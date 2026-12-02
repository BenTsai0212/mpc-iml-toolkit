"""The map of a set: tables of readings and the starts expected (#297 PR 2)."""

import copy
from typing import Any

import pytest

from mpc_iml.grooves import PART_ROLES, STEPS, Decision, Pattern, Tracker
from mpc_iml.grooves.early import EARLY_MIN, EARLY_STEP, leaving
from mpc_iml.grooves.feel import Feel, feel
from mpc_iml.setmap import PHRASE, Map, Reading, Settings, Step, status
from mpc_iml.sets import Cell, SetFile, parse_set

SET: dict[str, Any] = {
    "format": "mpc-iml-set",
    "format_version": 1,
    "name": "test-map",
    "title": "Test map",
    "tempo": 90,
    "levels": ["verse", "chorus"],
    "break": "breakdown",
    "variants": [
        {"name": "home"},
        {"name": "slow", "move": "half-time"},
        {"name": "club", "move": "four-on-the-floor"},
    ],
    "starts": {
        "home": {"verse": 36, "chorus": 37, "breakdown": 38},
        "slow": {"verse": 40, "chorus": 41, "breakdown": 42},
        "club": {"verse": 44, "chorus": 45, "breakdown": 46},
    },
}

FEELS = {
    "h": Feel("normal", False, "8ths"),
    "H": Feel("half", False, "8ths"),
    "F": Feel("normal", True, "8ths"),
    "v": Feel("normal", False, "8ths", varied=True),
}


def make_set(**fields: Any) -> SetFile:
    data = copy.deepcopy(SET)
    data.update(fields)
    return parse_set(data, "test-map.json")


def readings(bars: str) -> list[tuple[Reading, bool]]:
    """One reading per character, and whether `early` sees a fill in that bar:

    `h`, `H`, `F`, `v` a groove bar with that feel (`v` varied); `f` a fill (the groove
    stays); `E` a fill that `early` sees too; `s` a sparse fill (1 hit); `.` no drums,
    no groove.
    """
    out: list[tuple[Reading, bool]] = []
    feel: Feel | None = None
    for bar, token in enumerate(bars):
        if token in FEELS:
            feel = FEELS[token]
            out.append((Reading(bar, Decision(bar, groove=1), feel, 8), False))
        elif token in "fEs":
            hits = 1 if token == "s" else 6
            decision = Decision(bar, groove=1, fill=True)
            out.append((Reading(bar, decision, feel, hits), token == "E"))
        else:
            feel = None
            out.append((Reading(bar, Decision(bar), None, 0), False))
    return out


def play(bars: str, settings: Settings | None = None, found: SetFile | None = None) -> list[Any]:
    """The starts as `(bar, note)`; `early` starts as `(bar, note, "early")`."""
    m = Map(found or make_set(), settings or Settings())
    starts: list[Any] = []
    for reading, early in readings(bars):
        if (reading.bar % PHRASE) == PHRASE - 1:
            step = m.early(early, reading.hits)
            if step.start is not None:
                starts.append((reading.bar, step.start.note, "early"))
        step = m.bar(reading)
        if step.start is not None:
            starts.append((reading.bar, step.start.note))
    return starts


# Starts are returned at the bar line after bars 2, 6, 10 … (the line that begins the
# last bar of a phrase), and land a bar later.

STAYING_HOME = [
    ("hhhhhhhhhhhh", Settings(), []),
    ("hhhhhhhhhhhh", Settings(gate="all"), []),
    ("hhhhhhhhhhhh", Settings(gate="off", down="sparse", half_time="level"), []),
]


@pytest.mark.parametrize(("bars", "settings", "expected"), STAYING_HOME)
def test_staying_home(bars: str, settings: Settings, expected: list[Any]) -> None:
    assert play(bars, settings) == expected


MOVE_AND_BACK = [
    # half-time from bar 4: slow at the line after bar 6; home again from bar 8
    ("hhhhHHHHhhhh", Settings(), [(6, 40), (10, 36)]),
    ("hhhhFFFFhhhh", Settings(), [(6, 44), (10, 36)]),
    # half-time is a level: nothing below the verse, so no start, and leaving it
    # does not go up
    ("hhhhHHHHhhhh", Settings(half_time="level"), []),
    # gate all: at bar 2 the meter is 2, the move waits for bar 6
    ("hhHHHHHH", Settings(gate="all"), [(6, 40)]),
    ("hhHHHHHH", Settings(), [(2, 40)]),
    ("hhHHHHHH", Settings(gate="off"), [(2, 40)]),
    # gate all, back home: the meter is 3 at bar 10 (a start at 6), home waits for 14
    ("hhhhHHHHhhhhhhhh", Settings(gate="all"), [(6, 40), (14, 36)]),
    ("hhhhHHHHhhhh", Settings(down="sparse"), [(6, 40), (10, 36)]),
]


@pytest.mark.parametrize(("bars", "settings", "expected"), MOVE_AND_BACK)
def test_a_move_and_back(bars: str, settings: Settings, expected: list[Any]) -> None:
    assert play(bars, settings) == expected


FILLS = [
    # a fill in bar 5 with the meter at 5: chorus at the line after bar 6
    ("hhhhhfhh", Settings(fill_bars="any"), [(6, 37)]),
    # a fill in bar 1 with the meter at 1: below the gate
    ("hfhhhhhh", Settings(fill_bars="any"), []),
    ("hfhhhhhh", Settings(fill_bars="any", gate="all"), []),
    ("hfhhhhhh", Settings(fill_bars="any", gate="off"), [(2, 37)]),
    ("hfhhhhhh", Settings(fill_bars="any", gate_bars=1), [(2, 37)]),
    # a fill in bar 3, at the gate (meter 3 < 4) does not count; bar 4 (meter 4) does
    ("hhhfhhhh", Settings(fill_bars="any"), []),
    ("hhhhfhhh", Settings(fill_bars="any"), [(6, 37)]),
    # a fill in the last bar, through early: sent at once in bar 7
    ("hhhhhhhEhhhh", Settings(), [(7, 37, "early")]),
    # a fill in the last bar that early does not see: waits for the next phrase
    ("hhhhhhhfhhhh", Settings(fill_bars="any"), [(10, 37)]),
    # early below the gate: no start, and the bar's reading does not count either
    ("hhhEhhhhhhhh", Settings(), []),
    ("hhhEhhhh", Settings(gate="off"), [(3, 37, "early")]),
]


@pytest.mark.parametrize(("bars", "settings", "expected"), FILLS)
def test_fills(bars: str, settings: Settings, expected: list[Any]) -> None:
    assert play(bars, settings) == expected


TOP = [
    # up at 6 (landing at 8); the meter is 4 again at bar 10; a fill in 11 is too late
    # for 10 and lands in 14
    ("hhhhhfhhhhhfhhhh", Settings(fill_bars="any"), [(6, 37), (14, 36)]),
    # with down sparse, a fill at the top asks for nothing
    ("hhhhhfhhhhhfhhhh", Settings(fill_bars="any", down="sparse"), [(6, 37)]),
    # a sparse bar (1 hit) goes down; it is not gated
    ("hhhhhfhhshhhhhhh", Settings(fill_bars="any", down="sparse"), [(6, 37), (10, 36)]),
    # a sparse bar at the lowest level asks for nothing; with down fill it is a fill
    # when `fill_hits` allows one hit
    ("hhhhshhh", Settings(down="sparse"), []),
    ("hhhhshhh", Settings(fill_bars="any", fill_hits=1), [(6, 37)]),
    ("hhhhshhh", Settings(fill_bars="any", fill_hits=1, down="sparse", sparse_hits=0), [(6, 37)]),
    # half-time as a level: up by a fill, down when half-time is confirmed, up when
    # it is left
    (
        "hhhhhfhhHHHHhhhh",
        Settings(fill_bars="any", half_time="level"),
        [(6, 37), (10, 36), (14, 37)],
    ),
    # with gate all, half-time levels are not gated
    (
        "hhhhhfhhHHhhhhhh",
        Settings(fill_bars="any", half_time="level", gate="all"),
        [(6, 37), (10, 36)],
    ),
]


@pytest.mark.parametrize(("bars", "settings", "expected"), TOP)
def test_the_top_level(bars: str, settings: Settings, expected: list[Any]) -> None:
    assert play(bars, settings) == expected


TOGETHER = [
    # half-time from 4 and a fill in 5: the level first, the variant a phrase later
    ("hhhhHfHHHHHH", Settings(fill_bars="any"), [(6, 37), (10, 41)]),
    # early replaces the move returned at the line after bar 6
    ("hhhhHHHEHHHH", Settings(gate="off"), [(6, 40), (7, 37, "early"), (10, 41)]),
    # the start at bar 6 emptied the meter: the fill in bar 7 is below the gate
    ("hhhhHHHEHHHH", Settings(), [(6, 40)]),
]


@pytest.mark.parametrize(("bars", "settings", "expected"), TOGETHER)
def test_a_level_and_a_variant_together(bars: str, settings: Settings, expected: list[Any]) -> None:
    assert play(bars, settings) == expected


@pytest.mark.parametrize(
    "settings",
    [Settings(), Settings(gate="off", down="sparse"), Settings(half_time="level", gate="all")],
)
def test_no_drums(settings: Settings) -> None:
    assert play("." * 16, settings) == []
    m = Map(make_set(), settings)
    for reading, _ in readings("." * 8):
        step = m.bar(reading)
    assert (m.home, step.meter, step.at, step.next) == (None, 0, m.at, m.at)
    # silence keeps the target: a move held, then no drums, still lands
    assert play("hhhhHH......", settings if settings.gate != "all" else Settings()) == [(6, 40)]


def test_a_set_with_one_variant() -> None:
    one = make_set(
        variants=[{"name": "home"}],
        starts={"home": {"verse": 36, "chorus": 37, "breakdown": 38}},
    )
    assert play("hhhhHHHHFFFF", found=one) == []
    assert play("hhhhHfHHHHHH", Settings(fill_bars="any"), found=one) == [(6, 37)]
    assert play("hhhhHHHHhhhh", Settings(half_time="level"), found=one) == []


def test_home_is_the_first_feel() -> None:
    # the first groove is half-time: half-time is home, the normal feel is no move
    assert play("HHHHhhhh") == []
    assert play("....HHHHFFFF") == [(10, 44)]


def test_the_meter() -> None:
    m = Map(make_set(), Settings(meter_bars=3, gate_bars=3))
    steps = [m.bar(r) for r, _ in readings("hh.hhh")]
    assert [s.meter for s in steps] == [1, 2, 2, 3, 3, 3]
    assert [s.full for s in steps] == [False, False, False, True, True, True]
    # the meter never returns a start, and a start empties it
    m = Map(make_set())
    steps = [m.bar(r) for r, _ in readings("hhhhHHH")]
    assert [s.meter for s in steps] == [1, 2, 3, 4, 5, 6, 0]


def test_the_steps_say_where_the_band_is_and_goes() -> None:
    m = Map(make_set())
    steps: list[Step] = [m.bar(r) for r, _ in readings("hhhhHHHHh")]
    verse, slow = Cell("home", "verse", 36), Cell("slow", "verse", 40)
    assert steps[3].at == steps[3].next == verse and steps[3].why is None
    # from bar 4 the band is about to go to slow, by a move
    assert (steps[4].next, steps[4].why, steps[4].start) == (slow, "move", None)
    assert (steps[6].start, steps[6].at, steps[6].next) == (slow, verse, slow)
    assert (steps[7].at, steps[7].next) == (slow, slow)
    assert (steps[8].next, steps[8].why) == (verse, "move")


def test_early_changes_nothing_outside_the_last_bar() -> None:
    m = Map(make_set(), Settings(gate="off"))
    m.bar(readings("h")[0][0])
    step = m.early(True, 6)
    assert (step.start, step.early, step.bar) == (None, True, 1)
    for reading, _ in readings("hhh")[1:]:
        m.bar(reading)
    assert m.early(True, 6).start == Cell("home", "chorus", 37)
    assert m.early(True, 6).start is None


def test_status() -> None:
    m = Map(make_set())
    steps = [m.bar(r) for r, _ in readings("hhhhHHH")]
    assert status(steps[0]) == "bar 0: home/verse; meter 1"
    assert status(steps[6]) == "bar 6: home/verse -> slow/verse (move); start note 40; meter 0"
    m = Map(make_set(), Settings(meter_bars=2, gate_bars=2))
    assert status([m.bar(r) for r, _ in readings("hh")][1]) == "bar 1: home/verse; meter 2 full"


@pytest.mark.parametrize(
    "fields",
    [
        {"down": "never"},
        {"gate": "some"},
        {"half_time": "both"},
        {"meter_bars": 0},
        {"gate_bars": -1},
        {"gate_bars": 9},
        {"sparse_hits": -1},
        {"fill_bars": "first"},
        {"fill_hits": -1},
    ],
)
def test_settings_are_checked(fields: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        Settings(**fields)


def test_settings_defaults() -> None:
    s = Settings()
    assert (s.down, s.gate, s.gate_bars, s.half_time, s.meter_bars, s.sparse_hits) == (
        "fill",
        "fills",
        4,
        "variant",
        8,
        2,
    )
    assert (s.fill_bars, s.fill_hits) == ("last", EARLY_MIN)


# Played through the real tracker (#302): the decision of `grooves.Tracker`, the feel
# of the held groove's prototype, and `grooves.early.leaving` at step 12.

EIGHTHS = frozenset(range(0, 16, 2))
GROOVE = Pattern(kick=frozenset({0, 8}), snare=frozenset({4, 12}), hat=EIGHTHS)
HALF = Pattern(kick=frozenset({0}), snare=frozenset({8}), hat=EIGHTHS)
# the groove until beat 3, then snares to the end of the bar and no hats
FILL = Pattern(
    kick=frozenset({0}), snare=frozenset({4, *range(8, 16)}), hat=frozenset({0, 2, 4, 6})
)
SILENT = Pattern()
PATTERNS = {"g": GROOVE, "H": HALF, "f": FILL, ".": SILENT}


def hits(p: Pattern, upto: int = STEPS) -> int:
    return sum(1 for name in PART_ROLES for s in p.role(name) if s < upto)


def play_tracker(bars: str, settings: Settings) -> list[Any]:
    """The starts as in `play`, for one pattern per character of `bars` (`PATTERNS`)."""
    m = Map(make_set(), settings)
    tracker = Tracker()
    held: int | None = None
    starts: list[Any] = []
    for bar, token in enumerate(bars):
        p = PATTERNS[token]
        prototypes = {g.id: g.prototype for g in tracker.grooves}
        if bar % PHRASE == PHRASE - 1:
            fill = held is not None and leaving(prototypes[held], p)
            step = m.early(fill, hits(p, EARLY_STEP))
            if step.start is not None:
                starts.append((bar, step.start.note, "early"))
        decision = tracker.observe(bar, p)
        held = decision.groove
        prototypes = {g.id: g.prototype for g in tracker.grooves}
        groove_feel = None if held is None else feel(prototypes[held])
        step = m.bar(Reading(bar, decision, groove_feel, hits(p)))
        if step.start is not None:
            starts.append((bar, step.start.note))
    return starts


BOTH = [Settings(), Settings(fill_bars="any")]


@pytest.mark.parametrize("settings", BOTH)
def test_a_move_is_not_a_fill(settings: Settings) -> None:
    # half-time from bar 8 and the groove again from bar 16: the first bar of each move
    # leaves the held groove, but only the variant changes
    assert play_tracker("g" * 8 + "H" * 8 + "g" * 8, settings) == [(10, 40), (18, 36)]


@pytest.mark.parametrize("settings", BOTH)
@pytest.mark.parametrize("silent", [10, 11])
def test_a_bar_without_drums_is_not_a_fill(settings: Settings, silent: int) -> None:
    bars = ["g"] * 16
    bars[silent] = "."
    assert play_tracker("".join(bars), settings) == []


@pytest.mark.parametrize("settings", BOTH)
def test_four_bars_without_drums_are_not_a_fill(settings: Settings) -> None:
    assert play_tracker("g" * 8 + "." * 4 + "g" * 8, settings) == []


@pytest.mark.parametrize("settings", BOTH)
def test_a_fill_in_the_last_bar_of_a_phrase(settings: Settings) -> None:
    assert play_tracker("ggggggg" + "f" + "gggg", settings) == [(7, 37, "early")]


def test_a_fill_in_another_bar() -> None:
    # the second bar of a phrase, back to the groove after it: up with `any` only
    bars = "g" * 9 + "f" + "g" * 6
    assert play_tracker(bars, Settings(fill_bars="any")) == [(10, 37)]
    assert play_tracker(bars, Settings()) == []


# Playing around the groove (#320)

AROUND = [{"name": "home"}, {"name": "around", "move": "varied"}]
AROUND_STARTS = {
    "home": {"verse": 36, "chorus": 37, "breakdown": 38},
    "around": {"verse": 48, "chorus": 49, "breakdown": 50},
}


def around_set(variants: list[dict[str, Any]] = AROUND) -> SetFile:
    starts = {v["name"]: {**AROUND_STARTS, **SET["starts"]}[v["name"]] for v in variants}
    return make_set(variants=variants, starts=starts)


@pytest.mark.parametrize(
    ("bars", "settings", "expected"),
    [
        # the start of the variant at the bar line: no fill at step 12 in that bar
        ("hhhhhhvE", Settings(), [(6, 48)]),
        ("hhhhhhvE", Settings(gate="off"), [(6, 48)]),
        ("hhhhhvvEvvvh", Settings(), [(6, 48)]),
        # at the variant while varied is held, a fill counts as before #320 (#322)
        ("hhhhhhvEvvvE", Settings(), [(6, 48), (11, 49, "early")]),
        ("hhhhhhvEvvvE", Settings(gate="off"), [(6, 48), (11, 49, "early")]),
        # the gate: the meter is 4 before bar 11
        ("hhhhhhvEvvvE", Settings(gate_bars=5), [(6, 48)]),
        # the variant, then home again (the band is still in `around` in bar 11, so the
        # fill asks for its next level)
        ("hhhhhhvEhhhE", Settings(gate="off"), [(6, 48), (10, 36), (11, 49, "early")]),
        # a fill while the feel is not varied counts as before
        ("hhhhhhhE", Settings(), [(7, 37, "early")]),
        ("hhhhhhvhhhhE", Settings(), [(6, 48), (10, 36)]),
        # a fill counts on the way to the chorus (bar 7); the start of `around` at the
        # chorus is returned at the line after bar 10, so no fill in bar 11
        ("hhhhhhhEvvvE", Settings(gate="off"), [(7, 37, "early"), (10, 49)]),
    ],
)
def test_no_fill_going_into_varied(bars: str, settings: Settings, expected: list[Any]) -> None:
    assert play(bars, settings, around_set()) == expected


def test_a_set_without_the_variant_counts_fills_while_varied() -> None:
    assert play("hhhhhhvE", found=make_set()) == [(7, 37, "early")]
    slow = around_set([{"name": "home"}, {"name": "slow", "move": "half-time"}])
    assert play("hhhhhhvE", found=slow) == [(7, 37, "early")]


def test_the_variants_of_skeleton_moves_come_first() -> None:
    """The first variant in the order of the file whose move is among the moves."""
    feels = {"h": FEELS["h"], "w": Feel("half", False, "8ths", varied=True)}
    first = around_set([*AROUND, {"name": "slow", "move": "half-time"}])
    later = around_set([AROUND[0], {"name": "slow", "move": "half-time"}, AROUND[1]])
    for found, note in ((first, 48), (later, 40)):
        m = Map(found)
        steps = [
            m.bar(Reading(bar, Decision(bar, groove=1), feels[t], 8)) for bar, t in enumerate("hhw")
        ]
        assert steps[-1].start is not None and steps[-1].start.note == note


# The time of home in the set file (#326)

HOME_NORMAL = {"home": {"time": "normal"}}


@pytest.mark.parametrize(
    ("bars", "with_field", "without_field"),
    [
        # drums that begin in half-time: half-time is already a move
        ("HHHHHHHH", [(2, 40)], []),
        ("HHHHhhhhHHHH", [(2, 40), (6, 36), (10, 40)], []),
        # drums that begin with the home groove: the same starts
        ("hhhhhhhEhhhhHHHHhhhh", [(7, 37, "early"), (14, 41), (18, 37)], None),
        ("hhhhFFFFhhhh", [(6, 44), (10, 36)], None),
    ],
)
def test_a_set_that_names_home(
    bars: str, with_field: list[Any], without_field: list[Any] | None
) -> None:
    assert play(bars, found=make_set(**HOME_NORMAL)) == with_field
    assert play(bars) == (with_field if without_field is None else without_field)


def test_home_keeps_the_hats_and_weight_of_the_first_feel() -> None:
    m = Map(make_set(**HOME_NORMAL))
    m.bar(Reading(0, Decision(0, groove=1), Feel("half", True, "16ths", 90.0), 8))
    assert m.home == Feel("normal", False, "16ths", 90.0)
