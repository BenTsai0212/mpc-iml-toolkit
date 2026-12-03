"""Engine protocol 1.4: MIDI clock sync (ADR 0008, #130).

As in `test_engine.py`, each test starts an engine on free ports and talks OSC to
it. MIDI clock never comes from a DAW: a fake clock backend lets the test send
messages as the DAW would, and replays carry clock bytes as raw MIDI events.
"""

import dataclasses
import json
import threading
from collections.abc import Callable, Mapping
from typing import Any

import pytest
import test_engine
from test_engine import TIMEOUT, Front

from mpc_iml.clock import TEST_NOTES, TICKS_PER_BEAT, BarStart, ClockAccess, GridHit, PadHit
from mpc_iml.demo import PRESET as DEMO
from mpc_iml.engine import Engine, build_parser
from mpc_iml.events import Event, MidiEvent, RawMidiEvent
from mpc_iml.presets import Preset, available_presets
from mpc_iml.pressure import PRESET as PRESSURE
from mpc_iml.sources import CLOCK_PORT_NAME, PortNotFoundError

receivers = test_engine.receivers
start = test_engine.start
"""The engine fixtures of `test_engine.py`."""

TICK, START, STOP = b"\xf8", b"\xfa", b"\xfc"
INTERVAL = 60 / 120 / TICKS_PER_BEAT
"""Seconds per tick at 120 BPM."""


class FakeClockBackend:
    """A `ClockInputBackend` the test drives: `send` plays the DAW."""

    made: list["FakeClockBackend"] = []

    def __init__(self) -> None:
        self.opened: str | None = None
        self.callback: Callable[[bytes, float], None] | None = None
        self.closed = False
        FakeClockBackend.made.append(self)

    def port_names(self) -> list[str]:
        return ["MPC Sample", "IAC Driver Bus 1"]

    def open(self, index: int) -> None:
        self.opened = self.port_names()[index]

    def open_virtual(self, name: str) -> None:
        self.opened = name

    def set_callback(self, callback: Callable[[bytes, float], None]) -> None:
        self.callback = callback

    def close(self) -> None:
        self.closed = True

    def send(self, data: bytes, delta: float = 0.0) -> None:
        """Send `data`; `delta` is the time the MIDI library reports for it."""
        assert self.callback is not None
        self.callback(data, delta)


@pytest.fixture(autouse=True)
def _fresh_backends() -> None:
    FakeClockBackend.made = []


def clocked(start: Any, source: Any = None, **kwargs: Any) -> Front:
    front: Front = start(source, clock=True, clock_backend=FakeClockBackend, **kwargs)
    return front


def daw() -> FakeClockBackend:
    return FakeClockBackend.made[-1]


def clock_replies(front: Front) -> list[list[Any]]:
    """The `/mpciml/clock` replies so far (read up to a `pong`)."""
    front.send("/mpciml/ping")
    replies = front.replies.until("/mpciml/pong")
    return [args for address, args in replies if address == "/mpciml/clock"]


def bars(beats: int, t0: float = 0.0) -> list[Event]:
    """Start at `t0`, then `beats` beats of ticks at 120 BPM, as raw MIDI events."""
    events: list[Event] = [RawMidiEvent(t0, START)]
    events += [RawMidiEvent(t0 + i * INTERVAL, TICK) for i in range(beats * TICKS_PER_BEAT)]
    return events


def hit(t: float, note: int = 37, velocity: int = 100) -> MidiEvent:
    return MidiEvent(t, "note_on", 1, velocity, note=note)


def with_hook(hook: Callable[[ClockAccess], None]) -> Callable[[], Mapping[str, Preset]]:
    preset = dataclasses.replace(DEMO, name="synced", clock=hook)
    return lambda: {"demo": DEMO, "synced": preset}


# Sync off


def test_without_clock_no_port_opens_and_the_hook_gets_an_access_without_clock(
    start: Any,
) -> None:
    called: list[ClockAccess] = []
    front = start(preset="synced", presets=with_hook(called.append))
    assert front.ask("/mpciml/state/get")[-1] == ("/mpciml/clock", ["off", 0.0, 0, 0])
    assert FakeClockBackend.made == []
    (access,) = called
    assert access.state().status == "off"
    assert access.scheduler is None


def test_without_clock_pad_hits_arrive_and_notes_go_out_at_once(start: Any) -> None:
    FakeMidiOut.made = []
    pads: list[PadHit] = []
    done = threading.Event()

    def hook(access: ClockAccess) -> None:
        def on_pad(pad_hit: PadHit) -> None:
            pads.append(pad_hit)
            access.send_now([bytes([0x91, 33, 90])])
            done.set()

        access.on_pad(on_pad)

    start(
        [hit(0.05, note=40, velocity=0), hit(0.1, note=40)],
        preset="synced",
        presets=with_hook(hook),
        midi_backend=FakeMidiOut,
    )
    assert done.wait(TIMEOUT)
    assert pads == [PadHit(0.1, 4, 0, 100, None)]
    (port,) = FakeMidiOut.made
    assert (port.opened, port.sent) == ("mpc-iml", [bytes([0x91, 33, 90])])


# Clock input and replies


def test_clock_opens_the_virtual_input_and_waits(start: Any) -> None:
    front = clocked(start)
    assert daw().opened == CLOCK_PORT_NAME
    assert front.ask("/mpciml/state/get")[-1] == ("/mpciml/clock", ["waiting", 0.0, 0, 0])
    front.engine.close()
    assert daw().closed


def test_clock_port_opens_an_existing_port(start: Any) -> None:
    clocked(start, clock_port="iac")
    assert daw().opened == "IAC Driver Bus 1"


def test_unknown_clock_port_fails_on_start(tmp_path: Any) -> None:
    engine = Engine(
        tmp_path, clock=True, clock_port="nope", clock_backend=FakeClockBackend, control_port=0
    )
    with pytest.raises(PortNotFoundError, match="IAC Driver Bus 1"):
        engine.start()
    engine.close()


def test_reports_status_changes_and_each_beat(start: Any) -> None:
    front = clocked(start)
    clock = daw()
    clock.send(START)
    for _ in range(2 * 4 * TICKS_PER_BEAT):
        clock.send(TICK)
    clock.send(STOP)
    replies = clock_replies(front)
    assert [r[0] for r in replies] == ["running"] * 9 + ["stopped"]
    assert [(r[2], r[3]) for r in replies[:9]] == [(0, 0)] + [
        (b, k) for b in (1, 2) for k in (1, 2, 3, 4)
    ]
    assert replies[-1][1] > 0
    assert front.ask("/mpciml/state/get")[-1][1][:1] == ["stopped"]


def test_replayed_clock_bytes_drive_the_clock_and_lost(start: Any) -> None:
    """Clock in the gesture source feeds the clock; a gap of 1 s marks it `lost`."""
    events = [*bars(4, t0=0.0), hit(3.0)]
    front = clocked(start, events)
    statuses: list[str] = []
    while "lost" not in statuses:
        statuses.append(front.expect("/mpciml/clock")[0])
    assert statuses[:5] == ["running"] * 5
    assert statuses[-1] == "lost"


def test_beats_per_bar(start: Any) -> None:
    front = clocked(start, beats_per_bar=3)
    clock = daw()
    clock.send(START)
    for _ in range(4 * TICKS_PER_BEAT):
        clock.send(TICK)
    replies = clock_replies(front)
    assert [(r[2], r[3]) for r in replies] == [(0, 0), (1, 1), (1, 2), (1, 3), (2, 1)]


# Preset.clock


def test_preset_hook_gets_pad_hits_on_the_grid(start: Any) -> None:
    hits: list[GridHit] = []
    done = threading.Event()

    def hook(access: ClockAccess) -> None:
        def on_hit(grid_hit: GridHit) -> None:
            hits.append(grid_hit)
            if len(hits) == 2:
                done.set()

        access.on_hit(on_hit)

    sixteenth = 6 * INTERVAL
    events = bars(8)
    events.insert(4 * TICKS_PER_BEAT + 2, hit(4 * TICKS_PER_BEAT * INTERVAL + 0.004))
    events.insert(-10, hit((6 * TICKS_PER_BEAT + 12) * INTERVAL - 0.005, note=40))
    clocked(start, sorted(events, key=lambda e: e.t), preset="synced", presets=with_hook(hook))
    assert done.wait(TIMEOUT)
    first, second = hits
    assert (first.bar, first.step, first.pad, first.velocity) == (1, 0, 1, 100)
    assert first.offset_ms == pytest.approx(4.0, abs=0.01)
    assert (second.bar, second.step, second.pad) == (1, 10, 4)
    assert second.offset == pytest.approx(-0.005 / sixteenth, abs=1e-6)


def test_preset_load_gives_the_new_preset_a_new_access(start: Any) -> None:
    called: list[ClockAccess] = []
    front = clocked(start, presets=with_hook(called.append))
    assert called == []
    front.ask("/mpciml/preset/load", "synced")
    assert len(called) == 1
    assert called[0].state().status == "waiting"


def test_a_failing_hook_is_logged_and_the_preset_loads(start: Any) -> None:
    lines: list[str] = []

    def hook(access: ClockAccess) -> None:
        raise RuntimeError("broken")

    front = clocked(start, preset="synced", presets=with_hook(hook), log=lines.append)
    assert front.state() == "idle"
    assert any("broken" in line for line in lines)


# Scheduled notes and the test pattern


class FakeMidiOut:
    """A `MidiOutputBackend` that keeps what is sent; `made` lists every instance."""

    made: list["FakeMidiOut"] = []

    def __init__(self) -> None:
        self.opened: str | None = None
        self.sent: list[bytes] = []
        self.closed = False
        FakeMidiOut.made.append(self)

    def port_names(self) -> list[str]:
        return []

    def open(self, index: int) -> None:
        raise AssertionError("no existing port is used")

    def open_virtual(self, name: str) -> None:
        self.opened = name

    def send(self, message: bytes) -> None:
        self.sent.append(message)

    def close(self) -> None:
        self.closed = True


def notes(port: FakeMidiOut) -> list[bytes]:
    return [m for m in port.sent if m[0] & 0xF0 in (0x80, 0x90)]


class _Off:
    """Equal to the error message of `clock/test` without `--clock`."""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, str) and "clock sync is off" in other


ANY_OFF = _Off()


def test_clock_test_needs_clock_sync(start: Any) -> None:
    front = start()
    replies = front.ask("/mpciml/clock/test", 1)
    assert replies == [("/mpciml/error", ["bad_arguments", "/mpciml/clock/test", ANY_OFF])]


def test_clock_test_plays_beats_from_the_next_bar_on_its_own_port(start: Any) -> None:
    FakeMidiOut.made = []
    front = clocked(start, midi_backend=FakeMidiOut)
    assert front.error("/mpciml/clock/test", 2)[0] == "bad_arguments"
    clock = daw()
    clock.send(START)
    for _ in range(10):
        clock.send(TICK)
    (port,) = FakeMidiOut.made
    assert port.sent == []
    front.ask("/mpciml/clock/test", 1)
    bar = 4 * TICKS_PER_BEAT
    for _ in range(10, bar + 3 * TICKS_PER_BEAT + 7):
        clock.send(TICK)
    assert FakeMidiOut.made == [port]
    accent, other = TEST_NOTES
    assert port.opened == "mpc-iml"
    assert notes(port) == [
        bytes([0x90, accent, 100]),
        bytes([0x80, accent, 0]),
        *[bytes([s, other, v]) for _ in range(3) for s, v in ((0x90, 100), (0x80, 0))],
    ]
    for _ in range(bar + 3 * TICKS_PER_BEAT + 7, 2 * bar + 2):
        clock.send(TICK)
    front.ask("/mpciml/clock/test", 0)
    assert notes(port)[-1] == bytes([0x80, accent, 0])
    count = len(port.sent)
    for _ in range(2 * 4 * TICKS_PER_BEAT):
        clock.send(TICK)
    assert len(port.sent) == count


def test_notes_share_the_presets_midi_port_and_end_on_stop(start: Any) -> None:
    FakeMidiOut.made = []
    scheduled: list[ClockAccess] = []
    pressure = dataclasses.replace(PRESSURE, clock=scheduled.append)
    clocked(
        start, preset="pressure", presets=lambda: {"pressure": pressure}, midi_backend=FakeMidiOut
    )
    (port,) = FakeMidiOut.made
    (access,) = scheduled
    assert access.scheduler is not None
    access.scheduler.note(0, 0, 36, length_steps=16)
    clock = daw()
    clock.send(START)
    clock.send(TICK)
    clock.send(STOP)
    assert notes(port) == [bytes([0x90, 36, 100]), bytes([0x80, 36, 0])]


def test_notes_sent_at_once_end_on_stop_and_on_preset_load(start: Any) -> None:
    """`send_now` notes count as sounding; a preset switch drops pending notes and
    ends sounding ones, and the test pattern carries on from the next bar (#138)."""
    FakeMidiOut.made = []
    called: list[ClockAccess] = []
    front = clocked(
        start, preset="synced", presets=with_hook(called.append), midi_backend=FakeMidiOut
    )
    (access,) = called
    clock = daw()
    clock.send(START)
    clock.send(TICK)
    access.send_now([bytes([0x91, 33, 90])])
    clock.send(STOP)
    (port,) = FakeMidiOut.made
    assert notes(port) == [bytes([0x91, 33, 90]), bytes([0x81, 33, 0])]
    clock.send(START)
    clock.send(TICK)
    front.ask("/mpciml/clock/test", 1)
    access.send_now([bytes([0x91, 34, 90])])
    assert access.scheduler is not None
    access.scheduler.at(0, 8, [bytes([0x91, 35, 90])])
    front.ask("/mpciml/preset/load", "demo")
    assert notes(port)[-1] == bytes([0x81, 34, 0])
    for _ in range(1, 4 * TICKS_PER_BEAT + 1):
        clock.send(TICK)
    assert bytes([0x91, 35, 90]) not in port.sent
    assert notes(port)[-1] == bytes([0x90, TEST_NOTES[0], 100])


# The engine's own port for notes is opened at start (#318)

PLAY_SET = available_presets()["play-set"]
SET = {
    "format": "mpc-iml-set",
    "format_version": 1,
    "name": "test-set",
    "title": "Test set",
    "tempo": 120,
    "channel": 16,
    "levels": ["verse", "chorus"],
    "variants": [{"name": "home"}],
    "starts": {"home": {"verse": 36, "chorus": 37}},
}


class BrokenMidiOut(FakeMidiOut):
    """A `MidiOutputBackend` whose virtual port cannot be opened."""

    def open_virtual(self, name: str) -> None:
        raise OSError("no virtual ports here")


def play_set(start: Any, tmp_path: Any, **kwargs: Any) -> Front:
    sets = tmp_path / "data" / "sets"
    sets.mkdir(parents=True)
    (sets / "test-set.json").write_text(json.dumps(SET), encoding="utf-8")
    front = clocked(start, preset="play-set", presets=lambda: {"play-set": PLAY_SET}, **kwargs)
    front.ask("/mpciml/preset/play-set/set", "test-set")
    return front


def test_play_set_port_is_open_before_the_clock_and_notes_open_nothing(
    start: Any, tmp_path: Any
) -> None:
    FakeMidiOut.made = []
    lines: list[str] = []
    front = play_set(start, tmp_path, midi_backend=FakeMidiOut, log=lines.append)
    (port,) = FakeMidiOut.made
    assert (port.opened, port.sent) == ("mpc-iml", [])
    assert lines.index("scheduled notes on 'mpc-iml'") < next(
        i for i, line in enumerate(lines) if line.startswith("MIDI clock: waiting")
    )
    front.ask("/mpciml/preset/play-set/learn-start", "home", "chorus")
    assert notes(port) == [bytes([0x9F, 37, 100]), bytes([0x8F, 37, 0])]
    clock = daw()
    clock.send(START)
    clock.send(TICK)
    front.ask("/mpciml/preset/play-set/resend")
    for _ in range(TICKS_PER_BEAT):
        clock.send(TICK)
    assert notes(port)[2:] == [bytes([0x9F, 36, 100]), bytes([0x8F, 36, 0])]
    assert FakeMidiOut.made == [port]
    assert lines.count("scheduled notes on 'mpc-iml'") == 1


def test_port_that_cannot_open_is_logged_once_and_the_engine_runs_on(
    start: Any, tmp_path: Any
) -> None:
    FakeMidiOut.made = []
    lines: list[str] = []
    front = play_set(start, tmp_path, midi_backend=BrokenMidiOut, log=lines.append)
    assert any(line.startswith("MIDI clock: waiting") for line in lines)
    front.ask("/mpciml/preset/play-set/learn-start", "home", "chorus")
    clock = daw()
    clock.send(START)
    clock.send(TICK)
    replies = front.ask("/mpciml/preset/play-set/resend")
    assert replies and all(address != "/mpciml/error" for address, _ in replies)
    for _ in range(TICKS_PER_BEAT):
        clock.send(TICK)
    failed = [line for line in lines if line.startswith("MIDI output for scheduled notes")]
    assert failed == ["MIDI output for scheduled notes not opened: no virtual ports here"]
    (port,) = FakeMidiOut.made
    assert port.sent == []


def test_preset_with_its_own_midi_output_never_opens_the_engines_port(start: Any) -> None:
    FakeMidiOut.made = []
    scheduled: list[ClockAccess] = []
    pressure = dataclasses.replace(PRESSURE, clock=scheduled.append)
    presets = {"pressure": pressure, "demo": DEMO}
    front = clocked(start, preset="pressure", presets=lambda: presets, midi_backend=FakeMidiOut)
    (cc,) = FakeMidiOut.made
    access = scheduled[-1]
    access.send_now([bytes([0x91, 33, 90])])
    assert FakeMidiOut.made == [cc] and notes(cc) == [bytes([0x91, 33, 90])]
    front.ask("/mpciml/preset/load", "demo")
    assert cc.closed
    (own,) = FakeMidiOut.made[1:]
    assert (own.opened, own.sent, own.closed) == ("mpc-iml", [], False)
    front.ask("/mpciml/preset/load", "pressure")
    assert own.closed
    (cc2,) = FakeMidiOut.made[2:]
    scheduled[-1].send_now([bytes([0x91, 34, 90])])
    assert len(FakeMidiOut.made) == 3 and notes(cc2) == [bytes([0x91, 34, 90])]


def test_without_clock_no_port_opens_at_start(start: Any, tmp_path: Any) -> None:
    FakeMidiOut.made = []
    start(preset="play-set", presets=lambda: {"play-set": PLAY_SET}, midi_backend=FakeMidiOut)
    start(midi_backend=FakeMidiOut)
    assert FakeMidiOut.made == []


# ClockAccess.on_bar (#144)


def test_on_bar_gets_the_hits_of_each_bar_from_a_replay(start: Any) -> None:
    starts: list[BarStart] = []
    done = threading.Event()

    def hook(access: ClockAccess) -> None:
        def on_bar(bar_start: BarStart) -> None:
            starts.append(bar_start)
            if bar_start.bar == 2:
                done.set()

        access.on_bar(on_bar)

    events = bars(9)
    events += [hit(10 * 6 * INTERVAL, note=36), hit((4 + 2) * TICKS_PER_BEAT * INTERVAL)]
    clocked(start, sorted(events, key=lambda e: e.t), preset="synced", presets=with_hook(hook))
    assert done.wait(TIMEOUT)
    assert [(s.bar, s.complete) for s in starts[:3]] == [(0, False), (1, True), (2, True)]
    assert [(h.bar, h.step, h.pad) for h in starts[1].hits] == [(0, 10, 0)]
    assert [(h.bar, h.step, h.pad) for h in starts[2].hits] == [(1, 8, 1)]


def test_notes_scheduled_on_bar_for_step_0_go_out_on_the_bar_line(start: Any) -> None:
    FakeMidiOut.made = []
    accesses: list[ClockAccess] = []

    def hook(access: ClockAccess) -> None:
        def on_bar(bar_start: BarStart) -> None:
            assert access.scheduler is not None
            access.scheduler.note(bar_start.bar, 0, 40 + bar_start.bar, channel=3)

        access.on_bar(on_bar)
        accesses.append(access)

    front = clocked(start, preset="synced", presets=with_hook(hook), midi_backend=FakeMidiOut)
    clock = daw()
    clock.send(START)
    clock.send(TICK)
    (port,) = FakeMidiOut.made
    assert notes(port) == [bytes([0x92, 40, 100])]
    for _ in range(4 * TICKS_PER_BEAT - 1):
        clock.send(TICK)
    assert notes(port)[-1] == bytes([0x82, 40, 0])
    clock.send(TICK)
    assert notes(port)[-1] == bytes([0x92, 41, 100])
    front.ask("/mpciml/preset/load", "demo")
    for _ in range(4 * TICKS_PER_BEAT):
        clock.send(TICK)
    assert notes(port)[-1] == bytes([0x82, 41, 0])
    assert len(accesses) == 1


def test_on_bar_never_fires_without_clock(start: Any) -> None:
    starts: list[BarStart] = []
    pads: list[PadHit] = []
    done = threading.Event()

    def hook(access: ClockAccess) -> None:
        access.on_bar(starts.append)
        access.on_pad(lambda pad_hit: (pads.append(pad_hit), done.set()))

    start([*bars(8), hit(4.5)], preset="synced", presets=with_hook(hook))
    assert done.wait(TIMEOUT)
    assert starts == []


# Command line


def test_clock_options() -> None:
    args = build_parser().parse_args(["data"])
    assert (args.clock, args.clock_port, args.beats_per_bar) == (False, None, 4)
    args = build_parser().parse_args(["data", "--clock-port", "IAC", "--beats-per-bar", "3"])
    assert (args.clock_port, args.beats_per_bar) == ("IAC", 3)
    assert args.clock_lead_ms == 0.0
    assert build_parser().parse_args(["data", "--clock-lead-ms", "12.5"]).clock_lead_ms == 12.5
    with pytest.raises(SystemExit):
        build_parser().parse_args(["data", "--clock-lead-ms", "-1"])


def test_beats_per_bar_must_be_positive() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["data", "--clock", "--beats-per-bar", "0"])


def test_play_set_state_replies_for_a_screen_arrive_in_order(start: Any, tmp_path: Any) -> None:
    """#328: after `moves`, the map of the set, then what is being played."""
    front = play_set(start, tmp_path, midi_backend=FakeMidiOut)
    clock = daw()
    clock.send(START)
    clock.send(TICK)
    replies = front.ask("/mpciml/state/get")
    prefix = "/mpciml/preset/play-set/"
    found = [(a.removeprefix(prefix), args) for a, args in replies if a.startswith(prefix)]
    found = found[[name for name, _ in found].index("moves") + 1 :][:15]
    empty = ["K ................", "S ................", "H ................"]
    assert found == [
        ("set-title", ["Test set"]),
        ("tempo", [120]),
        ("channel", [16]),
        ("levels", ["verse", "chorus"]),
        ("break", ["-"]),
        ("variants", ["home", "Home", "-"]),
        ("starts", [36, 37]),
        ("pad-hits", [0] * 16),
        ("last-hit", ["-", "-"]),
        ("bar", [0]),
        ("now", empty),
        ("home-bar", ["-"]),
        ("away", ["-"]),
        ("hits", ["-"]),
        ("hears", ["listening", 0]),
    ]


def test_play_set_sends_the_state_after_a_hit_on_any_pad_with_hears_last(start: Any) -> None:
    """#334: a hit on pad 16 with the clock not running sends `pad-hits` and
    `last-hit` before `bar`, and `hears` last."""
    prefix = "/mpciml/preset/play-set/"
    front = clocked(
        start,
        [hit(0.2, note=51, velocity=70)],
        preset="play-set",
        presets=lambda: {"play-set": PLAY_SET},
    )
    for _ in range(5):
        replies = front.replies.until(prefix + "hears")
        found = [(a.removeprefix(prefix), args) for a, args in replies if a.startswith(prefix)]
        if dict(found).get("last-hit") == [16, 70]:
            break
    names = [name for name, _ in found]
    assert names[names.index("starts") + 1 :] == [
        "pad-hits",
        "last-hit",
        "bar",
        "now",
        "home-bar",
        "away",
        "hits",
        "hears",
    ]
    assert dict(found)["pad-hits"] == [0] * 15 + [1]
    assert dict(found)["last-hit"] == [16, 70]
