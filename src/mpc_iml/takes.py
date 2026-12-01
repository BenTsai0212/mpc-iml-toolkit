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


def _open_new(folder: Path, started: datetime) -> tuple[Path, IO[str], Path, IO[str]]:
    """Create the two files of a take under the first free name."""
    stem = PREFIX + started.strftime("%Y%m%d-%H%M%S")
    number = 1
    while True:
        name = stem if number == 1 else f"{stem}-{number}"
        number += 1
        events_path, log_path = folder / f"{name}.jsonl", folder / f"{name}.log"
        if events_path.exists() or log_path.exists():
            continue
        try:
            events = events_path.open("x", encoding="utf-8")
        except FileExistsError:
            continue
        try:
            log = log_path.open("x", encoding="utf-8")
        except FileExistsError:
            events.close()
            events_path.unlink()
            continue
        return events_path, events, log_path, log


class Take:
    """The two files of one take, open until `close()`; every method may be called
    from any thread."""

    def __init__(self, folder: Path | str, started: datetime | None = None) -> None:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.events_path, self._events, self.log_path, self._log = _open_new(
            folder, started or datetime.now()
        )
        self._lock = threading.Lock()
        self._closed = False
        self.event_count = 0
        self.line_count = 0
        self._events.write(json.dumps(header_to_dict(Header())) + "\n")
        self._events.flush()

    def event(self, event: Event) -> None:
        """Write one event the engine read from its source."""
        self._write_event(event)

    def clock(self, data: bytes, t: float) -> None:
        """Write one message from the clock input, at the time the engine used;
        anything but a clock message is left out, as `record --clock` does."""
        if data[:1] and data[0] in CLOCK_BYTES:
            self._write_event(RawMidiEvent(t, data))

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
        """Close both files with everything written so far (idempotent)."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._events.close()
            self._log.close()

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
