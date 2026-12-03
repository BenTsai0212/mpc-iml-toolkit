"""The screen: a front end of the engine that serves one page (#330, ADR 0017).

`Screen` listens for the engine's replies on the reply port (UDP, `127.0.0.1`) and
sends only `hello` (with its reply port), `ping` and `state/get` (ADR 0004). It keeps
the newest arguments of every reply. Until the engine answers it sends `hello` again
every `tick` seconds; once it answers, `ping`, and `state/get` every `state_every`
seconds while the clock does not run (while it runs the engine reports every bar). When
nothing has come back for `timeout` seconds the engine does not answer, and the screen
sends `hello` again until it does.

The page is served at `/` and the view (`view.view`) at `/events` as Server-Sent
Events: the whole view when a page connects, then again whenever it changes. A
snapshot of `play-set` ends with `hears`, so its replies make a new view only then
(`view.remember` keeps the history at that moment); any other reply makes one at once.
"""

import json
import socket
import threading
import time
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any

from pythonosc.osc_message_builder import OscMessageBuilder
from pythonosc.osc_packet import OscPacket, ParseError

from mpc_iml.screen.view import PRESET, History, remember, view

__all__ = [
    "CONTROL_PORT",
    "HOST",
    "HTTP_PORT",
    "PROTOCOL_MAJOR",
    "REPLY_PORT",
    "PortTaken",
    "Screen",
    "page",
]

HOST = "127.0.0.1"
CONTROL_PORT = 6450
REPLY_PORT = 6451
HTTP_PORT = 6452
PROTOCOL_MAJOR = 1

_END = f"/mpciml/preset/{PRESET}/hears"
_SUBTREE = "/mpciml/preset/"


class PortTaken(OSError):
    """A port the screen listens on is in use."""


def page() -> bytes:
    """The page served at `/`."""
    return resources.files("mpc_iml.screen").joinpath("page.html").read_bytes()


def _message(address: str, *args: int) -> bytes:
    builder = OscMessageBuilder(address)
    for a in args:
        builder.add_arg(a)
    return builder.build().dgram


class Screen:
    """The screen (module docstring). `start` opens the ports, `close` closes them."""

    def __init__(
        self,
        http_port: int = HTTP_PORT,
        control_port: int = CONTROL_PORT,
        reply_port: int = REPLY_PORT,
        tick: float = 0.5,
        timeout: float = 2.0,
        state_every: float = 5.0,
    ) -> None:
        self.control_port = control_port
        self.reply_port = reply_port
        self._http_port = http_port
        self._tick = tick
        self._timeout = timeout
        self._state_every = state_every
        self._lock = threading.Condition()
        self._replies: dict[str, list[Any]] = {}
        self._history = History()
        self._alive = False
        self._heard = 0.0
        self._asked = 0.0
        self._version = 0
        self._data = ""
        self._closed = threading.Event()
        self._udp: socket.socket | None = None
        self._http: ThreadingHTTPServer | None = None
        self._threads: list[threading.Thread] = []

    @property
    def url(self) -> str:
        port = self._http.server_address[1] if self._http is not None else self._http_port
        return f"http://{HOST}:{port}/"

    def start(self) -> None:
        """Open the reply port and the HTTP port and start; `PortTaken` when either is
        in use."""
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            udp.bind((HOST, self.reply_port))
        except OSError as error:
            udp.close()
            raise PortTaken(
                f"screen: reply port {self.reply_port} is taken: another front end is open"
                " (one front end at a time)"
            ) from error
        udp.settimeout(0.1)
        self.reply_port = udp.getsockname()[1]
        try:
            http = ThreadingHTTPServer((HOST, self._http_port), _handler(self))
        except OSError as error:
            udp.close()
            raise PortTaken(f"screen: HTTP port {self._http_port} is taken") from error
        http.daemon_threads = True
        self._udp, self._http = udp, http
        with self._lock:
            self._publish()
        for target in (self._receive, self._ask, http.serve_forever):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self._threads.append(thread)

    def close(self) -> None:
        self._closed.set()
        with self._lock:
            self._lock.notify_all()
        if self._http is not None:
            self._http.shutdown()
            self._http.server_close()
        for thread in self._threads:
            thread.join(timeout=2)
        if self._udp is not None:
            self._udp.close()

    def current(self) -> tuple[int, str]:
        """The version of the view and the view as JSON."""
        with self._lock:
            return self._version, self._data

    def wait(self, version: int, seconds: float) -> tuple[int, str | None]:
        """The view once it is newer than `version`; `None` after `seconds` or on close."""
        with self._lock:
            self._lock.wait_for(lambda: self._version != version or self._closed.is_set(), seconds)
            if self._version == version:
                return version, None
            return self._version, self._data

    @property
    def closed(self) -> bool:
        return self._closed.is_set()

    def _send(self, address: str, *args: int) -> None:
        if self._udp is None:
            return
        try:
            self._udp.sendto(_message(address, *args), (HOST, self.control_port))
        except OSError:
            pass  # nothing listens yet; the engine is asked again

    def _ask(self) -> None:
        while not self._closed.wait(self._tick):
            now = time.monotonic()
            with self._lock:
                if self._alive and now - self._heard > self._timeout:
                    self._alive = False
                    self._publish()
                alive = self._alive
                stopped = self._replies.get(f"{_SUBTREE}{PRESET}/bar", ["-"])[0] == "-"
                ask = alive and stopped and now - self._asked >= self._state_every
                if ask:
                    self._asked = now
            if not alive:
                self._send("/mpciml/hello", PROTOCOL_MAJOR, self.reply_port)
            elif ask:
                self._send("/mpciml/state/get")
            else:
                self._send("/mpciml/ping")

    def _receive(self) -> None:
        assert self._udp is not None
        while not self._closed.is_set():
            try:
                data = self._udp.recv(65536)
            except TimeoutError:
                continue
            except OSError:
                return
            try:
                packet = OscPacket(data)
            except ParseError:
                continue
            for timed in packet.messages:
                self.reply(timed.message.address, list(timed.message.params))

    def reply(self, address: str, args: Sequence[Any]) -> None:
        """One reply from the engine (`_receive`)."""
        with self._lock:
            self._heard = time.monotonic()
            if address == "/mpciml/version":
                if not self._alive:
                    self._asked = self._heard
                self._alive = True
            if address == "/mpciml/preset" and self._replies.get(address) != list(args):
                self._replies = {
                    k: v for k, v in self._replies.items() if not k.startswith(_SUBTREE)
                }
            self._replies[address] = list(args)
            if address == _END:
                self._history = remember(self._history, self._replies)
            if address == _END or not address.startswith(_SUBTREE):
                self._publish()

    def _publish(self) -> None:
        """Make the view; a new version when it changed. Call with the lock held."""
        data = json.dumps(view(self._replies, self._history, self._alive), sort_keys=True)
        if data != self._data:
            self._data = data
            self._version += 1
            self._lock.notify_all()


def _handler(screen: Screen) -> Callable[..., BaseHTTPRequestHandler]:
    body = page()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            if self.path == "/":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/events":
                self._events()
            else:
                self.send_error(404)

        def _events(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            version, data = screen.current()
            try:
                self._write(f"retry: 1000\ndata: {data}\n\n")
                while not screen.closed:
                    version, found = screen.wait(version, 15.0)
                    self._write(f"data: {found}\n\n" if found is not None else ": still here\n\n")
            except OSError:
                return

        def _write(self, text: str) -> None:
            self.wfile.write(text.encode())
            self.wfile.flush()

    return Handler
