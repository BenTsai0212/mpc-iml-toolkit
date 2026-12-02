"""Keep each run of the engine as a take: what it read and what it logged (#314).

`--takes <folder>` on the engine opens a `Take` when the engine starts. It writes
two files in the folder, created when missing, named after the local time the
engine started: `take-<YYYYMMDD-HHMMSS>.jsonl` and `take-<YYYYMMDD-HHMMSS>.log`.
A name already used, by either file, is never overwritten: the next free name
adds `-2`, `-3` and so on.

The `.jsonl` file is a recording (ADR 0002, format unchanged) of every event the
engine read, in the order and with the times the engine used: pad events from its
source and, with `--clock` or `--clock-port`, the clock messages (`CLOCK_BYTES`)
as raw `midi` events, as `python -m mpc_iml.record --clock` writes them. The
`.log` file holds every line written to standard error while the take is open (the
engine's and the preset's log lines), as printed. Nothing the engine does changes.

With a clock input there is a third file, `take-<YYYYMMDD-HHMMSS>.clock.jsonl`
(#316): one JSON line per clock message in the recording, in the same order, with
`t` (its time in the recording, when it arrived) and `stamp` (the running sum, in
seconds, of the times the MIDI library reported for the messages on the clock port
since the first clock message of the run: the sender's own time stamps). It only
sits beside the take; the engine still follows the clock by arrival time.

Takes are the musician's own material: keep them outside the repository.
"""

import json
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import IO, TextIO

from mpc_iml.events import Event, RawMidiEvent
from mpc_iml.recording import Header, event_to_dict, header_to_dict
from mpc_iml.sources import CLOCK_BYTES

PREFIX = "take-"


def _open_new(
    folder: Path, started: datetime, suffixes: tuple[str, ...]
) -> list[tuple[Path, IO[str]]]:
    """Create the files of a take, one per suffix, under the first free name."""
    stem = PREFIX + started.strftime("%Y%m%d-%H%M%S")
    number = 1
    while True:
        name = stem if number == 1 else f"{stem}-{number}"
        number += 1
        paths = [folder / f"{name}{suffix}" for suffix in suffixes]
        if any(path.exists() for path in paths):
            continue
        opened: list[tuple[Path, IO[str]]] = []
        try:
            for path in paths:
                opened.append((path, path.open("x", encoding="utf-8")))
        except FileExistsError:
            for path, file in opened:
                file.close()
                path.unlink()
            continue
        return opened


class Take:
    """The files of one take, open until `close()`; every method may be called from
    any thread. `clock` adds the third file of clock stamps (`clock_path`, else
    `None`)."""

    def __init__(
        self, folder: Path | str, started: datetime | None = None, clock: bool = False
    ) -> None:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        suffixes = (".jsonl", ".log", ".clock.jsonl") if clock else (".jsonl", ".log")
        files = _open_new(folder, started or datetime.now(), suffixes)
        (self.events_path, self._events), (self.log_path, self._log) = files[:2]
        self.clock_path: Path | None = files[2][0] if clock else None
        self._stamps: IO[str] | None = files[2][1] if clock else None
        self._lock = threading.Lock()
        self._closed = False
        self.event_count = 0
        self.line_count = 0
        self.stamp_count = 0
        self._stamp: float | None = None
        self._events.write(json.dumps(header_to_dict(Header())) + "\n")
        self._events.flush()

    def event(self, event: Event) -> None:
        """Write one event the engine read from its source."""
        self._write_event(event)

    def clock(self, data: bytes, t: float, delta: float = 0.0) -> None:
        """Write one message from the clock input, at the time the engine used;
        anything but a clock message is left out, as `record --clock` does. `delta`
        is the time the MIDI library reported for the message (seconds since the
        previous message on the port); it goes to the clock stamps file."""
        is_clock = bool(data[:1]) and data[0] in CLOCK_BYTES
        line = json.dumps(event_to_dict(RawMidiEvent(t, data))) + "\n" if is_clock else ""
        with self._lock:
            if self._stamp is not None:
                self._stamp += delta
            elif is_clock:
                self._stamp = 0.0
            if self._closed or not is_clock:
                return
            self._events.write(line)
            self.event_count += 1
            if self._stamps is not None:
                self._stamps.write(json.dumps({"t": t, "stamp": self._stamp}) + "\n")
                self.stamp_count += 1

    def _write_event(self, event: Event) -> None:
        line = json.dumps(event_to_dict(event)) + "\n"
        with self._lock:
            if self._closed:
                return
            self._events.write(line)
            self.event_count += 1

    def write_log(self, text: str) -> None:
        """Write text printed to standard error; lines are counted by line ends."""
        with self._lock:
            if self._closed:
                return
            self._log.write(text)
            self.line_count += text.count("\n")
            if "\n" in text:
                self._log.flush()

    def close(self) -> None:
        """Close the files with everything written so far (idempotent)."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._events.close()
            self._log.close()
            if self._stamps is not None:
                self._stamps.close()

    @contextmanager
    def capturing(self) -> Iterator[None]:
        """Copy everything written to standard error into the log until the end."""
        original = sys.stderr
        sys.stderr = _Tee(original, self)
        try:
            yield
        finally:
            sys.stderr = original


class _Tee:
    """Standard error that also writes to a take's log."""

    def __init__(self, stream: TextIO, take: Take) -> None:
        self._stream = stream
        self._take = take

    def write(self, text: str) -> int:
        written = self._stream.write(text)
        self._take.write_log(text)
        return written

    def flush(self) -> None:
        self._stream.flush()

    def __getattr__(self, name: str) -> object:
        return getattr(self._stream, name)
