"""`LiveSource(wait=True)`: the engine's MPC input waits, reconnects and says which (#335).

The MIDI system is a fake: `FakeSystem` holds the ports there are now and the
messages each port has queued, and every `FakeInput` the source makes reads it. The
looking thread is off (`look_interval=None`) unless a test checks the thread, so
each test calls `look()` itself, and the source's clock only moves when a test sets
it.
"""

import threading
import time
from collections import deque
from pathlib import Path

import pytest
from test_sources import FakeBackend, FakeClock

from mpc_iml.events import Event, MidiEvent, RawMidiEvent
from mpc_iml.record import main as record_main
from mpc_iml.sources import LiveSource, PortNotFoundError

MPC = "MPC Sample MIDI"
TIMEOUT = 10.0


class FakeSystem:
    """The system's MIDI input ports now; `play` queues a message on a port."""

    def __init__(self, *ports: str) -> None:
        self.ports = list(ports)
        self.queues: dict[str, deque[bytes]] = {}
        self.made: list[FakeInput] = []
        self.open_now = 0
        self.most_open = 0
        self.gate: threading.Event | None = None
        self.looking = threading.Event()

    def backend(self) -> "FakeInput":
        made = FakeInput(self)
        self.made.append(made)
        return made

    def play(self, data: bytes, port: str = MPC) -> None:
        self.queues.setdefault(port, deque()).append(data)

    def unplug(self, port: str = MPC) -> None:
        self.ports.remove(port)
        self.queues.pop(port, None)


class FakeInput:
    """A `MidiInputBackend` on a `FakeSystem`; lists the ports there are when asked."""

    def __init__(self, system: FakeSystem) -> None:
        self.system = system
        self.opened: str | None = None
        self.closed = False

    def port_names(self) -> list[str]:
        gate = self.system.gate
        if gate is not None:
            self.system.looking.set()
            assert gate.wait(TIMEOUT)
        return list(self.system.ports)

    def open(self, index: int) -> None:
        self.opened = self.system.ports[index]
        self.system.open_now += 1
        self.system.most_open = max(self.system.most_open, self.system.open_now)

    def poll(self) -> bytes | None:
        if self.opened is None or self.closed:
            return None
        queue = self.system.queues.get(self.opened)
        return queue.popleft() if queue else None

    def close(self) -> None:
        if self.opened is not None and not self.closed:
            self.system.open_now -= 1
        self.closed = True


def waiting(
    system: FakeSystem, clock: FakeClock | None = None, **kwargs: object
) -> tuple[LiveSource, list[str], list[tuple[str, str]]]:
    """A waiting source on `system`; returns it, its log lines and its status changes."""
    lines: list[str] = []
    changes: list[tuple[str, str]] = []
    clock = clock or FakeClock()
    options: dict[str, object] = {"look_interval": None, **kwargs}
    source = LiveSource(
        wait=True,
        backends=system.backend,
        clock=clock,
        sleep=clock.sleep,
        log=lines.append,
        **options,  # type: ignore[arg-type]
    )
    source.listen(lambda status, text: changes.append((status, text)))
    return source, lines, changes


def drain(source: LiveSource) -> list[Event]:
    events: list[Event] = []
    while (event := source.poll()) is not None:
        events.append(event)
    return events


def notes(events: list[Event]) -> list[tuple[str, int | None, int, float]]:
    return [(e.kind, e.note, e.value, e.t) for e in events if isinstance(e, MidiEvent)]


def test_starts_without_the_port_and_says_what_it_waits_for() -> None:
    system = FakeSystem("IAC Bus 1")
    source, lines, changes = waiting(system)
    source.open()
    assert lines == [
        "MPC input: no MIDI input port contains 'MPC'; waiting for one (ports now: 'IAC Bus 1')"
    ]
    assert source.status == ("waiting", "MPC")
    assert source.port_name is None
    assert source.now() == 0.0
    assert source.poll() is None
    assert not source.done()
    assert changes == []
    source.close()


def test_says_none_when_there_is_no_port_at_all() -> None:
    source, lines, _ = waiting(FakeSystem())
    source.open()
    assert lines[0].endswith("(ports now: none)")
    source.close()


def test_opens_the_port_at_once_when_it_is_there() -> None:
    system = FakeSystem("IAC Bus 1", MPC)
    source, lines, _ = waiting(system)
    source.open()
    assert lines == [f"MPC input: reading {MPC!r}"]
    assert source.status == ("ok", MPC)
    source.close()
    assert system.open_now == 0


def test_finds_the_port_when_it_appears_and_reads_it() -> None:
    system = FakeSystem("IAC Bus 1")
    clock = FakeClock()
    clock.now = 100.0
    source, lines, changes = waiting(system, clock)
    source.open()
    source.look()
    assert source.status == ("waiting", "MPC")
    system.ports.append(MPC)
    clock.now = 102.5
    source.look()
    assert lines[-1] == f"MPC input: reading {MPC!r}"
    assert changes == [("ok", MPC)]
    system.play(b"\x90\x25\x64")
    assert notes(drain(source)) == [("note_on", 37, 100, 2.5)]
    source.close()


def test_loss_releases_the_pads_down_then_waits_and_finds_it_again() -> None:
    system = FakeSystem(MPC)
    clock = FakeClock()
    source, lines, changes = waiting(system, clock)
    source.open()
    clock.now = 1.0
    for data in (b"\x90\x25\x64", b"\x91\x26\x50", b"\x90\x27\x40", b"\x90\x27\x00"):
        system.play(data)
    assert len(drain(source)) == 4

    clock.now = 2.0
    system.unplug()
    source.look()
    assert notes(drain(source)) == [("note_off", 37, 0, 2.0), ("note_off", 38, 0, 2.0)]
    assert lines[-1] == (
        f"MPC input: {MPC!r} is gone; released 2 pads; waiting for a port that contains 'MPC'"
    )
    assert source.status == ("waiting", "MPC")
    assert changes == [("ok", MPC), ("waiting", "MPC")]

    clock.now = 3.0
    source.look()
    assert source.poll() is None
    system.ports.append(MPC)
    clock.now = 4.0
    source.look()
    system.play(b"\x90\x25\x70")
    clock.now = 4.25
    assert notes(drain(source)) == [("note_on", 37, 112, 4.25)]
    assert changes == [("ok", MPC), ("waiting", "MPC"), ("ok", MPC)]
    assert system.most_open == 1
    source.close()


def test_loss_with_no_pad_down_says_nothing_about_pads() -> None:
    system = FakeSystem(MPC)
    source, lines, _ = waiting(system)
    source.open()
    system.unplug()
    source.look()
    assert lines[-1] == f"MPC input: {MPC!r} is gone; waiting for a port that contains 'MPC'"
    assert source.poll() is None
    source.close()


def test_time_never_goes_backwards_across_reconnects() -> None:
    system = FakeSystem(MPC)
    clock = FakeClock()
    source, _, _ = waiting(system, clock)
    source.open()
    seen: list[float] = []
    for _ in range(3):
        clock.now += 0.5
        system.play(b"\x90\x24\x64")
        seen += [e.t for e in drain(source)]
        clock.now += 0.5
        system.unplug()
        source.look()
        seen += [e.t for e in drain(source)]
        clock.now += 0.5
        system.ports.append(MPC)
        source.look()
    assert seen == sorted(seen)
    assert seen == [0.5, 1.0, 2.0, 2.5, 3.5, 4.0]


def test_clock_messages_injected_while_waiting_pass_on() -> None:
    system = FakeSystem()
    clock = FakeClock()
    source, _, _ = waiting(system, clock)
    source.open()
    clock.now = 0.25
    source.inject(b"\xf8")
    (event,) = drain(source)
    assert isinstance(event, RawMidiEvent)
    assert (event.data, event.t) == (b"\xf8", 0.25)
    source.close()


def test_each_look_lists_with_a_new_backend_and_never_opens_a_second_port() -> None:
    system = FakeSystem(MPC, "MPC Sample MIDI 2")
    source, _, _ = waiting(system)
    source.open()
    for _ in range(3):
        source.look()
    assert len(system.made) == 4
    assert [b.opened for b in system.made] == [MPC, None, None, None]
    assert all(b.closed for b in system.made[1:])
    assert system.most_open == 1
    source.close()
    assert system.made[0].closed


def test_a_slow_look_does_not_delay_the_stamp_of_a_hit() -> None:
    system = FakeSystem(MPC)
    clock = FakeClock()
    source, _, _ = waiting(system, clock)
    source.open()
    system.gate = threading.Event()
    looking = threading.Thread(target=source.look)
    looking.start()
    assert system.looking.wait(TIMEOUT)
    clock.now = 3.0
    system.play(b"\x90\x24\x64")
    assert notes(drain(source)) == [("note_on", 36, 100, 3.0)]
    system.gate.set()
    looking.join(TIMEOUT)
    source.close()


def test_the_thread_looks_by_itself_and_stops_on_close() -> None:
    system = FakeSystem()
    lines: list[str] = []
    found = threading.Event()
    source = LiveSource(wait=True, backends=system.backend, look_interval=0.01, log=lines.append)
    source.listen(lambda status, _: found.set() if status == "ok" else None)
    source.open()
    system.ports.append(MPC)
    assert found.wait(TIMEOUT)
    source.close()
    made = len(system.made)
    time.sleep(0.05)
    assert len(system.made) == made
    assert system.open_now == 0
    assert source.done()


def test_a_failing_look_is_logged_once_and_looking_goes_on() -> None:
    system = FakeSystem()
    calls: list[int] = []
    lines: list[str] = []
    found = threading.Event()

    def backends() -> FakeInput:
        calls.append(1)
        if 2 <= len(calls) <= 4:
            raise OSError("no MIDI service")
        return system.backend()

    source = LiveSource(wait=True, backends=backends, look_interval=0.01, log=lines.append)
    source.listen(lambda status, _: found.set())
    source.open()
    system.ports.append(MPC)
    assert found.wait(TIMEOUT)
    source.close()
    failed = [line for line in lines if "cannot look" in line]
    assert failed == ["MPC input: cannot look at the MIDI input ports: OSError('no MIDI service')"]


def test_without_wait_a_missing_port_still_fails() -> None:
    with pytest.raises(PortNotFoundError, match="'IAC Bus 1'"):
        LiveSource(backend=FakeBackend(FakeClock(), ports=["IAC Bus 1"])).open()


def test_record_still_fails_without_the_port(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "out.jsonl"
    code = record_main([str(path)], backend=FakeBackend(FakeClock(), ports=["IAC Bus 1"]))
    assert code == 1
    assert "no MIDI input port contains 'MPC'" in capsys.readouterr().err
    assert not path.exists()


OWN = "mpc-iml"
"""The engine's own port for notes: its name contains `MPC` (#335)."""


def leaving_out_own(system: FakeSystem) -> tuple[LiveSource, list[str], list[tuple[str, str]]]:
    source, lines, changes = waiting(system)
    source.leave_out(lambda: [OWN])
    return source, lines, changes


def test_never_opens_a_port_the_process_made_and_lists_it_while_waiting() -> None:
    system = FakeSystem(OWN)
    source, lines, changes = leaving_out_own(system)
    source.open()
    source.look()
    assert source.status == ("waiting", "MPC")
    assert lines == [
        "MPC input: no MIDI input port contains 'MPC'; waiting for one"
        " (ports now: 'mpc-iml' (this program's own))"
    ]
    assert changes == []
    assert all(made.opened is None for made in system.made)
    source.close()


@pytest.mark.parametrize("ports", [(OWN, MPC), (MPC, OWN)])
def test_opens_the_controller_next_to_the_own_port_in_either_order(
    ports: tuple[str, str],
) -> None:
    system = FakeSystem(*ports)
    source, lines, _ = leaving_out_own(system)
    source.open()
    assert source.status == ("ok", MPC)
    assert lines == [f"MPC input: reading {MPC!r}"]
    source.close()


def test_waits_after_the_controller_is_lost_with_the_own_port_still_listed() -> None:
    system = FakeSystem(OWN, MPC)
    source, lines, changes = leaving_out_own(system)
    source.open()
    system.unplug()
    source.look()
    source.look()
    assert source.status == ("waiting", "MPC")
    assert changes == [("ok", MPC), ("waiting", "MPC")]
    assert system.open_now == 0
    assert lines[-1] == f"MPC input: {MPC!r} is gone; waiting for a port that contains 'MPC'"
    source.close()


def test_the_own_names_are_asked_at_each_look() -> None:
    system = FakeSystem()
    own: list[str] = []
    source, _, _ = waiting(system)
    source.leave_out(lambda: own)
    source.open()
    own.append(OWN)
    system.ports.append(OWN)
    source.look()
    assert source.status == ("waiting", "MPC")
    system.ports.append("RtMidiOut Client:MPC Sample MIDI 24:0")
    source.look()
    assert source.status == ("ok", "RtMidiOut Client:MPC Sample MIDI 24:0")
    source.close()


def test_alsa_names_of_own_ports_are_left_out() -> None:
    system = FakeSystem("RtMidiOut Client:mpc-iml 130:0")
    source, _, _ = leaving_out_own(system)
    source.open()
    assert source.status == ("waiting", "MPC")
    source.close()


def test_tick_looks_once_a_second_of_the_clock_however_often_it_is_called() -> None:
    system = FakeSystem()
    clock = FakeClock()
    source, _, changes = waiting(system, clock)
    source.open()
    assert len(system.made) == 1
    for _ in range(50):
        source.tick()
    clock.now = 0.95
    source.tick()
    assert len(system.made) == 1
    system.ports.append(MPC)
    clock.now = 1.0
    for _ in range(50):
        source.tick()
    assert len(system.made) == 2
    assert changes == [("ok", MPC)]
    system.unplug()
    clock.now = 1.5
    source.tick()
    assert source.status == ("ok", MPC)
    clock.now = 2.0
    source.tick()
    assert changes == [("ok", MPC), ("waiting", "MPC")]
    assert len(system.made) == 3
    source.close()
    source.tick()
    assert len(system.made) == 3


def test_tick_does_nothing_with_a_looking_thread_or_without_wait() -> None:
    system = FakeSystem()
    clock = FakeClock()
    source = LiveSource(wait=True, backends=system.backend, clock=clock, log=lambda _: None)
    source.open()
    made = len(system.made)
    clock.now = 5.0
    source.tick()
    assert len(system.made) == made
    source.close()
    plain = LiveSource(backend=FakeBackend([MPC]), clock=clock)
    plain.open()
    plain.tick()
    plain.close()


def test_a_failing_tick_is_logged_once_and_not_raised() -> None:
    system = FakeSystem()
    clock = FakeClock()
    failing = [False]

    def backends() -> FakeInput:
        if failing[0]:
            raise OSError("no MIDI service")
        return system.backend()

    lines: list[str] = []
    source = LiveSource(
        wait=True, backends=backends, clock=clock, look_interval=None, log=lines.append
    )
    source.open()
    failing[0] = True
    for second in range(1, 4):
        clock.now = float(second)
        source.tick()
    failed = [line for line in lines if "cannot look" in line]
    assert failed == ["MPC input: cannot look at the MIDI input ports: OSError('no MIDI service')"]
    failing[0] = False
    system.ports.append(MPC)
    clock.now = 4.0
    source.tick()
    assert source.status == ("ok", MPC)
    source.close()


@pytest.mark.parametrize("plugged", [False, True])
def test_close_during_a_look_leaves_nothing_open(plugged: bool) -> None:
    system = FakeSystem(MPC) if plugged else FakeSystem()
    clock = FakeClock()
    source, _, changes = waiting(system, clock)
    source.open()
    if plugged:
        system.unplug()
    else:
        system.ports.append(MPC)
    system.gate = threading.Event()
    clock.now = 1.0
    looking = threading.Thread(target=source.tick)
    looking.start()
    assert system.looking.wait(TIMEOUT)
    closing = threading.Thread(target=source.close)
    closing.start()
    system.gate.set()
    looking.join(TIMEOUT)
    closing.join(TIMEOUT)
    assert not looking.is_alive() and not closing.is_alive()
    assert source.done()
    assert source.status == ("waiting", "MPC")
    assert system.open_now == 0
    assert all(b.closed for b in system.made if b.opened is not None)
