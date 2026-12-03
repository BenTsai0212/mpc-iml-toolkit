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
each bar with at least `fill_hits` hits gives `grooves.feel.feel` of its pattern with
the `weight` of its hits. Each part of the feel is held by itself (#310): the
`four_on_floor` that is held is the one the last `HELD_BARS` of those bars agree on,
else the one held before, and the same for `hats` (`held_part`); the weight is the
mean of those bars. A bar whose `time` is `other` is a bar in which the time could not
be told, and says nothing about `time` (#312, `hold_time`): the `time` that is held is
the `time` the last `HELD_BARS` bars with a `time` other than `other` agree on (they
need not be next to each other), else the one held before. After `OTHER_BARS` such
bars in a row, `other` is held, and the bars before them no longer count towards the
next `time`. `varied` is held by itself in the same way as `four_on_floor` and `hats`,
and is false until it has been held (#320). A feel is held once each of `time`,
`four_on_floor` and `hats` has been held, not necessarily in the same bars (`hold`).
The feel that is held goes
to the map in every `Reading`, whether or not the tracker holds a groove (#308): the
bars of a move can differ too much from each other for the tracker to hold one. It is
`None` until a feel is held.

**The base bar** (#320, #322). Whether a bar is `varied` is read against the base bar,
home's bar (`grooves.feel.feel`'s `base`), as every other move is read against home.
After the map begins, among the last `BASE_BARS` read bars (those with at least
`fill_hits` hits) whose `time` and `four_on_floor` are the ones that are held, the
home bar is the one that the most other of those bars match (`grooves.feel.distance`
0); it needs at least one other, and the latest wins a tie (`base_bar`). It is found
once and kept until the map begins again (playing around it, or settling on another
pattern, does not replace it). The `time` and `four_on_floor` held when it was found
are home's: while the ones held differ from them there is no base bar (no bar is
varied), and when they are home's again the base bar is the home bar at once. A bar is
read against the base bar kept before it, so its `time` and `four_on_floor` are
compared with the ones that are held. When the set file names `home` (#326), home's
`time` and `four_on_floor` are the file's: the home bar is looked for only among bars
read while the ones held are the file's, bars read while they differ are not kept for
it, and until it is found there is no base bar (no bar is varied).

**What was read.** The log line of every bar line, and the state replies, also give
the pattern of the bar that ended (`K`, `S` and `H` rows of 16 steps), the offset of
its hits from their steps (`offset_ms`: the circular mean in ms, negative is early;
`-` for a bar without hits, #310), its feel, the feel that is held and the moves from
home (`what_was_read`). A feel that is varied ends with `, varied` in the log line and
with 1 in the state replies (#320).

**What a screen shows** (#328, RFC 0007 step 5). After `moves`, the state replies give
the map of the chosen set, so that a front end does not read set files: `set-title`,
`tempo`, `channel`, `levels` (from the lowest), `break` (`-` without one), `variants`
(three arguments for each, in file order: name, title and move, `-` for home) and
`starts` (the notes in the order of `SetFile.cells()`); each is `-` with no set chosen.
Then what is being played: `bar` (the bar being played, from 0, while the clock runs),
`now` (the hits placed so far in that bar, pads 1 to 14 by the roles in use, written as
`read` is), `home-bar` (the home bar once it is found), `away` (the `distance` of the
bar last read from the base bar it was read against), `hits` (its number of hits, as
given to the map) and `hears` (`hears`: what the band takes the drums for, and how
sure, 0 to 2; a bar last read whose `time` or `four_on_floor` is not home's and that
points at no variant points nowhere, so `hears` stays with the held place, #331); each
is `-` (`hears` `- 0`) when there is nothing to give. Between `starts` and `bar` come
the hits of every pad (#334): `pad-hits` (for pads 1 to 16, whatever the bank, the
number of hits since the preset was loaded; a front end lights a pad when its number
goes up) and `last-hit` (the pad, 1 to 16, and velocity of the newest hit; `- -` before
the first). The state is sent again at every bar line and at an early step as before,
and once after every pad hit (velocity above 0, `ClockAccess.on_pad`), in any clock
status: also for a pad whose role is `other`, for pads 15 and 16, and while the clock
does not run. A hit placed on step 0 of the next bar
(played just before the bar line, or moved there by `shift-ms`) is in `now` of that bar,
so the `read` of a bar has the hits `now` showed for it.

**Shift.** The control `shift-ms` (a whole number, `SHIFT_MS` -100 to 100, default 0)
places every pad hit on the grid as if it had arrived that many ms later
(`ClockAccess.shift_ms`), for a musician who plays ahead by the latency of the sound
(#310). A hit that moves past a bar line belongs to the next bar, in its reading and
in its early reading. With 0 nothing changes.

**Early.** In the last bar of a phrase, at step `EARLY_STEP` (12, `ClockAccess.on_step`),
the hits of the bar so far (pads 1 to 14) are read against the prototype of the
groove held at the bar line (`grooves.early.leaving`); that and the number of hits go
to `Map.early`. With `fill-more` above 0 (a whole number, `FILL_MORE` 0 to 8, default
0, #310), a bar that leaves the groove counts as a fill only when its kick and snare
hits before step 12 are at least `fill-more` more than the kick and snare steps of the
prototype before step 12 (`busier`). A start it returns is sent at once, with its Note
Off one 16th note later. Nothing is read there when no groove is held, the bar before
was not read, or the clock did not run from the bar line on.

**Settings.** Every field of `setmap.Settings` is a control (`SETTINGS`), and so are
`shift-ms` and `fill-more` (`PLAY_SETTINGS`, kept here so that the map stays free of
patterns), each refused while the clock runs; a value out of range changes nothing. A
new setting makes the map new.

**The set's settings** (#324). Choosing a set (the control `set`, or the data folder
read again while it is chosen) gives each setting a set file may name (every field of
`setmap.Settings`, and `fill-more`) the file's value (`SetFile.settings`), or its
default when the file does not name it, and logs one line that names them when the
file has `settings`, and one that names its home when the file has `home` (#326).
So a setting sent as a control before the set was chosen is
replaced. `shift-ms` is left as it is: it belongs to the machine, not to the set. A
control sent after that changes the setting until the set is chosen again or the data
folder is read again, as `role` does for the roles.

**Where the band begins.** At the bar line of bar 0 after Start the map, the tracker
and the held feel are new: home, the lowest level, meter 0. The musician starts Live
by launching that scene; nothing is sent for it. An incomplete bar is not read (the
tracker stops, as in `ensemble`). When Live and the map disagree, the control `resend`
(only while the clock runs) sends the start of the cell the band is in, at once, with
its Note Off one 16th note later.

**Mapping help.** While the clock is not running, `learn-start <variant> <level>` sends
the start of that cell (a level or the break) once, its Note On and Note Off at once,
so that the musician can map it in Live's MIDI map mode (as `learn-cc` in `ensemble`).
The starts go out on the engine's own port (`mpc-iml`), which the engine opens when it
starts with `--clock`, before Live plays (#318).

Without `--clock` it logs `NEEDS_CLOCK` and sends nothing. `ensemble` does not import
this module and plays as before.
"""

import dataclasses
import math
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import NamedTuple

from mpc_iml import __version__
from mpc_iml.clock import SIXTEENTHS, BarStart, ClockAccess, GridHit, PadHit, StepStart
from mpc_iml.content import ContentError
from mpc_iml.ensemble import DEFAULT_ROLES, ROLES
from mpc_iml.frames import PADS
from mpc_iml.grooves import CONTROL_PADS, STEPS, Pattern, Tracker, pattern
from mpc_iml.grooves.early import EARLY_STEP, cut, leaving
from mpc_iml.grooves.feel import Feel, distance, feel, moves, weight
from mpc_iml.presets import ControlHandler, Preset
from mpc_iml.setmap import PHRASE, Map, Reading, Settings, Step, status
from mpc_iml.sets import (
    FILL_MORE,
    SETTINGS,
    SetFile,
    Variant,
    home_text,
    read_set,
    settings_text,
)

__all__ = [
    "BASE_BARS",
    "FILL_MORE",
    "HELD_BARS",
    "OTHER_BARS",
    "HeldParts",
    "HeldTime",
    "NAME",
    "NEEDS_CLOCK",
    "PLAY_SETTINGS",
    "SETTINGS",
    "SHIFT_MS",
    "SET_FOLDER",
    "START_STEP",
    "START_VELOCITY",
    "PlaySet",
    "base_bar",
    "busier",
    "feel_text",
    "hears",
    "held_feel",
    "held_part",
    "hold",
    "hold_time",
    "make_preset",
    "offset_ms",
    "offset_text",
    "rows",
]

NAME = "play-set"

SET_FOLDER = "sets"
"""The set files, under the engine's data folder."""

HELD_BARS = 2
"""The bars whose feels must agree for that feel to be held."""

OTHER_BARS = 4
"""The bars in a row whose `time` is `other` after which `other` is held (#312)."""

_OTHER = "other"

BASE_BARS = 8
"""The read bars among which the base bar is found (#320)."""

START_VELOCITY = 100

START_STEP = 1
"""The step of the bar line's bar at which a start from `Map.bar` is sent."""

NEEDS_CLOCK = f"{NAME}: needs MIDI clock (start the engine with --clock); nothing is sent"

SHIFT_MS = (-100, 100)
"""The lowest and highest `shift-ms`."""

PLAY_SETTINGS = {"shift-ms": SHIFT_MS, "fill-more": FILL_MORE}
"""The controls (and state replies) of the settings of `play-set` itself (#310), each
a whole number in the range given, 0 by default."""

ReplyArgs = list[int | float | str]


def held_part[T](values: Sequence[T], before: T | None) -> T | None:
    """One part of the feel held after the last `HELD_BARS` `values` of that part: the
    value they agree on, else `before`."""
    if len(values) < HELD_BARS:
        return before
    last = values[-HELD_BARS:]
    return last[0] if all(v == last[0] for v in last) else before


@dataclasses.dataclass(frozen=True)
class HeldParts:
    """The parts of the feel that are held, each `None` until it has been held (`varied`
    false), and the weight of the last bars."""

    time: str | None = None
    four_on_floor: bool | None = None
    hats: str | None = None
    weight: float | None = None
    varied: bool = False

    @property
    def feel(self) -> Feel | None:
        """The feel that is held, `None` while a part has never been held."""
        if self.time is None or self.four_on_floor is None or self.hats is None:
            return None
        return Feel(self.time, self.four_on_floor, self.hats, self.weight, self.varied)


@dataclasses.dataclass(frozen=True)
class HeldTime:
    """The `time` that is held (`None` until one has been held), the last `HELD_BARS`
    times other than `other` that count towards the next one, and the bars in a row
    whose `time` is `other` (#312)."""

    time: str | None = None
    told: tuple[str, ...] = ()
    others: int = 0


def hold_time(time: str, before: HeldTime) -> HeldTime:
    """The `time` held after a read bar whose time is `time` (module docstring): a bar
    whose time is `other` changes nothing until it is the `OTHER_BARS`-th in a row, which
    holds `other` and leaves out the bars before; any other time counts with the last
    times other than `other` (`held_part`) and ends a run of `other`."""
    if time == _OTHER:
        others = before.others + 1
        if others < OTHER_BARS:
            return dataclasses.replace(before, others=others)
        return HeldTime(_OTHER, (), others)
    told = (*before.told, time)[-HELD_BARS:]
    return HeldTime(held_part(told, before.time), told, 0)


def hold(bars: Sequence[Feel], before: HeldParts, time: str | None) -> HeldParts:
    """The parts held after the feels of the read `bars`: `time` as given
    (`hold_time`), and each of `four_on_floor`, `hats` and `varied` by itself
    (`held_part` of the last `HELD_BARS`, from the part of `before`), with the mean
    weight of those bars (`None` when one is unknown). Fewer than `HELD_BARS` bars
    change only the time."""
    if len(bars) < HELD_BARS:
        return dataclasses.replace(before, time=time)
    last = bars[-HELD_BARS:]
    weights = [f.weight for f in last]
    mean = None if None in weights else sum(w for w in weights if w is not None) / len(weights)
    return HeldParts(
        time,
        held_part([f.four_on_floor for f in last], before.four_on_floor),
        held_part([f.hats for f in last], before.hats),
        mean,
        held_part([f.varied for f in last], before.varied) is True,
    )


def held_feel(bars: Sequence[Feel], before: Feel | None) -> Feel | None:
    """The feel held after the read `bars` when `before` was held (`hold_time` over
    all of `bars`, `hold`); `None` while a part has never been held."""
    if len(bars) < HELD_BARS:
        return before
    parts = HeldParts() if before is None else HeldParts(**dataclasses.asdict(before))
    time = HeldTime(parts.time)
    for f in bars:
        time = hold_time(f.time, time)
    return hold(bars, parts, time.time).feel


def base_bar(
    bars: Sequence[tuple[Pattern, Feel]], time: str | None, four_on_floor: bool | None
) -> Pattern | None:
    """The base bar among the last `BASE_BARS` read `bars` (pattern and feel) whose
    `time` and `four_on_floor` are the ones given: the one that the most other of those
    bars match (`distance` 0), the latest on a tie; `None` when none matches another."""
    found = [p for p, f in bars[-BASE_BARS:] if (f.time, f.four_on_floor) == (time, four_on_floor)]
    best: Pattern | None = None
    most = 0
    for i, p in enumerate(found):
        matches = sum(1 for j, q in enumerate(found) if j != i and distance(p, q) == 0)
        if matches and matches >= most:
            best, most = p, matches
    return best


def offset_ms(hits: Sequence[GridHit]) -> float | None:
    """How far `hits` fall from their steps: the circular mean of their offsets (a
    step is a whole turn), in ms at their tempo, negative when early; `None` without
    hits."""
    if not hits:
        return None
    sin = sum(math.sin(2 * math.pi * h.offset) for h in hits)
    cos = sum(math.cos(2 * math.pi * h.offset) for h in hits)
    steps = math.atan2(sin, cos) / (2 * math.pi)
    lengths = [h.offset_ms / h.offset for h in hits if h.offset]
    return steps * sum(lengths) / len(lengths) if lengths else 0.0


def offset_text(ms: float | None) -> str:
    """`ms` as a signed whole number (`+12`, `0`, `-45`); `-` for `None`."""
    if ms is None:
        return "-"
    whole = round(ms)
    return f"{whole:+d}" if whole else "0"


def busier(prototype: Pattern, hits: Sequence[GridHit], roles: Sequence[str], more: int) -> bool:
    """Whether the kick and snare `hits` before `EARLY_STEP` are at least `more` more
    than the kick and snare steps of `prototype` before it (always with `more` 0)."""
    if more <= 0:
        return True
    held = cut(prototype, EARLY_STEP)
    played = sum(
        1
        for h in hits
        if h.pad not in CONTROL_PADS
        and 0 <= h.pad < len(roles)
        and roles[h.pad] in ("kick", "snare")
        and 0 <= h.step < EARLY_STEP
    )
    return played >= len(held.kick) + len(held.snare) + more


def rows(p: Pattern) -> tuple[str, str, str]:
    """The kick, snare and hat of `p` as rows of 16 steps, for example
    `K x.......x.x.....`."""

    def row(letter: str, steps: frozenset[int]) -> str:
        return f"{letter} " + "".join("x" if s in steps else "." for s in range(STEPS))

    return row("K", p.kick), row("S", p.snare), row("H", p.hat)


def _weight(f: Feel) -> int | str:
    return round(f.weight) if f.weight is not None else "-"


def feel_text(f: Feel | None) -> str:
    """`f` in words, for example `normal, four on the floor, hats 8ths, weight 100`
    (and `, varied` when it is varied); `-` for `None`."""
    if f is None:
        return "-"
    floor = ", four on the floor" if f.four_on_floor else ""
    varied = ", varied" if f.varied else ""
    return f"{f.time}{floor}, hats {f.hats}, weight {_weight(f)}{varied}"


def _feel_args(f: Feel | None) -> list[int | float | str]:
    if f is None:
        return ["-", "-", "-", "-", "-"]
    return [f.time, int(f.four_on_floor), f.hats, _weight(f), int(f.varied)]


def _points(set_file: SetFile, home: Feel, f: Feel) -> Variant:
    """The variant the map would go to for `f`: the first, in file order, whose move is
    in `moves(home, f)`, else home."""
    found = moves(home, f)
    return next(
        (v for v in set_file.variants if v.move is not None and v.move in found), set_file.home
    )


def hears(read: Feel | None, held: Feel | None, map_: Map, step: Step | None) -> tuple[str, int]:
    """What the band takes the drums for, and how sure (0 to 2), from the feel of the
    bar last read (`read`), the feel that is held, the map and its last step (#328). The
    first rule that applies: `fill 2` while a start from `Map.early` is in that bar;
    `listening 1` (or 0 when that bar's `time` is `other` or no bar was read) while no
    feel is held; `sparse 2` when the last step goes somewhere for a sparse bar; the
    place the bar last read points at, `1`, when it points somewhere and that is another
    variant than the held feel points at; else the place the held feel points at, `2`.
    The bar last read points at the first variant in file order whose move is in its
    moves from home; else at home only when its `time` and `four_on_floor` are home's
    (#331); else nowhere. The held feel points at the same first variant, else home. A
    place is the move of the variant, or `home`."""
    if step is not None and step.early and step.start is not None:
        return ("fill", 2)
    home = map_.home
    if held is None or home is None:
        return ("listening", int(read is not None and read.time != "other"))
    if step is not None and step.why == "sparse":
        return ("sparse", 2)
    there = _points(map_.set, home, held)
    if read is not None:
        heard = _points(map_.set, home, read)
        on_home = (read.time, read.four_on_floor) == (home.time, home.four_on_floor)
        if heard != there and (heard is not map_.set.home or on_home):
            return (heard.move or "home", 1)
    return (there.move or "home", 2)


class _Read(NamedTuple):
    """The bar last read."""

    pattern: Pattern
    feel: Feel
    offset: float | None
    """ms (`offset_ms`)."""
    away: int | None
    """Its `distance` from the base bar it was read against, `None` without one."""
    hits: int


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
        self.shift_ms = 0
        """`shift-ms` (module docstring)."""
        self.fill_more = 0
        """`fill-more` (module docstring)."""
        self._map: Map | None = None
        self._step: Step | None = None
        self._tracker = Tracker()
        self._feels: list[Feel] = []
        self._parts = HeldParts()
        self._time = HeldTime()
        self._held: Feel | None = None
        self._bars: list[tuple[Pattern, Feel]] = []
        """The last read bars since the held `time` or `four_on_floor` changed, until the
        home bar is found."""
        self._skeleton: tuple[str | None, bool | None] = (None, None)
        """The held `time` and `four_on_floor` of `_bars`; home's once the home bar is
        found."""
        self._home: Pattern | None = None
        """The home bar, the base bar of home's `time` and `four_on_floor` (#322)."""
        self._base: Pattern | None = None
        self._groove: tuple[int, int] | None = None
        """The bar last read and the groove held in it."""
        self.roles: list[str] = list(DEFAULT_ROLES)
        """The roles in use, pads 1 to 16."""
        self._read: _Read | None = None
        """The bar last read."""
        self._now: list[GridHit] = []
        """The hits (pads 1 to 14, not `other`) placed in the bar being played or later."""
        self._pad_hits = [0] * PADS
        """The hits of pads 1 to 16, whatever the bank, since the preset was loaded."""
        self._last_hit: tuple[int, int] | None = None
        """The pad (1 to 16) and velocity of the newest hit."""

    def controls(self) -> dict[str, ControlHandler]:
        """The preset controls (`/mpciml/preset/play-set/<name>`)."""
        controls: dict[str, ControlHandler] = {"set": self._set_control}
        for name, field in SETTINGS.items():
            controls[name] = self._setting_control(name, field)
        for name in PLAY_SETTINGS:
            controls[name] = self._play_control(name)
        controls["role"] = self._role
        controls["resend"] = self._resend
        controls["learn-start"] = self._learn_start
        return controls

    def attach(self, access: ClockAccess) -> None:
        """The `Preset.clock` hook: read every bar line, step `EARLY_STEP` and every pad
        hit; the preset is loaded, so no pad has been hit yet."""
        with self._lock:
            self._access = access
            access.shift_ms = float(self.shift_ms)
            self._pad_hits = [0] * PADS
            self._last_hit = None
        access.on_bar(self.on_bar)
        access.on_step(self.on_step, EARLY_STEP)
        access.on_pad(self.on_pad)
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

    def _play_control(self, name: str) -> ControlHandler:
        low, high = PLAY_SETTINGS[name]

        def handle(args: Sequence[float | int | str]) -> None:
            with self._lock:
                if len(args) != 1:
                    raise ValueError(f"{name} takes one value, got {list(args)}")
                value = _whole(name, args[0])
                if not low <= value <= high:
                    raise ValueError(f"{name} must be {low} to {high}, got {value}")
                if self._running():
                    raise ValueError("the clock is running; stop the clock in the DAW first")
                if name == "shift-ms":
                    self.shift_ms = value
                    if self._access is not None:
                        self._access.shift_ms = float(value)
                else:
                    self.fill_more = value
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
        if found is not None:
            fields = {SETTINGS[k]: v for k, v in found.settings.items() if k in SETTINGS}
            self.settings = Settings(**fields)  # type: ignore[arg-type]
            fill_more = found.settings.get("fill-more", 0)
            self.fill_more = fill_more if isinstance(fill_more, int) else 0
            if found.named_settings:
                text = settings_text(found.settings)
                self._log(f"{NAME}: set {found.name!r} plays with settings {text}")
            home = home_text(found)
            if home is not None:
                self._log(f"{NAME}: set {found.name!r} plays from home {home}")
        self._new()

    def _new(self) -> None:
        """The map begins again: home, the lowest level, meter 0."""
        self._map = Map(self.set, self.settings) if self.set is not None else None
        self._step = None
        self._tracker = Tracker()
        self._feels = []
        self._parts = HeldParts()
        self._time = HeldTime()
        self._held = None
        self._bars = []
        self._skeleton = (None, None)
        self._home = None
        self._base = None
        self._groove = None
        self._read = None

    def on_pad(self, hit: PadHit) -> None:
        """A pad hit in any clock status: in `pad-hits` and `last-hit`, and in `now`
        when it is placed on the grid; the state is sent once (module docstring)."""
        with self._lock:
            if 0 <= hit.pad < PADS:
                self._pad_hits[hit.pad] += 1
                self._last_hit = (hit.pad + 1, hit.velocity)
            if hit.grid is not None:
                self._on_hit(hit.grid)
        if self._access is not None:
            self._access.report()

    def _on_hit(self, hit: GridHit) -> None:
        """Keep `hit` for `now` (pads 1 to 14, not `other`)."""
        if hit.pad in CONTROL_PADS or not 0 <= hit.pad < len(self.roles):
            return
        if self.roles[hit.pad] == "other":
            return
        self._now.append(hit)

    def _playing(self) -> int | None:
        """The bar being played, `None` while the clock does not run."""
        if self._access is None:
            return None
        state = self._access.state()
        return state.bar if state.status == "running" and state.tick >= 0 else None

    def _now_rows(self) -> tuple[str, str, str] | None:
        bar = self._playing()
        if bar is None:
            return None
        return rows(pattern([h for h in self._now if h.bar == bar], self.roles))

    def on_bar(self, start: BarStart) -> None:
        with self._lock:
            # a hit before the first tick after Start is not placed on the grid
            self._now = [h for h in self._now if h.bar == start.bar and start.bar > 0]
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
        bar_feel = feel(p, weight(h.velocity for h in hits), self._base)
        away = distance(p, self._base) if self._base is not None else None
        self._read = _Read(p, bar_feel, offset_ms(hits), away, len(hits))
        self._hold(p, bar_feel, hits)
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
            read = " ".join(rows(self._read.pattern)) if self._read is not None else "-"
            offset = offset_text(self._read.offset) if self._read is not None else "-"
            offset += " ms" if offset != "-" else ""
            bar_feel = feel_text(self._read.feel) if self._read is not None else "-"
            found = " ".join(self._moves()) or "-"
            return (
                f"read {read}; offset {offset}; feel {bar_feel};"
                f" held {feel_text(self._held)}; moves {found}"
            )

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
        fill = leaving(prototype, pattern(hits, self.roles)) and busier(
            prototype, hits, self.roles, self.fill_more
        )
        step = self._map.early(fill, len(hits))
        if step.start is None:
            return False
        self._step = step
        self._send(step, at.bar, at.step)
        self._log(f"{NAME}: {status(step)}")
        return True

    def _hold(self, p: Pattern, bar_feel: Feel, hits: Sequence[GridHit]) -> None:
        """Keep the feel of a bar with at least `fill_hits` hits, and find the base bar
        (module docstring)."""
        if len(hits) < self.settings.fill_hits:
            return
        self._feels = [*self._feels, bar_feel][-HELD_BARS:]
        self._time = hold_time(bar_feel.time, self._time)
        self._parts = hold(self._feels, self._parts, self._time.time)
        self._held = self._parts.feel
        skeleton = (self._parts.time, self._parts.four_on_floor)
        if self._home is None:
            if skeleton != self._skeleton:
                self._skeleton, self._bars = skeleton, []
            named = self.set is not None and self.set.home_time is not None
            if not named or skeleton == self._file_home():
                self._bars = [*self._bars, (p, bar_feel)][-BASE_BARS:]
                self._home = base_bar(self._bars, *skeleton)
        # once the home bar is found, `_skeleton` is home's
        self._base = self._home if skeleton == self._skeleton else None

    def _file_home(self) -> tuple[str | None, bool | None]:
        """Home's `time` and `four_on_floor` as the set file names them (#326)."""
        if self.set is None:
            return (None, None)
        return (self.set.home_time, self.set.home_four_on_floor)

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
            replies += [("shift-ms", [self.shift_ms]), ("fill-more", [self.fill_more])]
            replies += [
                ("roles", list(self.roles)),
                ("read", list(rows(self._read.pattern)) if self._read is not None else ["-"]),
                ("offset", [_offset_arg(self._read.offset if self._read is not None else None)]),
                ("feel", _feel_args(self._read.feel if self._read is not None else None)),
                ("held", _feel_args(self._held)),
                ("moves", list(self._moves()) or ["-"]),
            ]
            last: ReplyArgs = list(self._last_hit) if self._last_hit is not None else ["-", "-"]
            replies += _map_replies(self.set)
            replies += [("pad-hits", list(self._pad_hits)), ("last-hit", last)]
            return replies + self._playing_replies()

    def _playing_replies(self) -> list[tuple[str, ReplyArgs]]:
        """`bar`, `now`, `home-bar`, `away`, `hits` and `hears` (module docstring)."""
        bar = self._playing()
        now = self._now_rows()
        read = self._read
        away = read.away if read is not None and read.away is not None else "-"
        what: tuple[str, int] = ("-", 0)
        if self._map is not None and bar is not None:
            what = hears(read.feel if read is not None else None, self._held, self._map, self._step)
        return [
            ("bar", [bar if bar is not None else "-"]),
            ("now", list(now) if now is not None else ["-"]),
            ("home-bar", list(rows(self._home)) if self._home is not None else ["-"]),
            ("away", [away]),
            ("hits", [read.hits if read is not None else "-"]),
            ("hears", list(what)),
        ]

    def _clock_on(self) -> bool:
        return self._access is not None and self._access.scheduler is not None


def _map_replies(set_file: SetFile | None) -> list[tuple[str, ReplyArgs]]:
    """The map of `set_file` (module docstring); each `-` for `None`."""
    names = ("set-title", "tempo", "channel", "levels", "break", "variants", "starts")
    if set_file is None:
        return [(name, ["-"]) for name in names]
    tempo = set_file.tempo
    variants: ReplyArgs = []
    for v in set_file.variants:
        variants += [v.name, v.title, v.move or "-"]
    values: list[ReplyArgs] = [
        [set_file.title],
        [int(tempo) if float(tempo).is_integer() else tempo],
        [set_file.channel],
        list(set_file.levels),
        [set_file.break_ or "-"],
        variants,
        [c.note for c in set_file.cells()],
    ]
    return list(zip(names, values, strict=True))


def _offset_arg(ms: float | None) -> int | str:
    return round(ms) if ms is not None else "-"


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
