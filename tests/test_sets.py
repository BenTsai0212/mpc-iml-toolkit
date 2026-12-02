"""Set files: every field, the example and `python -m mpc_iml.sets check` (#297, ADR 0016)."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from mpc_iml.content import ContentError
from mpc_iml.ensemble import DEFAULT_ROLES
from mpc_iml.grooves.feel import MOVES
from mpc_iml.sets import CHANNEL, SET_SETTINGS, Cell, Variant, line, main, parse_set, read_set

EXAMPLE = Path(__file__).parent.parent / "examples" / "sets" / "harbour-lights.json"

SET: dict[str, Any] = {
    "format": "mpc-iml-set",
    "format_version": 1,
    "name": "test-set",
    "title": "Test set",
    "description": "Hand-written for the tests.",
    "tempo": 90,
    "channel": 10,
    "levels": ["intro", "verse", "chorus"],
    "break": "breakdown",
    "variants": [
        {"name": "home"},
        {"name": "slow", "title": "Slow", "move": "half-time"},
        {"name": "club", "move": "four-on-the-floor"},
    ],
    "starts": {
        "home": {"intro": 36, "verse": 37, "chorus": 38, "breakdown": 39},
        "slow": {"intro": 40, "verse": 41, "chorus": 42, "breakdown": 43},
        "club": {"intro": 44, "verse": 45, "chorus": 46, "breakdown": 47},
    },
}


def changed(**fields: Any) -> dict[str, Any]:
    data = copy.deepcopy(SET)
    for key, value in fields.items():
        if value is ...:
            del data[key]
        else:
            data[key] = value
    return data


def refused(data: Any, *words: str) -> str:
    with pytest.raises(ContentError) as error:
        parse_set(data, "test-set.json")
    message = str(error.value)
    assert message.startswith("test-set.json: "), message
    for word in words:
        assert word in message, message
    return message


def test_a_full_set_is_read() -> None:
    found = parse_set(SET, "test-set.json")
    assert found.name == "test-set"
    assert found.title == "Test set"
    assert found.description == "Hand-written for the tests."
    assert found.tempo == 90.0
    assert found.channel == 10
    assert found.levels == ("intro", "verse", "chorus")
    assert found.break_ == "breakdown"
    assert found.variants == (
        Variant("home", "Home", None),
        Variant("slow", "Slow", "half-time"),
        Variant("club", "Club", "four-on-the-floor"),
    )
    assert found.home.name == "home"
    assert found.variant("club").move == "four-on-the-floor"
    assert found.cell("slow", "chorus") == Cell("slow", "chorus", 42)
    assert found.cell("home", "breakdown") == Cell("home", "breakdown", 39)
    assert [c.note for c in found.cells()] == list(range(36, 48))
    assert found.origin == "test-set.json"


def test_optional_fields_take_their_defaults() -> None:
    data = changed(description=..., channel=..., **{"break": ...})
    for notes in data["starts"].values():
        del notes["breakdown"]
    found = parse_set(data)
    assert found.description == ""
    assert found.channel == CHANNEL == 16
    assert found.break_ is None
    assert len(found.cells()) == 9
    assert found.roles == DEFAULT_ROLES and not found.named_roles


def test_the_example_is_valid() -> None:
    found = read_set(EXAMPLE)
    assert found.levels == ("verse", "chorus")
    assert [v.move for v in found.variants] == [None, "half-time"]
    assert found.break_ is None
    assert found.channel == 16


@pytest.mark.parametrize(
    "field", ["format", "format_version", "name", "title", "tempo", "levels", "variants", "starts"]
)
def test_a_missing_field_is_refused(field: str) -> None:
    refused(changed(**{field: ...}), field, "is required")


def test_not_an_object_and_unknown_fields_are_refused() -> None:
    refused([], "not a JSON object")
    refused(changed(preset="ensemble"), "unknown field 'preset'")


@pytest.mark.parametrize(
    ("fields", "words"),
    [
        ({"format": "mpc-iml-band"}, ("format", "mpc-iml-set")),
        ({"format_version": 2}, ("format_version",)),
        ({"format_version": True}, ("format_version",)),
        ({"name": "Test Set"}, ("name", "not a name")),
        ({"name": 3}, ("name", "not a name")),
        ({"title": 3}, ("title", "text")),
        ({"description": None}, ("description", "text")),
        ({"tempo": "fast"}, ("tempo",)),
        ({"tempo": True}, ("tempo",)),
        ({"tempo": 19}, ("tempo", "20-300")),
        ({"tempo": 301}, ("tempo", "20-300")),
        ({"tempo": float("nan")}, ("tempo",)),
        ({"channel": "16"}, ("channel",)),
        ({"channel": 1.0}, ("channel",)),
        ({"channel": 0}, ("channel", "1-16")),
        ({"channel": 17}, ("channel", "1-16")),
    ],
)
def test_wrong_header_values_are_refused(fields: dict[str, Any], words: tuple[str, ...]) -> None:
    refused(changed(**fields), *words)


def test_the_ends_of_the_ranges_are_accepted() -> None:
    assert parse_set(changed(tempo=20, channel=1)).channel == 1
    assert parse_set(changed(tempo=300.0, channel=16)).tempo == 300.0


@pytest.mark.parametrize(
    ("levels", "words"),
    [
        ("verse", ("levels", "2-4")),
        (["verse"], ("levels", "2-4")),
        (["a", "b", "c", "d", "e"], ("levels", "2-4")),
        (["intro", 2], ("levels[1]", "not a name")),
        (["intro", "Verse"], ("levels[1]", "not a name")),
        (["intro", "intro"], ("levels[1]", "already a level")),
    ],
)
def test_wrong_levels_are_refused(levels: Any, words: tuple[str, ...]) -> None:
    refused(changed(levels=levels), *words)


def test_four_levels_are_accepted() -> None:
    data = changed(levels=["intro", "verse", "chorus", "peak"])
    for i, notes in enumerate(data["starts"].values()):
        notes["peak"] = 100 + i
    assert parse_set(data).levels[-1] == "peak"


def test_a_break_that_is_also_a_level_is_refused() -> None:
    refused(changed(**{"break": "verse"}), "break", "also a level")
    refused(changed(**{"break": 5}), "break", "not a name")


@pytest.mark.parametrize(
    ("variants", "words"),
    [
        ({"name": "home"}, ("variants", "1-6")),
        ([], ("variants", "1-6")),
        (
            [{"name": "home"}] + [{"name": f"v{i}", "move": m} for i, m in enumerate(MOVES)],
            ("1-6",),
        ),
        (["home"], ("variants[0]", "object")),
        ([{"title": "Home"}], ("variants[0]", "name is required")),
        ([{"name": "home", "colour": "red"}], ("variants[0]", "unknown field 'colour'")),
        ([{"name": "home", "title": 1}], ("variants[0].title", "text")),
        ([{"name": "home", "move": "half-time"}], ("variants[0]", "home and has no move")),
        ([{"name": "home"}, {"name": "slow"}], ("variants[1]", "move is required")),
        (
            [{"name": "home"}, {"name": "swung", "move": "swing"}],
            ("variants[1].move", "'swing'", "not a move"),
        ),
        ([{"name": "home"}, {"name": "slow", "move": 1}], ("variants[1].move", "not a move")),
        (
            [{"name": "home"}, {"name": "home", "move": "half-time"}],
            ("variants[1]", "two variants"),
        ),
        (
            [
                {"name": "home"},
                {"name": "slow", "move": "half-time"},
                {"name": "slower", "move": "half-time"},
            ],
            ("variants[2].move", "'half-time' already leads to 'slow'"),
        ),
    ],
)
def test_wrong_variants_are_refused(variants: Any, words: tuple[str, ...]) -> None:
    refused(changed(variants=variants), *words)


def test_six_variants_and_one_variant_are_accepted() -> None:
    six = [{"name": "home"}] + [{"name": f"v{i}", "move": m} for i, m in enumerate(MOVES[:5])]
    starts = {
        v["name"]: {
            "intro": 10 * i,
            "verse": 10 * i + 1,
            "chorus": 10 * i + 2,
            "breakdown": 10 * i + 3,
        }
        for i, v in enumerate(six)
    }
    assert len(parse_set(changed(variants=six, starts=starts)).variants) == 6
    one = parse_set(changed(variants=[{"name": "home"}], starts={"home": SET["starts"]["home"]}))
    assert [v.name for v in one.variants] == ["home"]


def starts(**changes: Any) -> dict[str, Any]:
    data = copy.deepcopy(SET["starts"])
    for where, value in changes.items():
        variant, _, place = where.partition("__")
        if value is ...:
            del data[variant][place]
        else:
            data[variant][place] = value
    return data


@pytest.mark.parametrize(
    ("value", "words"),
    [
        ([36, 37], ("starts", "map each variant")),
        ({**SET["starts"], "fast": {}}, ("starts", "'fast' is not a variant")),
        (
            {"home": SET["starts"]["home"], "slow": SET["starts"]["slow"]},
            ("starts", "club is required"),
        ),
        ({**SET["starts"], "slow": [40, 41]}, ("starts.slow", "map each level")),
        (starts(slow__chorus=...), ("starts.slow.chorus is required",)),
        (starts(slow__breakdown=...), ("starts.slow.breakdown is required",)),
        (starts(slow__outro=50), ("starts.slow", "'outro' is not a level or the break")),
        (starts(slow__chorus="42"), ("starts.slow.chorus", "note number")),
        (starts(slow__chorus=42.0), ("starts.slow.chorus", "note number")),
        (starts(slow__chorus=True), ("starts.slow.chorus", "note number")),
        (starts(slow__chorus=-1), ("starts.slow.chorus", "0-127")),
        (starts(slow__chorus=128), ("starts.slow.chorus", "0-127")),
        (starts(slow__chorus=37), ("starts.slow.chorus", "note 37 is also starts.home.verse")),
        (starts(home__verse=36), ("starts.home.verse", "note 36 is also starts.home.intro")),
    ],
)
def test_wrong_starts_are_refused(value: Any, words: tuple[str, ...]) -> None:
    refused(changed(starts=value), *words)


def test_the_ends_of_the_note_range_are_accepted() -> None:
    found = parse_set(changed(starts=starts(home__intro=0, club__breakdown=127)))
    assert found.cell("home", "intro").note == 0
    assert found.cell("club", "breakdown").note == 127


def test_the_file_name_must_equal_the_name(tmp_path: Path) -> None:
    path = tmp_path / "other.json"
    path.write_text(json.dumps(SET), encoding="utf-8")
    with pytest.raises(ContentError, match="file name must equal the name 'test-set'"):
        read_set(path)
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    with pytest.raises(ContentError, match="broken.json: cannot read"):
        read_set(broken)


def test_line() -> None:
    assert line(parse_set(SET)) == (
        "set 'test-set': levels intro < verse < chorus; break breakdown;"
        " variants home (home), slow (half-time), club (four-on-the-floor); channel 10, 90 BPM"
    )


def test_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "test-set.json"
    good.write_text(json.dumps(SET), encoding="utf-8")
    assert main(["check", str(EXAMPLE), str(good)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        f"{EXAMPLE}: ok, set 'harbour-lights': levels verse < chorus;"
        " variants home (home), slow (half-time); channel 16, 92 BPM",
        f"{good}: ok, {line(parse_set(SET))}",
    ]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(changed(name="bad", tempo=500)), encoding="utf-8")
    assert main(["check", str(good), str(bad)]) == 1
    captured = capsys.readouterr()
    assert captured.out.splitlines() == [f"{good}: ok, {line(parse_set(SET))}"]
    assert captured.err == f"error: {bad}: tempo must be a number of BPM, 20-300, got 500\n"


def test_roles_name_the_pads_of_kick_snare_and_hat() -> None:
    found = parse_set(changed(roles={"kick": [1, 5], "snare": [3], "hat": [7, 14]}))
    assert found.named_roles
    assert len(found.roles) == 16
    assert found.roles[:8] == ("kick", "other", "snare", "other", "kick", "other", "hat", "other")
    assert found.roles[13] == "hat"
    assert found.roles[14:] == ("other", "other")
    assert parse_set(changed(roles={})).roles == ("other",) * 16
    assert parse_set(changed(roles={"snare": []})).roles == ("other",) * 16


@pytest.mark.parametrize(
    ("roles", "words"),
    [
        ([1, 2], ("roles must map",)),
        ({"kick": [0]}, ("roles.kick", "pad 0", "1-14")),
        ({"hat": [15]}, ("roles.hat", "pad 15", "1-14")),
        ({"kick": [1], "snare": [2, 1]}, ("roles.snare", "pad 1 is also roles.kick")),
        ({"kick": [1, 1]}, ("roles.kick", "pad 1 is also roles.kick")),
        ({"tom": [9]}, ("roles", "'tom' is not a role", "kick, snare, hat")),
        ({"other": [9]}, ("'other' is not a role",)),
        ({"kick": 1}, ("roles.kick", "list of pad numbers")),
        ({"kick": [1.0]}, ("roles.kick", "list of pad numbers")),
        ({"kick": ["1"]}, ("roles.kick", "list of pad numbers")),
        ({"kick": [True]}, ("roles.kick", "list of pad numbers")),
    ],
)
def test_wrong_roles_are_refused(roles: Any, words: tuple[str, ...]) -> None:
    refused(changed(roles=roles), *words)


def test_line_and_check_print_the_roles_of_a_set_that_names_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    named = changed(roles={"kick": [1, 5], "snare": [3], "hat": [7]})
    assert line(parse_set(named)).endswith("channel 10, 90 BPM; roles kick 1 5, snare 3, hat 7")
    assert line(parse_set(changed(roles={"kick": [1]}))).endswith("; roles kick 1, snare -, hat -")
    path = tmp_path / "test-set.json"
    path.write_text(json.dumps(named), encoding="utf-8")
    assert main(["check", str(path)]) == 0
    assert capsys.readouterr().out.rstrip().endswith("roles kick 1 5, snare 3, hat 7")


def test_varied_is_a_move_a_variant_may_name() -> None:
    """#320: playing around the groove."""
    variants = [{"name": "home"}, {"name": "around", "move": "varied"}]
    found = parse_set(
        changed(
            variants=variants,
            starts={
                "home": SET["starts"]["home"],
                "around": {"intro": 50, "verse": 51, "chorus": 52, "breakdown": 53},
            },
        )
    )
    assert found.variant("around").move == "varied"
    refused(changed(variants=[{"name": "home"}, {"name": "x", "move": "swing"}]), "varied")


def test_settings_name_controls_of_play_set() -> None:
    assert SET_SETTINGS == (
        "down",
        "fill-bars",
        "fill-hits",
        "gate",
        "gate-bars",
        "half-time",
        "meter-bars",
        "sparse-hits",
        "fill-more",
    )
    found = parse_set(changed(settings={"sparse-hits": 5, "down": "sparse"}))
    assert found.named_settings
    assert list(found.settings.items()) == [("down", "sparse"), ("sparse-hits", 5)]
    every = {
        "down": "sparse",
        "fill-bars": "any",
        "fill-hits": 3,
        "gate": "off",
        "gate-bars": 1,
        "half-time": "level",
        "meter-bars": 2,
        "sparse-hits": 0,
        "fill-more": 8,
    }
    assert parse_set(changed(settings=every)).settings == every
    empty = parse_set(changed(settings={}))
    assert empty.named_settings and empty.settings == {}
    without = parse_set(SET)
    assert not without.named_settings and without.settings == {}


KEYS = "keys: down, fill-bars, fill-hits, gate, gate-bars, half-time, meter-bars, sparse-hits"


@pytest.mark.parametrize(
    ("settings", "words"),
    [
        ([1, 2], ("settings must map", KEYS)),
        ({"shift-ms": 10}, ("settings: 'shift-ms' is not a setting", KEYS + ", fill-more")),
        ({"down": "up"}, ("settings.down: 'up' is refused", "one of fill, sparse", KEYS)),
        ({"down": 1}, ("settings.down: 1 is refused: text", KEYS)),
        ({"fill-bars": "first"}, ("settings.fill-bars: 'first'", KEYS)),
        ({"gate": "none"}, ("settings.gate: 'none'", KEYS)),
        ({"half-time": "beat"}, ("settings.half-time: 'beat'", KEYS)),
        ({"fill-hits": -1}, ("settings.fill-hits: -1", "at least 0", KEYS)),
        ({"sparse-hits": "5"}, ("settings.sparse-hits: '5'", "a whole number", KEYS)),
        ({"sparse-hits": 2.5}, ("settings.sparse-hits: 2.5", "a whole number", KEYS)),
        ({"sparse-hits": True}, ("settings.sparse-hits: True", "a whole number", KEYS)),
        ({"meter-bars": 0}, ("settings.meter-bars: 0", "meter-bars must be at least 1", KEYS)),
        ({"meter-bars": 2}, ("settings.meter-bars: 2", "gate-bars must be 0 to meter-bars", KEYS)),
        ({"gate-bars": 9}, ("settings.gate-bars: 9", "gate-bars must be 0 to meter-bars", KEYS)),
        (
            {"gate-bars": 6, "meter-bars": 5},
            ("settings.gate-bars: 6", "gate-bars must be 0 to meter-bars", KEYS),
        ),
        ({"fill-more": 9}, ("settings.fill-more: 9", "fill-more must be 0 to 8", KEYS)),
        ({"fill-more": -1}, ("settings.fill-more: -1", KEYS)),
    ],
)
def test_wrong_settings_are_refused(settings: Any, words: tuple[str, ...]) -> None:
    refused(changed(settings=settings), *words)


def test_settings_together_are_checked_together() -> None:
    found = parse_set(changed(settings={"meter-bars": 2, "gate-bars": 1}))
    assert found.settings == {"gate-bars": 1, "meter-bars": 2}


def test_line_and_check_print_the_settings_of_a_set_that_names_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    named = changed(roles={"kick": [1]}, settings={"sparse-hits": 5, "down": "sparse"})
    assert line(parse_set(named)).endswith(
        "; roles kick 1, snare -, hat -; settings down sparse, sparse-hits 5"
    )
    assert line(parse_set(changed(settings={}))).endswith("90 BPM; settings -")
    assert "settings" not in line(parse_set(SET))
    path = tmp_path / "test-set.json"
    path.write_text(json.dumps(named), encoding="utf-8")
    assert main(["check", str(path)]) == 0
    assert capsys.readouterr().out.rstrip().endswith("; settings down sparse, sparse-hits 5")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(changed(name="bad", settings={"down": "up"})), encoding="utf-8")
    assert main(["check", str(bad)]) == 1
    assert "settings.down: 'up' is refused" in capsys.readouterr().err


# The time of home (#326)


def test_home_names_the_time_of_home() -> None:
    found = parse_set(changed(home={"time": "normal"}))
    assert (found.home_time, found.home_four_on_floor) == ("normal", False)
    found = parse_set(changed(home={"time": "double", "four-on-the-floor": False}))
    assert (found.home_time, found.home_four_on_floor) == ("double", False)
    club = [{"name": "home"}, {"name": "slow", "move": "half-time"}]
    starts = {k: v for k, v in SET["starts"].items() if k != "club"}
    found = parse_set(
        changed(home={"time": "normal", "four-on-the-floor": True}, variants=club, starts=starts)
    )
    assert (found.home_time, found.home_four_on_floor) == ("normal", True)
    without = parse_set(SET)
    assert (without.home_time, without.home_four_on_floor) == (None, False)


@pytest.mark.parametrize(
    ("home", "words"),
    [
        ("normal", ("home must be an object", "'normal'")),
        ({}, ("home.time is required", "normal, half, double")),
        ({"time": "other"}, ("home.time: 'other' is not a time", "normal, half, double")),
        ({"time": "slow"}, ("home.time: 'slow' is not a time",)),
        ({"time": 1}, ("home.time: 1 is not a time",)),
        ({"time": "normal", "swing": 1}, ("home: unknown field 'swing'", "four-on-the-floor")),
        (
            {"time": "normal", "four-on-the-floor": "yes"},
            ("home.four-on-the-floor must be true or false, got 'yes'",),
        ),
        (
            {"time": "normal", "four-on-the-floor": 1},
            ("home.four-on-the-floor must be true or false, got 1",),
        ),
    ],
)
def test_a_wrong_home_is_refused(home: Any, words: tuple[str, ...]) -> None:
    refused(changed(home=home), *words)


@pytest.mark.parametrize(
    ("home", "variants", "words"),
    [
        (
            {"time": "half"},
            [{"name": "home"}, {"name": "slow", "move": "half-time"}],
            ("variants[1]: 'slow' can never be reached", "'half-time'", "home's time is half"),
        ),
        (
            {"time": "double"},
            [{"name": "home"}, {"name": "slow", "move": "double-time"}],
            ("variants[1]: 'slow' can never be reached", "'double-time'", "home's time is double"),
        ),
        (
            {"time": "normal", "four-on-the-floor": True},
            [{"name": "home"}, {"name": "slow", "move": "four-on-the-floor"}],
            ("variants[1]: 'slow'", "'four-on-the-floor'", "home is four on the floor"),
        ),
    ],
)
def test_a_variant_that_home_can_never_reach_is_refused(
    home: dict[str, Any], variants: list[dict[str, Any]], words: tuple[str, ...]
) -> None:
    starts = {"home": SET["starts"]["home"], "slow": SET["starts"]["slow"]}
    refused(changed(home=home, variants=variants, starts=starts), *words)


def test_line_and_check_print_the_home_of_a_set_that_names_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    named = changed(home={"time": "normal"}, roles={"kick": [1]})
    assert line(parse_set(named)).endswith("90 BPM; home normal; roles kick 1, snare -, hat -")
    variants = [{"name": "home"}, {"name": "slow", "move": "half-time"}]
    starts = {"home": SET["starts"]["home"], "slow": SET["starts"]["slow"]}
    floor = changed(
        home={"time": "half", "four-on-the-floor": True},
        variants=[*variants[:1], {"name": "slow", "move": "double-time"}],
        starts=starts,
    )
    assert line(parse_set(floor)).endswith("90 BPM; home half, four on the floor")
    assert "; home " not in line(parse_set(SET))
    path = tmp_path / "test-set.json"
    path.write_text(json.dumps(named), encoding="utf-8")
    assert main(["check", str(path)]) == 0
    assert "; home normal; roles" in capsys.readouterr().out
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps(changed(name="bad", home={"time": "half"}, variants=variants, starts=starts)),
        encoding="utf-8",
    )
    assert main(["check", str(bad)]) == 1
    assert "variants[1]: 'slow' can never be reached" in capsys.readouterr().err
