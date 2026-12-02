"""Event sources: live MIDI input from the MPC and replay of recordings (ADR 0002).

`LiveSource` and `ReplaySource` both iterate over `Event`s, so code downstream (frames,
OSC, models) takes either: test with a replay, run unchanged live. Both are also a
`ClockedSource` (non-blocking `poll` on a clock), which `frames.realtime_frames` uses
to produce frames on time even when no MIDI arrives.

`LiveSource` reads through a `MidiInputBackend`; `RtMidiBackend` wraps
`python-rtmidi`, and tests pass a fake backend. It is single-threaded: iterating polls
the backend, sleeping 1 ms when no message is pending, and `t` is the time a message
is received, in seconds since the source was opened.

`ClockInput` reads MIDI clock from a DAW for `mpc_iml.clock` (ADR 0008): by default
on a virtual input port `mpc-iml clock`, with an rtmidi callback on its own thread so
each tick is handled as it arrives. The MPC input keeps ignoring timing messages.
`LiveSource.inject` lets another thread add messages to the live stream, stamped on
the source's clock, so `python -m mpc_iml.record --clock` writes pad and clock
messages in one file with one time base.
"""

import json
import threading
import time
from collections import deque
from collections.abc import Callable, Generator, Iterable, Iterator
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self, runtime_checkable

from mpc_iml.events import Event
from mpc_iml.midi import decode
from mpc_iml.recording import Header, Recording, event_to_dict, header_to_dict, read_recording

__all__ = [
    "CLOCK_BYTES",
    "CLOCK_PORT_NAME",
    "DEFAULT_PORT_MATCH",
    "POLL_INTERVAL",
    "ClockInput",
    "ClockInputBackend",
    "ClockedSource",
    "LiveSource",
    "MidiInputBackend",
    "PortNotFoundError",
    "ReplaySource",
    "RtMidiBackend",
    "RtMidiClockBackend",
    "record",
    "tee",
]

DEFAULT_PORT_MATCH = "MPC"
"""Live input opens the first port whose name contains this (case-insensitive)."""

CLOCK_PORT_NAME = "mpc-iml clock"
"""The virtual input port the engine reads MIDI clock from (DAWs see an output)."""

CLOCK_BYTES = frozenset({0xF8, 0xFA, 0xFB, 0xFC, 0xF2})
"""Status bytes of the MIDI clock messages `mpc_iml.clock` reads: Timing Clock, Start,
Continue, Stop and Song Position Pointer."""

POLL_INTERVAL = 0.001
"""Seconds to sleep when no message is pending."""


class PortNotFoundError(LookupError):
    """No MIDI input port name contains the requested text."""


@runtime_checkable
class ClockedSource(Protocol):
    """A non-blocking event source with its own clock, for `realtime_frames`."""

    @property
    def realtime(self) -> bool:
        """True when events arrive in real time, so frames should follow the clock."""
        ...

    def start(self) -> None:
        """Get ready to poll; `now()` starts at 0 (live: open the port)."""
        ...

    def now(self) -> float:
        """Seconds on the source's clock, in the same time base as event `t`."""
        ...

    def poll(self) -> Event | None:
        """Return one event received at or before `now()`, or `None` if none is pending."""
        ...

    def sleep(self, seconds: float) -> None:
        """Wait on the source's clock (tests pass a fake clock and sleep)."""
        ...

    def done(self) -> bool:
        """True when no more events will come (live: closed; replay: all given)."""
        ...


class MidiInputBackend(Protocol):
    """Minimal MIDI input: list ports, open one, poll complete messages, close."""

    def port_names(self) -> list[str]: ...

    def open(self, index: int) -> None: ...

    def poll(self) -> bytes | None:
        """Return one pending complete message, or `None` if none is pending."""
        ...

    def close(self) -> None: ...


class RtMidiBackend:
    """`MidiInputBackend` on `python-rtmidi`.

    MIDI clock and active sensing are ignored; SysEx is kept (as raw events).
    """

    def __init__(self) -> None:
        import rtmidi

        self._midi_in = rtmidi.MidiIn()
        self._midi_in.ignore_types(sysex=False, timing=True, active_sense=True)

    def port_names(self) -> list[str]:
        return list(self._midi_in.get_ports())

    def open(self, index: int) -> None:
        self._midi_in.open_port(index)

    def poll(self) -> bytes | None:
        message = self._midi_in.get_message()
        if message is None:
            return None
        return bytes(message[0])

    def close(self) -> None:
        self._midi_in.close_port()
        self._midi_in.delete()


class ClockInputBackend(Protocol):
    """MIDI input for clock: open a port or a virtual one; messages go to a callback."""

    def port_names(self) -> list[str]: ...

    def open(self, index: int) -> None: ...

    def open_virtual(self, name: str) -> None:
        """Create a virtual input port that other applications see as a destination."""
        ...

    def set_callback(self, callback: Callable[[bytes, float], None]) -> None:
        """Call `callback` with each complete message and the time the MIDI library
        reports for it (seconds since the previous message on the port, from the
        sender's time stamps; #316), on the backend's thread."""
        ...

    def close(self) -> None: ...


class RtMidiClockBackend:
    """`ClockInputBackend` on `python-rtmidi`: keeps timing, ignores SysEx and sensing."""

    def __init__(self) -> None:
        import rtmidi

        self._midi_in = rtmidi.MidiIn()
        self._midi_in.ignore_types(sysex=True, timing=False, active_sense=True)

    def port_names(self) -> list[str]:
        return list(self._midi_in.get_ports())

    def open(self, index: int) -> None:
        self._midi_in.open_port(index)

    def open_virtual(self, name: str) -> None:
        self._midi_in.open_virtual_port(name)

    def set_callback(self, callback: Callable[[bytes, float], None]) -> None:
        self._midi_in.set_callback(
            lambda message, _: callback(bytes(message[0]), float(message[1]))
        )

    def close(self) -> None:
        self._midi_in.cancel_callback()
        self._midi_in.close_port()
        self._midi_in.delete()


class ClockInput:
    """The port MIDI clock arrives on; passes each message to `on_message`, with the
    time the MIDI library reports for it (seconds since the previous message, #316).

    `port_match` `None` opens a virtual input called `name` (`CLOCK_PORT_NAME`
    unless given, for example `mpc-iml trial clock` for the trial's recorder, #197);
    otherwise the first existing input port whose name contains it (case-insensitive).
    """

    def __init__(
        self,
        on_message: Callable[[bytes, float], None],
        port_match: str | None = None,
        backend: Callable[[], ClockInputBackend] = RtMidiClockBackend,
        name: str = CLOCK_PORT_NAME,
    ) -> None:
        self._on_message = on_message
        self._port_match = port_match
        self._name = name
        self._make_backend = backend
        self._backend: ClockInputBackend | None = None
        self.port_name: str | None = None

    def open(self) -> None:
        """Open the port; raises `PortNotFoundError` when no port matches."""
        backend = self._make_backend()
        if self._port_match is None:
            backend.open_virtual(self._name)
            self.port_name = self._name
        else:
            names = backend.port_names()
            needle = self._port_match.casefold()
            index = next((i for i, n in enumerate(names) if needle in n.casefold()), None)
            if index is None:
                available = ", ".join(repr(n) for n in names) or "none"
                raise PortNotFoundError(
                    f"no MIDI input port contains {self._port_match!r}; available: {available}"
                )
            backend.open(index)
            self.port_name = names[index]
        backend.set_callback(self._on_message)
        self._backend = backend

    def close(self) -> None:
        if self._backend is not None:
            self._backend.close()
            self._backend = None


class LiveSource:
    """Live MIDI input as events; a context manager that opens on `open()` or `with`."""

    def __init__(
        self,
        port_match: str = DEFAULT_PORT_MATCH,
        backend: MidiInputBackend | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._port_match = port_match
        self._backend = backend
        self._clock = clock
        self._sleep = sleep
        self._start: float | None = None
        self._port_name: str | None = None
        self._lock = threading.Lock()
        self._injected: deque[Event] = deque()

    @property
    def realtime(self) -> bool:
        return True

    @property
    def port_name(self) -> str | None:
        """The opened port's name, or `None` before `open()`."""
        return self._port_name

    def open(self) -> Self:
        """Open the first port whose name contains `port_match`; `t` starts at 0 now."""
        if self._start is not None:
            return self
        if self._backend is None:
            self._backend = RtMidiBackend()
        names = self._backend.port_names()
        needle = self._port_match.casefold()
        for index, name in enumerate(names):
            if needle in name.casefold():
                self._backend.open(index)
                self._port_name = name
                self._start = self._clock()
                return self
        available = ", ".join(repr(n) for n in names) or "none"
        raise PortNotFoundError(
            f"no MIDI input port contains {self._port_match!r}; available: {available}"
        )

    def now(self) -> float:
        """Seconds since the source was opened (the `t` of an event received now)."""
        if self._start is None:
            raise RuntimeError("the source is not open")
        return self._clock() - self._start

    def start(self) -> None:
        """Same as `open()`."""
        self.open()

    def inject(self, data: bytes) -> None:
        """Add a complete message to the stream, stamped with `now()`; thread-safe.

        Ignored while the source is not open. Injected and backend messages are
        stamped and queued under one lock, so `t` never goes backwards.
        """
        with self._lock:
            if self._start is None:
                return
            self._injected.append(decode(data, self.now()))

    def poll(self) -> Event | None:
        """One non-blocking read: an injected message, or the backend's pending
        message stamped with `now()`, or `None`."""
        with self._lock:
            if self._injected:
                return self._injected.popleft()
            backend = self._backend
            if self._start is None or backend is None:
                return None
        data = backend.poll()
        if data is None:
            return None
        with self._lock:
            if self._start is None:
                return None
            # Stamped after anything injected meanwhile, so it goes after it.
            self._injected.append(decode(data, self.now()))
            return self._injected.popleft()

    def sleep(self, seconds: float) -> None:
        self._sleep(seconds)

    def done(self) -> bool:
        """True when the port is not open (after `close()`)."""
        return self._start is None

    def events(
        self, duration: float | None = None, stop: Callable[[], bool] | None = None
    ) -> Iterator[Event]:
        """Yield events as received until `close()`, `duration` seconds or `stop()`."""
        self.open()
        while not self.done():
            if duration is not None and self.now() >= duration:
                return
            if stop is not None and stop():
                return
            event = self.poll()
            if event is None:
                self._sleep(POLL_INTERVAL)
                continue
            yield event

    def __iter__(self) -> Iterator[Event]:
        return self.events()

    def close(self) -> None:
        """Close the port; iteration stops."""
        with self._lock:
            if self._start is not None and self._backend is not None:
                self._backend.close()
            self._start = None
            self._injected.clear()

    def __enter__(self) -> Self:
        return self.open()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


class ReplaySource:
    """The events of a recording, as fast as possible or paced in real time."""

    def __init__(
        self,
        recording: Recording | Path | str,
        realtime: bool = False,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not isinstance(recording, Recording):
            recording = read_recording(recording)
        self._recording = recording
        self._realtime = realtime
        self._clock = clock
        self._sleep = sleep
        self._start: float | None = None
        self._next = 0

    @property
    def header(self) -> Header:
        return self._recording.header

    @property
    def realtime(self) -> bool:
        """True when replay is paced in real time (`realtime=True`)."""
        return self._realtime

    def start(self) -> None:
        """Restart from the first event; `now()` starts at 0."""
        self._start = self._clock()
        self._next = 0

    def now(self) -> float:
        """Seconds since `start()`, in the recording's time base."""
        if self._start is None:
            raise RuntimeError("the replay is not started")
        return self._clock() - self._start

    def poll(self) -> Event | None:
        """The next event once its `t` is at or before `now()`, otherwise `None`."""
        events = self._recording.events
        if self._next >= len(events) or events[self._next].t > self.now():
            return None
        self._next += 1
        return events[self._next - 1]

    def sleep(self, seconds: float) -> None:
        self._sleep(seconds)

    def done(self) -> bool:
        """True when every event has been given by `poll()`."""
        return self._start is not None and self._next >= len(self._recording.events)

    def __iter__(self) -> Iterator[Event]:
        start = self._clock()
        for event in self._recording.events:
            if self._realtime:
                wait = event.t - (self._clock() - start)
                if wait > 0:
                    self._sleep(wait)
            yield event


def tee(events: Iterable[Event], path: Path | str, header: Header) -> Generator[Event, None, None]:
    """Pass events through while writing them to `path` as a recording.

    The file is closed when the iteration ends, is closed, or raises.
    """
    with Path(path).open("w", encoding="utf-8") as f:
        f.write(json.dumps(header_to_dict(header)) + "\n")
        for event in events:
            f.write(json.dumps(event_to_dict(event)) + "\n")
            yield event


def record(events: Iterable[Event], path: Path | str, header: Header) -> int:
    """Write all events to `path` as a recording; return the number of events.

    Ctrl-C (`KeyboardInterrupt`) ends the recording normally: the events received
    so far are kept and the file is closed.
    """
    count = 0
    teed = tee(events, path, header)
    try:
        for _ in teed:
            count += 1
    except KeyboardInterrupt:
        pass
    finally:
        teed.close()
    return count
