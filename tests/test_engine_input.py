"""Engine protocol 1.6: the engine waits for the MPC and says which (ADR 0018, #335).

The MPC is the fake MIDI system of `test_sources_wait.py`; the source has no looking
thread (as in `run()`), so the engine's serving loop looks once a second of the
source's clock, and tests that keep that clock still call `look()` when they plug or
unplug the port. MIDI clock comes from
the fake DAW of `test_engine_clock.py`, on the source's clock, which only the test
moves.
"""

import dataclasses
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import test_engine
from test_engine import HOLD, TIMEOUT, LoopingReplay
from test_engine_clock import INTERVAL, START, TICK, FakeMidiOut, clocked, daw, with_hook
from test_sources_wait import MPC, FakeInput, FakeSystem

from mpc_iml.clock import ClockAccess, GridHit
from mpc_iml.demo import PRESET as DEMO
from mpc_iml.engine import Engine
from mpc_iml.events import MidiEvent
from mpc_iml.recording import read_recording
from mpc_iml.sources import LiveSource
from mpc_iml.takes import Take

receivers = test_engine.receivers
start = test_engine.start
"""The engine fixtures of `test_engine.py`."""


class SetClock:
    """A clock the test sets; the engine's input thread sleeps for real meanwhile."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def live(system: FakeSystem, clock: SetClock | None = None) -> tuple[LiveSource, list[str]]:
    lines: list[str] = []
    source = LiveSource(
        wait=True,
        backends=system.backend,
        clock=clock or SetClock(),
        sleep=lambda _: time.sleep(0.0005),
        look_interval=None,
        log=lines.append,
    )
    return source, lines


def input_after_clock(replies: list[tuple[str, list[Any]]]) -> list[Any]:
    """The `input` reply of a full state, checked to come right after `clock` (ADR 0018)."""
    replies = replies[[address for address, _ in replies].index("/mpciml/state") :]
    addresses = [address for address, _ in replies]
    at = addresses.index("/mpciml/input")
    assert addresses[at - 1] == "/mpciml/clock"
    assert addresses.count("/mpciml/input") == 1
    return replies[at][1]


def test_the_full_state_has_input_after_clock_and_changes_are_sent(start: Any) -> None:
    system = FakeSystem("IAC Driver Bus 1")
    source, lines = live(system)
    front = start(source)
    assert "waiting for one (ports now: 'IAC Driver Bus 1')" in lines[0]
    assert input_after_clock(front.ask("/mpciml/state/get")) == ["waiting", "MPC"]

    system.ports.append(MPC)
    source.look()
    assert front.expect("/mpciml/input") == ["ok", MPC]
    assert input_after_clock(front.ask("/mpciml/state/get")) == ["ok", MPC]

    system.unplug()
    source.look()
    assert front.expect("/mpciml/input") == ["waiting", "MPC"]
    assert input_after_clock(front.ask("/mpciml/state/get")) == ["waiting", "MPC"]


def test_the_port_found_at_start_is_sent_and_in_the_full_state(start: Any) -> None:
    source, lines = live(FakeSystem(MPC))
    front = start(source)
    assert lines == [f"MPC input: reading {MPC!r}"]
    assert front.expect("/mpciml/input") == ["ok", MPC]
    front.send("/mpciml/hello", 1)
    replies = front.replies.until("/mpciml/input")
    assert replies[-1] == ("/mpciml/input", ["ok", MPC])


def test_a_replay_says_replay(start: Any) -> None:
    front = start(LoopingReplay(HOLD))
    assert input_after_clock(front.ask("/mpciml/state/get")) == ["replay", "-"]


def test_without_a_source_there_is_no_input_reply(start: Any) -> None:
    front = start()
    replies = front.ask("/mpciml/state/get")
    assert "/mpciml/input" not in [address for address, _ in replies]


def test_a_take_has_the_release_and_one_time_base(start: Any, tmp_path: Path) -> None:
    system = FakeSystem(MPC)
    clock = SetClock()
    source, _ = live(system, clock)
    front = start(source)
    take = Take(tmp_path / "takes")
    front.engine.keep_take(take)
    clock.now = 1.0
    system.play(b"\x90\x25\x64")
    system.play(b"\x90\x26\x50")
    wait_for(lambda: take.event_count == 2)
    clock.now = 2.0
    system.unplug()
    source.look()
    wait_for(lambda: take.event_count == 4)
    clock.now = 3.0
    system.ports.append(MPC)
    source.look()
    clock.now = 3.5
    system.play(b"\x90\x25\x64")
    wait_for(lambda: take.event_count == 5)
    front.engine.close()
    take.close()
    events = read_recording(take.events_path).events
    assert [(e.kind, e.note, e.t) for e in events if isinstance(e, MidiEvent)] == [
        ("note_on", 37, 1.0),
        ("note_on", 38, 1.0),
        ("note_off", 37, 2.0),
        ("note_off", 38, 2.0),
        ("note_on", 37, 3.5),
    ]


def test_hits_after_a_reconnect_land_on_the_steps_their_time_says(start: Any) -> None:
    hits: list[GridHit] = []
    system = FakeSystem(MPC)
    clock = SetClock()
    source, _ = live(system, clock)

    def hook(access: ClockAccess) -> None:
        access.on_hit(hits.append)

    clocked(start, source, preset="synced", presets=with_hook(hook))
    playing = daw()

    def ticks(first: int, last: int) -> None:
        for i in range(first, last):
            clock.now = i * INTERVAL
            playing.send(TICK)

    def hit(at: float, count: int) -> None:
        clock.now = at
        system.play(b"\x90\x25\x64")
        wait_for(lambda: len(hits) == count)

    playing.send(START)
    ticks(0, 25)
    hit(24 * INTERVAL + 0.004, 1)
    ticks(25, 48)
    system.unplug()
    source.look()
    ticks(48, 72)
    system.ports.append(MPC)
    source.look()
    ticks(72, 97)
    hit(96 * INTERVAL + 0.004, 2)
    before, after = hits
    assert (before.bar, before.step, before.pad) == (0, 4, 1)
    assert (after.bar, after.step, after.pad) == (1, 0, 1)
    assert before.offset_ms == after.offset_ms
    assert abs(after.offset_ms - 4.0) < 0.01


def test_the_full_state_still_ends_with_the_preset_state(start: Any) -> None:
    def state() -> list[tuple[str, list[Any]]]:
        return [("level", [1])]

    preset = dataclasses.replace(DEMO, name="stateful", state=state)
    source, _ = live(FakeSystem(MPC))
    front = start(source, preset="stateful", presets=lambda: {"demo": DEMO, "stateful": preset})
    replies = front.ask("/mpciml/state/get")
    assert input_after_clock(replies) == ["ok", MPC]
    assert replies[-1] == ("/mpciml/preset/stateful/level", [1])


class SystemMidiOut(FakeMidiOut):
    """A fake MIDI output whose virtual port the fake MIDI system lists as an input,
    as macOS and ALSA do."""

    system: FakeSystem

    def open_virtual(self, name: str) -> None:
        super().open_virtual(name)
        self.system.ports.append(name)


def test_with_clock_the_engine_waits_and_never_reads_its_own_port(start: Any) -> None:
    system = FakeSystem("IAC Driver Bus 1")
    SystemMidiOut.system = system
    FakeMidiOut.made = []
    source, lines = live(system)
    front = clocked(start, source, midi_backend=SystemMidiOut)
    assert system.ports == ["IAC Driver Bus 1", "mpc-iml"]
    assert lines == [
        "MPC input: no MIDI input port contains 'MPC'; waiting for one"
        " (ports now: 'IAC Driver Bus 1', 'mpc-iml' (this program's own))"
    ]
    source.look()
    assert source.status == ("waiting", "MPC")
    assert input_after_clock(front.ask("/mpciml/state/get")) == ["waiting", "MPC"]
    system.ports.append(MPC)
    source.look()
    assert front.expect("/mpciml/input") == ["ok", MPC]
    system.unplug()
    source.look()
    assert front.expect("/mpciml/input") == ["waiting", "MPC"]
    source.look()
    assert source.status == ("waiting", "MPC")
    assert system.open_now == 0


def test_close_stops_looking(start: Any) -> None:
    system = FakeSystem()
    source = LiveSource(wait=True, backends=system.backend, look_interval=0.01, log=lambda _: None)
    engine: Engine = start(source).engine
    system.ports.append(MPC)
    wait_for(lambda: source.status == ("ok", MPC))
    engine.close()
    assert source.done()
    assert system.open_now == 0


def wait_for(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + TIMEOUT
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.005)


def test_run_starts_without_the_mpc(monkeypatch: Any, tmp_path: Path, capsys: Any) -> None:
    import mpc_iml.engine as engine_module

    system = FakeSystem("IAC Driver Bus 1")

    class Waiting(LiveSource):
        def __init__(self, port_match: str, wait: bool, look_interval: float | None) -> None:
            assert look_interval is None
            super().__init__(
                port_match, wait=wait, backends=system.backend, look_interval=look_interval
            )

    monkeypatch.setattr(engine_module, "LiveSource", Waiting)
    seen: list[tuple[str, str]] = []

    def on_started(engine: Engine) -> None:
        source = engine._source
        assert isinstance(source, LiveSource)
        seen.append(source.status)
        raise KeyboardInterrupt

    args = engine_module.build_parser().parse_args(
        [str(tmp_path / "data"), "--control-port", "0", "--reply-port", "9"]
    )
    assert engine_module.run(args, on_started) == 0
    assert seen == [("waiting", "MPC")]
    out, err = capsys.readouterr()
    assert "no MIDI input port contains 'MPC'; waiting for one" in err
    assert "(protocol 1.6) listening" in out


def test_the_serving_loop_looks_and_the_source_has_no_thread(start: Any) -> None:
    system = FakeSystem("IAC Driver Bus 1")
    clock = SetClock()
    source, lines = live(system, clock)
    front = start(source)
    assert not [t for t in threading.enumerate() if t.name == "mpc-iml input"]
    assert len(system.made) == 1
    system.ports.append(MPC)
    time.sleep(0.3)
    assert len(system.made) == 1
    assert source.status == ("waiting", "MPC")
    clock.now = 1.0
    assert front.expect("/mpciml/input") == ["ok", MPC]
    assert lines[-1] == f"MPC input: reading {MPC!r}"
    time.sleep(0.3)
    assert len(system.made) == 2
    system.unplug()
    clock.now = 2.0
    assert front.expect("/mpciml/input") == ["waiting", "MPC"]
    assert system.open_now == 0
    time.sleep(0.3)
    assert len(system.made) == 3


def test_a_look_that_raises_does_not_stop_the_engine_serving(start: Any) -> None:
    system = FakeSystem()
    failing = [False]

    def backends() -> FakeInput:
        if failing[0]:
            raise OSError("no MIDI service")
        return system.backend()

    clock = SetClock()
    lines: list[str] = []
    source = LiveSource(
        wait=True, backends=backends, clock=clock, look_interval=None, log=lines.append
    )
    front = start(source)
    failing[0] = True
    for second in range(1, 4):
        clock.now = float(second)
        assert input_after_clock(front.ask("/mpciml/state/get")) == ["waiting", "MPC"]
        time.sleep(0.1)
    failed = [line for line in lines if "cannot look" in line]
    assert failed == ["MPC input: cannot look at the MIDI input ports: OSError('no MIDI service')"]
    failing[0] = False
    system.ports.append(MPC)
    clock.now = 4.0
    assert front.expect("/mpciml/input") == ["ok", MPC]


def test_close_during_a_look_of_the_serving_loop(start: Any) -> None:
    system = FakeSystem()
    clock = SetClock()
    source, _ = live(system, clock)
    front = start(source)
    system.ports.append(MPC)
    system.gate = threading.Event()
    clock.now = 1.0
    assert system.looking.wait(TIMEOUT)
    closing = threading.Thread(target=front.engine.close)
    closing.start()
    time.sleep(0.05)
    system.gate.set()
    closing.join(TIMEOUT)
    assert not closing.is_alive()
    assert source.done()
    assert system.open_now == 0
