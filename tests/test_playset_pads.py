"""The hits of every pad in the state replies of `play-set` (#334): `pad-hits` and
`last-hit`, sent once after every pad hit in any clock status.

The rig and the notes are those of `test_playset.py`.
"""

from pathlib import Path
from typing import Any

import pytest
from test_playset import BAR, KICK, PAD16, SNARE, STEP, STOP, TOM, Rig, write_set

from mpc_iml.events import MidiEvent

NONE = [0] * 16
BANK_B = 36 + 16 + 2
"""Pad 3 in the second bank."""


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    write_set(tmp_path)
    return tmp_path


def hit(rig: Rig, note: int, velocity: int = 100) -> None:
    rig.access.deliver(MidiEvent(rig.t, "note_on", 1, velocity, note))


def pads(rig: Rig) -> dict[str, list[Any]]:
    state = rig.state()
    return {"pad-hits": state["pad-hits"], "last-hit": state["last-hit"]}


def counts(**pads: int) -> list[int]:
    """`pad-hits` with the hits of the pads named `p<n>` (1 to 16)."""
    found = list(NONE)
    for name, n in pads.items():
        found[int(name[1:]) - 1] = n
    return found


def play(rig: Rig) -> None:
    """A kick, a pad whose role is `other`, pad 16 and a pad in another bank."""
    hit(rig, KICK, 90)
    hit(rig, TOM, 80)
    hit(rig, PAD16, 70)
    hit(rig, BANK_B, 60)


EXPECTED = {"pad-hits": counts(p1=1, p3=1, p9=1, p16=1), "last-hit": [3, 60]}


def test_before_any_hit(folder: Path) -> None:
    assert pads(Rig(folder)) == {"pad-hits": NONE, "last-hit": ["-", "-"]}
    assert pads(Rig(folder, clock=False)) == {"pad-hits": NONE, "last-hit": ["-", "-"]}


def test_hits_while_the_clock_runs(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.until(BAR + 1)
    before = len(rig.reports)
    play(rig)
    assert pads(rig) == EXPECTED
    reports = rig.reports[before:]
    assert [r["last-hit"] for r in reports] == [[1, 90], [9, 80], [16, 70], [3, 60]]
    assert [r["pad-hits"] for r in reports] == [
        counts(p1=1),
        counts(p1=1, p9=1),
        counts(p1=1, p9=1, p16=1),
        counts(p1=1, p3=1, p9=1, p16=1),
    ]


def test_hits_before_start_and_while_the_clock_is_stopped(folder: Path) -> None:
    rig = Rig(folder)
    before = len(rig.reports)
    hit(rig, KICK, 90)
    assert len(rig.reports) == before + 1
    rig.start()
    rig.until(BAR + 1)
    rig.send(STOP)
    before = len(rig.reports)
    play(rig)
    assert len(rig.reports) == before + 4
    assert pads(rig) == {**EXPECTED, "pad-hits": counts(p1=2, p3=1, p9=1, p16=1)}
    assert rig.state()["now"] == ["-"]


def test_hits_without_clock(folder: Path) -> None:
    rig = Rig(folder, clock=False)
    before = len(rig.reports)
    play(rig)
    assert len(rig.reports) == before + 4
    assert pads(rig) == EXPECTED


def test_a_hit_that_changes_now_sends_the_state_once(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.until(BAR + 1)
    before = len(rig.reports)
    rig.bar(1, {KICK: (0, 8), SNARE: (4,)})
    reports = rig.reports[before:]
    assert len(reports) == 3
    assert [r["now"][0] for r in reports] == [
        "K x...............",
        "K x...............",
        "K x.......x.......",
    ]
    assert [r["last-hit"] for r in reports] == [[1, 100], [2, 100], [1, 100]]


def test_a_hit_on_the_bar_line_counts_once(folder: Path) -> None:
    """A hit placed on step 0 of the next bar is in `now` there, and counted once."""
    rig = Rig(folder)
    rig.start()
    rig.until(2 * BAR - 1)
    hit(rig, KICK)
    rig.until(2 * BAR + STEP)
    assert rig.state()["pad-hits"] == counts(p1=1)


def test_the_counts_begin_again_when_the_preset_is_loaded_again(folder: Path) -> None:
    rig = Rig(folder)
    hit(rig, KICK)
    assert rig.state()["pad-hits"] == counts(p1=1)
    rig.play.attach(rig.access)
    assert pads(rig) == {"pad-hits": NONE, "last-hit": ["-", "-"]}


def test_the_rest_of_the_state_is_the_same_with_and_without_hits(folder: Path) -> None:
    """A hit while the clock is stopped changes nothing but the two replies."""
    rig = Rig(folder)
    before = rig.state()
    play(rig)
    after = rig.state()
    assert {k: v for k, v in after.items() if k not in EXPECTED} == {
        k: v for k, v in before.items() if k not in EXPECTED
    }
