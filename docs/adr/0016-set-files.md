# ADR 0016: Set files

- Status: Proposed
- Date: 2026-11-29
- Related: RFC 0007, ADR 0008, ADR 0014, #294, #297

## Context

RFC 0007 turns a Live set into a small map: levels of energy (intro, verse, chorus)
up and down, and variants of the same song left and right, each neighbour reached by
a move of the drums (#294). The musician makes the set in Live, with whatever help
they choose; this repository does not make it. The engine needs only the layout of
the set and a way to start each cell of the map (a level in a variant).

RFC 0007 left two questions to this ADR: the format of the layout, and how a start
reaches Live.

## Options

### 1. Where the layout lives
- **A JSON file written by the musician (chosen)**, kept on their machine with their
  set, like the musician's other files of the engine (for the engine:
  `<folder>/sets/<name>.json`). A set, its clips and its sounds are never committed
  or uploaded (RFC 0007, "Rules"); only an example with invented names is.
- Read from the Live set: the `.als` file is Live's own, and reading it would tie
  the engine to one version of Live.
- Engine controls: the layout is chosen before playing, and RFC 0007 adds nothing to
  adjust while playing.

### 2. How a start reaches Live
- **A MIDI note the musician maps to a scene (chosen)**: the engine sends a Note On
  (velocity 100) and its Note Off on its own MIDI port (the virtual port of
  `midi_out`), on the channel named in the file. In Live's MIDI map mode the musician
  maps each note to the launch button of a scene once; Live saves the mapping with the
  set. Everything the engine does is a message on a port, which tests can read without
  Live.
- The Max for Live device starts scenes through the Live API (not taken): it cannot be
  tested without Live, so neither agents nor CI could check it, and a scene it starts
  meets the same launch quantisation (below), so it would not be any earlier.

### 3. When a start is sent
- **During the bar before the one it is meant for (chosen)**: Live starts a scene on
  its own launch quantisation, one bar by default. A start sent during bar `n` begins
  at the bar line of bar `n + 1`. A start sent on the bar line itself could fall just
  before or just after it and land one bar late.
- On the bar line it is meant for: the change would be heard a bar late.

## Decision

### Format 1

```json
{
  "format": "mpc-iml-set",
  "format_version": 1,
  "name": "harbour-lights",
  "title": "Harbour lights",
  "description": "An invented set: a verse and a chorus, and a half-time neighbour.",
  "tempo": 92,
  "channel": 16,
  "levels": ["verse", "chorus"],
  "break": "breakdown",
  "variants": [
    {"name": "home", "title": "Home"},
    {"name": "slow", "title": "Slow", "move": "half-time"}
  ],
  "starts": {
    "home": {"verse": 36, "chorus": 37, "breakdown": 38},
    "slow": {"verse": 40, "chorus": 41, "breakdown": 42}
  }
}
```

- `format` `mpc-iml-set`, `format_version` 1, `name` (lower case letters, digits and
  hyphens; equal to the file name), `title` (text) and `description` (text, optional).
  Other top-level fields are errors.
- `tempo`: the tempo of the set in BPM, 20 to 300, for the reader. The engine follows
  the MIDI clock (ADR 0008), not this field.
- `channel`: the MIDI channel of the starts, 1 to 16, 16 when left out.
- `levels`: 2 to 4 names, in order from the lowest. Names are unique.
- `break` (optional): a name that is not a level. The file may name it; the map does
  not go there yet (#297).
- `variants`: 1 to 6, each with `name`, `title` (optional) and `move`. The first is
  home and has no `move`. Every other variant has a `move` from
  `grooves.feel.MOVES`, and no move appears twice. Names are unique.
- `starts`: for every variant (by name), a note number (0 to 127) for every level, and
  for the break when there is one. No note number appears twice, so each note starts
  one scene.
- Errors are `ContentError`s naming the file and the field, for example
  `harbour-lights.json: starts.slow.chorus: note 37 is also starts.home.chorus`.

### Code

- `mpc_iml.sets` (standard library only, no I/O but reading a file): `parse_set`,
  `read_set`, `SetFile`, `Variant`, `Cell` (a level, or the break, in a variant, and
  its note).
- `python -m mpc_iml.sets check <file>…` prints one line for each file or its error,
  and exits 1 when a file has errors.
- The state of the map, which reads the drums bar by bar and says which cell to start,
  is a module of its own without I/O (#297 PR 2). Sending the starts is step 3 of
  RFC 0007.

### Unchanged

No engine control and no protocol change. `ensemble` does not read set files, and
plays exactly as before.

## Consequences

- The musician maps each note to a scene once per Live set, and the mapping travels
  with the set.
- A start always takes effect at a bar line, one bar after it is sent; the map plans a
  bar ahead (#297 PR 2).
- The engine never knows whether Live has mapped a note: a note mapped to nothing
  changes nothing. A set to start from, with the mapping written down and checked by a
  person in Live, is step 6 of RFC 0007.
- Launch quantisation other than one bar is not supported: a start would land late or
  early.
