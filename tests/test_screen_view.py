"""The view of the screen of `play-set` (#330): what the page shows, made from the
engine's replies and the history the screen keeps."""

from pathlib import Path
from typing import Any

import pytest
from test_playset import BAR, HALF, HOME, Rig, write_set

from mpc_iml.grooves.feel import MOVES, VARIED_STEPS
from mpc_iml.screen.view import (
    CONTROLS,
    HEARS,
    METER_BARS,
    MOVE_WORDS,
    TAKE_BARS,
    History,
    control,
    last_bar,
    remember,
    view,
)

P = "/mpciml/preset/play-set/"
EMPTY = ["K ................", "S ................", "H ................"]
HOME_ROWS = ["K x.......x.......", "S ....x.......x...", "H x.x.x.x.x.x.x.x."]


def replies(**play: list[Any]) -> dict[str, list[Any]]:
    """The replies of an engine with `play-set` loaded, a set chosen and the clock
    running in bar 5; a name with `_` is the reply with `-` (`home_bar`)."""
    found: dict[str, list[Any]] = {
        "set": ["test"],
        "sets": ["test"],
        "clock": ["ok"],
        "set-title": ["Test set"],
        "levels": ["verse", "chorus"],
        "break": ["-"],
        "variants": ["home", "Home", "-", "slow", "Slow", "half-time"],
        "at": ["home", "verse"],
        "next": ["home", "verse", "-"],
        "meter": [3, 0],
        "meter-bars": [8],
        "down": ["fill"],
        "sparse-hits": [2],
        "read": HOME_ROWS,
        "bar": [5],
        "now": EMPTY,
        "home-bar": HOME_ROWS,
        "away": [0],
        "hits": [12],
        "hears": ["home", 2],
    }
    found.update({k.replace("_", "-"): v for k, v in play.items()})
    return {
        "/mpciml/preset": ["play-set", "0.1.0"],
        "/mpciml/clock": ["running", 120.0, 6, 1],
        **{P + k: v for k, v in found.items()},
    }


def shown(**play: list[Any]) -> dict[str, Any]:
    return view(replies(**play), History(), True)


# The band hears


@pytest.mark.parametrize(("hears", "say"), [(list(k), v[0]) for k, v in HEARS.items()])
def test_each_line_of_the_band_hears(hears: list[Any], say: str) -> None:
    found = shown(hears=hears)["hears"]
    assert found["say"] == say
    assert found["sub"]
    assert found["sure"] == hears[1]


@pytest.mark.parametrize(
    ("hears", "say", "sub"),
    [
        (["home", 2], "On your groove", "the band stays with you"),
        (["home", 1], "Coming back?", "that bar was your groove again · one more bar"),
        (["varied", 2], "Playing around", "same backbeat, away from your groove"),
        (["varied", 1], "Starting to play?", "one bar away from your groove · one more bar"),
        (["half-time", 2], "Half-time", "the snare sits on beat 3"),
        (["half-time", 1], "Half-time?", "snare moved to beat 3 · one more bar"),
        (["four-on-the-floor", 2], "Four on the floor", "a kick on every beat"),
        (["four-on-the-floor", 1], "Four on the floor?", "kick on every beat · one more bar"),
        (["double-time", 2], "Double-time", "the band goes with it"),
        (["double-time", 1], "Double-time?", "one more bar"),
        (["fill", 2], "Fill", "the end of your phrase left the groove"),
        (["sparse", 2], "Loosening up", "fewer hits, more space"),
        (["listening", 1], "Listening", "play your groove twice and the band has it"),
        (["listening", 0], "Listening", "play your groove twice and the band has it"),
    ],
)
def test_the_words_of_hears(hears: list[Any], say: str, sub: str) -> None:
    found = shown(hears=hears)["hears"]
    assert (found["say"], found["sub"]) == (say, sub)


def test_the_words_beside_the_lights() -> None:
    assert shown(hears=["home", 2])["hears"]["sure_text"] == "sure"
    assert shown(hears=["home", 1])["hears"]["sure_text"] == "heard once"
    assert shown(hears=["listening", 0])["hears"]["sure_text"] == ""


def test_every_move_has_words() -> None:
    assert set(MOVE_WORDS) == set(MOVES)
    for move in MOVES:
        if move == "varied":
            continue
        assert shown(hears=[move, 2])["hears"]["say"] == MOVE_WORDS[move]
        assert shown(hears=[move, 1])["hears"]["say"] == MOVE_WORDS[move] + "?"
    assert shown(hears=["half-time", 2])["hears"]["say"] == "Half-time"
    assert shown(hears=["four-on-the-floor", 1])["hears"]["say"] == "Four on the floor?"


# The status line


@pytest.mark.parametrize(
    ("bar", "left"), [(4, "4 bars"), (5, "3 bars"), (6, "2 bars"), (7, "1 bar")]
)
def test_the_status_line_in_each_bar_of_a_phrase(bar: int, left: str) -> None:
    status = shown(bar=[bar], next=["slow", "verse", "move"])["status"]
    assert status == {"text": f"Band follows in {left}: Slow · verse", "go": True}


def test_the_status_line_after_an_early_fill_and_when_the_band_holds() -> None:
    status = shown(bar=[7], next=["home", "chorus", "fill"])["status"]
    assert status == {"text": "Band follows in 1 bar: Home · chorus", "go": True}
    assert shown()["status"] == {"text": "Band holds: Home · verse", "go": False}


# The map

FOUR = ["intro", "verse", "chorus", "peak"]
VARIANTS = ["home", "Home", "-", "around", "Around", "varied", "floor", "Floor"]
VARIANTS += ["four-on-the-floor"]


def test_the_map_of_a_set_with_two_levels() -> None:
    found = shown(next=["slow", "verse", "move"])["map"]
    assert found["variants"] == [
        {"name": "home", "title": "Home", "way": "your groove", "colour": 0},
        {"name": "slow", "title": "Slow", "way": "half-time", "colour": 1},
    ]
    assert [r["level"] for r in found["rows"]] == ["chorus", "verse"]
    assert found["rows"][1]["cells"] == [
        {"state": "at", "label": "on"},
        {"state": "next", "label": "in 3"},
    ]
    assert found["rows"][0]["cells"] == [{"state": "", "label": ""}] * 2
    assert (found["meter"], found["meter_bars"], found["full"]) == (3, 8, False)


def test_the_map_of_a_set_with_four_levels_and_a_break() -> None:
    found = shown(
        levels=FOUR,
        **{"break": ["breakdown"]},
        variants=VARIANTS,
        at=["around", "chorus"],
        next=["around", "chorus", "-"],
        meter=[8, 1],
    )["map"]
    assert [r["level"] for r in found["rows"]] == ["peak", "chorus", "verse", "intro"]
    assert [v["way"] for v in found["variants"]] == [
        "your groove",
        "playing around",
        "four on the floor",
    ]
    assert [v["colour"] for v in found["variants"]] == [0, 1, 2]
    states = [[c["state"] for c in r["cells"]] for r in found["rows"]]
    assert states == [["", "", ""], ["", "at", ""], ["", "", ""], ["", "", ""]]
    assert found["full"] is True


# Your drums


def steps(found: dict[str, Any], role: str, key: str) -> list[int]:
    row = next(r for r in found["drums"]["rows"] if r["role"] == role)
    return [i for i, s in enumerate(row["steps"]) if s[key]]


def test_the_drums_before_the_home_bar_is_found() -> None:
    found = shown(home_bar=["-"], now=["K x.......", "S ....x...", "H "])
    assert found["drums"]["home_found"] is False
    assert steps(found, "kick", "hit") == [0]
    assert steps(found, "snare", "hit") == [4]
    assert steps(found, "kick", "home") == []
    assert steps(found, "kick", "added") == []


def test_the_drums_after_the_home_bar_is_found_with_an_added_hit() -> None:
    found = shown(now=["K x.....x.", "S ....x...", "H x......."])
    assert found["drums"]["home_found"] is True
    assert [r["label"] for r in found["drums"]["rows"]] == ["Kick", "Snare", "Hats"]
    assert steps(found, "kick", "home") == [0, 8]
    assert steps(found, "kick", "hit") == [0, 6]
    assert steps(found, "kick", "added") == [6]
    assert steps(found, "hat", "home") == [0, 2, 4, 6, 8, 10, 12, 14]
    assert steps(found, "hat", "added") == []


# The last bar


def rows(kick: str, snare: str, hat: str) -> list[str]:
    return [f"K {kick:.<16}", f"S {snare:.<16}", f"H {hat:.<16}"]


HOME_HATS = "x.x.x.x.x.x.x.x."


@pytest.mark.parametrize(
    ("read", "words"),
    [
        (HOME_ROWS, ["exactly your groove"]),
        (rows(".x.......x", "....x.......x", HOME_HATS), ["exactly your groove"]),
        (rows("x.......x", "....x.......x.x", HOME_HATS), ["snare pickup"]),
        (rows("x.......x", "....x...x...x", HOME_HATS), ["+1 snare"]),
        (rows("x.......x", "....x", HOME_HATS), ["−1 snare"]),
        (rows("x....x", "....x.......x", HOME_HATS), ["1 kick moved"]),
        (rows("x.......x", "....x.......x", "x.x.x.x.x.x"), ["−2 hats"]),
        (rows("x...x...x...x", "....x.......x", HOME_HATS), ["kick on every beat"]),
        (rows("x.........x", "........x", HOME_HATS), ["snare on beat 3", "1 kick moved"]),
        (rows("x.......x", "....x.......x", ""), ["no hats"]),
        (
            rows("x.x...x.x.....x", "....x.x.x...x.xx", ""),
            ["snare pickup", "no hats", "+3 kicks", "+3 snares"],
        ),
    ],
)
def test_each_kind_of_last_bar_words(read: list[str], words: list[str]) -> None:
    assert last_bar(read, HOME_ROWS) == words


def test_hats_on_every_8th_and_nothing_before_the_home_bar() -> None:
    sparse_hats = rows("x.......x", "....x.......x", "x...x...x...x")
    assert last_bar(rows("x.......x", "....x.......x", HOME_HATS), sparse_hats) == [
        "hats on every 8th"
    ]
    assert last_bar(HOME_ROWS, ["-"]) is None
    assert last_bar(["-"], HOME_ROWS) is None
    assert shown(home_bar=["-"])["last_bar"] is None
    assert shown()["last_bar"] == ["exactly your groove"]


# The meters and the take


def take(snapshots: list[dict[str, Any]], history: History | None = None) -> History:
    history = history or History()
    for play in snapshots:
        history = remember(history, replies(**play))
    return history


def test_the_meters_over_more_than_16_bars_with_a_dash_among_them() -> None:
    bars = [{"bar": [b], "away": [b % 5], "hits": [10 + b % 3]} for b in range(1, 20)]
    bars[-3] = {**bars[-3], "away": ["-"], "hits": ["-"]}
    history = take(bars)
    found = view(replies(**bars[-1], down=["sparse"], sparse_hits=[4]), history, True)["meters"]
    variation = found["variation"]
    assert len(variation["bars"]) == METER_BARS
    assert [b["value"] for b in variation["bars"]] == [b % 5 for b in range(4, 20)][:13] + [
        None,
        3,
        4,
    ]
    assert variation["line"] == VARIED_STEPS
    assert variation["value"] == 4
    assert [b["over"] for b in variation["bars"][-3:]] == [False, True, True]
    density = found["density"]
    assert density["line"] == 4
    assert density["value"] == 10 + 19 % 3
    assert density["bars"][-3]["value"] is None
    assert found["hold"] == {"value": 3, "of": 8, "full": False}
    assert view(replies(**bars[-1]), history, True)["meters"]["density"]["line"] is None


def test_the_take_keeps_where_the_band_was_and_the_last_move() -> None:
    plays: list[dict[str, Any]] = [{"bar": [b]} for b in range(0, 3)]
    plays.append({"bar": [3], "next": ["slow", "verse", "move"]})
    plays.append({"bar": [3], "next": ["slow", "verse", "move"], "now": HOME_ROWS})
    plays += [{"bar": [b], "at": ["slow", "verse"]} for b in range(4, 70)]
    history = take(plays)
    assert len(history.bars) == TAKE_BARS
    assert history.bars[-1] == (69, "slow", "verse")
    assert history.moved == (4, "move", "slow", "verse")
    found = view(replies(**plays[-1]), history, True)["take"]
    assert found["moved"]["text"] == "Bar 4: move → Slow · verse"
    assert found["bars"][-1] == {
        "bar": 69,
        "colour": 1,
        "height": 0.5,
        "phrase": False,
        "current": True,
    }
    assert [b["bar"] for b in found["bars"] if b["phrase"]][:2] == [8, 12]
    assert take(plays[:4]).moved is None


def test_the_history_begins_again_when_bar_goes_back_or_the_set_changes() -> None:
    history = take([{"bar": [b]} for b in range(0, 6)])
    assert [b for b, *_ in history.bars] == list(range(6))
    assert len(history.reads) == 5
    again = take([{"bar": [0]}], history)
    assert again.bars == ((0, "home", "verse"),)
    assert again.reads == ()
    other = take([{"bar": [6], "set": ["other"]}], history)
    assert other.bars == ((6, "home", "verse"),)
    assert other.reads == ((0, 12),)


# When there is less to show


def test_the_engine_does_not_answer() -> None:
    found = view(replies(), History(), False)
    assert found["mode"] == "offline"
    assert found["notice"]["title"] == "Engine not answering"
    assert found["map"] is None
    assert found["meters"]["hold"] == {"value": 0, "of": 8, "full": False}
    assert view(replies(meter=[8, 1]), History(), False)["meters"]["hold"]["value"] == 0


def test_another_preset_is_loaded() -> None:
    found = view({"/mpciml/preset": ["ensemble", "0.1.0"]}, History(), True)
    assert found["mode"] == "other-preset"
    assert "ensemble" in found["notice"]["text"]
    assert view({}, History(), True)["mode"] == "other-preset"


def test_no_set_is_chosen() -> None:
    found = shown(set=["-"], sets=["a", "b"])
    assert found["mode"] == "no-set"
    assert "a, b" in found["notice"]["text"]


def test_the_engine_has_no_clock() -> None:
    found = shown(clock=["needs-clock"], bar=["-"])
    assert found["mode"] == "needs-clock"
    assert found["map"] is not None


def test_the_clock_is_not_running() -> None:
    found = shown(bar=["-"], now=["-"])
    assert found["mode"] == "stopped"
    assert found["notice"]["title"] == "Clock stopped"
    assert found["map"] is not None
    assert found["set"] == "Test set"
    assert not any(s["hit"] or s["home"] for r in found["drums"]["rows"] for s in r["steps"])
    assert found["bar"] is None


def test_hold_is_empty_while_the_clock_is_stopped() -> None:
    found = shown(bar=["-"], now=["-"], meter=[8, 1])
    assert found["meters"]["hold"] == {"value": 0, "of": 8, "full": False}
    assert (found["map"]["meter"], found["map"]["full"]) == (0, False)
    playing = shown(meter=[8, 1])
    assert playing["meters"]["hold"] == {"value": 8, "of": 8, "full": True}


def test_playing_has_no_notice() -> None:
    found = shown()
    assert found["mode"] == "playing"
    assert found["notice"] is None
    assert (found["bar"], found["phrase_bar"], found["tempo"]) == (5, 1, 120)
    assert found["set"] == "Test set"


# With the replies of play-set itself


def test_a_take_of_play_set(tmp_path: Path) -> None:
    write_set(tmp_path)
    rig = Rig(tmp_path)
    rig.start()
    history = History()
    engine = {"/mpciml/preset": ["play-set", "0.1.0"], "/mpciml/clock": ["running", 120.0, 1, 1]}
    for bar, notes in enumerate([HOME] * 6 + [HALF] * 6):
        rig.bar(bar, notes)
        rig.until((bar + 1) * BAR + 1)
        found = {P + k: v for k, v in rig.state().items()}
        history = remember(history, {**engine, **found})
    shown = view({**engine, **found}, history, True)
    assert shown["mode"] == "playing"
    assert shown["bar"] == 12
    assert len(history.reads) == 12
    assert [b for b, *_ in history.bars] == list(range(1, 13))
    assert shown["map"]["variants"][1]["way"] == "half-time"
    assert history.moved is not None and history.moved[2] == "slow"
    assert shown["hears"]["say"] == "Half-time"


# Pads (#338)

SET_ROLES = ["kick", "snare", "hat"] + ["other"] * 13
DEFAULT = ["kick", "snare", "hat", "hat", "kick", "snare", "hat", "other"] + ["other"] * 8


def pad(found: dict[str, Any], n: int) -> dict[str, Any]:
    return next(p for p in found["pads"]["pads"] if p["pad"] == n)


def test_the_pads_are_laid_out_as_on_the_controller() -> None:
    found = shown(roles=DEFAULT)["pads"]
    order = [p["pad"] for p in found["pads"]]
    assert order == [13, 14, 15, 16, 9, 10, 11, 12, 5, 6, 7, 8, 1, 2, 3, 4]
    assert [p["n"] for p in found["pads"]][:2] == ["13", "14"]
    assert pad({"pads": found}, 1)["n"] == "01"


def test_the_pads_with_the_default_roles() -> None:
    found = shown(roles=DEFAULT)
    assert found["pads"]["known"] is True
    one = pad(found, 1)
    assert (one["kind"], one["name"], one["sub"]) == ("kick", "Kick", "read")
    assert (pad(found, 2)["kind"], pad(found, 2)["name"]) == ("snare", "Snare")
    assert (pad(found, 4)["kind"], pad(found, 4)["name"]) == ("hat", "Hat")
    eight = pad(found, 8)
    assert (eight["kind"], eight["name"], eight["sub"]) == ("other", "Free", "yours")
    for n in (15, 16):
        assert (pad(found, n)["kind"], pad(found, n)["name"]) == ("ctl", "Never read")
    lines = [(r["label"], r["text"], r["note"]) for r in found["pads"]["roles"]]
    assert lines == [
        ("Kick", "pads 1, 5", "the band reads them"),
        ("Snare", "pads 2, 6", "the band reads them"),
        ("Hat", "pads 3–4, 7", "the band reads them"),
        ("Free", "pads 8–14", "the band does not read them"),
        ("15–16", "never read", ""),
    ]
    assert "yours" in found["pads"]["note"] and "set file" in found["pads"]["note"]


def test_the_pads_with_a_set_s_roles() -> None:
    found = shown(roles=SET_ROLES[:15] + ["kick"])
    lines = {r["label"]: r["text"] for r in found["pads"]["roles"]}
    assert lines["Kick"] == "pad 1"
    assert lines["Free"] == "pads 4–14"
    assert next(r for r in found["pads"]["roles"] if r["label"] == "Kick")["note"] == (
        "the band reads it"
    )
    assert pad(found, 16)["kind"] == "ctl"
    assert pad(found, 9)["kind"] == "other"


def test_a_role_with_no_pad() -> None:
    found = shown(roles=["kick", "snare"] + ["other"] * 14)
    hat = next(r for r in found["pads"]["roles"] if r["label"] == "Hat")
    assert (hat["text"], hat["note"]) == ("no pad", "")


def test_the_numbers_of_pad_hits() -> None:
    hits = list(range(16))
    found = shown(roles=DEFAULT, pad_hits=hits)
    assert [pad(found, n)["hits"] for n in range(1, 17)] == hits
    assert pad(shown(roles=DEFAULT), 1)["hits"] is None


@pytest.mark.parametrize("mode", ["no-set", "needs-clock", "stopped", "playing"])
def test_the_pads_in_each_mode_where_roles_are_known(mode: str) -> None:
    play: dict[str, list[Any]] = {"roles": DEFAULT, "pad_hits": [1] * 16}
    play.update(MODE_REPLIES[mode])
    found = shown(**play)
    assert found["mode"] == mode
    assert found["pads"]["known"] is True
    assert pad(found, 3)["hits"] == 1


def test_the_pads_when_the_engine_does_not_answer_or_plays_another_preset() -> None:
    gone = view(replies(roles=DEFAULT, pad_hits=[1] * 16), History(), False)["pads"]
    assert gone["known"] is False and gone["roles"] == []
    assert pad({"pads": gone}, 1)["kind"] == "" and pad({"pads": gone}, 1)["hits"] is None
    assert pad({"pads": gone}, 15)["kind"] == "ctl"
    other = view({"/mpciml/preset": ["ensemble", "0.1.0"]}, History(), True)["pads"]
    assert other["known"] is False


def test_the_drums_on_pads_are_the_drums_of_play() -> None:
    found = shown(roles=DEFAULT, now=["K x.....x.", "S ....x...", "H x......."])
    assert steps(found, "kick", "added") == [6]


# Live (#338)

MODE_REPLIES: dict[str, dict[str, list[Any]]] = {
    "no-set": {"set": ["-"], "sets": ["a", "b"], "set_title": ["-"], "channel": ["-"]},
    "needs-clock": {"clock": ["needs-clock"], "bar": ["-"]},
    "stopped": {"bar": ["-"], "now": ["-"]},
    "playing": {},
}


def connection(found: dict[str, Any], name: str) -> dict[str, Any]:
    return next(c for c in found["live"]["connections"] if c["name"] == name)


def with_clock(clock: list[Any], **play: list[Any]) -> dict[str, Any]:
    return view({**replies(**play), "/mpciml/clock": clock}, History(), True)


def test_the_connections_are_in_order() -> None:
    names = [c["name"] for c in shown()["live"]["connections"]]
    assert names == ["engine", "pads", "clock", "tempo", "set", "starts"]


def test_the_engine_answering_or_not() -> None:
    assert connection(shown(), "engine")["state"] == "up"
    gone = view(replies(), History(), False)
    assert (connection(gone, "engine")["state"], connection(gone, "engine")["text"]) == (
        "off",
        "not answering",
    )
    assert all(c["state"] == "off" for c in gone["live"]["connections"])


def test_the_pads_without_the_input_reply() -> None:
    none = connection(shown(), "pads")
    assert (none["state"], none["text"], none["input"]) == ("off", "no hit yet", None)
    found = connection(shown(last_hit=[3, 96], pad_hits=[0, 0, 2] + [0] * 13), "pads")
    assert (found["state"], found["text"]) == ("up", "newest hit: pad 3, velocity 96")
    assert found["count"] == 2


def test_the_pads_with_the_input_reply() -> None:
    ok = {**replies(last_hit=[3, 96]), "/mpciml/input": ["ok", "MPC Sample"]}
    found = connection(view(ok, History(), True), "pads")
    assert (found["state"], found["input"]) == ("up", "ok")
    assert found["text"] == "MPC Sample · pad 3, velocity 96"
    waiting = {**replies(), "/mpciml/input": ["waiting", "MPC"]}
    found = connection(view(waiting, History(), True), "pads")
    assert (found["state"], found["text"], found["input"]) == ("warn", "waiting for MPC", "waiting")


@pytest.mark.parametrize(
    ("clock", "state", "text"),
    [
        (["running", 120.0, 6, 1], "up", "running · bar 5"),
        (["stopped", 120.0, 0, 0], "warn", "stopped: start Live to play"),
        (["waiting", 0.0, 0, 0], "warn", "waiting: no clock from Live yet"),
        (["lost", 120.0, 6, 1], "warn", "lost: the clock from Live stopped coming"),
        (["off", 0.0, 0, 0], "off", "none: the engine was started without --clock"),
    ],
)
def test_each_clock_status(clock: list[Any], state: str, text: str) -> None:
    found = connection(with_clock(clock), "clock")
    assert (found["state"], found["text"]) == (state, text)


def test_the_engine_without_clock() -> None:
    found = connection(shown(clock=["needs-clock"], bar=["-"]), "clock")
    assert (found["state"], found["text"]) == (
        "off",
        "none: the engine was started without --clock",
    )
    assert connection(shown(), "clock")["state"] == "up"
    missing = {k: v for k, v in replies().items() if k != "/mpciml/clock"}
    assert connection(view(missing, History(), True), "clock")["text"] == "unknown"


@pytest.mark.parametrize(
    ("bpm", "tempo", "state", "text"),
    [
        (120.0, [120], "up", "Live 120 · the set's"),
        (120.4, [120], "up", "Live 120.4 · the set's"),
        (121.0, [120], "warn", "Live 121 · the set 120: not the set's"),
        (92.0, [92.5], "up", "Live 92 · the set's"),
        (92.0, [92.6], "warn", "Live 92 · the set 92.6: not the set's"),
        (0.0, [120], "off", "Live unknown (no clock) · the set 120"),
        (120.0, ["-"], "up", "Live 120 · no set"),
    ],
)
def test_the_tempo(bpm: float, tempo: list[Any], state: str, text: str) -> None:
    found = connection(with_clock(["running", bpm, 6, 1], tempo=tempo), "tempo")
    assert (found["state"], found["text"]) == (state, text)


def test_the_set() -> None:
    found = connection(shown(), "set")
    assert (found["state"], found["text"]) == ("up", "Test set (test)")
    none = connection(shown(**MODE_REPLIES["no-set"]), "set")
    assert (none["state"], none["text"]) == ("warn", "none chosen (a, b)")
    empty = connection(shown(set=["-"], sets=[]), "set")
    assert empty["text"] == "none chosen (no set files in sets/)"
    skipped = connection(shown(skipped=[2]), "set")
    assert (skipped["state"], skipped["text"]) == ("warn", "Test set (test) · 2 files skipped")
    assert connection(shown(skipped=[0]), "set")["state"] == "up"


def test_the_starts() -> None:
    found = connection(shown(channel=[16]), "starts")
    assert (found["state"], found["text"]) == ("up", "channel 16")
    none = connection(shown(**MODE_REPLIES["no-set"]), "starts")
    assert none["state"] == "off"


def test_another_preset_on_live() -> None:
    found = view(
        {"/mpciml/preset": ["ensemble", "0.1.0"], "/mpciml/clock": ["running", 100.0, 2, 1]},
        History(),
        True,
    )
    assert connection(found, "engine")["state"] == "up"
    assert connection(found, "set")["text"] == "none: play-set is not loaded"
    assert connection(found, "clock")["state"] == "up"
    assert connection(found, "tempo")["text"] == "Live 100 · no set"
    assert found["live"]["scenes"] is None


def test_the_scenes_without_a_break() -> None:
    found = shown(starts=[36, 37, 38, 39], at=["slow", "verse"])["live"]
    scenes = found["scenes"]
    assert [v["name"] for v in scenes["variants"]] == ["home", "slow"]
    assert [(r["level"], r["break"]) for r in scenes["rows"]] == [
        ("chorus", False),
        ("verse", False),
    ]
    assert [[c["note"] for c in r["cells"]] for r in scenes["rows"]] == [[37, 39], [36, 38]]
    assert [[c["at"] for c in r["cells"]] for r in scenes["rows"]] == [
        [False, False],
        [False, True],
    ]
    assert "cannot see inside Live" in found["note"]


def test_the_scenes_with_a_break() -> None:
    scenes = shown(
        **{"break": ["breakdown"]},
        starts=[36, 37, 38, 40, 41, 42],
        at=["home", "breakdown"],
    )["live"]["scenes"]
    assert [(r["level"], r["break"]) for r in scenes["rows"]] == [
        ("chorus", False),
        ("verse", False),
        ("breakdown", True),
    ]
    assert [[c["note"] for c in r["cells"]] for r in scenes["rows"]] == [
        [37, 41],
        [36, 40],
        [38, 42],
    ]
    assert scenes["rows"][2]["cells"][0]["at"] is True


@pytest.mark.parametrize("mode", ["needs-clock", "stopped", "playing"])
def test_the_scenes_in_each_mode_with_a_set(mode: str) -> None:
    found = shown(starts=[36, 37, 38, 39], **MODE_REPLIES[mode])
    assert found["mode"] == mode
    assert found["live"]["scenes"] is not None


def test_live_is_drawn_in_every_mode() -> None:
    cases = [
        view(replies(), History(), False),
        view({"/mpciml/preset": ["ensemble", "0.1.0"]}, History(), True),
        view({}, History(), True),
        *(shown(**MODE_REPLIES[m]) for m in MODE_REPLIES),
    ]
    for found in cases:
        assert len(found["live"]["connections"]) == 6
        assert all(c["text"] for c in found["live"]["connections"])
    assert shown(**MODE_REPLIES["no-set"])["live"]["scenes"] is None


def test_pads_and_live_with_the_replies_of_play_set(tmp_path: Path) -> None:
    write_set(tmp_path)
    rig = Rig(tmp_path)
    rig.start()
    rig.bar(0, HOME)
    rig.until(BAR + 1)
    engine = {"/mpciml/preset": ["play-set", "0.1.0"], "/mpciml/clock": ["running", 120.0, 1, 1]}
    found = view({**engine, **{P + k: v for k, v in rig.state().items()}}, History(), True)
    assert found["pads"]["known"] is True
    assert sum(p["hits"] for p in found["pads"]["pads"]) > 0
    assert connection(found, "pads")["text"].startswith("newest hit: pad ")
    assert connection(found, "starts")["text"].startswith("channel ")
    assert found["live"]["scenes"] is not None
    assert all(c["note"] is not None for r in found["live"]["scenes"]["rows"] for c in r["cells"])


# Controls from the screen (#340)

STOPPED = ["stopped", 120.0, 0, 1]
RUNNING = ["running", 120.0, 6, 1]


def can(found: dict[str, Any]) -> dict[str, str]:
    """For each control, `ok` or the reason it cannot be used."""
    setup = found["live"]["setup"]
    shown = {
        "set": setup["set"],
        "role": found["pads"]["edit"]["role"],
        "learn-start": setup["map"],
        "resend": setup["resend"],
    }
    assert all(c["ok"] == (c["why"] == "") for c in shown.values())
    return {name: "ok" if c["ok"] else c["why"] for name, c in shown.items()}


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        (
            lambda: view(replies(), History(), False),
            dict.fromkeys(CONTROLS, "the engine does not answer"),
        ),
        (
            lambda: view({"/mpciml/preset": ["ensemble", "0.1.0"]}, History(), True),
            dict.fromkeys(CONTROLS, "play-set is not loaded"),
        ),
        (
            lambda: with_clock(STOPPED, **MODE_REPLIES["no-set"]),
            {"set": "ok", "role": "ok", "learn-start": "no set chosen", "resend": "no set chosen"},
        ),
        (
            lambda: with_clock(RUNNING, **{**MODE_REPLIES["no-set"], "bar": ["-"]}),
            {
                "set": "stop Live first",
                "role": "stop Live first",
                "learn-start": "no set chosen",
                "resend": "no set chosen",
            },
        ),
        (
            lambda: view(
                {**replies(**MODE_REPLIES["needs-clock"]), "/mpciml/clock": ["off", 0.0, 0, 0]},
                History(),
                True,
            ),
            {
                "set": "ok",
                "role": "ok",
                "learn-start": "start the engine with --clock",
                "resend": "start the engine with --clock",
            },
        ),
        (
            lambda: with_clock(STOPPED, **MODE_REPLIES["stopped"]),
            {"set": "ok", "role": "ok", "learn-start": "ok", "resend": "start Live first"},
        ),
        (
            lambda: with_clock(RUNNING),
            {
                "set": "stop Live first",
                "role": "stop Live first",
                "learn-start": "stop Live first",
                "resend": "ok",
            },
        ),
        (
            lambda: with_clock(STOPPED, set=["-"], sets=["-"], bar=["-"]),
            {
                "set": "no set files in sets/",
                "role": "ok",
                "learn-start": "no set chosen",
                "resend": "no set chosen",
            },
        ),
    ],
)
def test_what_can_be_used_in_each_mode(found: Any, expected: dict[str, str]) -> None:
    assert can(found()) == expected


def test_what_edit_roles_and_set_up_offer() -> None:
    found = with_clock(STOPPED, **{"break": ["breakdown"]}, sets=["test", "other"], bar=["-"])
    edit = found["pads"]["edit"]
    assert [r["label"] for r in edit["roles"]] == ["Kick", "Snare", "Hat", "Free"]
    assert [r["role"] for r in edit["roles"]] == ["kick", "snare", "hat", "other"]
    assert "until the set is chosen again" in edit["note"]
    assert "not written to the set file" in edit["note"]
    assert "begins the map again" in edit["note"]
    choosable = {p["pad"] for p in found["pads"]["pads"] if p["choosable"]}
    assert choosable == set(range(1, 15))
    setup = found["live"]["setup"]
    assert (setup["sets"], setup["chosen"]) == (["test", "other"], "test")
    assert "MIDI map mode first" in setup["note"]
    rows = found["live"]["scenes"]["rows"]
    assert [c["map"] for c in rows[0]["cells"]] == [["home", "chorus"], ["slow", "chorus"]]
    assert [c["map"] for c in rows[2]["cells"]] == [["home", "breakdown"], ["slow", "breakdown"]]


def test_an_error_is_shown_on_the_page_it_was_sent_from() -> None:
    found = view(replies(), History(), True, {"pads": "role: the clock is running"})
    assert found["pads"]["error"] == "role: the clock is running"
    assert found["live"]["error"] is None
    assert shown()["pads"]["error"] is None


@pytest.mark.parametrize(
    ("name", "args", "sent"),
    [
        ("set", ["test"], ["test"]),
        ("role", [14, "snare"], [14, "snare"]),
        ("role", [1, "other"], [1, "other"]),
        ("learn-start", ["slow", "chorus"], ["slow", "chorus"]),
        ("learn-start", ["home", "breakdown"], ["home", "breakdown"]),
        ("resend", [], []),
    ],
)
def test_a_control_the_screen_may_send(name: str, args: list[Any], sent: list[Any]) -> None:
    found = replies(**{"break": ["breakdown"]})
    assert control(found, name, args) == (P + name, sent)


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("down", ["fill"]),
        ("shift-ms", [10]),
        ("../stop", []),
        ("set", ["missing"]),
        ("set", []),
        ("set", ["test", "test"]),
        ("role", [15, "snare"]),
        ("role", [16, "kick"]),
        ("role", [0, "kick"]),
        ("role", [3.0, "kick"]),
        ("role", ["3", "kick"]),
        ("role", [True, "kick"]),
        ("role", [3, "bass"]),
        ("role", [3]),
        ("learn-start", ["fast", "verse"]),
        ("learn-start", ["home", "breakdown"]),
        ("learn-start", ["home"]),
        ("resend", ["now"]),
    ],
)
def test_a_control_the_screen_refuses(name: str, args: list[Any]) -> None:
    with pytest.raises(ValueError):
        control(replies(), name, args)
