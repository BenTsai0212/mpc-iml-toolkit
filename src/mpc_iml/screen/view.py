"""What the screen of `play-set` shows (#330), made from the engine's replies.

No I/O: `remember` keeps a short history from a snapshot of the replies, and `view`
makes, from the replies and that history, one JSON object with everything the page
draws, the words for a person included. The page only draws it. Besides Play, the
view has two more pages (#338): `pads` (the sixteen pads by their roles and their hits)
and `live` (each connection with a light and its words, and the scenes with the note
that starts each); the moment a pad lights is the page's, which compares the numbers
of `pad-hits` it had. Since #340 Pads and Live also say which of the four controls the
screen may send (`CONTROLS`) can be used now and why not (`usable`), and `control`
checks one before the screen sends it.

The replies are kept by address, the newest arguments of each (`Replies`). The
replies of `play-set` are under `/mpciml/preset/play-set/` (ADR 0009, `playset`).
"""

import dataclasses
from collections.abc import Mapping, Sequence
from typing import Any

from mpc_iml.grooves import CONTROL_PADS, STEPS
from mpc_iml.grooves.feel import VARIED_STEPS
from mpc_iml.setmap import PHRASE

__all__ = [
    "CONTROLS",
    "HEARS",
    "METER_BARS",
    "MODES",
    "MOVE_WORDS",
    "PRESET",
    "SURE",
    "TAKE_BARS",
    "ROLE_PADS",
    "TEMPO_DIFF",
    "History",
    "Replies",
    "control",
    "last_bar",
    "live",
    "pads",
    "remember",
    "usable",
    "view",
]

PRESET = "play-set"
_PREFIX = f"/mpciml/preset/{PRESET}/"

Replies = Mapping[str, Sequence[Any]]
"""The newest arguments of every reply, by address."""

TAKE_BARS = 64
"""The bars the take keeps."""

METER_BARS = 16
"""The bars the meters VARIATION and DENSITY show."""

MODES = ("offline", "other-preset", "no-set", "needs-clock", "stopped", "playing")
"""What the view is, in the order they are checked: the first five have less to show."""

MOVE_WORDS = {
    "half-time": "Half-time",
    "double-time": "Double-time",
    "four-on-the-floor": "Four on the floor",
    "hats-16ths": "Hats in 16ths",
    "hats-8ths": "Hats in 8ths",
    "lighter": "Lighter",
    "heavier": "Heavier",
    "varied": "Playing around",
}
"""The words of every move of `grooves.feel.MOVES`."""

HEARS = {
    ("home", 2): ("On your groove", "the band stays with you"),
    ("home", 1): ("Coming back?", "that bar was your groove again · one more bar"),
    ("varied", 2): ("Playing around", "same backbeat, away from your groove"),
    ("varied", 1): ("Starting to play?", "one bar away from your groove · one more bar"),
    ("half-time", 2): ("Half-time", "the snare sits on beat 3"),
    ("half-time", 1): ("Half-time?", "snare moved to beat 3 · one more bar"),
    ("four-on-the-floor", 2): ("Four on the floor", "a kick on every beat"),
    ("four-on-the-floor", 1): ("Four on the floor?", "kick on every beat · one more bar"),
    ("fill", 2): ("Fill", "the end of your phrase left the groove"),
    ("sparse", 2): ("Loosening up", "fewer hits, more space"),
    ("listening", 1): ("Listening", "play your groove twice and the band has it"),
    ("listening", 0): ("Listening", "play your groove twice and the band has it"),
}
"""The line and the line under it of `hears`, other than the other moves."""

SURE = {0: "", 1: "heard once", 2: "sure"}
"""The words beside the two lights of `hears`."""

_WHY = {"move": "move", "fill": "fill", "sparse": "sparse bar", "half-time": "half-time"}
_ROLES = (
    ("kick", "K", "Kick", "kick", "kicks"),
    ("snare", "S", "Snare", "snare", "snares"),
    ("hat", "H", "Hats", "hat", "hats"),
)
"""Each role: its name, the letter of its row, its label and its words."""
_BEATS = frozenset({0, 4, 8, 12})
_EIGHTHS = frozenset(range(0, STEPS, 2))
_BACKBEAT = frozenset({4, 12})
_PICKUP = frozenset({14, 15})
_WORDS = 4
"""The most items of the words of the last bar."""


@dataclasses.dataclass(frozen=True)
class History:
    """What the screen keeps of the take: the set and the last bar it was kept for,
    where the band was in each bar (bar, variant, level), the `away` and `hits` of the
    bars read (`None` for `-`), where the band is about to go (variant, level, why) and
    the last time it went somewhere (bar, why, variant, level)."""

    set: str | None = None
    bar: int | None = None
    bars: tuple[tuple[int, str, str], ...] = ()
    reads: tuple[tuple[int | None, int | None], ...] = ()
    going: tuple[str, str, str] | None = None
    moved: tuple[int, str, str, str] | None = None


def _get(replies: Replies, name: str) -> Sequence[Any] | None:
    return replies.get(_PREFIX + name)


def _one(replies: Replies, name: str) -> Any:
    """The first argument of a reply of `play-set`; `None` when missing or `-`."""
    args = _get(replies, name)
    if not args or args[0] == "-":
        return None
    return args[0]


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value)


def _pair(replies: Replies, name: str) -> tuple[str, str] | None:
    args = _get(replies, name)
    if not args or len(args) < 2 or args[0] == "-":
        return None
    return (str(args[0]), str(args[1]))


def remember(history: History, replies: Replies) -> History:
    """The history after a snapshot of the replies of `play-set`: it begins again when
    `bar` goes back (to 0) or the set changes; a new bar keeps where the band is and the
    `away` and `hits` of the bar read at its bar line."""
    chosen = _one(replies, "set")
    chosen = str(chosen) if chosen is not None else None
    if chosen != history.set:
        history = History(set=chosen)
    bar = _int(_one(replies, "bar"))
    at = _pair(replies, "at")
    if bar is None or at is None:
        return history
    if history.bar is not None and bar < history.bar:
        history = History(set=chosen)
    moved = history.moved
    if history.bar is not None and bar > history.bar and history.bars:
        last = history.bars[-1]
        if (last[1], last[2]) != at:
            why = history.going[2] if history.going is not None else "-"
            moved = (bar, why, *at)
    bars = history.bars
    reads = history.reads
    if history.bar is None or bar > history.bar:
        bars = (*bars, (bar, *at))[-TAKE_BARS:]
        if bar > 0:
            away = _int(_one(replies, "away"))
            hits = _int(_one(replies, "hits"))
            reads = (*reads, (away, hits))[-METER_BARS:]
    else:
        bars = (*bars[:-1], (bar, *at))
    nxt = _get(replies, "next")
    going = None
    if nxt and len(nxt) >= 3 and nxt[0] != "-" and (str(nxt[0]), str(nxt[1])) != at:
        going = (str(nxt[0]), str(nxt[1]), str(nxt[2]))
    return History(chosen, bar, bars, reads, going, moved)


def _rows(args: Sequence[Any] | None) -> dict[str, frozenset[int]] | None:
    """`K x...` rows (as `playset.rows`) by role; `None` for `-`."""
    if not args or args[0] == "-":
        return None
    found: dict[str, frozenset[int]] = {}
    for role, letter, *_ in _ROLES:
        row = next((str(a) for a in args if str(a).startswith(letter + " ")), "")
        found[role] = frozenset(i for i, c in enumerate(row[2:]) if c == "x")
    return found


def _unpaired(a: frozenset[int], b: frozenset[int]) -> tuple[list[int], list[int]]:
    """The steps of `a` and of `b` left unpaired, a step paired with one of the other
    that is the same step or one step away (as `grooves.feel.distance`)."""
    free = sorted(b)
    left: list[int] = []
    for step in sorted(a):
        for i, other in enumerate(free):
            if other > step + 1:
                left.append(step)
                break
            if other >= step - 1:
                del free[i]
                break
        else:
            left.append(step)
    return left, free


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def last_bar(read: Sequence[Any] | None, home: Sequence[Any] | None) -> list[str] | None:
    """The bar last read (`read`) against the home bar (`home-bar`), in a drummer's
    words: `["exactly your groove"]`, or up to four of the named cases and of the hits
    added, left out or moved, by role; `None` before the home bar is found."""
    r, h = _rows(read), _rows(home)
    if r is None or h is None:
        return None
    named: list[str] = []
    items: list[str] = []
    for role, _letter, _label, one, many in _ROLES:
        added, left = _unpaired(r[role], h[role])
        if role == "kick" and _BEATS <= r[role] and not _BEATS <= h[role]:
            named.append("kick on every beat")
            continue
        if role == "snare":
            if 8 in r[role] and not r[role] & _BACKBEAT and h[role] & _BACKBEAT:
                named.append("snare on beat 3")
                continue
            pickup = [s for s in added if s in _PICKUP]
            if pickup:
                named.append("snare pickup")
                added.remove(pickup[0])
        if role == "hat":
            if h[role] and not r[role]:
                named.append("no hats")
                continue
            if _EIGHTHS <= r[role] and not _EIGHTHS <= h[role]:
                named.append("hats on every 8th")
                continue
        moved = min(len(added), len(left))
        if len(added) > moved:
            items.append("+" + _count(len(added) - moved, one, many))
        if len(left) > moved:
            items.append("−" + _count(len(left) - moved, one, many))
        if moved:
            items.append(_count(moved, one, many) + " moved")
    words = (named + items)[:_WORDS]
    return words or ["exactly your groove"]


def _hears(replies: Replies) -> dict[str, Any]:
    args = _get(replies, "hears") or ["-", 0]
    what = str(args[0])
    sure = _int(args[1]) if len(args) > 1 else 0
    sure = max(0, min(2, sure or 0))
    if (what, sure) in HEARS:
        say, sub = HEARS[(what, sure)]
    elif what in MOVE_WORDS:
        say = MOVE_WORDS[what] + ("" if sure >= 2 else "?")
        sub = "the band goes with it" if sure >= 2 else "one more bar"
    elif what == "-":
        say, sub = "—", ""
    else:
        say, sub = what, ""
    return {"say": say, "sub": sub, "sure": sure, "sure_text": SURE[sure], "long": len(say) > 14}


def _variants(replies: Replies) -> list[dict[str, Any]]:
    args = list(_get(replies, "variants") or [])
    found: list[dict[str, Any]] = []
    for i in range(0, len(args) - 2, 3):
        name, title, move = (str(a) for a in args[i : i + 3])
        way = "your groove" if move == "-" else MOVE_WORDS.get(move, move).lower()
        found.append({"name": name, "title": title, "way": way, "colour": len(found)})
    return found


def _levels(replies: Replies) -> list[str]:
    args = _get(replies, "levels") or []
    return [] if not args or args[0] == "-" else [str(a) for a in args]


def _phrase_left(bar: int | None) -> int:
    """The bars from `bar` to the next phrase start."""
    return PHRASE - (bar or 0) % PHRASE


def _bars(n: int) -> str:
    return _count(n, "bar", "bars")


def _cell_text(variants: Sequence[Mapping[str, Any]], cell: tuple[str, str] | None) -> str:
    if cell is None:
        return "-"
    title = next((str(v["title"]) for v in variants if v["name"] == cell[0]), cell[0])
    return f"{title} · {cell[1]}"


def _map(replies: Replies, bar: int | None, playing: bool) -> dict[str, Any] | None:
    variants = _variants(replies)
    levels = _levels(replies)
    if not variants or not levels:
        return None
    at = _pair(replies, "at")
    nxt = _pair(replies, "next")
    meter = (_get(replies, "meter") or [0, 0]) if playing else [0, 0]
    bars = _int(_one(replies, "meter-bars")) or 1
    rows = []
    for level in reversed(levels):
        row = []
        for v in variants:
            cell = (v["name"], level)
            state, label = "", ""
            if cell == at:
                state, label = "at", "on"
            elif nxt is not None and cell == nxt and nxt != at:
                state, label = "next", f"in {_phrase_left(bar)}"
            row.append({"state": state, "label": label})
        rows.append({"level": level, "cells": row})
    return {
        "variants": variants,
        "rows": rows,
        "meter": _int(meter[0]) or 0,
        "meter_bars": bars,
        "full": bool(_int(meter[1]) if len(meter) > 1 else 0),
    }


def _status(replies: Replies, variants: Sequence[Mapping[str, Any]], bar: int | None) -> Any:
    at = _pair(replies, "at")
    nxt = _pair(replies, "next")
    if at is None:
        return {"text": "", "go": False}
    if nxt is not None and nxt != at and bar is not None:
        n = _phrase_left(bar)
        return {"text": f"Band follows in {_bars(n)}: {_cell_text(variants, nxt)}", "go": True}
    return {"text": f"Band holds: {_cell_text(variants, at)}", "go": False}


def _drums(replies: Replies, playing: bool) -> dict[str, Any]:
    home = _rows(_get(replies, "home-bar")) if playing else None
    now = _rows(_get(replies, "now")) if playing else None
    rows = []
    for role, _letter, label, *_ in _ROLES:
        steps = []
        for s in range(STEPS):
            on = home is not None and s in home[role]
            hit = now is not None and s in now[role]
            steps.append({"home": on, "hit": hit, "added": hit and home is not None and not on})
        rows.append({"role": role, "label": label, "steps": steps})
    return {"rows": rows, "home_found": home is not None}


def _meter(values: Sequence[int | None], line: int | None, up: bool, label: str) -> dict[str, Any]:
    known = [v for v in values if v is not None]
    top = max([*known, 2 * line if line is not None else 0, 4])
    bars = []
    for v in values:
        over = v is not None and line is not None and (v >= line if up else v <= line)
        bars.append({"value": v, "height": (v or 0) / top, "over": over})
    newest = values[-1] if values else None
    return {
        "bars": bars,
        "value": newest,
        "line": line,
        "line_at": line / top if line is not None else None,
        "label": label,
        "up": up,
    }


def _meters(replies: Replies, history: History, playing: bool) -> dict[str, Any]:
    """The meters; HOLD is 0 with no lights unless the band plays (`playing`)."""
    reads = history.reads[-METER_BARS:]
    sparse = _one(replies, "down") == "sparse"
    hold = (_get(replies, "meter") or [0, 0]) if playing else [0, 0]
    bars = _int(_one(replies, "meter-bars")) or 0
    return {
        "variation": _meter([a for a, _ in reads], VARIED_STEPS, True, "▲ varied"),
        "density": _meter(
            [h for _, h in reads],
            _int(_one(replies, "sparse-hits")) if sparse else None,
            False,
            "▼ sparse",
        ),
        "hold": {
            "value": _int(hold[0]) or 0,
            "of": bars,
            "full": bool(_int(hold[1]) if len(hold) > 1 else 0),
        },
    }


def _take(
    history: History, variants: Sequence[Mapping[str, Any]], levels: Sequence[str]
) -> dict[str, Any]:
    colour = {str(v["name"]): int(v["colour"]) for v in variants}
    bars = []
    for bar, variant, level in history.bars:
        height = (levels.index(level) + 1) / len(levels) if level in levels else 1.0
        bars.append(
            {
                "bar": bar,
                "colour": colour.get(variant, len(variants)),
                "height": height,
                "phrase": bar % PHRASE == 0,
                "current": bar == history.bar,
            }
        )
    moved = None
    if history.moved is not None:
        bar, why, variant, level = history.moved
        where = _cell_text(variants, (variant, level))
        reason = f": {_WHY.get(why, why)}" if why != "-" else ""
        moved = {
            "bar": bar,
            "why": why,
            "to": where,
            "colour": colour.get(variant, len(variants)),
            "text": f"Bar {bar}{reason} → {where}",
        }
    return {"bars": bars, "moved": moved}


def _notice(mode: str, replies: Replies) -> dict[str, str] | None:
    if mode == "offline":
        return {
            "title": "Engine not answering",
            "text": "Start the engine with --clock; the screen finds it by itself",
        }
    if mode == "other-preset":
        name = (replies.get("/mpciml/preset") or ["-"])[0]
        return {"title": "Another preset", "text": f"The engine plays {name}; load play-set"}
    if mode == "no-set":
        sets = [str(s) for s in _get(replies, "sets") or []]
        known = ", ".join(sets) if sets else "none in the data folder's sets/"
        return {"title": "No set chosen", "text": f"Choose a set with the control set ({known})"}
    if mode == "needs-clock":
        return {"title": "No clock", "text": "Start the engine with --clock"}
    if mode == "stopped":
        return {"title": "Clock stopped", "text": "Start the clock in the DAW to play"}
    return None


def _mode(replies: Replies, alive: bool) -> str:
    if not alive:
        return "offline"
    preset = replies.get("/mpciml/preset")
    if not preset or preset[0] != PRESET:
        return "other-preset"
    if _one(replies, "set") is None:
        return "no-set"
    if _one(replies, "clock") == "needs-clock":
        return "needs-clock"
    if _int(_one(replies, "bar")) is None:
        return "stopped"
    return "playing"


def view(
    replies: Replies,
    history: History,
    alive: bool,
    errors: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Everything the page shows, from the replies kept, the history, whether the
    engine answers and the engine's error for a control sent from a page (`errors`, by
    page: `pads` or `live`; module docstring)."""
    errors = errors or {}
    mode = _mode(replies, alive)
    shown = mode in ("needs-clock", "stopped", "playing")
    playing = mode == "playing"
    bar = _int(_one(replies, "bar")) if playing else None
    clock = replies.get("/mpciml/clock") or []
    bpm = clock[1] if len(clock) > 1 and isinstance(clock[1], int | float) else 0
    variants = _variants(replies) if shown else []
    levels = _levels(replies) if shown else []
    title = _one(replies, "set-title") if shown else None
    return {
        "mode": mode,
        "notice": _notice(mode, replies),
        "set": str(title) if title is not None else None,
        "tempo": round(bpm) if bpm and alive else None,
        "bar": bar,
        "phrase_bar": bar % PHRASE if bar is not None else None,
        "phrase": PHRASE,
        "hears": _hears(replies) if playing else _hears({}),
        "status": _status(replies, variants, bar) if shown else {"text": "", "go": False},
        "map": _map(replies, bar, playing) if shown else None,
        "drums": _drums(replies, playing),
        "last_bar": last_bar(_get(replies, "read"), _get(replies, "home-bar")) if playing else None,
        "meters": _meters(replies, history if playing else History(), playing),
        "take": _take(history, variants, levels) if playing else {"bars": [], "moved": None},
        "pads": pads(replies, mode, errors.get("pads")),
        "live": live(replies, mode, errors.get("live")),
    }


# Pads (#338)

_PADS = 16
_GRID = tuple(tuple(range(row * 4 + 1, row * 4 + 5)) for row in (3, 2, 1, 0))
"""The pads as on the controller, the top row first: pad 1 bottom left, 16 top right."""
_KINDS = {"kick": "Kick", "snare": "Snare", "hat": "Hat", "other": "Free"}
_READ = tuple(p + 1 for p in range(_PADS) if p not in CONTROL_PADS)
_NEVER = tuple(p + 1 for p in sorted(CONTROL_PADS))


def _numbers(pads: Sequence[int]) -> str:
    """`pads` in words: "pad 1", "pads 1, 5", "pads 4–14"; "no pad" for none."""
    runs: list[list[int]] = []
    for pad in sorted(pads):
        if runs and pad == runs[-1][-1] + 1:
            runs[-1].append(pad)
        else:
            runs.append([pad])
    if not runs:
        return "no pad"
    text = ", ".join(str(r[0]) if len(r) == 1 else f"{r[0]}–{r[-1]}" for r in runs)
    return f"{'pad' if len(pads) == 1 else 'pads'} {text}"


def _roles(replies: Replies, mode: str) -> list[str] | None:
    """The roles of pads 1 to 16 (`roles`), `None` when unknown."""
    if mode in ("offline", "other-preset"):
        return None
    args = _get(replies, "roles")
    if not args or len(args) < _PADS or args[0] == "-":
        return None
    return [str(a) if str(a) in _KINDS else "other" for a in args[:_PADS]]


def _hits(replies: Replies, mode: str) -> list[int] | None:
    """The number of hits of pads 1 to 16 (`pad-hits`), `None` when unknown."""
    if mode in ("offline", "other-preset"):
        return None
    args = _get(replies, "pad-hits")
    if not args or len(args) < _PADS:
        return None
    return [_int(a) or 0 for a in args[:_PADS]]


def pads(replies: Replies, mode: str, error: str | None = None) -> dict[str, Any]:
    """The page Pads: the sixteen pads in the order they are drawn (the top row first),
    each with its role, its number of hits and whether it can be given a role, the pads
    of each role in words, and what "Edit roles" offers (#340)."""
    roles = _roles(replies, mode)
    hits = _hits(replies, mode)
    grid = []
    for row in _GRID:
        for pad in row:
            if pad in _NEVER:
                kind, name, sub = "ctl", "Never read", "15–16"
            elif roles is None:
                kind, name, sub = "", "", ""
            else:
                kind = roles[pad - 1]
                name, sub = _KINDS[kind], "yours" if kind == "other" else "read"
            count = hits[pad - 1] if hits is not None else None
            grid.append(
                {
                    "pad": pad,
                    "n": f"{pad:02d}",
                    "kind": kind,
                    "name": name,
                    "sub": sub,
                    "hits": count,
                    "choosable": pad in ROLE_PADS,
                }
            )
    lines = []
    if roles is not None:
        for kind, name in _KINDS.items():
            found = [p for p in _READ if roles[p - 1] == kind]
            many = len(found) > 1
            if kind == "other":
                note = "the band does not read them" if many else "the band does not read it"
            else:
                note = "the band reads them" if many else "the band reads it"
            lines.append(
                {
                    "kind": kind,
                    "label": name,
                    "text": _numbers(found),
                    "note": note if found else "",
                }
            )
        never = f"{_NEVER[0]}–{_NEVER[-1]}"
        lines.append({"kind": "ctl", "label": never, "text": "never read", "note": ""})
    return {
        "known": roles is not None,
        "pads": grid,
        "roles": lines,
        "note": "Free pads are yours: load any sound, the band does not read them."
        " The roles come from the set file (or the defaults when it names none).",
        "edit": {
            "role": usable(replies, mode)["role"],
            "roles": [{"role": kind, "label": name} for kind, name in _KINDS.items()],
            "note": "A role set here holds until the set is chosen again (it is not written"
            " to the set file), and it begins the map again.",
        },
        "error": error,
    }


# Live (#338)

TEMPO_DIFF = 0.5
"""Live's tempo and the set's need attention when they differ by more than this (BPM)."""

_CLOCK = {
    "running": ("up", "running"),
    "stopped": ("warn", "stopped: start Live to play"),
    "waiting": ("warn", "waiting: no clock from Live yet"),
    "lost": ("warn", "lost: the clock from Live stopped coming"),
}


def _bpm(value: Any) -> str:
    rounded = round(float(value), 1)
    return str(int(rounded)) if rounded.is_integer() else str(rounded)


def _line(name: str, label: str, state: str, text: str) -> dict[str, Any]:
    return {"name": name, "label": label, "state": state, "text": text}


def _engine_line(alive: bool) -> dict[str, Any]:
    return _line(
        "engine", "Engine", "up" if alive else "off", "answering" if alive else "not answering"
    )


def _pads_line(replies: Replies, mode: str) -> dict[str, Any]:
    if mode == "offline":
        return _line("pads", "MPC pads in", "off", "unknown: the engine does not answer")
    last = _get(replies, "last-hit")
    hit = None
    if last and len(last) >= 2 and last[0] != "-":
        hit = f"pad {last[0]}, velocity {last[1]}"
    hits = _hits(replies, mode)
    found = _line(
        "pads", "MPC pads in", "up" if hit else "off", f"newest hit: {hit}" if hit else "no hit yet"
    )
    found["count"] = sum(hits) if hits is not None else None
    found["input"] = None
    port = replies.get("/mpciml/input")
    if port and len(port) >= 2:
        status, text = str(port[0]), str(port[1])
        found["input"] = status
        newest = f" · {hit}" if hit else ""
        if status == "ok":
            found["state"], found["text"] = "up", f"{text}{newest}"
        elif status == "waiting":
            found["state"], found["text"] = "warn", f"waiting for {text}{newest}"
        elif status == "replay":
            found["state"], found["text"] = "up", f"replaying a recording{newest}"
    return found


def _clock_line(replies: Replies, mode: str, bar: int | None) -> dict[str, Any]:
    label = "Clock from Live"
    if mode == "offline":
        return _line("clock", label, "off", "unknown: the engine does not answer")
    clock = replies.get("/mpciml/clock") or []
    status = str(clock[0]) if clock else "-"
    if _one(replies, "clock") == "needs-clock" or status == "off":
        return _line("clock", label, "off", "none: the engine was started without --clock")
    if status not in _CLOCK:
        return _line("clock", label, "off", "unknown")
    state, text = _CLOCK[status]
    if status == "running" and bar is not None:
        text = f"running · bar {bar}"
    return _line("clock", label, state, text)


def _tempo_line(replies: Replies, mode: str) -> dict[str, Any]:
    if mode == "offline":
        return _line("tempo", "Tempo", "off", "unknown: the engine does not answer")
    clock = replies.get("/mpciml/clock") or []
    live = clock[1] if len(clock) > 1 and isinstance(clock[1], int | float) and clock[1] else None
    wanted = _one(replies, "tempo") if mode != "other-preset" else None
    wanted = wanted if isinstance(wanted, int | float) and not isinstance(wanted, bool) else None
    of_set = f"the set {_bpm(wanted)}" if wanted is not None else "no set"
    if live is None:
        return _line("tempo", "Tempo", "off", f"Live unknown (no clock) · {of_set}")
    if wanted is None:
        return _line("tempo", "Tempo", "up", f"Live {_bpm(live)} · {of_set}")
    if abs(float(live) - float(wanted)) > TEMPO_DIFF:
        return _line("tempo", "Tempo", "warn", f"Live {_bpm(live)} · {of_set}: not the set's")
    return _line("tempo", "Tempo", "up", f"Live {_bpm(live)} · the set's")


def _set_line(replies: Replies, mode: str) -> dict[str, Any]:
    if mode == "offline":
        return _line("set", "Set", "off", "unknown: the engine does not answer")
    if mode == "other-preset":
        return _line("set", "Set", "off", "none: play-set is not loaded")
    skipped = _int(_one(replies, "skipped")) or 0
    chosen = _one(replies, "set")
    if chosen is None:
        sets = [str(s) for s in _get(replies, "sets") or [] if s != "-"]
        there = ", ".join(sets) if sets else "no set files in sets/"
        found = _line("set", "Set", "warn", f"none chosen ({there})")
    else:
        title = _one(replies, "set-title")
        found = _line(
            "set", "Set", "up", f"{title} ({chosen})" if title is not None else str(chosen)
        )
    if skipped:
        found["state"] = "warn"
        found["text"] += f" · {_count(skipped, 'file', 'files')} skipped"
    return found


def _starts_line(replies: Replies, mode: str) -> dict[str, Any]:
    label = "Starts out to Live"
    if mode == "offline":
        return _line("starts", label, "off", "unknown: the engine does not answer")
    channel = _int(_one(replies, "channel")) if mode != "other-preset" else None
    if channel is None:
        return _line("starts", label, "off", "none: no set chosen")
    return _line("starts", label, "up", f"channel {channel}")


def _scenes(replies: Replies, mode: str) -> dict[str, Any] | None:
    """The scenes of the set: variants by levels, the highest on top, then the break;
    each cell with the note that starts it and whether the band is in it."""
    if mode in ("offline", "other-preset") or _one(replies, "set") is None:
        return None
    variants = _variants(replies)
    levels = _levels(replies)
    if not variants or not levels:
        return None
    brk = _one(replies, "break")
    places = [*levels, *([str(brk)] if brk is not None else [])]
    notes = [_int(n) for n in _get(replies, "starts") or []]
    at = _pair(replies, "at")
    rows = []
    for place in [*reversed(levels), *places[len(levels) :]]:
        cells = []
        for i, v in enumerate(variants):
            k = i * len(places) + places.index(place)
            note = notes[k] if k < len(notes) else None
            cells.append({"note": note, "at": at == (v["name"], place), "map": [v["name"], place]})
        rows.append({"level": place, "break": place not in levels, "cells": cells})
    return {"variants": variants, "rows": rows}


def live(replies: Replies, mode: str, error: str | None = None) -> dict[str, Any]:
    """The page Live: the connections, each with a light (`up`, `warn` or `off`) and
    its words, the scenes of the set, and what "Set up" offers (#340)."""
    alive = mode != "offline"
    can = usable(replies, mode)
    chosen = _one(replies, "set") if mode not in ("offline", "other-preset") else None
    bar = _int(_one(replies, "bar")) if mode == "playing" else None
    return {
        "connections": [
            _engine_line(alive),
            _pads_line(replies, mode),
            _clock_line(replies, mode, bar),
            _tempo_line(replies, mode),
            _set_line(replies, mode),
            _starts_line(replies, mode),
        ],
        "scenes": _scenes(replies, mode),
        "note": "The engine cannot see inside Live: this page shows what the engine sent,"
        " not which scene Live plays.",
        "setup": {
            "sets": _set_names(replies) if mode not in ("offline", "other-preset") else [],
            "chosen": str(chosen) if chosen is not None else None,
            "set": can["set"],
            "map": can["learn-start"],
            "resend": can["resend"],
            "note": "Put Live in MIDI map mode first: outside it, a note that is already"
            " mapped starts its scene.",
        },
        "error": error,
    }


# Controls (#340)

CONTROLS = ("set", "role", "learn-start", "resend")
"""The controls of `play-set` the screen may send; the engine decides whether each is
allowed, as for any front end."""

ROLE_PADS = _READ
"""The pads a role can be given from the page: 1 to 14."""


def _set_names(replies: Replies) -> list[str]:
    return [str(s) for s in _get(replies, "sets") or [] if s != "-"]


def _places(replies: Replies) -> list[str]:
    """The levels, then the break when the set has one."""
    brk = _one(replies, "break")
    return [*_levels(replies), *([str(brk)] if brk is not None else [])]


def usable(replies: Replies, mode: str) -> dict[str, dict[str, Any]]:
    """For each control of `CONTROLS`, whether it can be used now (`ok`) and, if not,
    why in a few words (`why`): the engine refuses `set`, `role` and `learn-start`
    while the clock runs, and `resend` while it does not."""
    if mode == "offline":
        return {name: _can("the engine does not answer") for name in CONTROLS}
    if mode == "other-preset":
        return {name: _can("play-set is not loaded") for name in CONTROLS}
    clock = replies.get("/mpciml/clock") or []
    status = str(clock[0]) if clock else "-"
    running = mode == "playing" or status == "running"
    no_clock = _one(replies, "clock") == "needs-clock" or status == "off"
    chosen = _one(replies, "set") is not None
    stop = "stop Live first" if running else None
    needs = "no set chosen" if not chosen else "start the engine with --clock" if no_clock else None
    return {
        "set": _can(stop or (None if _set_names(replies) else "no set files in sets/")),
        "role": _can(stop),
        "learn-start": _can(needs or stop),
        "resend": _can(needs or (None if running else "start Live first")),
    }


def _can(why: str | None) -> dict[str, Any]:
    return {"ok": why is None, "why": why or ""}


def control(replies: Replies, name: str, args: Sequence[Any]) -> tuple[str, list[int | str]]:
    """The address and arguments of the control `name` with `args`, checked against the
    replies kept: `set <name>`, `role <pad 1-14> <role>`, `learn-start <variant>
    <level-or-break>` or `resend`; raises `ValueError` for anything else."""
    if name not in CONTROLS:
        raise ValueError(f"not a control the screen sends: {name!r}")
    args = list(args)
    count = {"set": 1, "role": 2, "learn-start": 2, "resend": 0}[name]
    if len(args) != count:
        raise ValueError(f"{name} takes {count} arguments, got {len(args)}")
    if name == "set":
        if args[0] not in _set_names(replies):
            raise ValueError(f"no set named {args[0]!r}")
    elif name == "role":
        pad, role = args
        if isinstance(pad, bool) or not isinstance(pad, int) or pad not in ROLE_PADS:
            raise ValueError(f"expected a pad 1-{ROLE_PADS[-1]}, got {pad!r}")
        if role not in _KINDS:
            raise ValueError(f"expected one of {', '.join(_KINDS)}, got {role!r}")
    elif name == "learn-start":
        variant, place = args
        if variant not in [v["name"] for v in _variants(replies)]:
            raise ValueError(f"no variant named {variant!r}")
        if place not in _places(replies):
            raise ValueError(f"no level or break named {place!r}")
    return _PREFIX + name, args
