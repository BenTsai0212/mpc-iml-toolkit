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
"""

import argparse
import json
import statistics
import sys
from collections.abc import Sequence

from mpc_iml.grooves import (
    CONTROL_PADS,
    FREE_BARS,
    GROUP_DISTANCE,
    GROUP_SCALE,
    PART_ROLES,
    RETURN,
    SIMILAR,
    STEPS,
    Descriptors,
    Groove,
    Tracker,
    descriptor_distance,
    rhythm_descriptors,
)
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
    try:
        recording = read_recording(args.path)
        result = track(recording.events, Tracker(args.similar, args.return_at, args.free_bars))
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
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
