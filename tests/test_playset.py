"""The built-in preset `play-set` (#304): the drums start the scenes of a set.

The preset runs on a simulated DAW clock at 120 BPM through a real `MidiClock`,
`Scheduler` and `ClockAccess` (as in `test_ensemble.py`); pad hits arrive as the engine
delivers them, and the MIDI out is read back as (tick, message). The set files are
written by the tests in `tmp_path/sets/`.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from mpc_iml.clock import TICKS_PER_BEAT, ClockAccess, MidiClock, Scheduler
from mpc_iml.events import MidiEvent
from mpc_iml.grooves.feel import Feel
from mpc_iml.playset import NEEDS_CLOCK, SETTINGS, PlaySet, held_feel, make_preset
from mpc_iml.presets import available_presets

TICK, START, STOP = b"\xf8", b"\xfa", b"\xfc"
INTERVAL = 60 / 120 / TICKS_PER_BEAT
STEP = 6
BAR = 16 * STEP
KICK, SNARE, HAT, TOM, PAD16 = 36, 37, 38, 44, 51
"""Notes of pads 1, 2, 3, 9 and 16, bank A."""

HOME = {KICK: (0, 8), SNARE: (4, 12), HAT: (0, 2, 4, 6, 8, 10, 12, 14)}
FILL = {KICK: (0,), SNARE: (4, 8, 9, 10), TOM: (11, 12, 13, 14, 15), HAT: (0, 2, 4, 6)}
"""Home for two beats, then a fill from beat 3."""
WHOLE_FILL = {SNARE: (0, 2, 4, 6, 8, 10, 12, 14), TOM: (1, 3, 5, 7, 9, 11, 13, 15)}
HALF = {KICK: (0, 10), SNARE: (8,), HAT: (0, 2, 4, 6, 8, 10, 12, 14)}

SET: dict[str, Any] = {
    "format": "mpc-iml-set",
    "format_version": 1,
    "name": "test-set",
    "title": "Test set",
    "tempo": 120,
    "channel": 16,
    "levels": ["verse", "chorus"],
    "variants": [{"name": "home"}, {"name": "slow", "move": "half-time"}],
    "starts": {"home": {"verse": 36, "chorus": 37}, "slow": {"verse": 38, "chorus": 39}},
}


def write_set(folder: Path, data: dict[str, Any] = SET, name: str | None = None) -> None:
    sets = folder / "sets"
    sets.mkdir(exist_ok=True)
    (sets / f"{name or data['name']}.json").write_text(json.dumps(data), encoding="utf-8")


class Rig:
    """A `PlaySet` on a simulated DAW clock (or without one)."""

    def __init__(
        self,
        folder: Path,
        clock: bool = True,
        choose: str | None = "test-set",
        settings: dict[str, Any] | None = None,
    ):
        self.sent: list[tuple[int, bytes]] = []
        self.log: list[str] = []
        self.reports: list[dict[str, list[Any]]] = []
        self.clock = MidiClock() if clock else None
        self.scheduler = Scheduler(self.clock, self.record) if self.clock else None
        self.access = ClockAccess(
            self.clock, self.log.append, self.scheduler, self.record, report=self.report
        )
        self.play = PlaySet(self.log.append)
        self.play.attach(self.access)
        self.play.data_folder(folder)
        if choose is not None:
            self.play.controls()["set"]([choose])
        for name, value in (settings or {}).items():
            self.play.controls()[name]([value])
        self.t = 0.0
        self.next_tick = 0

    def report(self, access: ClockAccess) -> None:
        self.reports.append(self.state())

    def state(self) -> dict[str, list[Any]]:
        return {name: list(args) for name, args in self.play.state()}

    def record(self, message: bytes) -> None:
        self.sent.append((self.clock.state().tick if self.clock else -1, message))

    def send(self, data: bytes) -> None:
        assert self.clock is not None and self.scheduler is not None
        self.clock.feed(data, self.t)
        self.access.bar_line()
        self.scheduler.update(self.t)

    def start(self) -> None:
        self.next_tick = 0
        self.send(START)

    def until(self, tick: int) -> None:
        while self.next_tick < tick:
            self.send(TICK)
            self.t += INTERVAL
            self.next_tick += 1

    def play_bars(self, bars: str) -> None:
        """One bar per letter from bar 0: `h` home, `f` a fill from beat 3, `F` a whole
        bar of fill; then up to the next bar line."""
        kinds = {"h": HOME, "f": FILL, "F": WHOLE_FILL}
        for bar, kind in enumerate(bars):
            self.bar(bar, kinds[kind])
        self.until(len(bars) * BAR)

    def bar(self, bar: int, notes: dict[int, tuple[int, ...]]) -> None:
        """Play `notes` (note -> steps) in `bar`."""
        hits = sorted((s, n) for n, steps in notes.items() for s in steps)
        for s, n in hits:
            self.until(bar * BAR + s * STEP)
            self.access.deliver(MidiEvent(self.t, "note_on", 1, 100, n))

    def on(self) -> list[tuple[int, int, int, int]]:
        """(tick, channel, note, velocity) of every Note On."""
        return [(t, (m[0] & 0x0F) + 1, m[1], m[2]) for t, m in self.sent if m[0] & 0xF0 == 0x90]

    def off(self) -> list[tuple[int, int]]:
        return [(t, m[1]) for t, m in self.sent if m[0] & 0xF0 == 0x80]


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    write_set(tmp_path)
    return tmp_path


def test_registered_as_a_preset() -> None:
    preset = available_presets()["play-set"]
    assert preset.outputs == () and set(preset.controls) >= {"set"}
    assert make_preset(lambda line: None).name == "play-set"


def test_staying_home_sends_nothing(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    for bar in range(9):
        rig.bar(bar, HOME)
    rig.until(10 * BAR)
    assert rig.sent == []
    state = rig.state()
    assert state["at"] == ["home", "verse"] and state["next"] == ["home", "verse", "-"]
    assert state["meter"] == [8, 1]
    assert sum("play-set: bar " in line for line in rig.log) == 9


def test_a_move_held_sends_the_neighbours_start_in_the_last_bar_of_the_phrase(
    folder: Path,
) -> None:
    rig = Rig(folder)
    rig.start()
    rig.bar(0, HOME)
    rig.bar(1, HOME)
    for bar in range(2, 8):
        rig.bar(bar, HALF)
    rig.until(8 * BAR)
    assert rig.on() == [(7 * BAR + STEP, 16, 38, 100)]
    assert rig.off() == [(7 * BAR + 2 * STEP, 38)]
    assert rig.reports[-1]["next"] == ["slow", "verse", "move"]
    rig.bar(8, HALF)
    rig.until(9 * BAR)
    assert rig.state()["at"] == ["slow", "verse"]


def test_stopping_and_starting_the_clock_begins_at_home_again(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.bar(0, HOME)
    rig.bar(1, HOME)
    for bar in range(2, 9):
        rig.bar(bar, HALF)
    rig.until(9 * BAR)
    assert rig.state()["at"] == ["slow", "verse"]
    rig.send(STOP)
    with pytest.raises(ValueError, match="no-such-set"):
        rig.play.controls()["set"](["no-such-set"])
    rig.start()
    rig.until(1)
    assert rig.state()["at"] == ["home", "verse"]
    assert rig.state()["meter"] == [0, 0]
    sent = len(rig.on())
    for bar in range(8):
        rig.bar(bar, HOME)
    rig.until(8 * BAR)
    assert len(rig.on()) == sent


def test_set_is_refused_while_the_clock_runs(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.until(STEP)
    with pytest.raises(ValueError, match="clock is running"):
        rig.play.controls()["set"](["test-set"])


def test_missing_and_broken_set_files(tmp_path: Path) -> None:
    rig = Rig(tmp_path, choose=None)
    assert rig.state()["sets"] == [] and rig.state()["skipped"] == [0]
    assert rig.state()["set"] == ["-"] and rig.state()["at"] == ["-", "-"]
    rig.start()
    for bar in range(8):
        rig.bar(bar, HOME)
    rig.until(8 * BAR)
    assert rig.sent == []
    write_set(tmp_path)
    write_set(tmp_path, {**SET, "levels": ["verse"]}, name="broken")
    write_set(tmp_path, SET, name="wrong-name")
    rig.play.data_folder(tmp_path)
    assert rig.state()["sets"] == ["test-set"] and rig.state()["skipped"] == [2]
    assert sum("skipped a set file" in line for line in rig.log) == 2
    (tmp_path / "sets" / "test-set.json").unlink()
    rig.play.data_folder(tmp_path)
    assert rig.state()["set"] == ["-"]


def test_without_the_clock_it_logs_and_sends_nothing(folder: Path) -> None:
    rig = Rig(folder, clock=False)
    assert rig.log == [NEEDS_CLOCK]
    assert rig.state()["clock"] == ["needs-clock"]
    rig.access.deliver(MidiEvent(0.0, "note_on", 1, 100, KICK))
    assert rig.sent == []


def test_pads_15_and_16_are_left_out(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    for bar in range(8):
        rig.bar(bar, {**HOME, PAD16: (2, 6, 10)})
    rig.until(8 * BAR)
    assert rig.sent == []
    assert any(line.endswith("meter 6") for line in rig.log)


def test_the_held_feel_needs_two_bars_that_agree() -> None:
    a = Feel("normal", False, "8ths", 100.0)
    b = Feel("normal", False, "8ths", 80.0)
    c = Feel("half", False, "8ths", 80.0)
    assert held_feel([a], None) is None
    assert held_feel([a, b], None) == Feel("normal", False, "8ths", 90.0)
    assert held_feel([a, c], b) == b
    assert held_feel([a, Feel("normal", False, "8ths")], None) == Feel("normal", False, "8ths")


def test_a_fill_from_beat_3_in_the_last_bar_sends_the_start_before_the_bar_line(
    folder: Path,
) -> None:
    rig = Rig(folder)
    rig.start()
    rig.play_bars("hhhhhhh")
    rig.bar(7, FILL)
    rig.until(7 * BAR + 12 * STEP + 1)
    assert rig.on() == [(7 * BAR + 12 * STEP, 16, 37, 100)]
    assert rig.off() == [(7 * BAR + 13 * STEP, 37)]
    assert rig.reports[-1]["next"] == ["home", "chorus", "fill"]
    assert (
        rig.log[-1]
        == "play-set: bar 7 (step 12): home/verse -> home/chorus (fill); start note 37; meter 0"
    )
    rig.until(9 * BAR)
    assert len(rig.on()) == 1
    assert rig.state()["at"] == ["home", "chorus"]


def test_a_fill_early_in_the_phrase_or_without_a_groove_sends_nothing(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.play_bars("hfhfhhhh")
    assert rig.sent == []
    rig = Rig(folder, settings={"gate": "off"})
    rig.start()
    rig.play_bars("fffffff")
    assert rig.sent == []


@pytest.mark.parametrize(
    ("bars", "settings", "expected"),
    [
        # as "hhhEhhhh" in tests/test_setmap.py
        ("hhhfhhhh", {}, []),
        ("hhhfhhhh", {"gate": "off"}, [(3 * BAR + 12 * STEP, 37)]),
        ("hhhfhhhh", {"gate-bars": 2}, [(3 * BAR + 12 * STEP, 37)]),
        # as "hhhhhfhh" in tests/test_setmap.py
        ("hhhhhFhh", {}, []),
        ("hhhhhFhh", {"fill-bars": "any"}, [(7 * BAR + STEP, 37)]),
        ("hhhhhhhf", {"fill-hits": 20}, []),
        ("hhhhhhhf", {"gate-bars": 8, "meter-bars": 8}, []),
    ],
)
def test_the_settings_change_the_result(
    folder: Path, bars: str, settings: dict[str, Any], expected: list[Any]
) -> None:
    rig = Rig(folder, settings=settings)
    rig.start()
    rig.play_bars(bars)
    assert [(t, note) for t, _, note, _ in rig.on()] == expected


def test_the_settings_controls(folder: Path) -> None:
    rig = Rig(folder)
    assert set(SETTINGS) <= set(rig.play.controls())
    controls = rig.play.controls()
    controls["gate"](["off"])
    controls["gate-bars"]([2.0])
    controls["fill-hits"](["3"])
    state = rig.state()
    assert (state["gate"], state["gate-bars"], state["fill-hits"]) == (["off"], [2], [3])
    for name, args in [
        ("gate", ["maybe"]),
        ("gate-bars", [9]),
        ("meter-bars", [0]),
        ("fill-hits", [1.5]),
        ("fill-hits", ["many"]),
        ("down", []),
    ]:
        with pytest.raises(ValueError):
            controls[name](args)
    assert rig.play.settings.gate_bars == 2 and rig.play.settings.meter_bars == 8
    rig.start()
    rig.until(STEP)
    with pytest.raises(ValueError, match="clock is running"):
        controls["down"](["sparse"])
    assert rig.state()["down"] == ["fill"]


def test_resend_sends_the_start_of_the_cell_the_band_is_in(folder: Path) -> None:
    rig = Rig(folder)
    resend = rig.play.controls()["resend"]
    with pytest.raises(ValueError, match="clock is not running"):
        resend([])
    rig.start()
    rig.until(STEP * 3 + 1)
    resend([])
    assert rig.on() == [(3 * STEP, 16, 36, 100)]
    rig.until(STEP * 4 + 1)
    assert rig.off() == [(4 * STEP, 36)]
    assert rig.log[-1] == "play-set: resent home/verse; start note 36"
    rig = Rig(folder)
    resend = rig.play.controls()["resend"]
    rig.start()
    rig.bar(0, HOME)
    rig.bar(1, HOME)
    for bar in range(2, 9):
        rig.bar(bar, HALF)
    rig.until(9 * BAR + STEP + 1)
    resend([])
    assert rig.on()[-1] == (9 * BAR + STEP, 16, 38, 100)
    with pytest.raises(ValueError, match="no arguments"):
        resend(["home"])


def test_resend_needs_the_clock_and_a_set(folder: Path) -> None:
    with pytest.raises(ValueError, match="needs MIDI clock"):
        Rig(folder, clock=False).play.controls()["resend"]([])
    rig = Rig(folder, choose=None)
    rig.start()
    rig.until(STEP)
    with pytest.raises(ValueError, match="no set"):
        rig.play.controls()["resend"]([])
    assert rig.sent == []


def test_learn_start_sends_one_cell_once_while_the_clock_is_stopped(folder: Path) -> None:
    rig = Rig(folder)
    learn = rig.play.controls()["learn-start"]
    learn(["slow", "chorus"])
    assert [m for _, m in rig.sent] == [bytes([0x9F, 39, 100]), bytes([0x8F, 39, 0])]
    for args in (["slow"], ["slow", "bridge"], ["fast", "verse"]):
        with pytest.raises(ValueError, match="expected"):
            learn(args)
    rig.start()
    rig.until(STEP)
    with pytest.raises(ValueError, match="clock is running"):
        learn(["home", "verse"])
    rig.send(STOP)
    learn(["home", "verse"])
    assert rig.sent[-2][1] == bytes([0x9F, 36, 100])
    assert rig.state()["at"] == ["home", "verse"]


def test_learn_start_needs_the_clock_and_a_set(folder: Path) -> None:
    with pytest.raises(ValueError, match="needs MIDI clock"):
        Rig(folder, clock=False).play.controls()["learn-start"](["home", "verse"])
    with pytest.raises(ValueError, match="no set"):
        Rig(folder, choose=None).play.controls()["learn-start"](["home", "verse"])
