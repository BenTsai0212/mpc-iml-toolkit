"""List the drummer's grooves in a recording: `python -m mpc_iml.grooves rec.jsonl`.

Reads a recording made with `python -m mpc_iml.record --clock` and runs the groove
tracker over its complete bars (`mpc_iml.grooves.offline`). Prints the sections (the
bars of each groove with its fills, free bars, gaps with no drums), then each groove
with its prototype as a 16-step grid per role and its mean features. `--json` prints
the `mpc-iml-grooves` document instead. The thresholds can be tried here only; live
they are fixed (RFC 0005 allows at most two controls to adjust while playing).

`--group-distance` (#250) adds each groove's rhythm descriptors with the other grooves
within that distance of it (`GROUP_DISTANCE` when given no value), which a nod on it
would reach with `learn-group`, or its nearest other groove when none is, and the
spread of each descriptor over the grooves, so the fixed scale and threshold can be
checked against recorded sessions.

`--feel` (#294) adds one line per groove: its feel (`mpc_iml.grooves.feel`; time, four
on the floor, hats, and the mean velocity of the hits in its bars, fills and pads 15
and 16 left out, as a whole number) and its moves from the first groove of the
recording (`home` for that groove, `none` when there are no moves). Not with `--json`:
the `mpc-iml-grooves` document does not change.

`--early` (#298) adds how well `mpc_iml.grooves.early.leaving` tells a fill from the
first steps of a bar (`EARLY_STEP`, or `--early-step` from 8 to 15): of the bars the
tracker marks as a fill of a held groove, how many it tells, against the groove's
prototype as it was before that bar; and of the bars the tracker keeps in a groove
from the third bar of a section, how many it wrongly tells. Not with `--json`.
"""

import argparse
import json
import statistics
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from mpc_iml.grooves import (
    CONTROL_PADS,
    FREE_BARS,
    GROUP_DISTANCE,
    GROUP_SCALE,
    PART_ROLES,
    RETURN,
    SIMILAR,
    STEPS,
    Decision,
    Descriptors,
    Groove,
    Pattern,
    Tracker,
    descriptor_distance,
    rhythm_descriptors,
)
from mpc_iml.grooves.early import EARLY_STEP, leaving
from mpc_iml.grooves.feel import Feel, feel, moves, weight
from mpc_iml.grooves.offline import Bar, Result, Section, descriptor_reach, document, track
from mpc_iml.recording import RecordingFormatError, read_recording

LABELS = {
    "groove": "groove {groove}",
    "free": "free",
    "none": "no groove",
    "silent": "no drums",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m mpc_iml.grooves",
        description="List the grooves of a recording with MIDI clock.",
    )
    parser.add_argument("path", help="a recording made with `python -m mpc_iml.record --clock`")
    parser.add_argument("--json", action="store_true", help="print the mpc-iml-grooves document")
    parser.add_argument(
        "--similar",
        type=float,
        default=SIMILAR,
        help=f"similarity that continues or starts a groove (default: {SIMILAR})",
    )
    parser.add_argument(
        "--return",
        dest="return_at",
        type=float,
        default=RETURN,
        help=f"similarity at which a groove takes an earlier id (default: {RETURN})",
    )
    parser.add_argument(
        "--free-bars",
        type=int,
        default=FREE_BARS,
        help=f"fills in a row after which the bars are free (default: {FREE_BARS})",
    )
    parser.add_argument(
        "--group-distance",
        type=float,
        nargs="?",
        const=GROUP_DISTANCE,
        help=f"also list the grooves a nod reaches at this distance (default: {GROUP_DISTANCE})",
    )
    parser.add_argument(
        "--feel",
        action="store_true",
        help="also list each groove's feel and its moves from the first groove",
    )
    parser.add_argument(
        "--early",
        action="store_true",
        help="also count the fills told and the groove bars wrongly told before the bar line",
    )
    parser.add_argument(
        "--early-step",
        type=int,
        default=EARLY_STEP,
        help=f"with --early, the step before which a bar is read, 8-15 (default: {EARLY_STEP})",
    )
    parser.add_argument(
        "--beats-per-bar", type=int, default=4, help="quarter notes per bar (only 4)"
    )
    return parser


def grid(steps: frozenset[int]) -> str:
    """`x` for a step with a hit, `.` without, a space every 4 steps."""
    cells = "".join("x" if s in steps else "." for s in range(STEPS))
    return " ".join(cells[i : i + 4] for i in range(0, STEPS, 4))


def span(bars: Sequence[Bar], s: Section) -> str:
    first, last = bars[s.first], bars[s.last]
    where = f"bar {first.bar}" if s.length == 1 else f"bars {first.bar}-{last.bar}"
    return f"take {first.take}  {where}"


def format_section(bars: Sequence[Bar], s: Section) -> str:
    unit = "bar" if s.length == 1 else "bars"
    line = f"{span(bars, s)}  {LABELS[s.kind].format(groove=s.groove)}  ({s.length} {unit})"
    if s.fills:
        line += "  fills: " + ", ".join(str(bars[i].bar) for i in s.fills)
    return line


def format_groove(g: Groove) -> list[str]:
    lines = [f"groove {g.id}: {g.bars} bars"]
    lines += [f"  {name:<5} {grid(g.prototype.role(name))}" for name in PART_ROLES]
    values = "  ".join(f"{k} {v:.2f}" for k, v in g.features.as_dict().items())
    return [*lines, f"  {values}"]


def format_result(result: Result) -> list[str]:
    lines = [format_section(result.bars, s) for s in result.sections]
    for g in result.grooves:
        lines += ["", *format_groove(g)]
    return lines


def values(d: Descriptors | dict[str, float]) -> str:
    items = d.as_dict() if isinstance(d, Descriptors) else d
    return "  ".join(f"{k} {v:.2f}" for k, v in items.items())


def format_reach(grooves: Sequence[Groove], distance: float) -> list[str]:
    """Each groove's descriptors and the grooves within `distance` of it, which a nod
    on it would reach (with the nearest other groove when none is), then the spread
    (population standard deviation) of each descriptor over the grooves."""
    lines = [f"reach at distance {distance:.2f}  (scale: {values(GROUP_SCALE)})"]
    reach = descriptor_reach(grooves, distance)
    found = {g.id: rhythm_descriptors(g.prototype) for g in grooves}
    for i, d in sorted(found.items()):
        lines.append(f"groove {i}  {values(d)}")
        near = ", ".join(f"groove {j} ({x:.2f})" for j, x in reach[i])
        others = [(descriptor_distance(d, e), j) for j, e in found.items() if j != i]
        if not near and others:
            x, j = min(others)
            near = f"none (nearest: groove {j}, {x:.2f})"
        lines.append(f"  reaches: {near or 'none'}")
    if len(found) > 1:
        spread = {
            name: statistics.pstdev(d.as_dict()[name] for d in found.values())
            for name in GROUP_SCALE.as_dict()
        }
        lines.append(f"spread: {values(spread)}")
    return lines


def groove_feel(result: Result, groove: Groove) -> Feel:
    """The feel of `groove`'s prototype, weighed by the velocities of the hits in its
    bars (fills left out, pads 15 and 16 too)."""
    velocities = (
        hit.velocity
        for bar in result.bars
        if bar.kind == "groove" and bar.groove == groove.id
        for hit in bar.hits
        if hit.pad not in CONTROL_PADS
    )
    return feel(groove.prototype, weight(velocities))


def format_feel(result: Result) -> list[str]:
    """One line per groove: its feel and its moves from the first groove."""
    feels = [(g.id, groove_feel(result, g)) for g in result.grooves]
    lines = []
    for n, (i, f) in enumerate(feels):
        found = moves(feels[0][1], f)
        said = "home" if n == 0 else " ".join(found) or "none"
        floor = "yes" if f.four_on_floor else "no"
        heft = "-" if f.weight is None else f"{f.weight:.0f}"
        lines.append(
            f"groove {i}  time {f.time}  four on the floor {floor}  hats {f.hats}"
            f"  weight {heft}  moves: {said}"
        )
    return lines


class Watched(Tracker):
    """A `Tracker` that keeps, for each bar it observes, the prototype of the groove
    of the decision before it (`None` without one): for a fill or a groove bar, the
    prototype as it was before that bar. It decides as `Tracker` does."""

    def __init__(self, similar: float, return_at: float, free_bars: int) -> None:
        super().__init__(similar, return_at, free_bars)
        self.before: list[Pattern | None] = []
        self._last: int | None = None

    def observe(self, bar: int, p: Pattern) -> Decision:
        held = {g.id: g.prototype for g in self.grooves}
        self.before.append(None if self._last is None else held.get(self._last))
        decision = super().observe(bar, p)
        self._last = decision.groove
        return decision


@dataclass(frozen=True)
class Early:
    """`leaving` at one step over a recording: fills told of fills, and groove bars
    (from the third bar of a section) wrongly told of groove bars."""

    step: int
    told: int = 0
    fills: int = 0
    wrong: int = 0
    kept: int = 0


def early(result: Result, before: Sequence[Pattern | None], step: int) -> Early:
    """`leaving` at `step` on the bars of `result`, by the live decisions, each against
    `before` (`Watched.before`, one per bar)."""
    told = fills = wrong = kept = 0
    for bar, held in zip(result.bars, before, strict=True):
        d = bar.decision
        if held is None or d.groove is None:
            continue
        if d.fill:
            fills += 1
            told += leaving(held, bar.pattern, step)
        elif d.position is not None and d.position >= 3:
            kept += 1
            wrong += leaving(held, bar.pattern, step)
    return Early(step, told, fills, wrong, kept)


def share(count: int, total: int) -> str:
    return f"{count} of {total} ({count / total:.0%})" if total else f"{count} of 0 (-)"


def format_early(e: Early) -> list[str]:
    return [
        f"early at step {e.step}",
        f"  fills told: {share(e.told, e.fills)}",
        f"  groove bars wrongly told: {share(e.wrong, e.kept)}",
    ]


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.beats_per_bar != 4:
        print("error: only 4/4 (--beats-per-bar 4) is supported", file=sys.stderr)
        return 2
    if args.free_bars < 1:
        print("error: --free-bars must be at least 1", file=sys.stderr)
        return 2
    if args.group_distance is not None and (args.json or args.group_distance < 0):
        print("error: --group-distance is at least 0 and not with --json", file=sys.stderr)
        return 2
    if args.feel and args.json:
        print("error: --feel is not with --json", file=sys.stderr)
        return 2
    if args.early and args.json:
        print("error: --early is not with --json", file=sys.stderr)
        return 2
    if not 8 <= args.early_step <= 15:
        print("error: --early-step is from 8 to 15", file=sys.stderr)
        return 2
    try:
        recording = read_recording(args.path)
        tracker = Watched(args.similar, args.return_at, args.free_bars)
        result = track(recording.events, tracker)
    except (OSError, RecordingFormatError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(document(result, str(args.path)), indent=2))
    else:
        lines = format_result(result)
        if args.group_distance is not None:
            lines += ["", *format_reach(result.grooves, args.group_distance)]
        if args.feel and result.grooves:
            lines += ["", *format_feel(result)]
        if args.early:
            lines += ["", *format_early(early(result, tracker.before, args.early_step))]
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
