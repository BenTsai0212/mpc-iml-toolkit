"""Event sources: live MIDI input from the MPC and replay of recordings (ADR 0002).

`LiveSource` and `ReplaySource` both iterate over `Event`s, so code downstream (frames,
OSC, models) takes either: test with a replay, run unchanged live. Both are also a
`ClockedSource` (non-blocking `poll` on a clock), which `frames.realtime_frames` uses
to produce frames on time even when no MIDI arrives.

`LiveSource` reads through a `MidiInputBackend`; `RtMidiBackend` wraps
`python-rtmidi`, and tests pass a fake backend. Iterating polls the backend, sleeping
1 ms when no message is pending, and `t` is the time a message is received, in
seconds since the source was opened. By default `open()` raises `PortNotFoundError`
when no port matches (`record`, `demo`, `trial`). With `wait=True` (the engine,
#335) it opens without the MPC and looks at the system's input ports about once a
second (`LOOK_INTERVAL`), each time with a new backend: it opens the first
matching port, and when the open port is no longer listed it closes it, releases the
pads that were down (note-offs stamped then) and waits again. A look leaves out the
ports the process itself made (`leave_out`: the engine's `mpc-iml` port for notes,
for example, whose name contains `MPC`), by their names at that moment. `t` keeps the clock
the source started on, so events before and after a reconnect share one time base;
looking never holds up reading, and `status` (`ok` and the port, or `waiting` and the
text looked for) goes to a listener whenever it changes. Who looks: a thread of the
source's own (`look_interval`), or, with `look_interval=None`, whoever calls `tick()`.
On macOS a process sees a device plugged in later only when it lists the ports on the
thread that first used MIDI in the process (measured on #337), so the engine looks
from the thread that serves control messages, never from a thread of the source.

`ClockInput` reads MIDI clock from a DAW for `mpc_iml.clock` (ADR 0008): by default
on a virtual input port `mpc-iml clock`, with an rtmidi callback on its own thread so
each tick is handled as it arrives. The MPC input keeps ignoring timing messages.
`LiveSource.inject` lets another thread add messages to the live stream, stamped on
the source's clock, so `python -m mpc_iml.record --clock` writes pad and clock
messages in one file with one time base.
"""

import json
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Generator, Iterable, Iterator
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self, runtime_checkable

from mpc_iml.events import Event, MidiEvent
from mpc_iml.midi import decode
from mpc_iml.recording import Header, Recording, event_to_dict, header_to_dict, read_recording

__all__ = [
    "CLOCK_BYTES",
    "CLOCK_PORT_NAME",
    "DEFAULT_PORT_MATCH",
    "LOOK_INTERVAL",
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

LOOK_INTERVAL = 1.0
"""Seconds between two looks at the input ports while waiting or reading (#335)."""

InputStatus = tuple[str, str]
"""A live source's status: `("ok", <port name>)` or `("waiting", <text looked for>)`."""


def _stderr(line: str) -> None:
    print(line, file=sys.stderr)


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
    """Live MIDI input as events; a context manager that opens on `open()` or `with`.

    `wait=False` (default): `open()` opens the first port whose name contains
    `port_match` through `backend` (an `RtMidiBackend` unless given), or raises
    `PortNotFoundError`. `wait=True` (#335): `open()` never raises for a missing port;
    each look makes a new backend with `backends`, so it sees the ports there are at
    that moment, and leaves out the ports `leave_out()` names then. With
    `look_interval` `None` no thread looks: call `tick()` often (it looks once every
    `LOOK_INTERVAL` seconds of `clock`) or `look()`. On macOS only the thread that
    first used MIDI in the process sees a device plugged in later, so the engine
    uses `look_interval=None` and ticks from that thread (#335). Lines go to `log`;
    `listen()` sets a callback for status changes.
    """

    def __init__(
        self,
        port_match: str = DEFAULT_PORT_MATCH,
        backend: MidiInputBackend | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        *,
        wait: bool = False,
        backends: Callable[[], MidiInputBackend] | None = None,
        look_interval: float | None = LOOK_INTERVAL,
        log: Callable[[str], None] = _stderr,
    ) -> None:
        self._port_match = port_match
        self._backend = backend
        self._clock = clock
        self._sleep = sleep
        self._wait = wait
        self._backends: Callable[[], MidiInputBackend] = backends or RtMidiBackend
        self._look_interval = look_interval
        self._log = log
        self._on_status: Callable[[str, str], None] | None = None
        self._own: Callable[[], Iterable[str]] = tuple
        self._start: float | None = None
        self._port_name: str | None = None
        self._lock = threading.Lock()
        """Guards the queue, the pads down and `_start`; taken after `_read_lock`."""
        self._read_lock = threading.Lock()
        """Held while the open backend is read, opened or closed; never while looking."""
        self._look_lock = threading.Lock()
        self._injected: deque[Event] = deque()
        self._down: set[tuple[int, int]] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._look_error: str | None = None
        self._last_look: float | None = None

    @property
    def realtime(self) -> bool:
        return True

    @property
    def port_name(self) -> str | None:
        """The open port's name, or `None` before `open()` or while waiting."""
        return self._port_name

    @property
    def status(self) -> InputStatus:
        """`("ok", <port name>)` while a port is open, else `("waiting", port_match)`."""
        name = self._port_name
        return ("ok", name) if name is not None else ("waiting", self._port_match)

    def listen(self, on_status: Callable[[str, str], None] | None) -> None:
        """Call `on_status(status, text)` whenever `status` changes (on the thread
        that looks; `wait=True` only)."""
        self._on_status = on_status

    def leave_out(self, own: Callable[[], Iterable[str]]) -> None:
        """Never open an input port whose name contains one of the names `own()`
        returns at the time of a look: the ports this process made, which other
        programs (and this source) see as inputs (`wait=True` only; #335)."""
        self._own = own

    def open(self) -> Self:
        """Open the first port whose name contains `port_match`; `t` starts at 0 now.

        With `wait=True`, look once now and then keep looking on a thread."""
        if self._start is not None:
            return self
        if self._wait:
            self._start = self._clock()
            self._stop.clear()
            self._look(first=True)
            if self._look_interval is not None:
                self._thread = threading.Thread(
                    target=self._watch, name="mpc-iml input", daemon=True
                )
                self._thread.start()
            return self
        if self._backend is None:
            self._backend = RtMidiBackend()
        names = self._backend.port_names()
        index = self._find(names)
        if index is None:
            raise PortNotFoundError(
                f"no MIDI input port contains {self._port_match!r}; available: {_listed(names)}"
            )
        self._backend.open(index)
        self._port_name = names[index]
        self._start = self._clock()
        return self

    def _find(self, names: list[str], own: Iterable[str] = ()) -> int | None:
        needle = self._port_match.casefold()
        return next(
            (
                i
                for i, name in enumerate(names)
                if needle in name.casefold() and not _is_own(name, own)
            ),
            None,
        )

    def look(self) -> None:
        """One look at the system's input ports (`wait=True`): open a matching port
        while none is open, or close the open one when it is no longer listed."""
        self._look(first=False)

    def tick(self) -> None:
        """Look when `LOOK_INTERVAL` seconds of `clock` have passed since the last
        look, for a source with `wait=True` and no looking thread of its own; else do
        nothing. A look that raises is logged once and not raised, so the caller (the
        engine's serving loop) goes on."""
        if not self._wait or self._thread is not None or self._start is None:
            return
        last = self._last_look
        if last is not None and self._clock() - last < LOOK_INTERVAL:
            return
        self._safe_look()

    def _safe_look(self) -> None:
        try:
            self.look()
        except Exception as error:
            text = repr(error)
            if text != self._look_error:
                self._log(f"MPC input: cannot look at the MIDI input ports: {text}")
            self._look_error = text
        else:
            self._look_error = None

    def _look(self, first: bool) -> None:
        with self._look_lock:
            if self._start is None:
                return
            self._last_look = self._clock()
            backend = self._backends()
            try:
                names = backend.port_names()
            except BaseException:
                backend.close()
                raise
            open_name = self._port_name
            if open_name is not None:
                backend.close()
                if open_name not in names:
                    self._lose(open_name)
                return
            own = [name for name in self._own() if name]
            index = self._find(names, own)
            if index is None:
                backend.close()
                if first:
                    self._log(
                        f"MPC input: no MIDI input port contains {self._port_match!r};"
                        f" waiting for one (ports now: {_listed(names, own)})"
                    )
                return
            try:
                backend.open(index)
            except BaseException:
                backend.close()
                raise
            with self._read_lock:
                if self._start is None:
                    backend.close()
                    return
                self._backend = backend
                self._port_name = names[index]
        self._log(f"MPC input: reading {names[index]!r}")
        self._changed()

    def _lose(self, name: str) -> None:
        """Close the port that is gone and queue a note-off for every pad down."""
        with self._read_lock:
            if self._start is None:
                return
            backend, self._backend, self._port_name = self._backend, None, None
            if backend is not None:
                backend.close()
            with self._lock:
                held = sorted(self._down)
                self._down.clear()
                if self._start is not None:
                    t = self.now()
                    for channel, note in held:
                        self._injected.append(decode(bytes([0x80 | (channel - 1), note, 0]), t))
        released = f"released {len(held)} pad{'' if len(held) == 1 else 's'}; " if held else ""
        self._log(
            f"MPC input: {name!r} is gone; {released}"
            f"waiting for a port that contains {self._port_match!r}"
        )
        self._changed()

    def _changed(self) -> None:
        on_status = self._on_status
        if on_status is not None:
            on_status(*self.status)

    def _watch(self) -> None:
        interval = self._look_interval
        assert interval is not None
        while not self._stop.wait(interval):
            self._safe_look()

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

        Ignored while the source is not open (with `wait=True`, passed on also while
        waiting for a port). Injected and backend messages are stamped and queued
        under one lock, so `t` never goes backwards.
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
            if self._start is None:
                return None
        with self._read_lock:
            backend = self._backend
            if backend is None:
                return None
            data = backend.poll()
            if data is None:
                return None
            with self._lock:
                if self._start is None:
                    return None
                # Stamped after anything injected meanwhile, so it goes after it.
                event = decode(data, self.now())
                self._track(event)
                self._injected.append(event)
                return self._injected.popleft()

    def _track(self, event: Event) -> None:
        """Keep the pads down, to release them when the port is lost."""
        if not isinstance(event, MidiEvent) or event.note is None:
            return
        key = (event.channel, event.note)
        if event.kind == "note_on" and event.value > 0:
            self._down.add(key)
        elif event.kind in ("note_on", "note_off"):
            self._down.discard(key)

    def sleep(self, seconds: float) -> None:
        self._sleep(seconds)

    def done(self) -> bool:
        """True when the source is not open (after `close()`)."""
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
        """Close the port and stop looking; iteration stops."""
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(5.0)
        with self._read_lock, self._lock:
            if self._start is not None and self._backend is not None:
                self._backend.close()
            self._start = None
            self._injected.clear()
            self._down.clear()
            self._last_look = None
            if self._wait:
                self._backend = None
                self._port_name = None

    def __enter__(self) -> Self:
        return self.open()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


def _is_own(name: str, own: Iterable[str]) -> bool:
    """Whether input port `name` is one this process made: it contains one of the
    names given (on macOS the name itself; ALSA adds a client name and numbers)."""
    folded = name.casefold()
    return any(o.casefold() in folded for o in own)


def _listed(names: list[str], own: Iterable[str] = ()) -> str:
    own = list(own)
    return (
        ", ".join(repr(n) + (" (this program's own)" if _is_own(n, own) else "") for n in names)
        or "none"
    )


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
