"""The feel of a groove and the moves between two feels (#294, RFC 0007 step 1).

No I/O, standard library only, and `ensemble` does not import it: nothing that plays
changes. A later step ties each move to a variant of a set.

`feel` reads a `Pattern` (a bar, or a groove's prototype), checking in this order:

- `time`: `normal` when the snare is on step 4 or 12 (the backbeat); else `half` when
  it is on step 8; else `double` when it is on at least `DOUBLE_SNARES` of steps 2,
  6, 10 and 14; else `other`.
- `four_on_floor`: the kick on steps 0, 4, 8 and 12.
- `hats`: `16ths` when at least `HATS_16THS` hat steps are odd; else `8ths` when
  there are at least `HATS_8THS` hat steps; else `few`.
- `weight`: the value the caller passes, unchanged (`weight` is the mean velocity of
  hits, the caller leaving out pads in `CONTROL_PADS`).
- `varied` (#320): false unless the caller passes a `base` bar, the bar the musician
  keeps returning to (`play-set` keeps it). With one, the bar is varied when all of
  these hold: its `distance` from the base is at least `VARIED_STEPS`; it has at most
  one step fewer than the base (a bar that thins out is not varied); and it is not a
  different skeleton that can be told: its `time` is `other`, or its `time` and
  `four_on_floor` are those of the base (else the bar is the start of another move).

`distance` compares two bars role by role (kick, snare, hat): each step of one bar is
paired with at most one step of the same role in the other bar that is the same step
or one step away (within the bar); the distance is the number of steps left unpaired
in both bars. Two bars match when it is 0, so a bar read a step late matches.

`moves` names, in the order of `MOVES`, what `now` does that `home` does not. The
thresholds are named constants so that a later Issue can tune them on recordings.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from mpc_iml.grooves import PART_ROLES, Pattern

__all__ = [
    "DOUBLE_SNARES",
    "HATS_8THS",
    "HATS_16THS",
    "MOVES",
    "VARIED_STEPS",
    "WEIGHT_STEP",
    "Feel",
    "distance",
    "feel",
    "moves",
    "weight",
]

DOUBLE_SNARES = 3
"""Snares on steps 2, 6, 10 and 14 at which the time is `double`."""

HATS_16THS = 3
"""Hats on odd steps at which the hats are `16ths`."""

HATS_8THS = 4
"""Hat steps at which the hats are `8ths` (when not `16ths`)."""

WEIGHT_STEP = 16
"""The change of mean velocity at which a groove is `lighter` or `heavier`."""

MOVES = (
    "half-time",
    "double-time",
    "four-on-the-floor",
    "hats-16ths",
    "hats-8ths",
    "lighter",
    "heavier",
    "varied",
)
"""The moves, in the order `moves` gives them."""

VARIED_STEPS = 2
"""The `distance` from the base bar at which a bar is varied (#320)."""

_BACKBEAT = frozenset({4, 12})
_HALF = 8
_DOUBLE = frozenset({2, 6, 10, 14})
_FLOOR = frozenset({0, 4, 8, 12})


@dataclass(frozen=True)
class Feel:
    """The feel of a pattern: `time` (`normal`, `half`, `double` or `other`),
    `four_on_floor`, `hats` (`16ths`, `8ths` or `few`), `weight` (a mean velocity,
    or `None` when unknown) and `varied` (#320)."""

    time: str
    four_on_floor: bool
    hats: str
    weight: float | None = None
    varied: bool = False


def _pairs(a: frozenset[int], b: frozenset[int]) -> int:
    """The most steps of `a` paired each with its own step of `b` that is the same step
    or one step away. Taking the steps in order, each to the earliest free step of `b`
    in reach, gives the most pairs, as every reach is an interval of the same width."""
    free = sorted(b)
    paired = 0
    for step in sorted(a):
        for i, other in enumerate(free):
            if other > step + 1:
                break
            if other >= step - 1:
                del free[i]
                paired += 1
                break
    return paired


def distance(a: Pattern, b: Pattern) -> int:
    """The steps of `a` and `b` left unpaired, role by role (module docstring)."""
    total = 0
    for name in PART_ROLES:
        x, y = a.role(name), b.role(name)
        total += len(x) + len(y) - 2 * _pairs(x, y)
    return total


def _steps(p: Pattern) -> int:
    return sum(len(p.role(name)) for name in PART_ROLES)


def feel(p: Pattern, weight: float | None = None, base: Pattern | None = None) -> Feel:
    """The feel of `p`, a bar or a groove's prototype, with `weight` unchanged; varied
    only against a `base` bar (module docstring)."""
    if p.snare & _BACKBEAT:
        time = "normal"
    elif _HALF in p.snare:
        time = "half"
    elif len(p.snare & _DOUBLE) >= DOUBLE_SNARES:
        time = "double"
    else:
        time = "other"
    if sum(1 for s in p.hat if s % 2) >= HATS_16THS:
        hats = "16ths"
    elif len(p.hat) >= HATS_8THS:
        hats = "8ths"
    else:
        hats = "few"
    floor = _FLOOR <= p.kick
    varied = False
    if base is not None:
        held = feel(base)
        varied = (
            distance(p, base) >= VARIED_STEPS
            and _steps(p) >= _steps(base) - 1
            and (time == "other" or (time, floor) == (held.time, held.four_on_floor))
        )
    return Feel(time, floor, hats, weight, varied)


def weight(velocities: Iterable[int]) -> float | None:
    """The mean of `velocities`, `None` when there are none. The caller leaves out
    the hits on pads in `CONTROL_PADS`."""
    values = list(velocities)
    return sum(values) / len(values) if values else None


def moves(home: Feel, now: Feel) -> tuple[str, ...]:
    """The moves from `home` to `now`, in the order of `MOVES`."""
    found = {
        "half-time": now.time == "half" and home.time != "half",
        "double-time": now.time == "double" and home.time != "double",
        "four-on-the-floor": now.four_on_floor and not home.four_on_floor,
        "hats-16ths": now.hats == "16ths" and home.hats != "16ths",
        "hats-8ths": home.hats == "16ths" and now.hats != "16ths",
        "lighter": False,
        "heavier": False,
        "varied": now.varied and not home.varied,
    }
    if home.weight is not None and now.weight is not None:
        found["lighter"] = now.weight <= home.weight - WEIGHT_STEP
        found["heavier"] = now.weight >= home.weight + WEIGHT_STEP
    return tuple(name for name in MOVES if found[name])
