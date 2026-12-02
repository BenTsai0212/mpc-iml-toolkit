"""Set files: the layout of a Live set as a map of levels and variants (#297, ADR 0016,
RFC 0007 step 2).

A set file is written by the musician and kept on their machine (for the engine:
`<folder>/sets/<name>.json`). Up and down are **levels** of energy, in order from the
lowest; left and right are **variants** of the same song. The first variant is home;
every other variant is reached by a move of the drums (`grooves.feel.MOVES`). Each
cell of the map (a level, or the break, in a variant) is started by a MIDI note the
musician maps to a scene in Live:

    {"format": "mpc-iml-set", "format_version": 1, "name": "harbour-lights",
     "title": "Harbour lights", "tempo": 92, "channel": 16,
     "levels": ["verse", "chorus"], "break": "breakdown",
     "variants": [{"name": "home"}, {"name": "slow", "move": "half-time"}],
     "starts": {"home": {"verse": 36, "chorus": 37, "breakdown": 38},
                "slow": {"verse": 40, "chorus": 41, "breakdown": 42}},
     "roles": {"kick": [1], "snare": [3], "hat": [7]}}

The optional `roles` says which pads of the set's drum rack are the kick, the snare
and the hat (pads 1 to 14; a pad not listed is `other`); without it a set uses
`ensemble.DEFAULT_ROLES` (#308).

The optional `settings` says how the set is played (#324): an object whose keys are
controls of `play-set` (`SET_SETTINGS`: the fields of `setmap.Settings`, by their
control names in `SETTINGS`, and `fill-more`), for example
`"settings": {"down": "sparse", "sparse-hits": 5}`. A key that is not one of them, or a
value the control of that name would refuse (alone, or together with the others, as
`setmap.Settings` checks), is an error of the file. `shift-ms` is not one of them: it
belongs to the machine, not to the set. Choosing the set in `play-set` gives each of
them the file's value, or its default when the file does not name it.

The optional `home` says what home is played in (#326): an object with `time`
(required: `normal`, `half` or `double`; `HOME_TIMES`) and `four-on-the-floor`
(optional, `true` or `false`, `false` when it is not there), for example
`"home": {"time": "normal"}`. Then the map takes home's `time` and `four_on_floor` from
the file instead of from the first feel the drums hold (`setmap`, rule 1). A variant
whose move can never happen from that home (`half-time` from `half`, `double-time`
from `double`, `four-on-the-floor` from a home with four on the floor) is an error of
the file. Without `home` the map reads it from the drums as before.

Nothing here sends anything or reads the drums; `ensemble` does not import it.

    python -m mpc_iml.sets check <file>…
"""

import argparse
import json
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mpc_iml.content import _NAME, ContentError, _fail
from mpc_iml.ensemble import DEFAULT_ROLES
from mpc_iml.grooves.feel import MOVES

__all__ = [
    "CHANNEL",
    "FILL_MORE",
    "HOME_TIMES",
    "LEVELS",
    "NOTES",
    "ROLE_PADS",
    "SETTINGS",
    "SET_FORMAT",
    "SET_SETTINGS",
    "TEMPO_RANGE",
    "VARIANTS",
    "Cell",
    "SetFile",
    "Variant",
    "home_text",
    "line",
    "main",
    "parse_set",
    "read_set",
    "role_text",
    "settings_text",
]

SET_FORMAT = "mpc-iml-set"
TEMPO_RANGE = (20, 300)
"""The tempos a set may give, in BPM; for the reader, the engine follows the clock."""
CHANNEL = 16
"""The MIDI channel of the starts when the file names none."""
LEVELS = (2, 4)
"""The fewest and the most levels."""
VARIANTS = (1, 6)
"""The fewest and the most variants."""
NOTES = (0, 127)
ROLE_PADS = (1, 14)
"""The pads a set's `roles` may name; pads 15 and 16 are never read as drums."""
_ROLES = ("kick", "snare", "hat")
HOME_TIMES = ("normal", "half", "double")
"""The `time` a set's `home` may name; not `other` (#326)."""
_HOME = ("time", "four-on-the-floor")
_NEVER = {"half-time": "half", "double-time": "double"}
"""The moves that can never happen from a home of that `time`."""

SETTINGS = {
    "down": "down",
    "fill-bars": "fill_bars",
    "fill-hits": "fill_hits",
    "gate": "gate",
    "gate-bars": "gate_bars",
    "half-time": "half_time",
    "meter-bars": "meter_bars",
    "sparse-hits": "sparse_hits",
}
"""The controls of `play-set` (and its state replies) of the fields of
`setmap.Settings`."""
FILL_MORE = (0, 8)
"""The lowest and highest `fill-more` of `play-set`."""
SET_SETTINGS = (*SETTINGS, "fill-more")
"""The controls of `play-set` a set's `settings` may name; not `shift-ms` (#324)."""

_TOP: tuple[str, ...] = ("format", "format_version", "name", "title", "description", "tempo")
_TOP += ("channel", "levels", "break", "variants", "starts", "roles", "settings", "home")
_REQUIRED: tuple[str, ...] = ("format", "format_version", "name", "title", "tempo", "levels")
_REQUIRED += ("variants", "starts")
_VARIANT = ("name", "title", "move")


@dataclass(frozen=True)
class Variant:
    """A variant of the set: home (`move` is `None`) or the neighbour a move leads to."""

    name: str
    title: str
    move: str | None


@dataclass(frozen=True)
class Cell:
    """A level, or the break, in a variant, and the note that starts it."""

    variant: str
    level: str
    note: int


@dataclass(frozen=True)
class SetFile:
    """A parsed set file."""

    name: str
    title: str
    description: str
    tempo: float
    channel: int
    """1 to 16."""
    levels: tuple[str, ...]
    """From the lowest."""
    break_: str | None
    """The file's `break`, apart from the levels."""
    variants: tuple[Variant, ...]
    """Home first."""
    starts: Mapping[str, Mapping[str, int]]
    """By variant, then by level or break: the note number."""
    origin: str = ""
    roles: tuple[str, ...] = DEFAULT_ROLES
    """The role of pads 1 to 16: the file's `roles`, else `ensemble.DEFAULT_ROLES`."""
    named_roles: bool = False
    """Whether the file names `roles`."""
    settings: Mapping[str, int | str] = field(default_factory=dict)
    """The file's `settings`, by control name in the order of `SET_SETTINGS`."""
    named_settings: bool = False
    """Whether the file names `settings`."""
    home_time: str | None = None
    """The `time` of the file's `home` (`HOME_TIMES`), or `None` when the file does
    not name `home` (#326)."""
    home_four_on_floor: bool = False
    """The `four-on-the-floor` of the file's `home`."""

    @property
    def home(self) -> Variant:
        return self.variants[0]

    def variant(self, name: str) -> Variant:
        """The variant named `name`; raises `KeyError` when there is none."""
        for v in self.variants:
            if v.name == name:
                return v
        raise KeyError(name)

    def cell(self, variant: str, level: str) -> Cell:
        """The cell of `level` (or the break) in `variant`; raises `KeyError`."""
        return Cell(variant, level, self.starts[variant][level])

    def cells(self) -> tuple[Cell, ...]:
        """Every cell, by variant in file order, the levels from the lowest, then the
        break."""
        places = self.levels + ((self.break_,) if self.break_ is not None else ())
        return tuple(self.cell(v.name, place) for v in self.variants for place in places)


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _name(value: Any, origin: str, where: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise _fail(
            origin, f"{where}: {value!r} is not a name: use lower case letters, digits and hyphens"
        )
    return value


def _text(value: Any, origin: str, where: str) -> str:
    if not isinstance(value, str):
        raise _fail(origin, f"{where} must be text, got {value!r}")
    return value


def _tempo(value: Any, origin: str) -> float:
    low, high = TEMPO_RANGE
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or not low <= value <= high
    ):
        raise _fail(origin, f"tempo must be a number of BPM, {low}-{high}, got {value!r}")
    return float(value)


def _channel(value: Any, origin: str) -> int:
    if not _whole(value) or not 1 <= value <= 16:
        raise _fail(origin, f"channel must be a MIDI channel, 1-16, got {value!r}")
    return int(value)


def _levels(value: Any, origin: str) -> tuple[str, ...]:
    low, high = LEVELS
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise _fail(origin, f"levels must be a list of {low}-{high} names, from the lowest")
    levels: list[str] = []
    for i, entry in enumerate(value):
        name = _name(entry, origin, f"levels[{i}]")
        if name in levels:
            raise _fail(origin, f"levels[{i}]: {name!r} is already a level")
        levels.append(name)
    return tuple(levels)


def _break(value: Any, origin: str, levels: Sequence[str]) -> str:
    name = _name(value, origin, "break")
    if name in levels:
        raise _fail(origin, f"break: {name!r} is also a level; the break is apart from them")
    return name


def _variant(value: Any, origin: str, where: str, home: bool) -> Variant:
    if not isinstance(value, dict):
        raise _fail(origin, f"{where} must be an object")
    for key in value:
        if key not in _VARIANT:
            raise _fail(origin, f"{where}: unknown field {key!r}; fields: {', '.join(_VARIANT)}")
    if "name" not in value:
        raise _fail(origin, f"{where}: name is required")
    name = _name(value["name"], origin, f"{where}.name")
    title = _text(value.get("title", name.capitalize()), origin, f"{where}.title")
    move = value.get("move")
    if home:
        if "move" in value:
            raise _fail(origin, f"{where}: the first variant is home and has no move")
        return Variant(name, title, None)
    if "move" not in value:
        raise _fail(origin, f"{where}: move is required: the move that leads to this variant")
    if not isinstance(move, str) or move not in MOVES:
        raise _fail(origin, f"{where}.move: {move!r} is not a move; moves: {', '.join(MOVES)}")
    return Variant(name, title, move)


def _variants(value: Any, origin: str) -> tuple[Variant, ...]:
    low, high = VARIANTS
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise _fail(origin, f"variants must be a list of {low}-{high} variants, home first")
    variants: list[Variant] = []
    for i, entry in enumerate(value):
        where = f"variants[{i}]"
        variant = _variant(entry, origin, where, home=i == 0)
        for other in variants:
            if other.name == variant.name:
                raise _fail(origin, f"{where}: two variants are named {variant.name!r}")
            if variant.move is not None and other.move == variant.move:
                raise _fail(
                    origin,
                    f"{where}.move: {variant.move!r} already leads to {other.name!r}",
                )
        variants.append(variant)
    return tuple(variants)


def _starts(
    value: Any, origin: str, variants: Sequence[Variant], places: Sequence[str]
) -> dict[str, dict[str, int]]:
    if not isinstance(value, dict):
        raise _fail(origin, "starts must map each variant to the notes of its levels")
    names = [v.name for v in variants]
    for key in value:
        if key not in names:
            raise _fail(origin, f"starts: {key!r} is not a variant; variants: {', '.join(names)}")
    low, high = NOTES
    starts: dict[str, dict[str, int]] = {}
    seen: dict[int, str] = {}
    for name in names:
        if name not in value:
            raise _fail(origin, f"starts: {name} is required: every variant has its starts")
        entry = value[name]
        if not isinstance(entry, dict):
            raise _fail(origin, f"starts.{name} must map each level to a note number")
        for key in entry:
            if key not in places:
                raise _fail(
                    origin,
                    f"starts.{name}: {key!r} is not a level or the break; places: "
                    + ", ".join(places),
                )
        notes: dict[str, int] = {}
        for place in places:
            where = f"starts.{name}.{place}"
            if place not in entry:
                raise _fail(origin, f"{where} is required")
            note = entry[place]
            if not _whole(note) or not low <= note <= high:
                raise _fail(origin, f"{where} must be a note number, {low}-{high}, got {note!r}")
            if note in seen:
                raise _fail(origin, f"{where}: note {note} is also {seen[note]}")
            seen[note] = where
            notes[place] = note
        starts[name] = notes
    return starts


def _roles(value: Any, origin: str) -> tuple[str, ...]:
    if not isinstance(value, dict):
        raise _fail(origin, "roles must map kick, snare and hat to lists of pad numbers")
    roles = ["other"] * len(DEFAULT_ROLES)
    seen: dict[int, str] = {}
    low, high = ROLE_PADS
    for role, pads in value.items():
        if role not in _ROLES:
            raise _fail(origin, f"roles: {role!r} is not a role; roles: {', '.join(_ROLES)}")
        where = f"roles.{role}"
        if not isinstance(pads, list) or not all(_whole(pad) for pad in pads):
            raise _fail(origin, f"{where} must be a list of pad numbers, got {pads!r}")
        for pad in pads:
            if not low <= pad <= high:
                raise _fail(origin, f"{where}: pad {pad} is not a pad {low}-{high}")
            if pad in seen:
                raise _fail(origin, f"{where}: pad {pad} is also roles.{seen[pad]}")
            seen[pad] = role
            roles[pad - 1] = role
    return tuple(roles)


def _home(value: Any, origin: str) -> tuple[str, bool]:
    if not isinstance(value, dict):
        raise _fail(
            origin, f"home must be an object with time and four-on-the-floor, got {value!r}"
        )
    for key in value:
        if key not in _HOME:
            raise _fail(origin, f"home: unknown field {key!r}; fields: {', '.join(_HOME)}")
    if "time" not in value:
        raise _fail(origin, f"home.time is required: one of {', '.join(HOME_TIMES)}")
    time = value["time"]
    if not isinstance(time, str) or time not in HOME_TIMES:
        raise _fail(origin, f"home.time: {time!r} is not a time; times: {', '.join(HOME_TIMES)}")
    floor = value.get("four-on-the-floor", False)
    if not isinstance(floor, bool):
        raise _fail(origin, f"home.four-on-the-floor must be true or false, got {floor!r}")
    return time, floor


def _never(variants: Sequence[Variant], origin: str, time: str, floor: bool) -> None:
    """Fail on the first variant whose move can never happen from home (#326)."""
    for i, v in enumerate(variants):
        if v.move in _NEVER and _NEVER[v.move] == time:
            why = f"home's time is {time}"
        elif v.move == "four-on-the-floor" and floor:
            why = "home is four on the floor"
        else:
            continue
        raise _fail(
            origin,
            f"variants[{i}]: {v.name!r} can never be reached: its move {v.move!r}"
            f" can never happen when {why}",
        )


def _refused(origin: str, key: str, value: Any, why: str) -> ContentError:
    return _fail(
        origin,
        f"settings.{key}: {value!r} is refused: {why}; keys: {', '.join(SET_SETTINGS)}",
    )


def _settings_check(values: Mapping[str, int | str]) -> str | None:
    """Why `setmap.Settings` refuses `values` (control names), or `None`."""
    from mpc_iml.setmap import Settings  # setmap imports this module

    try:
        Settings(**{SETTINGS[k]: v for k, v in values.items() if k in SETTINGS})  # type: ignore[arg-type]
    except ValueError as error:
        why = str(error)
        for key, name in SETTINGS.items():
            why = why.replace(name, key)
        return why
    return None


def _settings(value: Any, origin: str) -> dict[str, int | str]:
    if not isinstance(value, dict):
        raise _fail(
            origin,
            f"settings must map controls of play-set to values; keys: {', '.join(SET_SETTINGS)}",
        )
    from mpc_iml.setmap import Settings  # setmap imports this module

    defaults = Settings()
    found: dict[str, int | str] = {}
    for key, entry in value.items():
        if key not in SET_SETTINGS:
            raise _fail(
                origin, f"settings: {key!r} is not a setting; keys: {', '.join(SET_SETTINGS)}"
            )
        whole = key == "fill-more" or isinstance(getattr(defaults, SETTINGS[key]), int)
        if whole and not _whole(entry):
            raise _refused(origin, key, entry, "a whole number")
        if not whole and not isinstance(entry, str):
            raise _refused(origin, key, entry, "text")
        if key == "fill-more":
            low, high = FILL_MORE
            if not low <= entry <= high:
                raise _refused(origin, key, entry, f"fill-more must be {low} to {high}")
        found[key] = entry
    why = _settings_check(found)
    if why is not None:
        # the key the reason begins with, else the first key refused alone
        begins = (k for k in found if why.startswith(f"{k} "))
        alone = (k for k in found if _settings_check({k: found[k]}) is not None)
        named = next(begins, next(alone, next(iter(found))))
        raise _refused(origin, named, found[named], why)
    return {key: found[key] for key in SET_SETTINGS if key in found}


def parse_set(data: Any, origin: str = "set") -> SetFile:
    """Validate a set file's JSON object; raises `ContentError` naming `origin` and the
    field, for example `harbour-lights.json: variants[1].move: 'swing' is not a move`."""
    if not isinstance(data, dict):
        raise _fail(origin, "not a JSON object")
    for key in data:
        if key not in _TOP:
            raise _fail(origin, f"unknown field {key!r}")
    for key in _REQUIRED:
        if key not in data:
            raise _fail(origin, f"{key} is required")
    if data["format"] != SET_FORMAT:
        raise _fail(origin, f"format must be {SET_FORMAT!r}, got {data['format']!r}")
    version = data["format_version"]
    if not _whole(version) or version != 1:
        raise _fail(origin, f"format_version must be 1, got {version!r}")
    name = _name(data["name"], origin, "name")
    title = _text(data["title"], origin, "title")
    description = _text(data.get("description", ""), origin, "description")
    tempo = _tempo(data["tempo"], origin)
    channel = _channel(data.get("channel", CHANNEL), origin)
    levels = _levels(data["levels"], origin)
    break_ = _break(data["break"], origin, levels) if "break" in data else None
    variants = _variants(data["variants"], origin)
    places = levels + ((break_,) if break_ is not None else ())
    starts = _starts(data["starts"], origin, variants, places)
    named = "roles" in data
    roles = _roles(data["roles"], origin) if named else DEFAULT_ROLES
    named_settings = "settings" in data
    settings = _settings(data["settings"], origin) if named_settings else {}
    home_time: str | None = None
    home_floor = False
    if "home" in data:
        home_time, home_floor = _home(data["home"], origin)
        _never(variants, origin, home_time, home_floor)
    return SetFile(
        name,
        title,
        description,
        tempo,
        channel,
        levels,
        break_,
        variants,
        starts,
        origin,
        roles,
        named,
        settings,
        named_settings,
        home_time,
        home_floor,
    )


def read_set(path: Path) -> SetFile:
    """Read and validate the set file at `path`; raises `ContentError` when it cannot be
    read, is invalid, or its file name differs from its `name`."""
    origin = str(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ContentError(f"{origin}: cannot read: {error}") from error
    found = parse_set(data, origin)
    if found.name != path.stem:
        raise ContentError(f"{origin}: the file name must equal the name {found.name!r}")
    return found


def role_text(roles: Sequence[str]) -> str:
    """The pads of each of kick, snare and hat, for example `kick 1, snare 3, hat 7`
    (`-` for a role on no pad)."""
    parts = []
    for role in _ROLES:
        pads = " ".join(str(i + 1) for i, r in enumerate(roles) if r == role)
        parts.append(f"{role} {pads or '-'}")
    return ", ".join(parts)


def settings_text(settings: Mapping[str, int | str]) -> str:
    """`settings` in the words of the controls, for example `down sparse, sparse-hits 5`
    (`-` for none)."""
    return ", ".join(f"{key} {value}" for key, value in settings.items()) or "-"


def home_text(found: SetFile) -> str | None:
    """The file's `home`, for example `normal` or `half, four on the floor`; `None`
    when the file does not name it."""
    if found.home_time is None:
        return None
    return found.home_time + (", four on the floor" if found.home_four_on_floor else "")


def line(found: SetFile) -> str:
    """One line about a set: its name, levels, break and variants with their moves, and
    its home, roles and settings when the file names them."""
    levels = " < ".join(found.levels)
    variants = ", ".join(f"{v.name} ({v.move or 'home'})" for v in found.variants)
    brk = f"; break {found.break_}" if found.break_ is not None else ""
    home = home_text(found)
    home = f"; home {home}" if home is not None else ""
    roles = f"; roles {role_text(found.roles)}" if found.named_roles else ""
    settings = f"; settings {settings_text(found.settings)}" if found.named_settings else ""
    return (
        f"set {found.name!r}: levels {levels}{brk}; variants {variants};"
        f" channel {found.channel}, {found.tempo:g} BPM{home}{roles}{settings}"
    )


def _check(paths: Sequence[str]) -> int:
    failed = 0
    for path in paths:
        try:
            found = read_set(Path(path))
        except ContentError as error:
            print(f"error: {error}", file=sys.stderr)
            failed += 1
            continue
        print(f"{path}: ok, {line(found)}")
    return 1 if failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mpc_iml.sets", description="Check set files.")
    commands = parser.add_subparsers(dest="command", required=True)
    chk = commands.add_parser("check", help="validate set files")
    chk.add_argument("files", nargs="+")
    args = parser.parse_args(argv)
    return _check(args.files)


if __name__ == "__main__":
    raise SystemExit(main())
