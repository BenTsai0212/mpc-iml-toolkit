"""The screen of `play-set` (#330) against a small UDP stand-in for the engine, and its
page."""

import http.client
import json
import re
import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from pythonosc.osc_message_builder import OscMessageBuilder
from pythonosc.osc_packet import OscPacket

from mpc_iml.screen.__main__ import main
from mpc_iml.screen.server import HOST, TOKEN_HEADER, PortTaken, Screen, page

P = "/mpciml/preset/play-set/"
EMPTY = ["K ................", "S ................", "H ................"]


def snapshot(bar: int | str = 5, now: list[str] = EMPTY) -> list[tuple[str, list[Any]]]:
    """A full state of an engine with `play-set` loaded, a set chosen, in `bar`."""
    play: list[tuple[str, list[Any]]] = [
        ("sets", ["test"]),
        ("set", ["test"]),
        ("clock", ["ok"]),
        ("at", ["home", "verse"]),
        ("next", ["home", "verse", "-"]),
        ("meter", [2, 0]),
        ("meter-bars", [8]),
        ("set-title", ["Test set"]),
        ("levels", ["verse", "chorus"]),
        ("break", ["breakdown"]),
        ("variants", ["home", "Home", "-", "slow", "Slow", "half-time"]),
        ("bar", [bar]),
        ("now", now),
        ("home-bar", ["-"]),
        ("away", ["-"]),
        ("hits", ["-"]),
        ("hears", ["listening", 1]),
    ]
    return [
        ("/mpciml/state", ["idle"]),
        ("/mpciml/preset", ["play-set", "0.1.0"]),
        ("/mpciml/clock", ["running", 120.0, 1, 1]),
        *[(P + name, args) for name, args in play],
    ]


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind((HOST, 0))
        port: int = s.getsockname()[1]
        return port


class Engine:
    """Answers `hello`, `ping` and `state/get` as the engine does, while `answering`."""

    def __init__(self, port: int = 0) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((HOST, port))
        self.sock.settimeout(0.05)
        self.port: int = self.sock.getsockname()[1]
        self.received: list[tuple[str, list[Any]]] = []
        self.answering = True
        self.reply_port: int | None = None
        self.state = snapshot()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                data = self.sock.recv(65536)
            except TimeoutError:
                continue
            except OSError:
                return
            for timed in OscPacket(data).messages:
                address, args = timed.message.address, list(timed.message.params)
                self.received.append((address, args))
                if not self.answering:
                    continue
                if address == "/mpciml/hello":
                    self.reply_port = args[1]
                    self.send("/mpciml/version", [1, 5, "0.1.0"])
                    self.send_state()
                elif address == "/mpciml/ping":
                    self.send("/mpciml/pong", [])
                elif address == "/mpciml/state/get":
                    self.send_state()

    def send(self, address: str, args: list[Any]) -> None:
        if self.reply_port is None:
            return
        builder = OscMessageBuilder(address)
        for a in args:
            builder.add_arg(a)
        self.sock.sendto(builder.build().dgram, (HOST, self.reply_port))

    def send_state(self, state: list[tuple[str, list[Any]]] | None = None) -> None:
        for address, args in state or self.state:
            self.send(address, args)

    def close(self) -> None:
        self._stop.set()
        self._thread.join()
        self.sock.close()

    def addresses(self) -> list[str]:
        return [a for a, _ in list(self.received)]


class Page:
    """A page connected to `/events`."""

    def __init__(self, screen: Screen) -> None:
        port = int(screen.url.rsplit(":", 1)[1].strip("/"))
        self.sock = socket.create_connection((HOST, port), timeout=5)
        self.sock.sendall(b"GET /events HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        self.file = self.sock.makefile("rb")
        head = []
        while (line := self.file.readline().decode().strip()) != "":
            head.append(line)
        assert head[0].split()[1] == "200"
        assert "Content-Type: text/event-stream" in head

    def event(self, seconds: float = 3.0) -> dict[str, Any] | None:
        """The next view, `None` when none comes within `seconds`."""
        self.sock.settimeout(seconds)
        data: list[str] = []
        try:
            while True:
                line = self.file.readline().decode().rstrip("\n")
                if line.startswith("data: "):
                    data.append(line[6:])
                elif line == "" and data:
                    found: dict[str, Any] = json.loads("\n".join(data))
                    return found
        except TimeoutError:
            return None

    def until(self, mode: str) -> dict[str, Any]:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            found = self.event()
            if found is not None and found["mode"] == mode:
                return found
        raise AssertionError(f"no view with mode {mode}")

    def close(self) -> None:
        self.file.close()
        self.sock.close()


@pytest.fixture
def engine() -> Iterator[Engine]:
    found = Engine()
    yield found
    found.close()


def make_screen(engine_port: int, error_seconds: float = 5.0) -> Screen:
    return Screen(
        0,
        engine_port,
        free_port(),
        tick=0.05,
        timeout=0.4,
        state_every=0.2,
        error_seconds=error_seconds,
    )


@pytest.fixture
def screen(engine: Engine) -> Iterator[Screen]:
    found = make_screen(engine.port)
    found.start()
    yield found
    found.close()


def wait(condition: Any, seconds: float = 3.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def test_hello_with_the_reply_port_then_only_ping_and_state_get(
    engine: Engine, screen: Screen
) -> None:
    wait(lambda: "/mpciml/ping" in engine.addresses())
    hello = next(args for a, args in engine.received if a == "/mpciml/hello")
    assert hello == [1, screen.reply_port]
    engine.state = snapshot(bar="-")
    engine.send_state()
    wait(lambda: "/mpciml/state/get" in engine.addresses())
    assert set(engine.addresses()) == {"/mpciml/hello", "/mpciml/ping", "/mpciml/state/get"}
    assert not any(a.startswith("/mpciml/preset/") for a in engine.addresses())


def test_a_page_gets_the_whole_view_then_only_changes(engine: Engine, screen: Screen) -> None:
    wait(lambda: "/mpciml/ping" in engine.addresses())
    page = Page(screen)
    first = page.until("playing")
    assert first["set"] == "Test set"
    assert first["bar"] == 5
    assert first["map"]["rows"][1]["cells"][0]["state"] == "at"
    engine.send_state(snapshot(now=["K x...............", *EMPTY[1:]]))
    changed = page.event()
    assert changed is not None
    assert changed["drums"]["rows"][0]["steps"][0]["hit"] is True
    engine.send_state(snapshot(now=["K x...............", *EMPTY[1:]]))
    assert page.event(0.5) is None
    second = Page(screen)
    assert second.event() == changed
    page.close()
    second.close()


def test_the_engine_going_silent_and_coming_back(engine: Engine, screen: Screen) -> None:
    page = Page(screen)
    page.until("playing")
    engine.answering = False
    silent = page.until("offline")
    assert silent["notice"]["title"] == "Engine not answering"
    hellos = engine.addresses().count("/mpciml/hello")
    engine.answering = True
    back = page.until("playing")
    assert back["set"] == "Test set"
    assert engine.addresses().count("/mpciml/hello") > hellos
    page.close()


def test_the_engine_starting_after_the_screen() -> None:
    port = free_port()
    screen = make_screen(port)
    screen.start()
    try:
        page = Page(screen)
        assert page.until("offline")["notice"] is not None
        engine = Engine(port)
        try:
            assert page.until("playing")["bar"] == 5
            assert engine.received[0][0] == "/mpciml/hello"
        finally:
            engine.close()
            page.close()
    finally:
        screen.close()


def test_the_reply_port_being_taken(capsys: pytest.CaptureFixture[str]) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as taken:
        taken.bind((HOST, 0))
        port = taken.getsockname()[1]
        with pytest.raises(PortTaken):
            Screen(0, free_port(), port).start()
        stop = threading.Event()
        stop.set()
        assert main(["--port", "0", "--reply-port", str(port), "--no-browser"], stop) == 2
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1
    assert str(port) in err[0] and "another front end" in err[0]


def test_the_command_prints_the_address_and_stops(capsys: pytest.CaptureFixture[str]) -> None:
    stop = threading.Event()
    stop.set()
    args = ["--port", "0", "--reply-port", str(free_port()), "--engine-port", str(free_port())]
    assert main([*args, "--no-browser"], stop) == 0
    assert re.fullmatch(r"screen: http://127\.0\.0\.1:\d+/ .*\n", capsys.readouterr().out)


# The page


def test_the_page_is_served_at_the_root(screen: Screen) -> None:
    port = int(screen.url.rsplit(":", 1)[1].strip("/"))
    conn = http.client.HTTPConnection(HOST, port, timeout=5)
    conn.request("GET", "/")
    response = conn.getresponse()
    assert response.status == 200
    assert response.getheader("Content-Type") == "text/html; charset=utf-8"
    served = response.read()
    assert served == page().replace(b"__SCREEN_TOKEN__", screen.token.encode())
    assert screen.token.encode() in served and len(screen.token) >= 32
    conn.request("GET", "/other")
    assert conn.getresponse().status == 404
    conn.close()


def test_the_page_loads_nothing_from_another_host(screen: Screen) -> None:
    conn = http.client.HTTPConnection(HOST, port_of(screen), timeout=5)
    conn.request("GET", "/")
    text = conn.getresponse().read().decode()
    conn.close()
    assert f'<meta name="screen-token" content="{screen.token}">' in text
    assert '<div class="device">' in text
    assert 'new EventSource("/events")' in text
    assert not re.search(r"https?:|//[\w.-]+\.\w|@import|<link|src=", text, re.IGNORECASE)
    assert not re.search(r"url\(", text)


def test_the_page_has_the_three_tabs_and_pages() -> None:
    text = page().decode()
    for name, key in (("play", "1"), ("pads", "2"), ("live", "3")):
        assert f'data-page="{name}"' in text
        assert f'id="page-{name}"' in text
        assert f"({key})" in text
    assert 'id="mpc"' in text and 'id="conn"' in text and 'id="livemap"' in text


def test_the_page_has_the_two_switches_off() -> None:
    text = page().decode()
    assert '<input type="checkbox" id="editroles">Edit roles' in text
    assert '<input type="checkbox" id="setupon">Set up' in text
    assert "checked>" not in text
    assert '"X-Screen-Token": TOKEN' in text


# Controls from the page (#340)


def port_of(screen: Screen) -> int:
    return int(screen.url.rsplit(":", 1)[1].strip("/"))


def ask(
    screen: Screen,
    body: Any,
    headers: dict[str, str] | None = None,
    method: str = "POST",
    path: str = "/control",
) -> tuple[int, dict[str, Any]]:
    """A request to the screen as its page makes it, with `headers` in place of the
    page's own (a value `None` leaves the header out)."""
    own = {
        "Host": screen.address,
        "Origin": f"http://{screen.address}",
        TOKEN_HEADER: screen.token,
        "Content-Type": "application/json",
    }
    sent = {k: v for k, v in {**own, **(headers or {})}.items() if v is not None}
    conn = http.client.HTTPConnection(HOST, port_of(screen), timeout=5)
    data = json.dumps(body).encode() if body is not None else None
    conn.request(method, path, data, headers=sent)
    response = conn.getresponse()
    found = json.loads(response.read() or b"{}")
    conn.close()
    return response.status, found


def ready(engine: Engine, screen: Screen) -> None:
    """The screen holds the engine's state."""
    page = Page(screen)
    page.until("playing")
    page.close()


def controls(engine: Engine) -> list[tuple[str, list[Any]]]:
    return [(a, args) for a, args in list(engine.received) if a.startswith(P)]


@pytest.mark.parametrize(
    ("page", "name", "args"),
    [
        ("live", "set", ["test"]),
        ("pads", "role", [3, "snare"]),
        ("live", "learn-start", ["slow", "chorus"]),
        ("live", "learn-start", ["home", "breakdown"]),
        ("live", "resend", []),
    ],
)
def test_each_control_arrives_with_its_address_and_arguments(
    engine: Engine, screen: Screen, page: str, name: str, args: list[Any]
) -> None:
    ready(engine, screen)
    status, found = ask(screen, {"page": page, "control": name, "args": args})
    assert (status, found) == (200, {"sent": P + name})
    wait(lambda: controls(engine) != [])
    assert controls(engine) == [(P + name, args)]
    if name == "role":
        assert type(controls(engine)[0][1][0]) is int


REFUSED: list[tuple[str, Any, dict[str, Any], str, int]] = [
    ("no token", {"control": "resend"}, {TOKEN_HEADER: None}, "POST", 403),
    ("a wrong token", {"control": "resend"}, {TOKEN_HEADER: "x" * 43}, "POST", 403),
    ("another Host", {"control": "resend"}, {"Host": "evil.test:6452"}, "POST", 403),
    ("localhost", {"control": "resend"}, {"Host": "localhost"}, "POST", 403),
    ("another Origin", {"control": "resend"}, {"Origin": "http://evil.test"}, "POST", 403),
    ("a null Origin", {"control": "resend"}, {"Origin": "null"}, "POST", 403),
    ("a GET", None, {}, "GET", 405),
    ("an unknown control", {"control": "down", "args": ["fill"]}, {}, "POST", 400),
    ("a settings control", {"control": "shift-ms", "args": [10]}, {}, "POST", 400),
    ("pad 15", {"control": "role", "args": [15, "snare"]}, {}, "POST", 400),
    ("pad 16", {"control": "role", "args": [16, "kick"]}, {}, "POST", 400),
    ("a pad as text", {"control": "role", "args": ["3", "kick"]}, {}, "POST", 400),
    ("a role not there", {"control": "role", "args": [3, "bass"]}, {}, "POST", 400),
    ("a set not there", {"control": "set", "args": ["other"]}, {}, "POST", 400),
    ("a variant not there", {"control": "learn-start", "args": ["x", "verse"]}, {}, "POST", 400),
    ("a level not there", {"control": "learn-start", "args": ["home", "x"]}, {}, "POST", 400),
    ("too few arguments", {"control": "role", "args": [3]}, {}, "POST", 400),
    ("too many arguments", {"control": "resend", "args": [1]}, {}, "POST", 400),
    ("no set name", {"control": "set", "args": []}, {}, "POST", 400),
    ("another page", {"page": "play", "control": "resend"}, {}, "POST", 400),
    ("not an object", ["resend"], {}, "POST", 400),
    ("arguments not a list", {"control": "resend", "args": "x"}, {}, "POST", 400),
]


@pytest.mark.parametrize(
    ("body", "headers", "method", "status"),
    [r[1:] for r in REFUSED],
    ids=[r[0] for r in REFUSED],
)
def test_a_refused_request_sends_nothing(
    engine: Engine,
    screen: Screen,
    body: Any,
    headers: dict[str, Any],
    method: str,
    status: int,
) -> None:
    ready(engine, screen)
    if isinstance(body, dict):
        body = {"page": "live", "args": [], **body}
    found_status, found = ask(screen, body, headers, method)
    assert found_status == status
    assert found["error"]
    time.sleep(0.2)
    assert controls(engine) == []


def test_bad_json_and_another_path_send_nothing(engine: Engine, screen: Screen) -> None:
    ready(engine, screen)
    conn = http.client.HTTPConnection(HOST, port_of(screen), timeout=5)
    own = {"Host": screen.address, TOKEN_HEADER: screen.token}
    conn.request("POST", "/control", b"{not json", headers=own)
    assert conn.getresponse().status == 400
    conn.close()
    assert ask(screen, {"page": "live", "control": "resend"}, path="/other")[0] == 404
    time.sleep(0.2)
    assert controls(engine) == []


def test_an_error_of_the_engine_is_shown_then_gone(engine: Engine) -> None:
    screen = make_screen(engine.port, error_seconds=0.5)
    screen.start()
    try:
        page = Page(screen)
        page.until("playing")
        ask(screen, {"page": "pads", "control": "role", "args": [3, "snare"]})
        words = "role: the clock is running; stop the clock in the DAW first"
        engine.send("/mpciml/error", ["bad_arguments", P + "set", "set: not this one"])
        engine.send("/mpciml/error", ["bad_arguments", P + "role", words])
        shown = until(page, lambda v: v["pads"]["error"] is not None)
        assert shown["pads"]["error"] == words
        assert shown["live"]["error"] is None
        gone = until(page, lambda v: v["pads"]["error"] is None)
        assert gone["live"]["error"] is None
        ask(screen, {"page": "live", "control": "resend"})
        engine.send("/mpciml/error", ["bad_arguments", P + "resend", "resend: no"])
        assert until(page, lambda v: v["live"]["error"] is not None)["live"]["error"] == (
            "resend: no"
        )
        ask(screen, {"page": "live", "control": "set", "args": ["test"]})
        assert until(page, lambda v: v["live"]["error"] is None)["pads"]["error"] is None
        page.close()
    finally:
        screen.close()


def until(page: Page, condition: Any) -> dict[str, Any]:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        found = page.event()
        if found is not None and condition(found):
            return found
    raise AssertionError("no such view")
