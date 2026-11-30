"""The built-in preset `play-set`: play a set from the drums (#304, RFC 0007 step 3,
ADR 0016).

The musician loads a set file (`<data folder>/sets/<name>.json`, `sets.read_set`),
starts Live and plays. At every bar line the hits of the bar that ended (pads 1 to
14) become a `grooves.Pattern` by the pad roles of `ensemble` (`DEFAULT_ROLES`) and
go to a `grooves.Tracker`; its `Decision`, the feel that is held and the number of
hits go to `setmap.Map.bar` in a `Reading`. A start the map returns is a Note On
(velocity 100) on the set's channel, sent one 16th note after that bar line (step 1
of the last bar of the phrase) with its Note Off at step 2, so that a Live clock
running slightly ahead does not launch the scene a bar early (#304, decision 4).

**The feel that is held.** The tracker's prototype follows a groove that is similar
enough to the home groove only after many bars, so the feel is read from the bars:
each of the last `HELD_BARS` bars with at least `fill_hits` hits gives
`grooves.feel.feel` of its pattern with the `weight` of its hits; when they all have
the same `time`, `four_on_floor` and `hats`, that feel (with the mean of the
weights) is held; otherwise the feel held before stays.

**Where the band begins.** At the bar line of bar 0 after Start the map, the tracker
and the held feel are new: home, the lowest level, meter 0. The musician starts Live
by launching that scene; nothing is sent for it. An incomplete bar is not read (the
tracker stops, as in `ensemble`).

Without `--clock` it logs `NEEDS_CLOCK` and sends nothing. `ensemble` does not import
this module and plays as before.
"""

import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from mpc_iml import __version__
from mpc_iml.clock import BarStart, ClockAccess, GridHit
from mpc_iml.content import ContentError
from mpc_iml.ensemble import DEFAULT_ROLES
from mpc_iml.grooves import CONTROL_PADS, Pattern, Tracker, pattern
from mpc_iml.grooves.feel import Feel, feel, weight
from mpc_iml.presets import ControlHandler, Preset
from mpc_iml.setmap import Map, Reading, Settings, Step, status
from mpc_iml.sets import SetFile, read_set

__all__ = [
    "HELD_BARS",
    "NAME",
    "NEEDS_CLOCK",
    "SET_FOLDER",
    "START_STEP",
    "START_VELOCITY",
    "PlaySet",
    "held_feel",
    "make_preset",
]

NAME = "play-set"

SET_FOLDER = "sets"
"""The set files, under the engine's data folder."""

HELD_BARS = 2
"""The bars whose feels must agree for that feel to be held."""

START_VELOCITY = 100

START_STEP = 1
"""The step of the bar line's bar at which a start from `Map.bar` is sent."""

NEEDS_CLOCK = f"{NAME}: needs MIDI clock (start the engine with --clock); nothing is sent"

ReplyArgs = list[int | float | str]


def held_feel(bars: Sequence[Feel], before: Feel | None) -> Feel | None:
    """The feel held after the feels of the last `HELD_BARS` read `bars`: theirs when
    they agree on `time`, `four_on_floor` and `hats` (with the mean weight, `None` when
    one is unknown), else `before`."""
    if len(bars) < HELD_BARS:
        return before
    last = bars[-HELD_BARS:]
    first = last[0]
    if any(
        (f.time, f.four_on_floor, f.hats) != (first.time, first.four_on_floor, first.hats)
        for f in last
    ):
        return before
    weights = [f.weight for f in last]
    mean = None if None in weights else sum(w for w in weights if w is not None) / len(weights)
    return Feel(first.time, first.four_on_floor, first.hats, mean)


class PlaySet:
    """The state of the preset (module docstring); every method may be called from
    any thread."""

    def __init__(self, log: Callable[[str], None] = lambda line: print(line, file=sys.stderr)):
        self._log = log
        self._lock = threading.RLock()
        self._access: ClockAccess | None = None
        self.sets: dict[str, SetFile] = {}
        self.skipped = 0
        """Set files with errors at the last read."""
        self.set: SetFile | None = None
        self.settings = Settings()
        self._map: Map | None = None
        self._step: Step | None = None
        self._tracker = Tracker()
        self._feels: list[Feel] = []
        self._held: Feel | None = None

    def controls(self) -> dict[str, ControlHandler]:
        """The preset controls (`/mpciml/preset/play-set/<name>`)."""
        return {"set": self._set_control}

    def attach(self, access: ClockAccess) -> None:
        """The `Preset.clock` hook: read every bar line."""
        with self._lock:
            self._access = access
        access.on_bar(self.on_bar)
        if access.scheduler is None:
            self._log(NEEDS_CLOCK)

    def data_folder(self, folder: Path) -> None:
        """The `Preset.data_folder` hook: read the set files in `<folder>/sets/`. A file
        with errors is skipped and counted; the chosen set is read again, or dropped
        when its file is gone."""
        sets: dict[str, SetFile] = {}
        skipped = 0
        paths = (
            sorted((folder / SET_FOLDER).glob("*.json")) if (folder / SET_FOLDER).is_dir() else []
        )
        for path in paths:
            try:
                found = read_set(path)
            except ContentError as error:
                self._log(f"{NAME}: skipped a set file: {error}")
                skipped += 1
                continue
            sets[found.name] = found
        with self._lock:
            self.sets, self.skipped = sets, skipped
            chosen = self.set.name if self.set is not None else None
            self._choose(sets.get(chosen) if chosen is not None else None)

    def _running(self) -> bool:
        return self._access is not None and self._access.state().status == "running"

    def _set_control(self, args: Sequence[float | int | str]) -> None:
        with self._lock:
            if len(args) != 1 or args[0] not in self.sets:
                known = ", ".join(self.sets) or "none"
                raise ValueError(f"expected one of the sets ({known}), got {list(args)}")
            if self._running():
                raise ValueError("the clock is running; stop the clock in the DAW first")
            self._choose(self.sets[str(args[0])])

    def _choose(self, found: SetFile | None) -> None:
        self.set = found
        self._new()

    def _new(self) -> None:
        """The map begins again: home, the lowest level, meter 0."""
        self._map = Map(self.set, self.settings) if self.set is not None else None
        self._step = None
        self._tracker = Tracker()
        self._feels = []
        self._held = None

    def on_bar(self, start: BarStart) -> None:
        with self._lock:
            changed = self._on_bar(start)
        if changed and self._access is not None:
            self._access.report()

    def _on_bar(self, start: BarStart) -> bool:
        """Read the bar that ended; `True` when there is something to report."""
        if start.bar == 0:
            self._new()
            return True
        if self._map is None or self.set is None:
            return False
        if not start.complete:
            self._tracker.stop()
            return False
        bar = start.bar - 1
        hits = [h for h in start.hits if h.pad not in CONTROL_PADS]
        p = pattern(hits, DEFAULT_ROLES)
        decision = self._tracker.observe(bar, p)
        self._hold(p, hits)
        held = self._held if decision.groove is not None else None
        step = self._map.bar(Reading(bar, decision, held, len(hits)))
        self._step = step
        if step.start is not None and self._access is not None:
            scheduler = self._access.scheduler
            if scheduler is not None:
                scheduler.note(
                    start.bar,
                    START_STEP,
                    step.start.note,
                    START_VELOCITY,
                    channel=self.set.channel,
                )
        self._log(f"{NAME}: {status(step)}")
        return True

    def _hold(self, p: Pattern, hits: Sequence[GridHit]) -> None:
        """Read the feel of a bar with at least `fill_hits` hits (module docstring)."""
        if len(hits) < self.settings.fill_hits:
            return
        self._feels = [*self._feels, feel(p, weight(h.velocity for h in hits))][-HELD_BARS:]
        self._held = held_feel(self._feels, self._held)

    def state(self) -> list[tuple[str, ReplyArgs]]:
        """The state replies (ADR 0009)."""
        with self._lock:
            replies: list[tuple[str, ReplyArgs]] = [
                ("sets", list(self.sets)),
                ("skipped", [self.skipped]),
                ("set", [self.set.name if self.set is not None else "-"]),
                ("clock", ["ok" if self._clock_on() else "needs-clock"]),
            ]
            if self._map is None:
                replies += [("at", ["-", "-"]), ("next", ["-", "-", "-"]), ("meter", [0, 0])]
            else:
                step = self._step
                at = step.at if step is not None else self._map.at
                nxt = step.next if step is not None else at
                why = step.why if step is not None and step.why is not None else "-"
                meter, full = (step.meter, int(step.full)) if step is not None else (0, 0)
                replies += [
                    ("at", [at.variant, at.level]),
                    ("next", [nxt.variant, nxt.level, why]),
                    ("meter", [meter, full]),
                ]
            s = self.settings
            replies += [
                ("down", [s.down]),
                ("fill-bars", [s.fill_bars]),
                ("fill-hits", [s.fill_hits]),
                ("gate", [s.gate]),
                ("gate-bars", [s.gate_bars]),
                ("half-time", [s.half_time]),
                ("meter-bars", [s.meter_bars]),
                ("sparse-hits", [s.sparse_hits]),
            ]
            return replies

    def _clock_on(self) -> bool:
        return self._access is not None and self._access.scheduler is not None


def make_preset(log: Callable[[str], None] | None = None) -> Preset:
    """The built-in preset `play-set`, with no set chosen."""
    play = PlaySet(log) if log is not None else PlaySet()
    return Preset(
        name=NAME,
        version=__version__,
        description=(
            "Play a set in Live from the drums: reads moves and fills bar by bar and"
            " sends the MIDI note that starts the next scene (needs --clock)"
        ),
        outputs=(),
        controls=play.controls(),
        clock=play.attach,
        state=play.state,
        data_folder=play.data_folder,
    )
