"""Telling before the bar line that a bar is leaving its groove (#298)."""

from collections.abc import Iterable
from pathlib import Path

import pytest

from mpc_iml.grooves import SIMILAR, Pattern
from mpc_iml.grooves.__main__ import main
from mpc_iml.grooves.early import EARLY_MIN, EARLY_SIMILAR, EARLY_STEP, cut, leaving

DATA = Path(__file__).parent / "data"
RECORDING = str(DATA / "grooves-early.jsonl")


def p(kick: Iterable[int] = (), snare: Iterable[int] = (), hat: Iterable[int] = ()) -> Pattern:
    return Pattern(frozenset(kick), frozenset(snare), frozenset(hat))


HATS = range(0, 16, 2)
GROOVE = p({0, 8}, {4, 12}, HATS)


def test_constants() -> None:
    assert (EARLY_STEP, EARLY_SIMILAR, EARLY_MIN) == (12, SIMILAR, 2)


def test_cut() -> None:
    assert cut(GROOVE, 0) == Pattern()
    assert cut(GROOVE, 12) == p({0, 8}, {4}, range(0, 12, 2))
    assert cut(GROOVE, 16) == GROOVE


def test_a_bar_equal_to_the_prototype() -> None:
    assert not leaving(GROOVE, GROOVE)
    assert not leaving(GROOVE, GROOVE, 15)


def test_a_fill_from_beat_1() -> None:
    assert leaving(GROOVE, p({0}, range(13)))


def test_a_fill_from_beat_3() -> None:
    assert leaving(GROOVE, p({0}, {4, *range(8, 16)}, {0, 2, 4, 6}))


def test_a_fill_only_on_beat_4() -> None:
    bar = p({0, 8, 12, 13, 14}, {4, 12, 13, 14, 15}, range(0, 12, 2))
    assert not leaving(GROOVE, bar)
    assert leaving(GROOVE, bar, 15)


def test_fewer_than_early_min_hits() -> None:
    assert not leaving(GROOVE, Pattern())
    assert not leaving(GROOVE, p(snare={2}))
    # The hits from step 12 on are not counted.
    assert not leaving(GROOVE, p(snare={2, 12, 13, 14}))
    assert leaving(GROOVE, p(snare={2, 3}))


EARLY_LINES = [
    "early at step 12",
    "  fills told: 1 of 2 (50%)",
    "  groove bars wrongly told: 1 of 6 (17%)",
]


def test_cli_early_on_a_recording(capsys: pytest.CaptureFixture[str]) -> None:
    # Ten bars of one groove: a fill from beat 1 (bar 6, told) and one on beat 4 only
    # (bar 9, not told at step 12); bar 4 drops the first hats and adds a kick, still
    # in the groove at the bar line but told at step 12.
    assert main([RECORDING, "--early"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "take 1  bars 1-10  groove 1  (10 bars)  fills: 6, 9"
    assert lines[-4:] == ["", *EARLY_LINES]


def test_cli_early_step(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([RECORDING, "--early", "--early-step", "15"]) == 0
    assert capsys.readouterr().out.splitlines()[-3:] == [
        "early at step 15",
        "  fills told: 2 of 2 (100%)",
        "  groove bars wrongly told: 0 of 6 (0%)",
    ]


@pytest.mark.parametrize("step", ["7", "16"])
def test_cli_early_step_range(step: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([RECORDING, "--early", "--early-step", step]) == 2
    assert "error: --early-step" in capsys.readouterr().err


def test_cli_early_is_not_with_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([RECORDING, "--early", "--json"]) == 2
    assert "error: --early" in capsys.readouterr().err


def test_without_early_the_output_does_not_change(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([RECORDING]) == 0
    plain = capsys.readouterr().out
    assert main([RECORDING, "--early"]) == 0
    with_early = capsys.readouterr().out
    assert "early at step" not in plain
    assert with_early == plain.rstrip("\n") + "\n\n" + "\n".join(EARLY_LINES) + "\n"
    assert main([RECORDING, "--json"]) == 0
    assert '"step"' not in capsys.readouterr().out
