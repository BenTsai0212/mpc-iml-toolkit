"""`--takes`: each run of the engine kept as a take (#314).

No hardware: the MPC is a fake MIDI input backend, the DAW a fake clock backend
(`test_engine_clock.FakeClockBackend`), and MIDI out a fake output.
"""

import dataclasses
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from test_engine import TIMEOUT
from test_engine_clock import FakeClockBackend, FakeMidiOut

import mpc_iml.engine as engine_module
from mpc_iml import grid
from mpc_iml.clock import TICKS_PER_BEAT, BarStart, ClockAccess, PadHit
from mpc_iml.demo import PRESET as DEMO
from mpc_iml.engine import Engine, build_parser, run
from mpc_iml.events import MidiEvent, RawMidiEvent
from mpc_iml.presets import Preset
from mpc_iml.recording import read_recording
from mpc_iml.sources import LiveSource
from mpc_iml.takes import Take

START, TICK, STOP = b"\xfa", b"\xf8", b"\xfc"
PAD_MESSAGES = [bytes([0x90, 37, 100]), bytes([0x80, 37, 0]), bytes([0x90, 38, 90])]
"""Two pad hits on the MPC (note on, note off, note on)."""


class FakeMpc:
    """A `MidiInputBackend` the test plays: `play` queues a message."""

    def __init__(self) -> None:
        self.messages: deque[bytes] = deque()

    def port_names(self) -> list[str]:
        return ["MPC Sample"]

    def open(self, index: int) -> None:
        pass

    def poll(self) -> bytes | None:
        return self.messages.popleft() if self.messages else None

    def close(self) -> None:
        pass


def wait_for(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + TIMEOUT
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.01)


@pytest.fixture
def faked(monkeypatch: pytest.MonkeyPatch) -> FakeMpc:
    """The engine's MPC, clock input and MIDI out are fakes; returns the MPC."""
    mpc = FakeMpc()
    FakeClockBackend.made = []
    FakeMidiOut.made = []
    monkeypatch.setattr(
        engine_module, "LiveSource", lambda port_match: LiveSource(port_match, backend=mpc)
    )
    monkeypatch.setattr(engine_module, "RtMidiClockBackend", FakeClockBackend)
    monkeypatch.setattr(engine_module, "RtMidiOutBackend", FakeMidiOut)
    return mpc


def args(data: Path, *extra: str) -> Any:
    return build_parser().parse_args(
        [str(data), "--control-port", "0", "--reply-port", "9", "--clock", *extra]
    )


def play(mpc: FakeMpc, interrupt: bool = True) -> Callable[[Engine], None]:
    """`on_started`: the MPC plays two hits, the DAW starts and ticks one bar and
    stops, a line is logged, then Ctrl-C (`KeyboardInterrupt`)."""

    def on_started(engine: Engine) -> None:
        mpc.messages.extend(PAD_MESSAGES)
        wait_for(lambda: not mpc.messages)
        daw = FakeClockBackend.made[-1]
        for data in [START, *[TICK] * (4 * TICKS_PER_BEAT), b"\xfe", STOP]:
            daw.send(data)
        print("a line the preset logged", file=sys.stderr)
        time.sleep(0.05)
        if interrupt:
            raise KeyboardInterrupt

    return on_started


def take_files(folder: Path) -> list[Path]:
    return sorted(folder.iterdir())


def test_a_run_keeps_what_the_engine_read_and_logged(
    faked: FakeMpc, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    takes = tmp_path / "data" / "takes"
    assert run(args(tmp_path / "data", "--takes", str(takes)), play(faked)) == 0
    out, err = capsys.readouterr()
    events_path, log_path = take_files(takes)
    assert events_path.name.startswith("take-") and events_path.suffix == ".jsonl"
    assert log_path == events_path.with_suffix(".log")

    events = read_recording(events_path).events
    pads = [e for e in events if isinstance(e, MidiEvent)]
    assert [(e.kind, e.note, e.value) for e in pads] == [
        ("note_on", 37, 100),
        ("note_off", 37, 0),
        ("note_on", 38, 90),
    ]
    clock = [e.data for e in events if isinstance(e, RawMidiEvent)]
    assert clock == [START, *[TICK] * (4 * TICKS_PER_BEAT), STOP]
    assert len(events) == len(pads) + len(clock)
    times = [e.t for e in events if isinstance(e, RawMidiEvent)]
    assert times == sorted(times)

    log = log_path.read_text(encoding="utf-8")
    assert log == err
    assert "a line the preset logged\n" in log
    assert "MIDI clock: waiting on" in log

    assert f"Take: {events_path} and {log_path}" in out
    lines = log.count("\n")
    assert f"Take: {len(events)} events in {events_path}, {lines} lines in {log_path}" in out

    assert grid.main([str(events_path)]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1 + 2


def test_two_runs_do_not_overwrite_each_other(faked: FakeMpc, tmp_path: Path) -> None:
    takes = tmp_path / "takes"
    for _ in range(2):
        assert run(args(tmp_path / "data", "--takes", str(takes)), play(faked)) == 0
    files = take_files(takes)
    assert len(files) == 4
    for path in files:
        if path.suffix == ".jsonl":
            assert len(read_recording(path).events) == 3 + 4 * TICKS_PER_BEAT + 2


def test_a_take_started_in_the_same_second_gets_another_name(tmp_path: Path) -> None:
    started = datetime(2026, 12, 1, 20, 15, 7)
    first, second = Take(tmp_path, started), Take(tmp_path, started)
    (tmp_path / "take-20261201-201507-3.log").write_text("kept", encoding="utf-8")
    third = Take(tmp_path, started)
    for take in (first, second, third):
        take.close()
    assert first.events_path.name == "take-20261201-201507.jsonl"
    assert second.events_path.name == "take-20261201-201507-2.jsonl"
    assert third.events_path.name == "take-20261201-201507-4.jsonl"
    assert (tmp_path / "take-20261201-201507-3.log").read_text(encoding="utf-8") == "kept"
    assert not (tmp_path / "take-20261201-201507-3.jsonl").exists()


def test_ctrl_c_while_events_arrive_leaves_both_files_complete(tmp_path: Path) -> None:
    take = Take(tmp_path)
    take.event(MidiEvent(0.1, "note_on", 1, 100, note=37))
    take.clock(TICK, 0.2)
    take.clock(b"\xfe", 0.25)
    take.write_log("line one\nline ")
    take.close()
    take.event(MidiEvent(0.3, "note_on", 1, 100, note=37))
    take.write_log("after\n")
    assert read_recording(take.events_path).events == (
        MidiEvent(0.1, "note_on", 1, 100, note=37),
        RawMidiEvent(0.2, TICK),
    )
    assert take.log_path.read_text(encoding="utf-8") == "line one\nline "
    assert (take.event_count, take.line_count) == (2, 1)


def test_without_takes_no_file_is_written(faked: FakeMpc, tmp_path: Path) -> None:
    assert run(args(tmp_path / "data"), play(faked)) == 0
    assert sorted(p.name for p in (tmp_path / "data").iterdir()) == []
    assert [p.name for p in tmp_path.iterdir()] == ["data"]


def test_takes_with_replay_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    parsed = build_parser().parse_args(
        [str(tmp_path / "data"), "--replay", "x.jsonl", "--takes", str(tmp_path / "takes")]
    )
    assert run(parsed) == 2
    assert "a --replay already is a recording" in capsys.readouterr().err
    assert not (tmp_path / "takes").exists()


def logging_preset(log: Callable[[str], None]) -> Callable[[], Mapping[str, Preset]]:
    """A preset that logs and sends a note for every pad hit and bar line."""

    def hook(access: ClockAccess) -> None:
        def on_pad(hit: PadHit) -> None:
            log(f"pad {hit.pad} {hit.velocity}")
            access.send_now([bytes([0x91, 40 + hit.pad, hit.velocity])])

        def on_bar(bar: BarStart) -> None:
            log(f"bar {bar.bar}")
            access.send_now([bytes([0x91, 60, 100 + bar.bar])])

        access.on_pad(on_pad)
        access.on_bar(on_bar)

    preset = dataclasses.replace(DEMO, name="logging", clock=hook)
    return lambda: {"demo": DEMO, "logging": preset}


def drive(tmp_path: Path, take: Take | None) -> tuple[list[str], list[bytes]]:
    """Run an engine on a faked source and clock; return what it logged and sent."""
    FakeClockBackend.made = []
    FakeMidiOut.made = []
    lines: list[str] = []
    hits = [MidiEvent(0.01 * i, "note_on", 1, 80 + i, note=37 + i % 3) for i in range(1, 7)]
    engine = Engine(
        tmp_path,
        hits,
        preset="logging",
        presets=logging_preset(lines.append),
        control_port=0,
        reply_port=9,
        log=lines.append,
        clock=True,
        clock_backend=FakeClockBackend,
        midi_backend=FakeMidiOut,
    )
    if take is not None:
        engine.keep_take(take)
    engine.start()
    server = threading.Thread(target=engine.serve_forever, daemon=True)
    server.start()
    wait_for(lambda: engine._input_thread is not None and not engine._input_thread.is_alive())
    daw = FakeClockBackend.made[-1]
    for data in [START, *[TICK] * (3 * 4 * TICKS_PER_BEAT), STOP]:
        daw.send(data)
    engine.close()
    server.join(TIMEOUT)
    sent = [m for port in FakeMidiOut.made for m in port.sent]
    return lines, sent


def test_with_takes_the_engine_sends_and_logs_the_same(tmp_path: Path) -> None:
    without = drive(tmp_path / "a", None)
    take = Take(tmp_path / "takes")
    with_take = drive(tmp_path / "b", take)
    take.close()
    assert with_take == without
    assert any(line.startswith("bar ") for line in without[0])
    assert any(line.startswith("pad ") for line in without[0])
    events = read_recording(take.events_path).events
    assert [e for e in events if isinstance(e, MidiEvent)] == [
        MidiEvent(0.01 * i, "note_on", 1, 80 + i, note=37 + i % 3) for i in range(1, 7)
    ]
    assert len([e for e in events if isinstance(e, RawMidiEvent)]) == 2 + 3 * 4 * TICKS_PER_BEAT
