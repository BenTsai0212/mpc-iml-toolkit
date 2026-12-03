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

Since #340 a page may also ask the screen to send one of four controls of `play-set`
(`view.CONTROLS`) with `POST /control`. The request is refused, and nothing is sent,
unless its `Host` is the screen's own address, its `Origin` (when it has one) is the
screen's own, and it carries the token the screen made at random when it started and
wrote into the page it served (`X-Screen-Token`); then `view.control` checks the name
and the arguments against the replies kept. The engine decides, as for any front end,
whether the control is allowed: an `/mpciml/error` for the control last sent is shown
on the page it came from until the next control is sent or `error_seconds` pass.
"""

import hmac
import json
import secrets
import socket
import threading
import time
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any

from pythonosc.osc_message_builder import OscMessageBuilder
from pythonosc.osc_packet import OscPacket, ParseError

from mpc_iml.screen.view import PRESET, History, control, remember, view

__all__ = [
    "CONTROL_PORT",
    "HOST",
    "HTTP_PORT",
    "PROTOCOL_MAJOR",
    "REPLY_PORT",
    "TOKEN_HEADER",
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
_ERROR = "/mpciml/error"
_PAGES = ("pads", "live")
TOKEN_HEADER = "X-Screen-Token"
_TOKEN_MARK = b"__SCREEN_TOKEN__"
_MOST_BYTES = 4096


class PortTaken(OSError):
    """A port the screen listens on is in use."""


def page() -> bytes:
    """The page served at `/`, before the screen writes its token into it."""
    return resources.files("mpc_iml.screen").joinpath("page.html").read_bytes()


def _message(address: str, *args: int | str) -> bytes:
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
        error_seconds: float = 5.0,
    ) -> None:
        self.control_port = control_port
        self.reply_port = reply_port
        self._http_port = http_port
        self._tick = tick
        self._timeout = timeout
        self._state_every = state_every
        self._error_seconds = error_seconds
        self.token = secrets.token_urlsafe(32)
        """Made at random at start, written into the page served, asked of every control."""
        self._sent: tuple[str, str] | None = None
        """The address of the control last sent and the page it came from."""
        self._error: tuple[str, str, float] | None = None
        """The page, the engine's words and the time of the error for that control."""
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

    @property
    def address(self) -> str:
        """The screen's own `host:port`, which a control request must name as `Host`."""
        port = self._http.server_address[1] if self._http is not None else self._http_port
        return f"{HOST}:{port}"

    def control(self, page: str, name: str, args: Sequence[Any]) -> str:
        """Send the control `name` with `args`, asked from `page` (`pads` or `live`),
        once `view.control` finds it allowed; raises `ValueError` and sends nothing
        otherwise. Returns the address sent."""
        if page not in _PAGES:
            raise ValueError(f"expected a page ({', '.join(_PAGES)}), got {page!r}")
        with self._lock:
            address, values = control(self._replies, name, args)
            self._sent = (address, page)
            self._error = None
            self._publish()
        self._send(address, *values)
        return address

    def _send(self, address: str, *args: int | str) -> None:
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
                if self._error is not None and now - self._error[2] >= self._error_seconds:
                    self._error = None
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
            sent = self._sent
            if address == _ERROR and sent is not None and len(args) >= 3 and args[1] == sent[0]:
                self._error = (sent[1], str(args[2]), self._heard)
            if address == _END:
                self._history = remember(self._history, self._replies)
            if address == _END or not address.startswith(_SUBTREE):
                self._publish()

    def _publish(self) -> None:
        """Make the view; a new version when it changed. Call with the lock held."""
        errors = {self._error[0]: self._error[1]} if self._error is not None else {}
        found = view(self._replies, self._history, self._alive, errors)
        data = json.dumps(found, sort_keys=True)
        if data != self._data:
            self._data = data
            self._version += 1
            self._lock.notify_all()


def _handler(screen: Screen) -> Callable[..., BaseHTTPRequestHandler]:
    body = page().replace(_TOKEN_MARK, screen.token.encode())

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def _answer(self, status: int, found: dict[str, Any]) -> None:
            data = json.dumps(found).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _own(self) -> bool:
            """The request comes from the page the screen served (module docstring)."""
            if self.headers.get("Host") != screen.address:
                return False
            origin = self.headers.get("Origin")
            if origin is not None and origin != f"http://{screen.address}":
                return False
            token = self.headers.get(TOKEN_HEADER) or ""
            return hmac.compare_digest(token.encode(), screen.token.encode())

        def do_POST(self) -> None:
            if self.path != "/control":
                self._answer(404, {"error": "not found"})
                return
            if not self._own():
                self._answer(403, {"error": "refused: not the screen's own page"})
                return
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                length = -1
            if not 0 < length <= _MOST_BYTES:
                self._answer(400, {"error": "expected a JSON body"})
                return
            try:
                asked = json.loads(self.rfile.read(length))
                if not isinstance(asked, dict) or not isinstance(asked.get("args", []), list):
                    raise ValueError("expected {page, control, args}")
                sent = screen.control(
                    str(asked.get("page")), str(asked.get("control")), asked.get("args", [])
                )
            except ValueError as error:
                self._answer(400, {"error": str(error)})
                return
            self._answer(200, {"sent": sent})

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
            elif self.path == "/control":
                self._answer(405, {"error": "send a control with POST"})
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
