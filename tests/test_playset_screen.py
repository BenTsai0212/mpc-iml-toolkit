"""What a screen shows of `play-set` (#328, RFC 0007 step 5): the map of the chosen
set, the bar being played, the home bar and what the band hears, as state replies.

The rig and the bars are those of `test_playset.py`.
"""

from pathlib import Path
from typing import Any

import pytest
from test_playset import (
    AROUND_SET,
    BAR,
    FAST,
    FILL,
    FLOOR,
    FLOOR_SET,
    HALF,
    HAT,
    HOME,
    KICK,
    PAD16,
    SET,
    SNARE,
    SPARSE,
    SPARSE_SETTINGS,
    STEP,
    STOP,
    TOM,
    Rig,
    write_set,
)

from mpc_iml.events import MidiEvent
from mpc_iml.grooves.feel import Feel
from mpc_iml.playset import hears
from mpc_iml.setmap import Map, Step
from mpc_iml.sets import Cell, SetFile, Variant

MAP = ("set-title", "tempo", "channel", "levels", "break", "variants", "starts")
PADS_HIT = ("pad-hits", "last-hit")
PLAYING = ("bar", "now", "home-bar", "away", "hits", "hears")
EMPTY = ["K ................", "S ................", "H ................"]
HOME_ROWS = ["K x.......x.......", "S ....x.......x...", "H x.x.x.x.x.x.x.x."]

BREAK_SET: dict[str, Any] = {
    **SET,
    "name": "with-break",
    "title": "With a break",
    "tempo": 92.5,
    "channel": 3,
    "levels": ["verse", "chorus", "outro"],
    "break": "breakdown",
    "variants": [{"name": "home", "title": "At home"}, {"name": "slow", "move": "half-time"}],
    "starts": {
        "home": {"verse": 36, "chorus": 37, "outro": 38, "breakdown": 39},
        "slow": {"verse": 40, "chorus": 41, "outro": 42, "breakdown": 43},
    },
}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    write_set(tmp_path)
    return tmp_path


def go(rig: Rig, bars: list[dict[int, tuple[int, ...]]], first: int = 0) -> list[list[Any]]:
    """Play `bars` from bar `first`, each up to just after its bar line; `hears` then."""
    found = []
    for bar, notes in enumerate(bars, start=first):
        rig.bar(bar, notes)
        rig.until((bar + 1) * BAR + 1)
        found.append(rig.state()["hears"])
    return found


def of(rig: Rig, names: tuple[str, ...]) -> dict[str, list[Any]]:
    state = rig.state()
    return {name: state[name] for name in names}


# The map of the chosen set


def test_the_map_of_a_set_with_a_break(tmp_path: Path) -> None:
    write_set(tmp_path, BREAK_SET)
    assert of(Rig(tmp_path, choose="with-break"), MAP) == {
        "set-title": ["With a break"],
        "tempo": [92.5],
        "channel": [3],
        "levels": ["verse", "chorus", "outro"],
        "break": ["breakdown"],
        "variants": ["home", "At home", "-", "slow", "Slow", "half-time"],
        "starts": [36, 37, 38, 39, 40, 41, 42, 43],
    }


def test_the_map_of_a_set_without_a_break_and_with_no_set_chosen(folder: Path) -> None:
    assert of(Rig(folder), MAP) == {
        "set-title": ["Test set"],
        "tempo": [120],
        "channel": [16],
        "levels": ["verse", "chorus"],
        "break": ["-"],
        "variants": ["home", "Home", "-", "slow", "Slow", "half-time"],
        "starts": [36, 37, 38, 39],
    }
    assert of(Rig(folder, choose=None), MAP) == {name: ["-"] for name in MAP}


def test_the_map_changes_when_another_set_is_chosen(folder: Path) -> None:
    write_set(folder, BREAK_SET)
    rig = Rig(folder)
    assert rig.state()["set-title"] == ["Test set"]
    rig.play.controls()["set"](["with-break"])
    assert rig.state()["set-title"] == ["With a break"]
    assert rig.state()["starts"] == [36, 37, 38, 39, 40, 41, 42, 43]


def test_the_map_replies_come_after_moves_and_before_what_is_played(folder: Path) -> None:
    names = [name for name, _ in Rig(folder).play.state()]
    assert names[names.index("moves") :] == ["moves", *MAP, *PADS_HIT, *PLAYING]


# What is being played

ONE_AWAY = {KICK: (0, 8), SNARE: (4, 12), HAT: (0, 2, 4, 6, 8, 10, 12)}
THREE_AWAY = {KICK: (0, 8, 14), SNARE: (4, 12), HAT: (0, 2, 4, 6, 8, 10)}


def test_bar_now_home_bar_away_hits_and_hears_through_a_take(folder: Path) -> None:
    rig = Rig(folder)
    stopped = {
        "bar": ["-"],
        "now": ["-"],
        "home-bar": ["-"],
        "away": ["-"],
        "hits": ["-"],
        "hears": ["-", 0],
    }
    assert of(rig, PLAYING) == stopped
    rig.start()
    rig.until(1)
    assert of(rig, PLAYING) == {**stopped, "bar": [0], "now": EMPTY, "hears": ["listening", 0]}
    found = []
    for bar, notes in enumerate([HOME] * 5 + [ONE_AWAY, THREE_AWAY]):
        rig.bar(bar, notes)
        rig.until((bar + 1) * BAR + 1)
        found.append(of(rig, PLAYING))
    assert [f["bar"] for f in found] == [[bar] for bar in range(1, 8)]
    assert all(f["now"] == EMPTY for f in found)
    assert [f["hits"] for f in found] == [[12]] * 5 + [[11], [11]]
    assert [f["home-bar"] for f in found] == [["-"], ["-"]] + [HOME_ROWS] * 5
    assert [f["away"] for f in found] == [["-"], ["-"], ["-"], [0], [0], [1], [3]]
    assert found[0]["hears"] == ["listening", 1]
    assert all(f["hears"] == ["home", 2] for f in found[1:])
    rig.send(STOP)
    assert of(rig, PLAYING) == {**found[-1], "bar": ["-"], "now": ["-"], "hears": ["-", 0]}


def test_the_home_bar_is_gone_when_the_map_begins_again(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.play_bars("hhhh")
    assert rig.state()["home-bar"] == HOME_ROWS
    rig.send(STOP)
    rig.start()
    rig.until(1)
    assert of(rig, ("home-bar", "away", "hits")) == {
        name: ["-"] for name in ("home-bar", "away", "hits")
    }


def test_now_after_each_hit_of_a_bar(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.until(BAR + 1)
    before = len(rig.reports)
    rig.bar(1, {KICK: (0, 8), SNARE: (4,)})
    assert [r["now"] for r in rig.reports[before:]] == [
        ["K x...............", "S ................", "H ................"],
        ["K x...............", "S ....x...........", "H ................"],
        ["K x.......x.......", "S ....x...........", "H ................"],
    ]
    assert all(r["bar"] == [1] for r in rig.reports[before:])


def test_a_hit_that_does_not_change_now_sends_the_state_once(folder: Path) -> None:
    """#334: a hit on a pad with the role `other` or on pad 16, and a hit while the
    clock is stopped, send the state too, with `now` as it was."""
    rig = Rig(folder)
    rig.start()
    rig.until(BAR + 1)
    before = len(rig.reports)
    rig.bar(1, {TOM: (2,), PAD16: (3,)})
    assert len(rig.reports) == before + 2
    assert all(r["now"] == EMPTY for r in rig.reports[before:])
    rig.send(STOP)
    before = len(rig.reports)
    rig.access.deliver(MidiEvent(rig.t, "note_on", 1, 100, KICK))
    assert len(rig.reports) == before + 1
    assert rig.reports[-1]["now"] == ["-"]


def test_a_hit_just_before_the_bar_line_is_in_now_of_the_next_bar(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.until(2 * BAR - 1)
    rig.access.deliver(MidiEvent(rig.t, "note_on", 1, 100, KICK))
    assert rig.state()["now"] == EMPTY
    rig.until(2 * BAR + 1)
    assert rig.state()["now"][0] == "K x..............."
    assert rig.state()["read"][0] == "K ................"


def test_with_shift_ms_the_read_of_a_bar_has_the_hits_now_showed(folder: Path) -> None:
    rig = Rig(folder, bpm=FAST, settings={"shift-ms": 60})
    rig.start()
    rig.until(BAR + 1)
    rig.early(1, {**HOME, KICK: (8,)}, 60)
    rig.early(2, {KICK: (0,)}, 60)
    rig.until(2 * BAR - 1)
    now = rig.state()["now"]
    assert now == ["K ........x.......", *HOME_ROWS[1:]]
    rig.until(2 * BAR + 1)
    assert rig.state()["read"] == now
    assert rig.state()["now"] == ["K x...............", *EMPTY[1:]]


# hears


def test_hears_a_fill_at_step_12_until_the_next_bar_line(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.play_bars("hhhhhhh")
    rig.bar(7, FILL)
    rig.until(7 * BAR + 12 * STEP + 1)
    assert rig.reports[-1]["hears"] == ["fill", 2]
    rig.until(8 * BAR + 1)
    assert rig.state()["hears"] == ["home", 2]


def test_hears_listening_before_a_feel_is_held(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    other = {KICK: (0, 8), SNARE: (6,), HAT: (0, 4, 8, 12)}
    rig.bar(0, other)
    rig.until(BAR + 1)
    assert rig.state()["hears"] == ["listening", 0]
    rig.bar(1, HOME)
    rig.until(2 * BAR + 1)
    assert rig.state()["hears"] == ["listening", 1]


def test_hears_a_sparse_bar(folder: Path) -> None:
    """Up a level with a fill, then home without its hats asks for one down."""
    rig = Rig(folder, settings=SPARSE_SETTINGS)
    rig.start()
    found = go(rig, [HOME] * 7 + [FILL, SPARSE])
    assert found[-2:] == [["home", 2], ["sparse", 2]]


@pytest.mark.parametrize(
    ("data", "move", "notes"),
    [(SET, "half-time", HALF), (FLOOR_SET, "four-on-the-floor", FLOOR)],
)
def test_hears_a_move_once_then_held(
    folder: Path, data: dict[str, Any], move: str, notes: dict[int, tuple[int, ...]]
) -> None:
    write_set(folder, data)
    rig = Rig(folder, choose=data["name"])
    rig.start()
    assert go(rig, [HOME] * 4 + [notes] * 2)[3:] == [["home", 2], [move, 1], [move, 2]]


def test_hears_varied_and_the_first_bar_back_on_the_groove(folder: Path) -> None:
    write_set(folder, AROUND_SET)
    rig = Rig(folder)
    rig.start()
    found = go(rig, [HOME] * 4 + [THREE_AWAY] * 2 + [HOME] * 2)
    assert found[3:] == [["home", 2], ["varied", 1], ["varied", 2], ["home", 1], ["home", 2]]


def test_hears_the_held_place_through_a_bar_whose_time_is_other(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    other = {KICK: (0, 10), HAT: (0, 2, 4, 6, 8, 10, 12, 14)}
    found = go(rig, [HOME] * 2 + [HALF] * 3 + [other])
    assert rig.state()["feel"][0] == "other"
    assert found[-2:] == [["half-time", 2], ["half-time", 2]]


# `hears` by itself

HOME_FEEL = Feel("normal", False, "8ths", 100)
BOTH = Feel("half", True, "8ths", 100)
"""Half-time and four on the floor at once."""


def a_set(*variants: Variant) -> SetFile:
    names = ("home", *(v.name for v in variants))
    return SetFile(
        name="s",
        title="S",
        description="",
        tempo=120,
        channel=16,
        levels=("verse", "chorus"),
        break_=None,
        variants=(Variant("home", "Home", None), *variants),
        starts={n: {"verse": 36 + 2 * i, "chorus": 37 + 2 * i} for i, n in enumerate(names)},
    )


SLOW = Variant("slow", "Slow", "half-time")
FLOOR_VARIANT = Variant("floor", "Floor", "four-on-the-floor")


@pytest.mark.parametrize(
    ("variants", "place"),
    [((SLOW, FLOOR_VARIANT), "half-time"), ((FLOOR_VARIANT, SLOW), "four-on-the-floor")],
)
def test_the_first_variant_in_file_order_decides(variants: tuple[Variant, ...], place: str) -> None:
    map_ = Map(a_set(*variants), home=HOME_FEEL)
    assert hears(BOTH, HOME_FEEL, map_, None) == (place, 1)
    assert hears(BOTH, BOTH, map_, None) == (place, 2)


def test_hears_by_its_rules_in_order() -> None:
    map_ = Map(a_set(SLOW), home=HOME_FEEL)
    half = Feel("half", False, "8ths", 100)
    other = Feel("other", False, "few", 100)
    at = Cell("home", "verse", 36)
    up = Cell("home", "chorus", 37)
    early = Step(7, up, at, up, 0, False, "fill", early=True)
    sparse = Step(7, None, at, Cell("home", "verse", 36), 3, False, "sparse")
    assert hears(half, None, map_, early) == ("fill", 2)
    assert hears(half, None, map_, sparse) == ("listening", 1)
    assert hears(other, None, map_, None) == ("listening", 0)
    assert hears(None, None, map_, None) == ("listening", 0)
    assert hears(half, HOME_FEEL, map_, sparse) == ("sparse", 2)
    assert hears(half, HOME_FEEL, map_, None) == ("half-time", 1)
    assert hears(other, half, map_, None) == ("half-time", 2)
    assert hears(HOME_FEEL, half, map_, None) == ("home", 1)
    assert hears(None, half, map_, None) == ("half-time", 2)
    assert hears(half, None, Map(a_set(SLOW)), None) == ("listening", 1)


AROUND = Variant("around", "Around", "varied")
VARIED_FEEL = Feel("normal", False, "8ths", 100, varied=True)
HALF_FEEL = Feel("half", False, "8ths", 100)


@pytest.mark.parametrize(("held", "place"), [(VARIED_FEEL, "varied"), (HALF_FEEL, "half-time")])
def test_a_bar_on_a_skeleton_the_set_has_no_place_for_points_nowhere(
    held: Feel, place: str
) -> None:
    """A bar read as `double` on a set without a double-time variant is not `home 1`
    (#331); a bar on home's skeleton that is not varied still is."""
    map_ = Map(a_set(SLOW, AROUND), home=HOME_FEEL)
    double = Feel("double", False, "16ths", 100)
    assert hears(double, held, map_, None) == (place, 2)
    assert hears(Feel("double", True, "8ths", 100), held, map_, None) == (place, 2)
    assert hears(Feel("normal", True, "8ths", 100), held, map_, None) == (place, 2)
    assert hears(HOME_FEEL, held, map_, None) == ("home", 1)
    assert hears(Feel("normal", False, "16ths", 60), held, map_, None) == ("home", 1)
