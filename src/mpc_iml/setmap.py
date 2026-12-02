"""The map of a set: where the band is, where it is about to go, and the meter (#297
PR 2, ADR 0016, RFC 0007 step 2).

No I/O, no random numbers, and `ensemble` does not import it: nothing that plays
changes. Step 3 of RFC 0007 sends the starts to Live.

A `Map` reads one `Reading` per whole bar: the tracker's `Decision`, the `Feel` that
is held (or `None`; `play-set` gives it whether or not a groove is held, #308) and the
number of hits. The band starts at home, on the lowest
level; a start is only ever sent for a cell of the set (`sets.Cell`). A groove is
**held** in a bar when the decision names a groove (`Decision.groove`), fills
included: the groove stays through a fill.

1. **Home.** The feel of the first reading with a feel is home. When the set file
   names `home` (#326), home's `time` and `four_on_floor` are the file's from the
   clock start on, and only its `hats` and `weight` are those of the first reading
   with a feel. So when the drums begin with the home groove, home is the same as
   without the field; when they begin with something else, for example half-time on a
   set whose home is `normal`, the first feel that is held is already a move
   (`half-time`), its variant is reached by the rules below, and the home groove after
   it leads back to home.
2. **Variant.** When a reading has a feel, the target variant is the first variant,
   in the order of the file, whose move is in `moves(home, feel)`; home when there is
   none. With `half_time` `level`, `half-time` is left out here. With no feel the
   target stays.
3. **Level.** A bar is read as a fill only when it has at least `fill_hits` hits (no
   drums is not a fill). With `fill_bars` `last`, a fill counts only in the last bar of
   a phrase and only through `Map.early`: the first bar of a move also leaves the held
   groove, and the bar-line reading cannot tell it from a fill, so a fill that reading
   finds, in any bar, asks for nothing. With `any`, a fill the bar-line reading finds
   counts too, and its request is dropped when the next reading confirms a new groove
   that starts at that bar (`Decision.new`): the bar was the first bar of a move. A fill
   that counts asks for one level up; at the top level for one down when `down` is
   `fill`, for nothing when `down` is `sparse`. With `down` `sparse`, a bar with at most
   `sparse_hits` hits while a groove is held asks for one level down (and is not read as
   a fill). With `half_time` `level`, a groove held in half-time (`half-time` in
   `moves(home, feel)`) asks for one level down when the groove before was not, and
   leaving it for one level up (only when the request for down was kept). A request that
   would leave the list is dropped; a later request replaces an earlier one.
4. **Gate.** With `gate` `fills`, a fill counts only when the meter (before its bar)
   is at least `gate_bars`. With `all`, a change of variant also waits for that. With
   `off`, everything counts. Sparse bars and half-time levels are not gated.
5. **One direction.** When a level and a variant are both asked for, the level is
   taken and the variant waits for the next phrase.
6. **When.** A phrase is `PHRASE` bars from the clock start (bar 0). `Map.bar` is
   called at every bar line with the reading of the bar that ended. At the bar line
   that begins the last bar of a phrase it returns the start to send, if the target is
   not where the band is; the start lands at the next bar line (ADR 0016).
   `Map.early(fill, hits)` is called once inside that last bar, at step 12, with the
   hits of the bar so far: a fill that
   counts there replaces what was returned (rule 5) and returns the start at once;
   that bar's reading is then not read as a fill again. With `fill_bars` `any`, a
   fill too late for `early` waits for the next phrase.
   **Into varied** (#320, #322): in a bar at whose bar line the map returned the start
   of a change to a variant whose move is `varied` (the musician playing around the
   groove), `early` counts no fill: the bars around it differ as much as it does, and
   the start returned at the bar line is the one that is sent. In every other bar
   fills count as above, also while the band is at that variant and `varied` is held.
7. **Meter.** One more for every bar with a held groove and no start returned; 0 when
   a start is returned; never above `meter_bars`; `full` at `meter_bars`. The meter
   never returns a start by itself.

The break of a set is not entered yet.
"""

from dataclasses import dataclass, field

from mpc_iml.grooves import Decision
from mpc_iml.grooves.early import EARLY_MIN
from mpc_iml.grooves.feel import Feel, moves
from mpc_iml.sets import Cell, SetFile

__all__ = [
    "DOWN",
    "FILL_BARS",
    "GATE",
    "HALF_TIME",
    "PHRASE",
    "WHY",
    "Map",
    "Reading",
    "Settings",
    "Step",
    "status",
]

PHRASE = 4
"""Bars in a phrase, from the clock start."""

DOWN = ("fill", "sparse")
FILL_BARS = ("last", "any")
GATE = ("fills", "all", "off")
HALF_TIME = ("variant", "level")
WHY = ("move", "fill", "sparse", "half-time")
"""Why the band goes somewhere."""


@dataclass(frozen=True)
class Settings:
    """Chosen before playing (RFC 0007, "Settings to compare by playing")."""

    down: str = "fill"
    """How the band goes down a level: a `fill` at the top level, or a `sparse` bar."""
    fill_bars: str = "last"
    """Where a fill counts: in the `last` bar of a phrase through `Map.early`, or in
    `any` bar."""
    fill_hits: int = EARLY_MIN
    """The fewest hits in a bar (so far, in `Map.early`) for it to be read as a fill."""
    gate: str = "fills"
    """Which readings count only when the meter is at least `gate_bars`."""
    gate_bars: int = 4
    half_time: str = "variant"
    """Whether half-time leads to a variant or down a level."""
    meter_bars: int = 8
    sparse_hits: int = 2
    """The most hits in a sparse bar."""

    def __post_init__(self) -> None:
        for name, value, allowed in (
            ("down", self.down, DOWN),
            ("fill_bars", self.fill_bars, FILL_BARS),
            ("gate", self.gate, GATE),
            ("half_time", self.half_time, HALF_TIME),
        ):
            if value not in allowed:
                raise ValueError(f"{name} must be one of {', '.join(allowed)}: {value!r}")
        if self.meter_bars < 1:
            raise ValueError(f"meter_bars must be at least 1: {self.meter_bars}")
        if not 0 <= self.gate_bars <= self.meter_bars:
            raise ValueError(f"gate_bars must be 0 to meter_bars: {self.gate_bars}")
        if self.fill_hits < 0:
            raise ValueError(f"fill_hits must be at least 0: {self.fill_hits}")
        if self.sparse_hits < 0:
            raise ValueError(f"sparse_hits must be at least 0: {self.sparse_hits}")


@dataclass(frozen=True)
class Reading:
    """One whole bar, as known at its end."""

    bar: int
    """From the clock start (0)."""
    decision: Decision
    feel: Feel | None
    """The feel that is held, or `None`."""
    hits: int
    """All hits in the bar."""


@dataclass(frozen=True)
class Step:
    """What the map says at a bar line, or inside the last bar of a phrase."""

    bar: int
    """The bar that ended, or the bar `early` was called in."""
    start: Cell | None
    """The start to send now, or `None`."""
    at: Cell
    """Where the band is."""
    next: Cell
    """Where it is about to go: the start in flight, else the plan if nothing else
    changes; `at` when it stays."""
    meter: int
    full: bool
    why: str | None
    """Why the band goes to `next` (`WHY`), or `None` when it stays."""
    early: bool = False
    """Returned by `Map.early`."""


@dataclass
class _Request:
    step: int
    """+1 up, -1 down."""
    why: str
    bar: int | None = None
    """The bar of the fill that asked, for a fill read at the bar line."""


@dataclass
class Map:
    """The state of the map for one set, from the clock start (module docstring)."""

    set: SetFile
    settings: Settings = field(default_factory=Settings)
    home: Feel | None = None
    meter: int = 0

    def __post_init__(self) -> None:
        self._variant = self.set.home.name
        self._level = 0
        self._target = self._variant
        self._request: _Request | None = None
        self._half = False
        self._half_down = False  # whether half-time took the band down
        self._last = -1  # the bar of the last reading
        # the start sent, why, and the bar after whose reading it has landed
        self._flight: tuple[Cell, str, int] | None = None
        self._early_bar: int | None = None  # the bar whose fill `early` took
        self._early_done = False
        self._varied = {v.name for v in self.set.variants if v.move == "varied"}
        self._into_varied: int | None = None  # the bar going into such a variant (rule 6)

    @property
    def at(self) -> Cell:
        return self.set.cell(self._variant, self.set.levels[self._level])

    def bar(self, reading: Reading) -> Step:
        """Read the bar that ended; at the bar line that begins the last bar of a phrase,
        return the start to send."""
        if self._flight is not None and reading.bar >= self._flight[2]:
            cell = self._flight[0]
            self._variant, self._level = cell.variant, self.set.levels.index(cell.level)
            self._flight = None
        self._read(reading)
        self._last = reading.bar
        self._early_done = False
        start: Cell | None = None
        why: str | None = None
        if (reading.bar + 1) % PHRASE == PHRASE - 1 and self._flight is None:
            planned = self._plan()
            if planned is not None:
                start, why = planned
                self._send(start, why, reading.bar + 1)
                if why == "move" and start.variant in self._varied:
                    self._into_varied = reading.bar + 1
        if start is not None:
            self.meter = 0
        elif reading.decision.groove is not None:
            self.meter = min(self.meter + 1, self.settings.meter_bars)
        return self._step(reading.bar, start, why)

    def early(self, fill: bool, hits: int) -> Step:
        """Inside the last bar of a phrase, at step 12: whether that bar is a fill, and
        the hits in it so far. A fill that counts replaces the start returned at the bar
        line. Elsewhere, or a second time in the same bar, it changes nothing."""
        now = self._last + 1
        last = now % PHRASE == PHRASE - 1
        fill = fill and hits >= self.settings.fill_hits
        fill = fill and now != self._into_varied  # rule 6
        if not fill or not last or self._early_done:
            self._early_done = self._early_done or last
            return self._step(now, None, None, early=True)
        self._early_done = True
        request = self._fill_request() if self._counts() else None
        if request is None:
            return self._step(now, None, None, early=True)
        self._early_bar = now
        self._request = None
        cell = self.set.cell(self._variant, self.set.levels[self._level + request.step])
        if self._flight is not None and self._flight[0] == cell:
            return self._step(now, None, None, early=True)
        self._send(cell, request.why, now)
        self.meter = 0
        return self._step(now, cell, request.why, early=True)

    def _read(self, reading: Reading) -> None:
        held = reading.decision.groove is not None
        feel = reading.feel
        if feel is not None:
            if self.home is None:
                self.home = self._home(feel)
            found = moves(self.home, feel)
            self._target = self._variant_for(found)
            if self.settings.half_time == "level":
                half = "half-time" in found
                if half and not self._half:
                    self._half_down = self._ask(_Request(-1, "half-time"))
                elif self._half and not half and self._half_down:
                    self._ask(_Request(1, "half-time"))
                    self._half_down = False
                self._half = half
        request = self._request
        if (
            reading.decision.new
            and request is not None
            and request.bar is not None
            and request.bar == reading.decision.start
        ):
            self._request = None  # the fill was the first bar of a move (rule 3)
        if reading.bar == self._early_bar:
            return  # `early` read this bar
        if self.settings.down == "sparse" and held and reading.hits <= self.settings.sparse_hits:
            self._ask(_Request(-1, "sparse"))
        elif (
            reading.decision.fill
            and self.settings.fill_bars == "any"
            and reading.hits >= self.settings.fill_hits
            and self._counts()
        ):
            request = self._fill_request()
            if request is not None:
                request.bar = reading.bar
                self._ask(request)

    def _home(self, feel: Feel) -> Feel:
        """Home from the first feel: the file's `time` and `four_on_floor` when it
        names `home` (rule 1)."""
        if self.set.home_time is None:
            return feel
        return Feel(self.set.home_time, self.set.home_four_on_floor, feel.hats, feel.weight)

    def _variant_for(self, found: tuple[str, ...]) -> str:
        for v in self.set.variants:
            if v.move is None or v.move not in found:
                continue
            if self.settings.half_time == "level" and v.move == "half-time":
                continue
            return v.name
        return self.set.home.name

    def _counts(self) -> bool:
        """Whether a fill counts now (rule 4)."""
        return self.settings.gate == "off" or self.meter >= self.settings.gate_bars

    def _fill_request(self) -> _Request | None:
        if self._level < len(self.set.levels) - 1:
            return _Request(1, "fill")
        return _Request(-1, "fill") if self.settings.down == "fill" else None

    def _ask(self, request: _Request) -> bool:
        """Keep `request` unless it would leave the list of levels."""
        if 0 <= self._level + request.step < len(self.set.levels):
            self._request = request
            return True
        return False

    def _plan(self) -> tuple[Cell, str] | None:
        """The start the target asks for from where the band is (rules 4 and 5)."""
        if self._request is not None:
            level = self.set.levels[self._level + self._request.step]
            return self.set.cell(self._variant, level), self._request.why
        if self._target != self._variant and (
            self.settings.gate != "all" or self.meter >= self.settings.gate_bars
        ):
            return self.set.cell(self._target, self.set.levels[self._level]), "move"
        return None

    def _send(self, cell: Cell, why: str, after: int) -> None:
        self._flight = (cell, why, after)
        self._request = None

    def _step(self, bar: int, start: Cell | None, why: str | None, early: bool = False) -> Step:
        at = self.at
        if self._flight is not None:
            nxt, why = self._flight[0], self._flight[1]
        else:
            planned = self._plan()
            nxt, why = planned if planned is not None else (at, None)
        full = self.meter >= self.settings.meter_bars
        return Step(bar, start, at, nxt, self.meter, full, why, early)


def status(step: Step) -> str:
    """One line of text about `step`, for a log."""
    where = f"{step.at.variant}/{step.at.level}"
    if step.next != step.at:
        where += f" -> {step.next.variant}/{step.next.level} ({step.why})"
    sent = f"; start note {step.start.note}" if step.start is not None else ""
    meter = f"meter {step.meter}" + (" full" if step.full else "")
    early = " (step 12)" if step.early else ""
    return f"bar {step.bar}{early}: {where}{sent}; {meter}"
