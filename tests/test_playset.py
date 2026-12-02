"""The built-in preset `play-set` (#304): the drums start the scenes of a set.

The preset runs on a simulated DAW clock at 120 BPM through a real `MidiClock`,
`Scheduler` and `ClockAccess` (as in `test_ensemble.py`); pad hits arrive as the engine
delivers them, and the MIDI out is read back as (tick, message). The set files are
written by the tests in `tmp_path/sets/`.
"""

import json
import math
from pathlib import Path
from typing import Any

import pytest

from mpc_iml.clock import TICKS_PER_BEAT, ClockAccess, MidiClock, Scheduler
from mpc_iml.events import MidiEvent
from mpc_iml.grooves import Pattern
from mpc_iml.grooves.feel import Feel, feel
from mpc_iml.playset import (
    NEEDS_CLOCK,
    OTHER_BARS,
    PLAY_SETTINGS,
    SETTINGS,
    HeldParts,
    HeldTime,
    PlaySet,
    base_bar,
    held_feel,
    held_part,
    hold,
    hold_time,
    make_preset,
    offset_text,
)
from mpc_iml.presets import available_presets

TICK, START, STOP = b"\xf8", b"\xfa", b"\xfc"
STEP = 6
BAR = 16 * STEP
KICK, SNARE, HAT, TOM, PAD16 = 36, 37, 38, 44, 51
"""Notes of pads 1, 2, 3, 9 and 16, bank A."""
PAD3, PAD7 = 38, 42
"""Notes of pads 3 and 7, bank A."""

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
        bpm: float = 120,
    ):
        self.interval = 60 / bpm / TICKS_PER_BEAT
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
            self.t += self.interval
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

    def early(self, bar: int, notes: dict[int, tuple[int, ...]], ms: float) -> None:
        """Play `notes` (note -> steps) in `bar`, each hit `ms` before its step."""
        hits = sorted((s, n) for n, steps in notes.items() for s in steps)
        for s, n in hits:
            tick = bar * BAR + s * STEP
            t = tick * self.interval - ms / 1000
            self.until(math.floor(t / self.interval))
            self.access.deliver(MidiEvent(t, "note_on", 1, 100, n))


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
    assert any("; meter 6; read " in line for line in rig.log)


def test_the_held_feel_needs_two_bars_that_agree() -> None:
    a = Feel("normal", False, "8ths", 100.0)
    b = Feel("normal", False, "8ths", 80.0)
    c = Feel("half", False, "8ths", 80.0)
    assert held_feel([a], None) is None
    assert held_feel([a, b], None) == Feel("normal", False, "8ths", 90.0)
    assert held_feel([a, c], b) == Feel("normal", False, "8ths", 90.0)
    assert held_feel([a, c], None) is None
    assert held_feel([a, Feel("normal", False, "8ths")], None) == Feel("normal", False, "8ths")


def test_each_part_of_the_feel_is_held_by_itself() -> None:
    held = Feel("normal", False, "8ths", 100.0)
    half_8ths = Feel("half", False, "8ths", 90.0)
    half_16ths = Feel("half", True, "16ths", 70.0)
    assert held_feel([half_8ths, half_16ths], held) == Feel("half", False, "8ths", 80.0)
    assert held_feel([half_16ths, half_16ths], held) == Feel("half", True, "16ths", 70.0)
    parts = hold([Feel("half", False, "8ths"), Feel("half", False, "16ths")], HeldParts(), "half")
    assert parts == HeldParts("half", False, None) and parts.feel is None
    parts = hold([Feel("normal", False, "16ths"), Feel("half", False, "16ths")], parts, "half")
    assert parts.feel == Feel("half", False, "16ths")
    assert held_part(["half"], "normal") == "normal"
    assert held_part(["half", "normal"], None) is None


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


# The roles of the set (#308)

ROLE_SET: dict[str, Any] = {**SET, "roles": {"kick": [1], "snare": [3], "hat": [7]}}
"""`SET` with the snare on pad 3 and the hat on pad 7."""
MOVED_HOME = {KICK: (0, 8), PAD3: (4, 12), PAD7: (0, 2, 4, 6, 8, 10, 12, 14)}
MOVED_HALF = {KICK: (0, 10), PAD3: (8,), PAD7: (0, 2, 4, 6, 8, 10, 12, 14)}
"""`HOME` and `HALF` played on that layout."""


def play_home_then_half(rig: Rig, home: Any = HOME, half: Any = HALF) -> None:
    rig.start()
    rig.bar(0, home)
    rig.bar(1, home)
    for bar in range(2, 8):
        rig.bar(bar, half)
    rig.until(8 * BAR)


def test_the_roles_of_the_set_read_the_bars(folder: Path) -> None:
    write_set(folder, ROLE_SET)
    rig = Rig(folder)
    assert rig.state()["roles"][:8] == ["kick", "other", "snare", "other"] + [
        "other",
        "other",
        "hat",
        "other",
    ]
    play_home_then_half(rig, MOVED_HOME, MOVED_HALF)
    assert rig.on() == [(7 * BAR + STEP, 16, 38, 100)]
    write_set(folder, SET)
    rig = Rig(folder)
    assert rig.state()["roles"][:3] == ["kick", "snare", "hat"]
    play_home_then_half(rig, MOVED_HOME, MOVED_HALF)
    assert rig.sent == []


def test_the_roles_of_the_set_read_the_early_fill(folder: Path) -> None:
    write_set(folder, ROLE_SET)
    rig = Rig(folder)
    rig.start()
    for bar in range(7):
        rig.bar(bar, MOVED_HOME)
    rig.bar(7, {KICK: (0,), PAD3: (4, 8, 9, 10), TOM: (11, 12, 13, 14, 15), PAD7: (0, 2, 4, 6)})
    rig.until(7 * BAR + 12 * STEP + 1)
    assert rig.on() == [(7 * BAR + 12 * STEP, 16, 37, 100)]


def test_the_role_control_changes_what_is_read_until_the_set_is_chosen_again(
    folder: Path,
) -> None:
    rig = Rig(folder)
    role = rig.play.controls()["role"]
    role([3, "snare"])
    role(["7", "hat"])
    assert rig.state()["roles"][2] == "snare"
    play_home_then_half(rig, MOVED_HOME, MOVED_HALF)
    assert rig.on() == [(7 * BAR + STEP, 16, 38, 100)]
    with pytest.raises(ValueError, match="clock is running"):
        role([3, "hat"])
    for args in ([3], [0, "kick"], [17, "kick"], [2.5, "kick"], ["two", "kick"], [3, "tom"]):
        with pytest.raises(ValueError, match="expected|whole number"):
            role(args)
    rig.send(STOP)
    rig.play.controls()["set"](["test-set"])
    assert rig.state()["roles"][2] == "hat"
    role([3, "snare"])
    rig.play.data_folder(folder)
    assert rig.state()["roles"][2] == "hat"


def test_the_role_control_makes_the_map_new(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.play_bars("hh")
    rig.send(STOP)
    assert rig.state()["read"] != ["-"]
    rig.play.controls()["role"]([16, "hat"])
    state = rig.state()
    assert state["read"] == ["-"] and state["held"] == ["-", "-", "-", "-", "-"]
    assert state["roles"][15] == "hat"


def test_the_state_and_the_log_say_what_was_read(folder: Path) -> None:
    rig = Rig(folder)
    state = rig.state()
    assert (state["read"], state["feel"], state["held"], state["moves"]) == (
        ["-"],
        ["-", "-", "-", "-", "-"],
        ["-", "-", "-", "-", "-"],
        ["-"],
    )
    rig.start()
    rig.play_bars("hh")
    rig.until(2 * BAR + 1)
    state = rig.state()
    assert state["read"] == ["K x.......x.......", "S ....x.......x...", "H x.x.x.x.x.x.x.x."]
    assert state["feel"] == ["normal", 0, "8ths", 100, 0]
    assert state["held"] == ["normal", 0, "8ths", 100, 0]
    assert state["moves"] == ["-"]
    assert rig.log[-1] == (
        "play-set: bar 1: home/verse; meter 1; read K x.......x....... S ....x.......x..."
        " H x.x.x.x.x.x.x.x.; offset 0 ms; feel normal, hats 8ths, weight 100;"
        " held normal, hats 8ths, weight 100; moves -"
    )
    for bar in range(2, 4):
        rig.bar(bar, {**HALF, KICK: (0, 4, 8, 12)})
    rig.until(4 * BAR + 1)
    state = rig.state()
    assert state["feel"] == ["half", 1, "8ths", 100, 0]
    assert state["held"] == ["half", 1, "8ths", 100, 0]
    assert state["moves"] == ["half-time", "four-on-the-floor"]
    assert rig.log[-1].endswith(
        "; feel half, four on the floor, hats 8ths, weight 100;"
        " held half, four on the floor, hats 8ths, weight 100; moves half-time four-on-the-floor"
    )


VARIED_HALF = [
    {KICK: (0, 10), SNARE: (8,), HAT: (0, 2, 4, 6, 8, 10, 12, 14)},
    {KICK: (0, 3, 6), SNARE: (8,), HAT: (0, 4, 8, 12)},
    {KICK: (2, 11, 14), SNARE: (8,), HAT: (0, 2, 6, 10, 14)},
    {KICK: (0, 5, 13), SNARE: (8,), HAT: (2, 4, 10, 12)},
    {KICK: (1, 7, 10), SNARE: (8,), HAT: (0, 6, 8, 14)},
    {KICK: (0, 12, 15), SNARE: (8,), HAT: (2, 4, 6, 8, 10)},
    {KICK: (3, 6, 9), SNARE: (8,), HAT: (0, 4, 12, 14)},
    {KICK: (0, 10), SNARE: (8,), HAT: (0, 2, 4, 6, 8, 10, 12, 14)},
]
"""Eight half-time bars (hats in 8ths, no four on the floor) whose kicks and hats
differ enough from bar to bar that the tracker holds no groove in them."""


def test_a_move_without_a_held_groove_sends_the_neighbours_start(folder: Path) -> None:
    """Home for four bars, two bars without drums (the groove ends), then the eight
    bars of `VARIED_HALF` (bars 6 to 13)."""
    rig = Rig(folder)
    rig.start()
    for bar in range(4):
        rig.bar(bar, HOME)
    for bar, notes in enumerate(VARIED_HALF, start=6):
        rig.bar(bar, notes)
    rig.until(14 * BAR)
    assert rig.on() == [(11 * BAR + STEP, 16, 38, 100)]
    assert rig.state()["at"] == ["slow", "verse"]
    assert rig.state()["meter"] == [0, 0]


def test_bars_whose_feel_differs_from_bar_to_bar_send_nothing(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    for bar in range(4):
        rig.bar(bar, HOME)
    for bar, notes in enumerate(VARIED_HALF, start=6):
        rig.bar(bar, notes if bar % 2 else {**notes, SNARE: (4, 12)})
    rig.until(14 * BAR)
    assert rig.sent == []
    assert rig.state()["held"] == ["normal", 0, "8ths", 100, 0]


# Where the hits fall, the shift, the feel held by part and fill-more (#310)

FLOOR_SET: dict[str, Any] = {
    **SET,
    "variants": [{"name": "home"}, {"name": "floor", "move": "four-on-the-floor"}],
    "starts": {"home": {"verse": 36, "chorus": 37}, "floor": {"verse": 40, "chorus": 41}},
}
FLOOR = {KICK: (0, 4, 8, 12), SNARE: (4, 12), HAT: (0, 2, 4, 6, 8, 10, 12, 14)}
FAST = 150
"""A 16th note is 100 ms: a hit 60 ms early is nearer the step before."""


def play_early(rig: Rig, ms: float) -> None:
    """Home for two bars, then four on the floor for six, every hit `ms` early."""
    rig.start()
    for bar in range(8):
        rig.early(bar, HOME if bar < 2 else FLOOR, ms)
    rig.until(8 * BAR)


def test_hits_played_early_are_read_on_the_beat_with_the_shift(folder: Path) -> None:
    write_set(folder, FLOOR_SET)
    rig = Rig(folder, bpm=FAST)
    play_early(rig, 60)
    assert rig.sent == []
    assert rig.state()["read"][0] == "K ...x...x...x...x"
    assert rig.state()["offset"] == [40]
    assert "; offset +40 ms; " in rig.log[-1]
    rig = Rig(folder, bpm=FAST, settings={"shift-ms": 60})
    play_early(rig, 60)
    assert rig.on() == [(7 * BAR + STEP, 16, 40, 100)]
    assert rig.state()["read"][0] == "K x...x...x...x..."
    assert rig.state()["offset"] == [0]
    assert "; offset 0 ms; " in rig.log[-1]


@pytest.mark.parametrize("ms", [30, 70])
def test_a_hit_shifted_past_the_bar_line_belongs_to_the_next_bar(folder: Path, ms: int) -> None:
    rig = Rig(folder, bpm=FAST, settings={"shift-ms": 60})
    rig.start()
    rig.early(0, {SNARE: (4,)}, 60)
    rig.until(BAR - 4)
    rig.access.deliver(MidiEvent(BAR * rig.interval - ms / 1000, "note_on", 1, 100, KICK))
    rig.until(BAR + 1)
    assert rig.state()["read"][:2] == ["K ................", "S ....x..........."]
    rig.until(2 * BAR + 1)
    assert rig.state()["read"][0] == "K x..............."
    assert rig.state()["offset"][0] == 60 - ms


@pytest.mark.parametrize(("kick", "sent"), [((0,), True), ((), False)])
def test_a_hit_shifted_past_the_bar_line_is_in_the_early_reading(
    folder: Path, kick: tuple[int, ...], sent: bool
) -> None:
    """Every hit 60 ms early, read with `shift-ms` 60; the kick on step 0 of bar 7 is
    played before its bar line. With `fill-more` 2 the fill needs that kick: its kick
    and snare hits before step 12 are 5, the groove's steps 3."""
    rig = Rig(folder, bpm=FAST, settings={"shift-ms": 60, "fill-more": 2})
    rig.start()
    for bar in range(7):
        rig.early(bar, HOME, 60)
    rig.early(7, {**FILL, KICK: kick}, 60)
    rig.until(7 * BAR + 12 * STEP + 1)
    assert rig.on() == ([(7 * BAR + 12 * STEP, 16, 37, 100)] if sent else [])


def test_shift_ms_and_fill_more_are_controls(folder: Path) -> None:
    rig = Rig(folder)
    controls = rig.play.controls()
    assert set(PLAY_SETTINGS) <= set(controls)
    state = rig.state()
    assert (state["shift-ms"], state["fill-more"], state["offset"]) == ([0], [0], ["-"])
    controls["shift-ms"]([-45.0])
    controls["fill-more"](["3"])
    assert (rig.state()["shift-ms"], rig.state()["fill-more"]) == ([-45], [3])
    assert rig.access.shift_ms == -45.0
    for name, args in [
        ("shift-ms", [101]),
        ("shift-ms", [-101]),
        ("shift-ms", [1.5]),
        ("fill-more", [9]),
        ("fill-more", [-1]),
        ("fill-more", []),
    ]:
        with pytest.raises(ValueError):
            controls[name](args)
    assert (rig.state()["shift-ms"], rig.state()["fill-more"]) == ([-45], [3])
    rig.start()
    rig.until(STEP)
    for name in PLAY_SETTINGS:
        with pytest.raises(ValueError, match="clock is running"):
            controls[name]([0])
    assert rig.access.shift_ms == -45.0


def test_offset_text() -> None:
    assert [offset_text(ms) for ms in (None, 0.2, -0.4, 12.4, -45.0)] == [
        "-",
        "0",
        "0",
        "+12",
        "-45",
    ]


def test_the_log_says_the_offset_is_unknown_for_a_bar_without_hits(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.play_bars("hh")
    rig.until(3 * BAR + 1)
    assert rig.state()["offset"] == ["-"]
    assert (
        "; read K ................ S ................ H ................; offset -; "
        in (rig.log[-1])
    )


HALF_16THS = {**HALF, HAT: tuple(range(16))}


def test_half_time_held_while_the_hats_change_sends_the_neighbours_start(folder: Path) -> None:
    rig = Rig(folder)
    rig.start()
    rig.bar(0, HOME)
    rig.bar(1, HOME)
    for bar in range(2, 8):
        rig.bar(bar, HALF if bar % 2 else HALF_16THS)
    rig.until(8 * BAR)
    assert rig.on() == [(7 * BAR + STEP, 16, 38, 100)]
    assert rig.state()["held"] == ["half", 0, "8ths", 100, 0]


THREE_SNARES = {**HOME, SNARE: (4, 9, 10, 11, 12)}
ONE_SNARE = {**HOME, SNARE: (4, 10, 12)}
NO_HATS = {KICK: (0, 8), SNARE: (4, 12)}
"""`HOME` before the hats come in."""


@pytest.mark.parametrize(
    ("last", "more", "sent"),
    [
        (THREE_SNARES, 0, True),
        (THREE_SNARES, 2, True),
        (THREE_SNARES, 4, False),
        (ONE_SNARE, 2, False),
        (HOME, 0, True),
        (HOME, 2, False),
    ],
)
def test_fill_more_asks_a_fill_for_more_kicks_and_snares(
    folder: Path, last: dict[int, tuple[int, ...]], more: int, sent: bool
) -> None:
    rig = Rig(folder, settings={"fill-more": more})
    rig.start()
    for bar in range(7):
        rig.bar(bar, NO_HATS if last is HOME else HOME)
    rig.bar(7, last)
    rig.until(8 * BAR)
    expected = [(7 * BAR + 12 * STEP, 16, 37, 100)] if sent else []
    assert rig.on() == expected


# A bar whose time cannot be read (#312)


def test_a_bar_whose_time_is_other_says_nothing_about_the_time() -> None:
    held = HeldTime()
    for time in ("half", "other", "half"):
        held = hold_time(time, held)
    assert held == HeldTime("half", ("half", "half"), 0)
    held = hold_time("other", hold_time("other", held))
    assert held.time == "half" and held.others == 2
    assert hold_time("normal", held) == HeldTime("half", ("half", "normal"), 0)
    normal = Feel("normal", False, "8ths")
    other = Feel("other", False, "8ths")
    half = Feel("half", False, "8ths")
    assert held_feel([half, other, half], normal) == half
    assert held_feel([half, other], normal) == normal


def test_bars_in_a_row_whose_time_is_other_hold_other() -> None:
    held = hold_time("normal", hold_time("normal", HeldTime()))
    for _ in range(OTHER_BARS - 1):
        held = hold_time("other", held)
        assert held.time == "normal"
    held = hold_time("other", held)
    assert held == HeldTime("other", (), OTHER_BARS)
    assert hold_time("normal", held) == HeldTime("other", ("normal",), 0)
    first = HeldTime()
    for _ in range(OTHER_BARS - 1):
        first = hold_time("other", first)
    assert first.time is None
    assert hold_time("other", first).time == "other"


NO_SNARE = {KICK: (0, 10), HAT: (0, 2, 4, 6, 8, 10, 12, 14)}
"""`HALF` without its snare: its time is `other`."""
OTHER_FILL = {KICK: (0,), SNARE: (9, 10, 11, 13, 14, 15), HAT: (0, 2, 4, 6)}
"""A fill in which the time cannot be told."""
HALF_SPLIT = {KICK: (0, 10), SNARE: (7,), HAT: (0, 2, 4, 6, 8, 10, 12, 14)}
"""`HALF` with the snare a step early: its time is `other`."""


def play(rig: Rig, bars: list[dict[int, tuple[int, ...]]]) -> None:
    """Play `bars` from bar 0, then up to the Note Off of a start sent after them."""
    rig.start()
    for bar, notes in enumerate(bars):
        rig.bar(bar, notes)
    rig.until(len(bars) * BAR + 2 * STEP + 1)


def test_half_time_with_bars_that_cannot_be_read_is_held_after_two_half_time_bars(
    folder: Path,
) -> None:
    """Bars 4 to 9 as bars 16 to 21 of the log: half-time, no snare, half-time, the
    fill at the end of the phrase, half-time twice."""
    rig = Rig(folder)
    play(rig, [HOME] * 4 + [HALF, NO_SNARE, HALF, OTHER_FILL, HALF, HALF])
    assert rig.on() == [(7 * BAR + STEP, 16, 38, 100)]
    assert rig.state()["at"] == ["slow", "verse"]


IN_SLOW = [HOME, HOME] + [HALF] * 5
"""Home, then half-time from bar 2: the start of `slow` is sent in bar 7."""
TO_SLOW = (7 * BAR + STEP, 16, 38, 100)
TO_HOME = (11 * BAR + STEP, 16, 36, 100)


@pytest.mark.parametrize(
    ("then", "sent"),
    [
        ([HALF, HALF, HALF_SPLIT, NO_SNARE, HALF, HALF], []),
        ([HALF_SPLIT, NO_SNARE, NO_SNARE, HALF_SPLIT], [TO_HOME]),
        ([HALF, HALF, HOME, HOME], [TO_HOME]),
        ([HALF, HALF, HOME, HALF, HOME, HALF], []),
    ],
)
def test_in_the_variant_only_a_time_that_is_told_or_four_bars_of_other_leave_it(
    folder: Path, then: list[dict[int, tuple[int, ...]]], sent: list[tuple[int, int, int, int]]
) -> None:
    """From bar 7, in `slow` from bar 8: two bars read as `other` (bars 9 and 10, read
    at the bar line of bar 11) and then half-time again stay; four bars in a row of
    `other` and two bars of the home time go home; half-time and the home time in turn
    stay. With `fill-more` 8 no bar is read as a fill."""
    rig = Rig(folder, settings={"fill-more": 8})
    play(rig, IN_SLOW + then)
    assert rig.on() == [TO_SLOW, *sent]


# Playing around the groove (#320)

TAKE = """
12 K x.....x...x..... S ....x.......x... H ..x.....x.....x.
13 K x.....x...x..... S ....x.......x..x H ..x.....x.....x.
14 K x.....x...x..... S ....x.......x... H ..x.....x.....x.
15 K x....x.x..x....x S .............xx. H ..x...x..x......
16 K xx....x....x.... S ....x........x.. H ...x.....x.....x
17 K .x.....x...x.... S .....x.......x.. H ...x.....x.....x
18 K .x..x..x..x.x..x S ................ H ...x..x..x....x.
19 K x...x.........xx S .......x..x..x.. H ..x.....x..x....
20 K x.....x...x..... S ....x.......x... H ...x....x.....x.
21 K x.x...x......... S .......x..x...x. H ....x....x..x..x
22 K x.x............. S ......x..x..xx.x H ....x..x..x...x.
23 K x...x..x..x...xx S ............xx.. H ..x...x..x......
24 K x.....x...x..... S ....x.......x... H ..x.....x.....x.
25 K x.....x....x.... S ....x........x.. H ..x.....x.....x.
26 K x......x...x.... S x....x.......x.. H ...x.....x.....x
27 K .x....x...x..... S ....x.......x... H ..x.....x.....x.
"""
"""Bars 12 to 27 of the take in #320, as the engine read them."""


def take_bars() -> dict[int, dict[int, tuple[int, ...]]]:
    bars: dict[int, dict[int, tuple[int, ...]]] = {}
    for line in TAKE.strip().splitlines():
        bar, _, kick, _, snare, _, hat = line.split()
        bars[int(bar)] = {
            note: tuple(s for s, c in enumerate(row) if c == "x")
            for note, row in ((KICK, kick), (SNARE, snare), (HAT, hat))
        }
    return bars


TAKE_BARS = take_bars()
BASE = TAKE_BARS[12]
WITH_TAKE = [BASE] * 12 + [TAKE_BARS[bar] for bar in range(12, 28)]
"""The base bar (bar 12) from bar 0, then bars 12 to 27."""

AROUND_SET: dict[str, Any] = {
    **SET,
    "variants": [{"name": "home"}, {"name": "around", "move": "varied"}],
    "starts": {"home": {"verse": 36, "chorus": 37}, "around": {"verse": 48, "chorus": 49}},
}


def read_feels(rig: Rig, bars: list[dict[int, tuple[int, ...]]]) -> list[tuple[bool, bool]]:
    """Play `bars` from bar 0; after the bar line of each, whether that bar was varied
    and whether `varied` is held."""
    rig.start()
    out: list[tuple[bool, bool]] = []
    for bar, notes in enumerate(bars):
        rig.bar(bar, notes)
        rig.until((bar + 1) * BAR + 1)
        state = rig.state()
        out.append((state["feel"][4] == 1, state["held"][4] == 1))
    return out


def test_the_bars_of_the_take_that_are_varied(folder: Path) -> None:
    write_set(folder, AROUND_SET)
    rig = Rig(folder, choose="test-set")
    found = read_feels(rig, WITH_TAKE)
    assert [bar for bar, (varied, _) in enumerate(found) if varied] == [15, 18, 19, 21, 22, 23]
    assert [bar for bar, (_, held) in enumerate(found) if held] == list(range(19, 25))
    assert rig.state()["held"] == ["normal", 0, "few", 100, 0]


def test_the_log_and_the_state_say_varied(folder: Path) -> None:
    write_set(folder, AROUND_SET)
    rig = Rig(folder)
    read_feels(rig, WITH_TAKE[:21])
    state = rig.state()
    assert state["feel"] == ["normal", 0, "few", 100, 0]
    assert state["held"] == ["normal", 0, "few", 100, 1]
    assert state["moves"] == ["varied"]
    lines = {int(line.split()[2].rstrip(":")): line for line in rig.log if ": bar " in line}
    assert lines[18].endswith(
        "; feel other, hats 8ths, weight 100, varied;"
        " held normal, hats 16ths, weight 100; moves hats-16ths"
    )
    assert lines[19].endswith(
        "; feel other, hats few, weight 100, varied;"
        " held normal, hats 16ths, weight 100, varied; moves hats-16ths varied"
    )
    assert lines[20].endswith(
        "; feel normal, hats few, weight 100; held normal, hats few, weight 100, varied;"
        " moves varied"
    )


def test_the_take_goes_to_the_variant_and_home_at_the_ends_of_phrases(folder: Path) -> None:
    """The variant's start in bar 23 (no fill read there), home's in bar 27."""
    write_set(folder, AROUND_SET)
    rig = Rig(folder)
    play(rig, WITH_TAKE)
    sent = [(tick // BAR, tick % BAR // STEP, note) for tick, _, note, _ in rig.on()]
    assert [s for s in sent if s[0] >= 20] == [(23, 1, 48), (27, 1, 36)]
    assert rig.state()["at"][0] == "home"


def test_a_single_varied_bar_at_the_end_of_a_phrase_sends_no_start_for_the_variant(
    folder: Path,
) -> None:
    write_set(folder, AROUND_SET)
    rig = Rig(folder)
    play(rig, WITH_TAKE[:18])
    assert all(note not in (48, 49) for _, _, note, _ in rig.on())
    assert rig.state()["held"][4] == 0


def test_a_bar_that_thins_out_or_moves_to_half_time_is_not_varied(folder: Path) -> None:
    thin = {KICK: (0, 6), SNARE: (4, 12), HAT: (5,)}
    half = {KICK: (0, 10), SNARE: (8,), HAT: (2, 5, 8, 11, 14)}
    rig = Rig(folder)
    found = read_feels(rig, [BASE] * 4 + [thin, BASE, half, half])
    assert found[4] == found[6] == found[7] == (False, False)
    assert rig.state()["held"][0] == "half" and rig.state()["moves"] == ["half-time"]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (
            SET,
            [(744, 37), (1128, 36), (1512, 37), (2214, 39), (2664, 38), (2982, 36), (4200, 37)],
        ),
        (FLOOR_SET, [(744, 37), (1128, 36), (1512, 37), (2664, 36), (3750, 40), (4134, 36)]),
    ],
)
def test_a_set_without_a_variant_for_varied_plays_as_before(
    folder: Path, data: dict[str, Any], expected: list[tuple[int, int]]
) -> None:
    """Fills, varied bars and moves; the starts as `play-set` sent them before #320."""
    write_set(folder, data)
    rig = Rig(folder)
    bars = (
        [HOME] * 4
        + [TAKE_BARS[bar] for bar in range(12, 28)]
        + [HALF] * 6
        + [HOME] * 7
        + [FILL]
        + [FLOOR] * 6
        + [HOME] * 3
        + [FILL]
        + [HOME] * 4
    )
    play(rig, bars)
    assert [(tick, note) for tick, _, note, _ in rig.on()] == expected


def test_the_base_bar_is_the_one_most_others_match() -> None:
    def bar(kick: tuple[int, ...], snare: tuple[int, ...] = (4, 12)) -> tuple[Pattern, Feel]:
        p = Pattern(frozenset(kick), frozenset(snare), frozenset({2, 8, 14}))
        return p, feel(p)

    a, late, b, half = bar((0, 6, 10)), bar((1, 7, 11)), bar((0, 2, 9)), bar((0, 10), (8,))
    assert base_bar([a], "normal", False) is None
    assert base_bar([a, b], "normal", False) is None
    assert base_bar([a, late], "normal", False) == late[0]
    assert base_bar([a, late, b, b], "normal", False) == b[0]
    assert base_bar([a, b, a, b, late], "normal", False) == late[0]
    assert base_bar([half, half, a], "normal", False) is None
    assert base_bar([half, half, a], "half", False) == half[0]
    assert base_bar([a, a] + [b] * 7, "normal", False) == b[0]
    assert base_bar([a, a] + [half] * 6, "normal", False) == a[0]
    assert base_bar([a, a] + [half] * 7, "normal", False) is None


# Read against the home bar (#322)

AROUND_HOME = """
h K x.....x...x..... S ....x.......x... H ..x.....x.....x.
a K x.....x...x..... S ....x.......x..x H x.x.x.x.x.x.x.x.
b K x.....x...x..... S ....x.......x... H x.x.x.x.x.x.x.x.
c K x.......x.x..... S ....x.......x..x H x.x.x.x.x.x.x.x.
d K x.....xx..x....x S ....x....x..x.x. H ..x..........x..
e K x.....xx..x..... S ....x....x..xxx. H ..x..........x..
f K x....xx...x..... S ...x....x...x.xx H .x..............
"""
"""The home bar and the bars of #322, as the engine read them."""


def named_bars(text: str) -> dict[str, dict[int, tuple[int, ...]]]:
    bars: dict[str, dict[int, tuple[int, ...]]] = {}
    for line in text.strip().splitlines():
        name, _, kick, _, snare, _, hat = line.split()
        bars[name] = {
            note: tuple(s for s, c in enumerate(row) if c == "x")
            for note, row in ((KICK, kick), (SNARE, snare), (HAT, hat))
        }
    return bars


NAMED = {
    **named_bars(AROUND_HOME),
    "H": HALF,
    "F": {KICK: (0, 6), SNARE: (4, 8, 9, 10), TOM: (11, 12, 13, 14, 15), HAT: (0, 2, 4, 6)},
}
"""`F`: bar `b` for two beats, then a fill from beat 3."""

AROUND_BARS = "h" * 8 + "abbcaabbcaab" + "defdefde" + "hh"
"""Eight bars of home, twelve of 8th-note hats, eight around home, home twice."""


def bars_of(names: str) -> list[dict[int, tuple[int, ...]]]:
    return [NAMED[name] for name in names]


def test_the_bars_around_home_are_varied_until_home_again(folder: Path) -> None:
    write_set(folder, AROUND_SET)
    found = read_feels(Rig(folder), bars_of(AROUND_BARS))
    assert [bar for bar, (varied, _) in enumerate(found) if varied] == list(range(8, 28))
    assert [bar for bar, (_, held) in enumerate(found) if held] == list(range(9, 29))


@pytest.mark.parametrize("settings", [{}, {"gate": "off"}])
def test_the_variant_and_its_next_level_from_fills_while_varied(
    folder: Path, settings: dict[str, Any]
) -> None:
    """The variant's start at the first phrase end after `varied` is held (bar 11), a
    fill there sending nothing more; a fill at the end of the next phrase (bar 15, the
    meter at 4) sends the variant's chorus."""
    write_set(folder, AROUND_SET)
    rig = Rig(folder, settings=settings)
    names = AROUND_BARS[:11] + "F" + AROUND_BARS[12:15] + "F" + AROUND_BARS[16:]
    play(rig, bars_of(names))
    sent = [(tick // BAR, tick % BAR // STEP, note) for tick, _, note, _ in rig.on()]
    assert sent == [(11, 1, 48), (15, 12, 49)]
    assert rig.state()["at"] == ["around", "chorus"]


def test_after_half_time_the_base_bar_is_home_again_at_once(folder: Path) -> None:
    """Not found anew among the bars after the change, where it would be `e`."""
    found = read_feels(Rig(folder), bars_of("h" * 8 + "HH" + "eee"))
    assert [varied for varied, _ in found[8:]] == [False, False, False, False, True]


def test_a_set_without_a_variant_for_varied_sends_the_same_starts(folder: Path) -> None:
    """Fills, varied bars and moves; the starts as `play-set` sent them before #322."""
    rig = Rig(folder, settings={"gate": "off"})
    names = AROUND_BARS[:11] + "F" + AROUND_BARS[12:15] + "F" + AROUND_BARS[16:] + "HHHHhhhh"
    play(rig, bars_of(names))
    sent = [(tick // BAR, tick % BAR // STEP, note) for tick, _, note, _ in rig.on()]
    assert sent == [(11, 12, 37), (15, 12, 36), (31, 12, 37), (35, 1, 39), (35, 12, 36)]


SPARSE = {KICK: (0, 8), SNARE: (4, 12)}
"""Home without its hats: four hits."""

SPARSE_SETTINGS = {"down": "sparse", "sparse-hits": 5}


def default_settings(rig: Rig) -> dict[str, list[Any]]:
    return {name: rig.state()[name] for name in [*SETTINGS, "fill-more"]}


def test_the_settings_of_the_set_are_applied_on_choosing(tmp_path: Path) -> None:
    write_set(tmp_path, {**SET, "settings": {**SPARSE_SETTINGS, "fill-more": 2}})
    rig = Rig(tmp_path, choose=None)
    before = default_settings(rig)
    rig.play.controls()["shift-ms"]([10])
    rig.play.controls()["gate"](["off"])
    rig.play.controls()["set"](["test-set"])
    state = rig.state()
    assert state["down"] == ["sparse"] and state["sparse-hits"] == [5]
    assert state["fill-more"] == [2] and rig.play.fill_more == 2
    assert state["gate"] == before["gate"] == ["fills"]
    assert state["shift-ms"] == [10]
    assert rig.log[-1] == (
        "play-set: set 'test-set' plays with settings down sparse, sparse-hits 5, fill-more 2"
    )


def test_a_set_without_settings_leaves_every_setting_at_its_default(folder: Path) -> None:
    rig = Rig(folder, choose=None)
    before = default_settings(rig)
    controls = rig.play.controls()
    controls["down"](["sparse"])
    controls["sparse-hits"]([5])
    controls["fill-more"]([3])
    controls["shift-ms"]([-20])
    controls["set"](["test-set"])
    assert default_settings(rig) == before
    assert rig.state()["shift-ms"] == [-20]
    assert not any("plays with settings" in line for line in rig.log)


def test_a_control_after_choosing_changes_the_setting_until_the_set_is_chosen_again(
    tmp_path: Path,
) -> None:
    write_set(tmp_path, {**SET, "settings": SPARSE_SETTINGS})
    rig = Rig(tmp_path, settings={"sparse-hits": 3, "gate": "off"})
    assert rig.state()["sparse-hits"] == [3] and rig.state()["gate"] == ["off"]
    rig.play.controls()["set"](["test-set"])
    assert rig.state()["sparse-hits"] == [5] and rig.state()["gate"] == ["fills"]
    rig.play.controls()["sparse-hits"]([3])
    rig.play.data_folder(tmp_path)
    assert rig.state()["sparse-hits"] == [5]


def test_a_set_with_wrong_settings_is_skipped(tmp_path: Path) -> None:
    write_set(tmp_path)
    write_set(tmp_path, {**SET, "name": "bad", "settings": {"shift-ms": 10}})
    rig = Rig(tmp_path)
    assert rig.state()["sets"] == ["test-set"] and rig.state()["skipped"] == [1]
    assert any("settings: 'shift-ms' is not a setting" in line for line in rig.log)


def play_sparse(rig: Rig) -> None:
    """Home, a fill at the end of the second phrase (up a level), then home without its
    hats."""
    rig.start()
    for bar in range(7):
        rig.bar(bar, HOME)
    rig.bar(7, FILL)
    for bar in range(8, 16):
        rig.bar(bar, SPARSE)
    rig.until(16 * BAR)


def test_settings_in_the_file_send_the_same_starts_as_the_controls(tmp_path: Path) -> None:
    write_set(tmp_path)
    by_controls = Rig(tmp_path, settings=SPARSE_SETTINGS)
    play_sparse(by_controls)
    write_set(tmp_path, {**SET, "settings": SPARSE_SETTINGS})
    by_file = Rig(tmp_path)
    play_sparse(by_file)
    assert by_file.on() == by_controls.on()
    assert [note for _, _, note, _ in by_file.on()] == [37, 36]
    write_set(tmp_path)
    without = Rig(tmp_path)
    play_sparse(without)
    assert [note for _, _, note, _ in without.on()] == [37]


# The time of home in the set file (#326)

HOME_NORMAL = {"home": {"time": "normal"}}
HALF_B = {KICK: (0, 6), SNARE: (8,), HAT: (0, 2, 4, 6, 8, 10, 12, 14)}
"""Half-time, two steps from `HALF`."""


def starts_of(rig: Rig) -> list[tuple[int, int, int]]:
    """(bar, step, note) of every start sent."""
    return [(tick // BAR, tick % BAR // STEP, note) for tick, _, note, _ in rig.on()]


def test_a_set_that_names_home_moves_from_drums_that_begin_elsewhere(folder: Path) -> None:
    """One bar of home, then half-time: the start of `slow` in bar 3, the first phrase
    end after half-time is held (bar 2); home again from bar 8 sends home's start, and
    half-time again `slow`'s. Without the field half-time is home and nothing is sent."""
    bars = [HOME] + [HALF] * 7 + [HOME] * 4 + [HALF] * 4
    write_set(folder, {**SET, **HOME_NORMAL})
    rig = Rig(folder)
    assert rig.log == ["play-set: set 'test-set' plays from home normal"]
    play(rig, bars)
    assert starts_of(rig) == [(3, 1, 38), (11, 1, 36), (15, 1, 38)]
    write_set(folder)
    without = Rig(folder)
    play(without, bars)
    assert without.on() == []


def test_a_set_that_names_home_finds_the_home_bar_in_its_time(folder: Path) -> None:
    """Half-time bars in turn, then the home bar three times and bars around it: no
    half-time bar is varied, the home bar is the normal bar, and the bars around it are
    varied; `varied` is held at bar 12, so the variant's start is sent in bar 15.
    Without the field the home bar is found among the half-time bars."""
    bars = [HALF, HALF_B] * 4 + bars_of("hhh" + "defdefde")
    write_set(folder, {**AROUND_SET, **HOME_NORMAL})
    found = read_feels(Rig(folder), bars)
    assert [bar for bar, (varied, _) in enumerate(found) if varied] == list(range(11, 19))
    rig = Rig(folder, settings={"fill-more": 8})
    play(rig, bars)
    assert starts_of(rig) == [(15, 1, 48)]
    write_set(folder, AROUND_SET)
    found = read_feels(Rig(folder), bars)
    assert [bar for bar, (varied, _) in enumerate(found) if varied] == [4, 6]


def test_drums_that_begin_with_home_send_the_same_starts_with_the_field(folder: Path) -> None:
    bars = [HOME] * 7 + [FILL] + [HOME] * 3 + [HALF] * 6 + [HOME] * 6
    write_set(folder)
    without = Rig(folder)
    play(without, bars)
    write_set(folder, {**SET, **HOME_NORMAL})
    named = Rig(folder)
    play(named, bars)
    assert named.on() == without.on()
    assert [note for _, _, note, _ in named.on()] == [37, 36, 38, 36]


def test_a_set_whose_variant_home_can_never_reach_is_skipped(tmp_path: Path) -> None:
    write_set(tmp_path)
    write_set(tmp_path, {**SET, "name": "bad", "home": {"time": "half"}})
    rig = Rig(tmp_path)
    assert rig.state()["sets"] == ["test-set"] and rig.state()["skipped"] == [1]
    assert any("variants[1]: 'slow' can never be reached" in line for line in rig.log)
