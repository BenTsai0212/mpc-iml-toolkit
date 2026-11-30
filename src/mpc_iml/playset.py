"""The built-in preset `play-set`: play a set from the drums (#304, RFC 0007 step 3,
ADR 0016).

The musician loads a set file (`<data folder>/sets/<name>.json`, `sets.read_set`),
starts Live and plays. At every bar line the hits of the bar that ended (pads 1 to
14) become a `grooves.Pattern` by the pad roles in use and go to a
`grooves.Tracker`; its `Decision`, the feel that is held and the number of hits go
to `setmap.Map.bar` in a `Reading`. A start the map returns is a Note On
(velocity 100) on the set's channel, sent one 16th note after that bar line (step 1
of the last bar of the phrase) with its Note Off at step 2, so that a Live clock
running slightly ahead does not launch the scene a bar early (#304, decision 4).

**Roles.** The roles in use are the chosen set's (`SetFile.roles`: its `roles`, else
`ensemble.DEFAULT_ROLES`); with no set, `DEFAULT_ROLES`. The control `role <pad 1-16>
<kick|snare|hat|other>` (as in `ensemble`, only while the clock is not running)
changes one pad until another set is chosen or the data folder is read again, and
makes the map new (#308).

**The feel that is held.** The tracker's prototype follows a groove that is similar
enough to the home groove only after many bars, so the feel is read from the bars:
each of the last `HELD_BARS` bars with at least `fill_hits` hits gives
`grooves.feel.feel` of its pattern with the `weight` of its hits; when they all have
the same `time`, `four_on_floor` and `hats`, that feel (with the mean of the
weights) is held; otherwise the feel held before stays. The feel that is held goes
to the map in every `Reading`, whether or not the tracker holds a groove (#308): the
bars of a move can differ too much from each other for the tracker to hold one. It is
`None` until a feel is held.

**What was read.** The log line of every bar line, and the state replies, also give
the pattern of the bar that ended (`K`, `S` and `H` rows of 16 steps), its feel, the
feel that is held and the moves from home (`what_was_read`).

**Early.** In the last bar of a phrase, at step `EARLY_STEP` (12, `ClockAccess.on_step`),
the hits of the bar so far (pads 1 to 14) are read against the prototype of the
groove held at the bar line (`grooves.early.leaving`); that and the number of hits go
to `Map.early`. A start it returns is sent at once, with its Note Off one 16th note
later. Nothing is read there when no groove is held, the bar before was not read, or
the clock did not run from the bar line on.

**Settings.** Every field of `setmap.Settings` is a control (`SETTINGS`), refused while
the clock runs; a value `Settings` refuses changes nothing. A new setting makes the
map new.

**Where the band begins.** At the bar line of bar 0 after Start the map, the tracker
and the held feel are new: home, the lowest level, meter 0. The musician starts Live
by launching that scene; nothing is sent for it. An incomplete bar is not read (the
tracker stops, as in `ensemble`). When Live and the map disagree, the control `resend`
(only while the clock runs) sends the start of the cell the band is in, at once, with
its Note Off one 16th note later.

**Mapping help.** While the clock is not running, `learn-start <variant> <level>` sends
the start of that cell (a level or the break) once, its Note On and Note Off at once,
so that the musician can map it in Live's MIDI map mode (as `learn-cc` in `ensemble`).

Without `--clock` it logs `NEEDS_CLOCK` and sends nothing. `ensemble` does not import
this module and plays as before.
"""

import dataclasses
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from mpc_iml import __version__
from mpc_iml.clock import SIXTEENTHS, BarStart, ClockAccess, GridHit, StepStart
from mpc_iml.content import ContentError
from mpc_iml.ensemble import DEFAULT_ROLES, ROLES
from mpc_iml.frames import PADS
from mpc_iml.grooves import CONTROL_PADS, STEPS, Pattern, Tracker, pattern
from mpc_iml.grooves.early import EARLY_STEP, leaving
from mpc_iml.grooves.feel import Feel, feel, moves, weight
from mpc_iml.presets import ControlHandler, Preset
from mpc_iml.setmap import PHRASE, Map, Reading, Settings, Step, status
from mpc_iml.sets import SetFile, read_set

__all__ = [
    "HELD_BARS",
    "NAME",
    "NEEDS_CLOCK",
    "SETTINGS",
    "SET_FOLDER",
    "START_STEP",
    "START_VELOCITY",
    "PlaySet",
    "feel_text",
    "held_feel",
    "make_preset",
    "rows",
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

SETTINGS = {
    "down": "down",
    "fill-bars": "fill_bars",
    "fill-hits": "fill_hits",
    "gate": "gate",
    "gate-bars": "gate_bars",
    "half-time": "half_time",
    "meter-bars": "meter_bars",
    "sparse-hits": "sparse_hits",
}
"""The controls (and state replies) of the fields of `setmap.Settings`."""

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


def rows(p: Pattern) -> tuple[str, str, str]:
    """The kick, snare and hat of `p` as rows of 16 steps, for example
    `K x.......x.x.....`."""

    def row(letter: str, steps: frozenset[int]) -> str:
        return f"{letter} " + "".join("x" if s in steps else "." for s in range(STEPS))

    return row("K", p.kick), row("S", p.snare), row("H", p.hat)


def _weight(f: Feel) -> int | str:
    return round(f.weight) if f.weight is not None else "-"


def feel_text(f: Feel | None) -> str:
    """`f` in words, for example `normal, four on the floor, hats 8ths, weight 100`;
    `-` for `None`."""
    if f is None:
        return "-"
    floor = ", four on the floor" if f.four_on_floor else ""
    return f"{f.time}{floor}, hats {f.hats}, weight {_weight(f)}"


def _feel_args(f: Feel | None) -> list[int | float | str]:
    if f is None:
        return ["-", "-", "-", "-"]
    return [f.time, int(f.four_on_floor), f.hats, _weight(f)]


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
        self._groove: tuple[int, int] | None = None
        """The bar last read and the groove held in it."""
        self.roles: list[str] = list(DEFAULT_ROLES)
        """The roles in use, pads 1 to 16."""
        self._read: tuple[Pattern, Feel] | None = None
        """The pattern and feel of the bar last read."""

    def controls(self) -> dict[str, ControlHandler]:
        """The preset controls (`/mpciml/preset/play-set/<name>`)."""
        controls: dict[str, ControlHandler] = {"set": self._set_control}
        for name, field in SETTINGS.items():
            controls[name] = self._setting_control(name, field)
        controls["role"] = self._role
        controls["resend"] = self._resend
        controls["learn-start"] = self._learn_start
        return controls

    def attach(self, access: ClockAccess) -> None:
        """The `Preset.clock` hook: read every bar line and step `EARLY_STEP`."""
        with self._lock:
            self._access = access
        access.on_bar(self.on_bar)
        access.on_step(self.on_step, EARLY_STEP)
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

    def _setting_control(self, name: str, field: str) -> ControlHandler:
        def handle(args: Sequence[float | int | str]) -> None:
            with self._lock:
                if len(args) != 1:
                    raise ValueError(f"{name} takes one value, got {list(args)}")
                if self._running():
                    raise ValueError("the clock is running; stop the clock in the DAW first")
                value: int | str
                if isinstance(getattr(self.settings, field), int):
                    value = _whole(name, args[0])
                else:
                    value = str(args[0])
                fields = dataclasses.asdict(self.settings)
                fields[field] = value
                self.settings = Settings(**fields)
                self._new()

        return handle

    def _role(self, args: Sequence[float | int | str]) -> None:
        """Change the role of one pad (clock not running); the map is new."""
        if len(args) != 2 or args[1] not in ROLES:
            raise ValueError(f"expected a pad 1-16 and one of {', '.join(ROLES)}, got {list(args)}")
        pad = _whole("role", args[0])
        if not 1 <= pad <= PADS:
            raise ValueError(f"expected a pad 1-{PADS}, got {pad}")
        with self._lock:
            if self._running():
                raise ValueError("the clock is running; stop the clock in the DAW first")
            self.roles[pad - 1] = str(args[1])
            self._new()

    def _resend(self, args: Sequence[float | int | str]) -> None:
        """Send the start of the cell the band is in at once, and its Note Off one 16th
        note later (only while the clock runs)."""
        if args:
            raise ValueError(f"expected no arguments, got {list(args)}")
        with self._lock:
            if self._access is None or self._access.scheduler is None:
                raise ValueError(NEEDS_CLOCK)
            if not self._running():
                raise ValueError("the clock is not running; start the clock in the DAW first")
            if self._map is None or self.set is None:
                raise ValueError("no set is chosen")
            at = self._step.at if self._step is not None else self._map.at
            channel = self.set.channel - 1
            scheduler = self._access.scheduler
            tick = max(self._access.state().tick, 0)
            scheduler.send_now([bytes([0x90 | channel, at.note, START_VELOCITY])])
            scheduler.at(0, tick + SIXTEENTHS, [bytes([0x80 | channel, at.note, 0])], 1)
            self._log(f"{NAME}: resent {at.variant}/{at.level}; start note {at.note}")

    def _learn_start(self, args: Sequence[float | int | str]) -> None:
        """Send the start of one cell once, so that Live can map it (clock not running)."""
        with self._lock:
            if self._access is None or self._access.scheduler is None:
                raise ValueError(NEEDS_CLOCK)
            if self.set is None:
                raise ValueError("no set is chosen")
            if len(args) != 2:
                raise ValueError(f"expected <variant> <level>, got {list(args)}")
            try:
                cell = self.set.cell(str(args[0]), str(args[1]))
            except KeyError:
                cells = ", ".join(f"{c.variant} {c.level}" for c in self.set.cells())
                raise ValueError(f"expected one of the cells ({cells}), got {list(args)}") from None
            if self._running():
                raise ValueError("the clock is running; stop the clock in the DAW first")
            channel = self.set.channel - 1
            self._access.scheduler.send_now(
                [
                    bytes([0x90 | channel, cell.note, START_VELOCITY]),
                    bytes([0x80 | channel, cell.note, 0]),
                ]
            )

    def _choose(self, found: SetFile | None) -> None:
        self.set = found
        self.roles = list(found.roles if found is not None else DEFAULT_ROLES)
        self._new()

    def _new(self) -> None:
        """The map begins again: home, the lowest level, meter 0."""
        self._map = Map(self.set, self.settings) if self.set is not None else None
        self._step = None
        self._tracker = Tracker()
        self._feels = []
        self._held = None
        self._groove = None
        self._read = None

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
            self._groove = None
            return False
        bar = start.bar - 1
        hits = [h for h in start.hits if h.pad not in CONTROL_PADS]
        p = pattern(hits, self.roles)
        decision = self._tracker.observe(bar, p)
        self._groove = (bar, decision.groove) if decision.groove is not None else None
        bar_feel = feel(p, weight(h.velocity for h in hits))
        self._read = (p, bar_feel)
        self._hold(bar_feel, hits)
        step = self._map.bar(Reading(bar, decision, self._held, len(hits)))
        self._step = step
        self._send(step, start.bar, START_STEP)
        self._log(f"{NAME}: {status(step)}; {self.what_was_read()}")
        return True

    def _moves(self) -> tuple[str, ...]:
        home = self._map.home if self._map is not None else None
        if home is None or self._held is None:
            return ()
        return moves(home, self._held)

    def what_was_read(self) -> str:
        """The bar last read, its feel, the feel that is held and the moves from home,
        for the log line of a bar."""
        with self._lock:
            read = " ".join(rows(self._read[0])) if self._read is not None else "-"
            bar_feel = feel_text(self._read[1]) if self._read is not None else "-"
            found = " ".join(self._moves()) or "-"
            return f"read {read}; feel {bar_feel}; held {feel_text(self._held)}; moves {found}"

    def _send(self, step: Step, bar: int, at: int) -> None:
        """The start of `step`, if any, at step `at` of `bar`, and its Note Off one 16th
        note later."""
        if step.start is None or self.set is None or self._access is None:
            return
        scheduler = self._access.scheduler
        if scheduler is not None:
            scheduler.note(bar, at, step.start.note, START_VELOCITY, channel=self.set.channel)

    def on_step(self, at: StepStart) -> None:
        with self._lock:
            changed = self._on_step(at)
        if changed and self._access is not None:
            self._access.report()

    def _on_step(self, at: StepStart) -> bool:
        """Step `EARLY_STEP` of a bar: `Map.early` in the last bar of a phrase (module
        docstring); `True` when it returned a start."""
        if self._map is None or at.bar % PHRASE != PHRASE - 1 or not at.complete:
            return False
        if self._groove is None or self._groove[0] != at.bar - 1:
            return False
        groove = self._groove[1]
        prototype = next((g.prototype for g in self._tracker.grooves if g.id == groove), None)
        if prototype is None:
            return False
        hits = [h for h in at.hits if h.pad not in CONTROL_PADS]
        fill = leaving(prototype, pattern(hits, self.roles))
        step = self._map.early(fill, len(hits))
        if step.start is None:
            return False
        self._step = step
        self._send(step, at.bar, at.step)
        self._log(f"{NAME}: {status(step)}")
        return True

    def _hold(self, bar_feel: Feel, hits: Sequence[GridHit]) -> None:
        """Keep the feel of a bar with at least `fill_hits` hits (module docstring)."""
        if len(hits) < self.settings.fill_hits:
            return
        self._feels = [*self._feels, bar_feel][-HELD_BARS:]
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
            replies += [(name, [getattr(self.settings, field)]) for name, field in SETTINGS.items()]
            replies += [
                ("roles", list(self.roles)),
                ("read", list(rows(self._read[0])) if self._read is not None else ["-"]),
                ("feel", _feel_args(self._read[1] if self._read is not None else None)),
                ("held", _feel_args(self._held)),
                ("moves", list(self._moves()) or ["-"]),
            ]
            return replies

    def _clock_on(self) -> bool:
        return self._access is not None and self._access.scheduler is not None


def _whole(name: str, value: float | int | str) -> int:
    """`value` as a whole number, for the control `name`."""
    try:
        number = float(value)
    except ValueError:
        number = 0.5
    if isinstance(value, bool) or not number.is_integer():
        raise ValueError(f"{name} takes a whole number, got {value!r}")
    return int(number)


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
