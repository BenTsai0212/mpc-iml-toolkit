"""Tell before the bar line that a bar is leaving its groove (#298, RFC 0007 step 3).

No I/O, standard library only, and `ensemble` does not import it: nothing that plays
changes. Live starts a scene on the next bar line, so a fill in the last bar of a
phrase has to be noticed before that bar ends: `leaving` reads the first steps of a
bar (`EARLY_STEP`, three beats) against the held groove's prototype.

`cut` keeps the steps of each role below `upto`. `leaving` cuts both patterns there;
it is false when the cut bar has fewer than `EARLY_MIN` hits in all roles together
(no drums is not a fill), else true when the `similarity` of the two cut patterns is
below `EARLY_SIMILAR`. The thresholds are named constants so that a person can tune
them after the numbers from recordings (`python -m mpc_iml.grooves --early`).
"""

from mpc_iml.grooves import PART_ROLES, SIMILAR, Pattern, similarity

__all__ = ["EARLY_MIN", "EARLY_SIMILAR", "EARLY_STEP", "cut", "leaving"]

EARLY_STEP = 12
"""The step before which `leaving` reads a bar: steps 0-11, the first three beats."""

EARLY_SIMILAR = SIMILAR
"""The similarity of the cut patterns below which a bar is leaving its groove."""

EARLY_MIN = 2
"""The fewest hits (all roles together) in the cut bar for it to be leaving."""


def cut(p: Pattern, upto: int) -> Pattern:
    """The steps of each role of `p` below `upto`."""
    return Pattern(*(frozenset(s for s in p.role(name) if s < upto) for name in PART_ROLES))


def leaving(prototype: Pattern, so_far: Pattern, upto: int = EARLY_STEP) -> bool:
    """Whether the bar played `so_far` is leaving the groove of `prototype`, read from
    the steps below `upto` (module docstring)."""
    held, bar = cut(prototype, upto), cut(so_far, upto)
    if sum(len(bar.role(name)) for name in PART_ROLES) < EARLY_MIN:
        return False
    return similarity(held, bar) < EARLY_SIMILAR
