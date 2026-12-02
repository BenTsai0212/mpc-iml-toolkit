"""The feel of a groove and the moves between two feels (#294, RFC 0007 step 1)."""

from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

import pytest

from mpc_iml.clock import SIXTEENTHS, TICKS_PER_BEAT
from mpc_iml.events import Event, MidiEvent, RawMidiEvent
from mpc_iml.frames import bank_pad_to_note
from mpc_iml.grooves import Pattern
from mpc_iml.grooves.__main__ import main
from mpc_iml.grooves.feel import (
    DOUBLE_SNARES,
    HATS_8THS,
    HATS_16THS,
    MOVES,
    VARIED_STEPS,
    WEIGHT_STEP,
    Feel,
    distance,
    feel,
    moves,
    weight,
)
from mpc_iml.recording import Header, write_recording

DATA = Path(__file__).parent / "data"


def p(kick: Iterable[int] = (), snare: Iterable[int] = (), hat: Iterable[int] = ()) -> Pattern:
    return Pattern(frozenset(kick), frozenset(snare), frozenset(hat))


@pytest.mark.parametrize(
    ("snare", "time"),
    [
        ({4, 12}, "normal"),
        ({4}, "normal"),
        ({12}, "normal"),
        ({4, 8}, "normal"),
        ({8}, "half"),
        ({8, 2, 6, 10}, "half"),
        ({2, 6, 10}, "double"),
        ({2, 6, 10, 14}, "double"),
        ({2, 6}, "other"),
        ({0, 3}, "other"),
        (set(), "other"),
    ],
)
def test_time(snare: set[int], time: str) -> None:
    assert feel(p(snare=snare)).time == time


def test_an_empty_pattern() -> None:
    assert feel(Pattern()) == Feel("other", False, "few", None)
    assert DOUBLE_SNARES == 3


def test_four_on_the_floor() -> None:
    assert feel(p(kick={0, 4, 8, 12})).four_on_floor
    assert feel(p(kick={0, 4, 8, 10, 12, 14})).four_on_floor
    assert not feel(p(kick={0, 4, 8})).four_on_floor
    assert not feel(p(kick={4, 8, 12})).four_on_floor


def test_hats_thresholds_on_both_sides() -> None:
    assert (HATS_16THS, HATS_8THS) == (3, 4)
    assert feel(p(hat={1, 3, 5})).hats == "16ths"
    assert feel(p(hat={1, 3})).hats == "few"
    assert feel(p(hat={0, 1, 3, 4})).hats == "8ths"
    assert feel(p(hat={0, 2, 4, 6})).hats == "8ths"
    assert feel(p(hat={0, 2, 4})).hats == "few"
    assert feel(p(hat=set(range(16)))).hats == "16ths"


def test_weight_is_passed_unchanged() -> None:
    assert feel(Pattern(), 93.5).weight == 93.5
    assert weight([80, 100, 90]) == 90.0
    assert weight([]) is None
    assert weight(iter(())) is None


HOME = Feel("normal", False, "8ths", 80.0)


@pytest.mark.parametrize(
    ("change", "there", "back"),
    [
        ({"time": "half"}, ("half-time",), ()),
        ({"time": "double"}, ("double-time",), ()),
        ({"four_on_floor": True}, ("four-on-the-floor",), ()),
        ({"hats": "16ths"}, ("hats-16ths",), ("hats-8ths",)),
        ({"hats": "few"}, (), ()),
        ({"weight": 80.0 - WEIGHT_STEP}, ("lighter",), ("heavier",)),
        ({"weight": 80.0 + WEIGHT_STEP}, ("heavier",), ("lighter",)),
    ],
)
def test_every_move_in_both_directions(
    change: dict[str, object], there: tuple[str, ...], back: tuple[str, ...]
) -> None:
    now = replace(HOME, **change)  # type: ignore[arg-type]
    assert moves(HOME, now) == there
    assert moves(now, HOME) == back


def test_half_to_double_and_hats_16ths_to_few() -> None:
    half = replace(HOME, time="half", hats="16ths")
    double = replace(HOME, time="double", hats="few")
    assert moves(half, double) == ("double-time", "hats-8ths")
    assert moves(double, half) == ("half-time", "hats-16ths")


def test_weight_step_on_both_sides() -> None:
    assert WEIGHT_STEP == 16
    assert moves(HOME, replace(HOME, weight=80.0 - WEIGHT_STEP + 0.5)) == ()
    assert moves(HOME, replace(HOME, weight=80.0 + WEIGHT_STEP - 0.5)) == ()


def test_an_unknown_weight_is_no_move() -> None:
    assert moves(HOME, replace(HOME, weight=None)) == ()
    assert moves(replace(HOME, weight=None), replace(HOME, weight=127.0)) == ()


def test_equal_feels_and_the_order_of_moves() -> None:
    assert moves(HOME, HOME) == ()
    assert moves(feel(Pattern()), feel(Pattern())) == ()
    every = Feel("half", True, "16ths", 120.0)
    assert moves(HOME, every) == ("half-time", "four-on-the-floor", "hats-16ths", "heavier")
    assert set(moves(HOME, every)) <= set(MOVES)
    assert MOVES == (
        "half-time",
        "double-time",
        "four-on-the-floor",
        "hats-16ths",
        "hats-8ths",
        "lighter",
        "heavier",
        "varied",
    )


def test_cli_feel_on_a_recording(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(DATA / "grooves-feel.jsonl"), "--feel"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[-3:] == [
        "",
        "groove 1  time normal  four on the floor no  hats 8ths  weight 80  moves: home",
        "groove 2  time half  four on the floor yes  hats 16ths  weight 110"
        "  moves: half-time four-on-the-floor hats-16ths heavier",
    ]


BAR = 4 * TICKS_PER_BEAT
KIT = {"kick": 0, "snare": 1, "hat": 2}


def played(bars: list[tuple[dict[str, set[int]], int]]) -> list[Event]:
    """A Start, `bars` (each its steps per role and a velocity, with a hit on pads
    15 and 16 at velocity 1 on step 0) on a clock, the next bar line and a Stop."""
    interval = 60.0 / 120 / TICKS_PER_BEAT
    events: list[Event] = [RawMidiEvent(0.0, b"\xfa")]
    for tick in range(len(bars) * BAR + 1):
        t = tick * interval
        events.append(RawMidiEvent(t, b"\xf8"))
        bar, rest = divmod(tick, BAR)
        if bar < len(bars) and rest % SIXTEENTHS == 0:
            roles, velocity = bars[bar]
            step = rest // SIXTEENTHS
            for name, steps in roles.items():
                if step in steps:
                    events.append(
                        MidiEvent(t, "note_on", 1, velocity, bank_pad_to_note(0, KIT[name]))
                    )
            if step == 0:
                for pad in (14, 15):
                    events.append(MidiEvent(t, "note_on", 1, 1, bank_pad_to_note(0, pad)))
    events.append(RawMidiEvent((len(bars) * BAR + 1) * interval, b"\xfc"))
    return events


def test_cli_feel_leaves_out_fills_and_the_control_pads(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    groove = {"kick": {0, 8}, "snare": {4, 12}, "hat": {0, 2, 4, 6, 8, 10, 12, 14}}
    fill = {"snare": {0, 1, 2, 3, 5, 7, 9, 11, 13, 15}}
    path = tmp_path / "take.jsonl"
    write_recording(path, Header(), played([(groove, 80), (groove, 80), (fill, 127), (groove, 90)]))
    assert main([str(path), "--feel"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "take 1  bars 1-4  groove 1  (4 bars)  fills: 3" in lines
    # (80 + 80 + 90) / 3 over the groove bars: no fill, no pad 15 or 16.
    assert (
        lines[-1]
        == "groove 1  time normal  four on the floor no  hats 8ths  weight 83  moves: home"
    )


def test_cli_feel_is_not_with_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(DATA / "grooves-feel.jsonl"), "--feel", "--json"]) == 2
    assert "error: --feel" in capsys.readouterr().err


def test_without_feel_the_output_does_not_change(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(DATA / "grooves-feel.jsonl")]) == 0
    assert "moves:" not in capsys.readouterr().out


# Playing around the groove (#320)

BASE = p((0, 6, 10), (4, 12), (2, 8, 14))
"""Bar 12 of the take in #320."""


@pytest.mark.parametrize(
    ("bar", "steps"),
    [
        (BASE, 0),
        (p((1, 7, 11), (5, 13), (3, 9, 15)), 0),
        (p((0, 1, 6, 11), (4, 13), (3, 9, 15)), 1),
        (p((0, 6, 10), (4, 12, 15), (2, 8, 14)), 1),
        (p((0, 6, 10), (4, 12)), 3),
        (p((0, 5, 7, 10, 15), (13, 14), (2, 6, 9)), 6),
        (p((0, 7, 8)), 2 + 2 + 3),
        (p((0, 2)), 3 + 2 + 3),
    ],
)
def test_the_distance_pairs_steps_one_step_apart(bar: Pattern, steps: int) -> None:
    assert distance(bar, BASE) == distance(BASE, bar) == steps


def test_each_step_is_paired_once_and_within_the_bar() -> None:
    assert distance(p((4, 5)), p((5,))) == 1
    assert distance(p((3, 5)), p((4,))) == 1
    assert distance(p((3, 5)), p((4, 6))) == 0
    assert distance(p((15,)), p((0,))) == 2
    assert distance(p(hat=(4,)), p(snare=(4,))) == 2


def test_a_bar_is_varied_only_against_a_base_bar() -> None:
    around = p((0, 5, 7, 10, 15), (13, 14), (2, 6, 9))
    assert not feel(around).varied
    assert feel(around, base=BASE).varied
    assert feel(around, 90.0, BASE) == Feel("other", False, "few", 90.0, True)
    assert not feel(BASE, base=BASE).varied


@pytest.mark.parametrize(
    ("bar", "varied"),
    [
        (p((0, 6, 10), (4, 12, 15), (2, 8, 14)), False),
        (p((0, 6, 10, 15), (4, 12), (2, 8, 14)), False),
        (p((0, 2, 6), (4, 12, 15), (2, 8, 14)), True),
        (p((0, 6), (4, 12), (2, 5, 8, 11)), True),
        (p((0, 6), (4, 12), (5, 11)), False),
        (p((0, 6), (4,), (5, 11)), False),
        (p((0, 6), (4, 12), (5,)), False),
        (p((0, 6, 10), (8,), (2, 5, 8, 11, 14)), False),
        (p((0, 4, 8, 12), (4, 12), (2, 8, 14)), False),
        (p((0, 4, 8, 12, 14), (6,), (2, 8)), True),
        (p((0, 1, 9), (2, 6, 10), (2, 8, 14)), False),
        (p((0, 1, 9), (3, 7), (2, 8, 14)), True),
    ],
)
def test_a_varied_bar(bar: Pattern, varied: bool) -> None:
    """At least `VARIED_STEPS` from the base, at most one step fewer, and not another
    skeleton that can be told (half-time, double-time, four on the floor)."""
    assert VARIED_STEPS == 2
    assert feel(bar, base=BASE).varied is varied


def test_varied_is_a_move_from_a_home_that_is_not_varied() -> None:
    varied = replace(HOME, varied=True)
    assert moves(HOME, varied) == ("varied",)
    assert moves(varied, varied) == ()
    assert moves(varied, HOME) == ()
    assert moves(HOME, replace(varied, time="half")) == ("half-time", "varied")
