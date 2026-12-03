# ADR 0016: Set files

- Status: Proposed
- Date: 2026-11-29
- Related: RFC 0007, ADR 0008, ADR 0009, ADR 0014, #294, #297, #304, #308, #310, #312, #320, #322, #324, #326

> **Amendment (2026-11-30, #308).** A set names the pad roles of its drum rack
> (`roles`, optional), because each Live set has its own rack; `play-set` reads the
> drums with them and gains the control `role`, and says what it read. Format 1 is
> amended in place, without a new format version, as ADR 0013 and ADR 0014 were: this
> ADR is still Proposed, and the field is optional, so every set file written before
> reads as before. See "Format 1" and the amendment "Roles and what was read".
>
> **Amendment (2026-12-01, #310).** After the first log of a person playing,
> `play-set` says where the hits fall, gains the settings `shift-ms` and `fill-more`,
> and holds each part of the feel by itself. See the amendment "Shift, the feel held
> by part, and fill-more".
>
> **Amendment (2026-12-01, #312).** A bar whose `time` is `other` says nothing about
> the `time` that is held. See the amendment "A bar whose time cannot be read".
>
> **Amendment (2026-12-02, #320).** Playing around the groove is a move, `varied`, that
> a variant may name; while it is held, the early reading counts no fill when the set
> has a variant for it. See the amendment "Playing around the groove".
>
> **Amendment (2026-12-02, #322).** `varied` is read against the home bar, which is not
> replaced while the map runs, and the early reading counts no fill only in the bar
> going into the variant for `varied`. See the amendment "Varied against the home bar".
>
> **Amendment (2026-12-02, #324).** A set names the settings of `play-set` it is played
> with (`settings`, optional), and choosing the set applies them; `shift-ms` is not one
> of them. Format 1 is amended in place, as for `roles`. See "Format 1" and the
> amendment "The settings of a set".
>
> **Amendment (2026-12-02, #326).** A set names the `time` (and four on the floor) of
> its home (`home`, optional); the map then takes them from the file instead of from
> the first feel the drums hold. Format 1 is amended in place, as for `roles`. See
> "Format 1" and the amendment "The time of home".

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
  `grooves.feel.MOVES` (`half-time`, `double-time`, `four-on-the-floor`, `hats-16ths`,
  `hats-8ths`, `lighter`, `heavier`, and `varied` since #320), and no move appears
  twice. Names are unique.
- `roles` (optional, #308): an object with any of `kick`, `snare` and `hat`, each a
  list of pad numbers 1 to 14, for example `{"kick": [1], "snare": [3], "hat": [7]}`.
  A pad not listed is `other`; pads 15 and 16 are never read as drums. A pad in two
  roles, a pad outside 1 to 14, another role name, or a value that is not a list of
  whole numbers is an error. Without `roles` a set uses `ensemble.DEFAULT_ROLES`.
  `SetFile.roles` gives the roles as 16 names, pads 1 to 16.
- `settings` (optional, #324): an object whose keys are controls of `play-set`
  (`sets.SET_SETTINGS`): `down`, `fill-bars`, `fill-hits`, `gate`, `gate-bars`,
  `half-time`, `meter-bars`, `sparse-hits` (the fields of `setmap.Settings`) and
  `fill-more`, for example `{"down": "sparse", "sparse-hits": 5}`. A value is text for
  `down`, `fill-bars`, `gate` and `half-time`, and a whole number for the others. Another
  key (`shift-ms` too), or a value the control of that name would refuse (alone, or
  together with the others, as `setmap.Settings` checks, for example `gate-bars` above
  `meter-bars`), is an error that names the key and the value and lists the keys.
- `home` (optional, #326): an object with `time` (required: `normal`, `half` or
  `double`; not `other`) and `four-on-the-floor` (optional, `true` or `false`, `false`
  when left out), for example `{"time": "normal"}`. Another key, another `time`, or a
  `four-on-the-floor` that is not `true` or `false` is an error that names the field and
  the value. A variant whose move can never happen from that home (`half-time` with
  `time` `half`, `double-time` with `double`, `four-on-the-floor` with
  `four-on-the-floor` `true`) is an error that names the variant and says why.
- `starts`: for every variant (by name), a note number (0 to 127) for every level, and
  for the break when there is one. No note number appears twice, so each note starts
  one scene.
- Errors are `ContentError`s naming the file and the field, for example
  `harbour-lights.json: starts.slow.chorus: note 37 is also starts.home.chorus`.

### Code

- `mpc_iml.sets` (no I/O but reading a file; it takes `DEFAULT_ROLES` from `ensemble`, #308): `parse_set`,
  `read_set`, `SetFile`, `Variant`, `Cell` (a level, or the break, in a variant, and
  its note).
- `python -m mpc_iml.sets check <file>…` prints one line for each file or its error,
  and exits 1 when a file has errors. The line gives the home of a set that names it
  (`home normal`, `home half, four on the floor`, #326), then the roles of a set that
  names them (`roles kick 1, snare 3, hat 7`), and after them the settings of a set that
  names them, in the words of the controls (`settings down sparse, sparse-hits 5`).
- The state of the map, which reads the drums bar by bar and says which cell to start,
  is a module of its own without I/O (#297 PR 2). Sending the starts is step 3 of
  RFC 0007.

### Unchanged

No engine control and no protocol change (the preset `play-set` adds its own controls
and replies; see the amendment). `ensemble` does not read set files, and
plays exactly as before.

### Amendment: the preset `play-set` (#304)

Step 3 of RFC 0007 sends the starts. This adds a preset and its controls and replies
(ADR 0004, ADR 0009); the core protocol does not change, and `ensemble` is unchanged.

- The built-in preset `play-set` (entry point group `mpc_iml.presets`) needs `--clock`.
  Without it, it logs that it needs it and sends nothing (`clock needs-clock`).
- It reads every `<folder>/sets/*.json` with `read_set` each time it loads; a file
  with errors is skipped, logged and counted (`skipped`).
- At every bar line, the hits of the bar that ended (pads 1 to 14) are read by the pad
  roles of `ensemble` into a `grooves.Tracker`, and its decision, the feel that is held
  and the number of hits go to the map. A start is a Note On (velocity 100) on the
  set's channel on the engine's MIDI port and its Note Off one 16th note later. A start
  the map returns at a bar line is sent one 16th note after it (step 1 of the last bar
  of the phrase), so that a Live clock set to run slightly ahead of its transport does
  not launch the scene a bar early (#304, decision 4).
- At step 12 of the last bar of a phrase (`ClockAccess.on_step`, ADR 0008), the hits of
  that bar so far (pads 1 to 14) are read against the prototype of the groove held at
  the bar line (`grooves.early.leaving`), and that and the number of hits go to
  `Map.early`. A start it returns is sent at once, with its Note Off one 16th note
  later. Nothing is read there when no groove is held at the bar line, the bar before
  was not read, or the clock did not run from the bar line on.
- A new setting, like a new set, makes the map new.
- At bar 0 after Start the map is new: home, the lowest level, meter 0. The musician
  starts Live by launching that scene; the engine does not send it.

Controls (`/mpciml/preset/play-set/<control> <args…>`):

| Control | Args | When |
| --- | --- | --- |
| `set` | `<name>` | Clock not running. Chooses a set read from `<folder>/sets/`; the map is new. |
| `down`, `fill-bars`, `fill-hits`, `gate`, `gate-bars`, `half-time`, `meter-bars`, `sparse-hits` | one value | Clock not running. Each sets one field of `setmap.Settings`; a value `Settings` refuses is an error and nothing changes. |
| `resend` | none | Clock running. Sends the start of the cell the band is in, at once, with its Note Off one 16th note later. |
| `learn-start` | `<variant> <level>` | Clock not running (with `--clock`). Sends the start of that cell (a level or the break) once, its Note On and Note Off at once, so that it can be mapped in Live's MIDI map mode. |

State replies (`/mpciml/preset/play-set/<reply> <args…>`), after load, after each
control and at every bar line:

- `sets <names…>`, `skipped <n>`, `set <name or ->`, `clock <ok|needs-clock>`
- `at <variant> <level>` (`- -` with no set), `next <variant> <level> <why or ->`
  (`why` from `setmap.WHY`), `meter <n> <0|1 full>`
- one reply for each setting, with the control's name and value

The log has one line for every bar line and one for a start sent at step 12
(`setmap.status`), and one for each `resend`.

### Amendment: roles and what was read (#308)

- **Roles.** `play-set` reads the bars, the feel that is held and the early fill with
  the roles of the chosen set (`SetFile.roles`); with no set, `DEFAULT_ROLES`.
- **The feel that is held** goes to the map in every reading, whether or not the
  tracker holds a groove: the bars of a move can differ too much from each other for
  the tracker to hold one. It is `None` until a feel is held. The meter still counts
  only bars with a held groove.

| Control | Args | When |
| --- | --- | --- |
| `role` | `<pad 1-16> <kick\|snare\|hat\|other>` | Clock not running. As in `ensemble`: changes the role of one pad until another set is chosen or the data folder is read again; the map is new. |

State replies gain:

- `roles <16 names>`, pads 1 to 16
- `read <K row> <S row> <H row>`: the pattern of the bar that ended, each row a letter
  and 16 steps (`K x.......x.x.....`); `-` before a bar is read
- `feel <time> <four on the floor 0|1> <hats> <weight>`: the feel of that bar, the
  weight a whole number (`-` when unknown); `- - - -` before a bar is read (#320 adds
  `<varied 0|1>` at the end, and a fifth `-`)
- `held <time> <four on the floor 0|1> <hats> <weight>`: the feel that is held, the
  same way
- `moves <moves…>`: the moves from home of the feel that is held (`-` for none)

The log line of every bar line also says these: `…; meter 3; read K x.......x.......
S ....x.......x... H x.x.x.x.x.x.x.x.; feel normal, hats 8ths, weight 100; held
normal, hats 8ths, weight 100; moves -`. They say what was read, not a style.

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

### Amendment: shift, the feel held by part, and fill-more (#310)

The first log with what was read (68 bars, one musician) showed hits read one step
early, a change of `time` waiting on the hats, and fills that added only a hat or a
snare. `setmap` and the format do not change; `ensemble` is unchanged.

- **Where the hits fall.** The log line of every bar line gives the offset of the
  bar's hits (pads 1 to 14) from their steps: the circular mean in ms, signed,
  negative early (`offset -45 ms`; `offset -` for a bar without hits). State reply:
  `offset <ms or ->`, a whole number.
- **Shift.** `ClockAccess.shift_ms` (0 unless a preset sets it) places every pad hit
  that access passes on as if it had arrived that many ms later (`MidiClock.tag`'s
  `shift_ms`). A hit shifted past a bar line belongs to the next bar, in its
  `BarStart` and its `StepStart`. `ensemble` does not set it. `play-set` sets it from
  its setting `shift-ms`.
- **The feel held by part.** The `time` that is held is the `time` the last
  `HELD_BARS` read bars agree on, else the one held before; the same for
  `four_on_floor` and for `hats` (for `time`, amended by #312 below). The weight is the mean of those bars. A feel is held
  once each part has been held.
- **Fill-more.** In the early reading, a bar that leaves the groove counts as a fill
  only when its kick and snare hits before step 12 are at least `fill-more` more than
  the kick and snare steps of the prototype before step 12. It is a setting of
  `play-set`, not of `setmap.Settings`, so that the map stays free of patterns.

| Control | Args | When |
| --- | --- | --- |
| `shift-ms` | a whole number, -100 to 100 (default 0) | Clock not running. Every pad hit is placed as if it had arrived that many ms later; 0 changes nothing. The map is new. |
| `fill-more` | a whole number, 0 to 8 (default 0) | Clock not running. As above; 0 reads as before. The map is new. |

State replies gain `offset <ms or ->`, `shift-ms <n>` and `fill-more <n>`.

### Amendment: a bar whose time cannot be read (#312)

With the hits on the grid, three logs of one musician (60 to 72 bars each) showed a
bar whose `time` is `other` (a bar without a snare, a fill, hits near the edge of a
step) making the band late into a variant, or making it leave one by mistake.
`setmap`, the format, the log line and the state replies do not change; `ensemble` is
unchanged.

- **Bars that say nothing.** A bar whose `time` is `other` is a bar in which the time
  could not be told, and is left out when the `time` that is held is decided: that
  `time` is the `time` the last `HELD_BARS` read bars with a `time` other than `other`
  agree on, else the one held before. Those bars need not be next to each other.
- **Several in a row.** After `OTHER_BARS` (4) read bars in a row whose `time` is
  `other`, the `time` that is held is `other`, and the bars before them no longer
  count towards the next `time`. This is also how `other` is first held after the
  clock starts.
- Bars with fewer than `fill_hits` hits are not read, as before: they do not count
  towards `OTHER_BARS` or break a run of them. `four_on_floor`, `hats` and the weight
  are held as before.

### Amendment: playing around the groove (#320)

A take of 73 bars on a steady clock showed a musician playing around the groove for a
few bars (five of six bars different from the bar before and after) and then
returning to it. No move answered that, and the fill read at the end of each phrase
moved the band between levels every four bars. The format gains one move; the log line
and the state replies gain one part; `ensemble` is unchanged.

- **The base bar.** `play-set` keeps the bar the musician keeps returning to: among the
  last `BASE_BARS` (8) read bars whose `time` and `four_on_floor` are the ones that are
  held, the bar that the most other of those bars match; it needs at least one other,
  and the latest wins a tie. It stays until another is found. When the `time` or the
  `four_on_floor` that is held changes, there is none until one is found among the
  bars read after the change.
- **A match allows one step.** Two bars are compared role by role (kick, snare, hat):
  each step of one is paired with at most one step of the same role in the other that
  is the same step or one step away, within the bar. The distance is the number of
  steps left unpaired in both bars; two bars match when it is 0. A bar read a step late
  matches.
- **A varied bar** has a base bar, a distance from it of at least `VARIED_STEPS` (2),
  at most one step fewer than it (a bar that thins out is not varied), and is not
  another skeleton that can be told (a `time` other than `other` whose `time` or
  `four_on_floor` differs from the ones held: that bar starts another move).
- **The move.** `varied` is held by itself, like `four_on_floor` and `hats`, and is
  false until it has been held. It is a move from home when it is held and was not in
  the home feel. The variant is chosen as before, the first in the order of the file
  whose move is among the moves, so a set lists the variants of the skeleton moves
  before it. The engine does not say what the variation means; it reads that the bars
  differ from the base bar.
- **No fill while varied.** When the set has a variant whose move is `varied` and the
  last reading holds `varied`, `Map.early` counts no fill: the bars around it differ as
  much as it does, and the start for the variant returned at the bar line is the one
  that is sent. A set without such a variant reads fills as before.
- **What was read.** A varied feel ends with `, varied` in the log line (`feel other,
  hats few, weight 100, varied`); the state replies `feel` and `held` gain a fifth
  argument, `<varied 0|1>` (`-` before a bar is read), and `moves` may name `varied`.

### Amendment: varied against the home bar (#322)

Two takes with a variant for `varied` showed what the move means to the musician: the
band answers when the playing leaves the bar of the home groove, by playing around it
or by settling on another clear pattern, and returning to the home bar brings the band
back. With a base bar that followed what was played last, a pattern of 8th-note hats
became the base bar after eight bars, and the band left the variant while the musician
was still on it. With the base bar fixed, `varied` is held for most of a take, and no
fill while it was held kept the band on one level. This replaces the bullets "The base
bar" and "No fill while varied" of the amendment above; the rest stands.

- **The base bar is home's.** After the map starts (clock Start, a set chosen, a role
  or setting changed), the base bar is found once, by the same rule (`base_bar`). The
  first one found is the home bar, kept until the map starts again.
- **Another skeleton has no base bar.** The `time` and `four_on_floor` held when the
  home bar was found are home's. While the ones held differ from them, there is no base
  bar and no bar is varied; when they are home's again, the base bar is the home bar at
  once (it is not found anew).
- **Fills.** `Map.early` counts no fill only in a bar at whose bar line the map returned
  the start of a change to a variant whose move is `varied`; that start is the one
  sent. In every other bar fills count as before #320, also while the band is at that
  variant and `varied` is held. A set without such a variant reads fills as before.

### Amendment: the settings of a set (#324)

In the last takes the musician sent `down sparse` and `sparse-hits 5` after the engine
started, every time: a bar with at most five hits takes the band down a level, and a
fill only takes it up. That is how this set is played, and the values belong to the
set: five hits is "the home groove without its hats" for a home groove of eight steps,
and another set would name another number. In the set file, a take can be repeated
from the set file and the recording alone.

- **The field.** `settings` (see "Format 1"). `format_version` stays 1; a file without
  the field reads as before.
- **Choosing a set.** When a set becomes the chosen one (the control `set`, or the data
  folder read again while it is chosen), each of those settings takes the file's value,
  or its default when the file does not name it. This is a change: a setting sent as a
  control before the set was chosen is replaced, also by a set without `settings`. A
  control sent after that changes the setting as before, until the set is chosen again
  or the data folder is read again, as `role` does for the roles.
- **`shift-ms` is not in the set.** It places the hits as if they arrived later, for the
  latency of the sound on the musician's machine (#310): it belongs to the machine, not
  to the set, and choosing a set leaves it as it is.
- **What is shown.** When a set with `settings` is chosen, `play-set` logs one line that
  names them (`play-set: set 'harbour-lights' plays with settings down sparse,
  sparse-hits 5`). The state replies of the settings give the values as before.

### Amendment: the time of home (#326)

The map took the feel of the first reading with a feel as home. That is right when the
musician begins with the home groove, and wrong when they do not: in a take that began
with one bar of the home groove and went straight to half-time, the first feel held was
half-time, so half-time was home for the whole take. The move `half-time` never
happened, its variant could not be reached, the return to the real home groove read as
nothing, and the home bar of `varied` (#322) was found among the half-time bars. Nothing
corrected it while the clock ran.

The material of a set is written for one home: its home scenes are in normal time, or
half-time, and the set knows which. So, as for the settings (#324), the set file says
so, and the map does not guess it from the first bars.

- **The field.** `home` (see "Format 1"). `format_version` stays 1; a file without the
  field reads and plays as before. A file with an error in it is skipped by `play-set`
  and counted, as for any other error.
- **What is in the file, and what is still read from the drums.** Only the skeleton of
  home: its `time` and whether it is four on the floor, the parts that tell moves to
  variants apart and that the scenes of the set are written in. Home's `hats` and
  `weight` are still those of the first reading with a feel: they depend on how the
  musician plays that day (the hats they choose, how hard they hit) more than on the
  set, and the moves read from them compare the drums with themselves.
- **Home in the map.** With `home` in the file, home's `time` and `four_on_floor` are
  the file's from the clock start on (`setmap`, rule 1). So the first feel that is held
  can already be a move; its variant is reached by the rules as they are, and the home
  groove after it leads back to home. Drums that begin with the home groove send the
  same starts as without the field.
- **The home bar.** With `home` in the file, the home bar of `varied` is looked for
  only among bars read while the held `time` and `four_on_floor` are the file's; until
  it is found there is no base bar. It is still found once and kept until the map
  begins again.
- **What is shown.** `sets check` names the home of a set that names it, before the
  roles. When a set with `home` is chosen, `play-set` logs one line that names it
  (`play-set: set 'harbour-lights' plays from home normal`), next to the line of its
  settings.
- **Not here.** A control that names home again while the clock runs; a varied variant
  for a variant other than home; a built-in set with the field.

### Amendment: what a screen shows (#328)

Step 5 of RFC 0007 is a screen. The state replies of `play-set` said where the band is
and what was read, but not the map of the set, the bar being played, the drums of that
bar as they are played, or the home bar, and a front end would have had to work out
again how far a bar is from home and what the band takes it for. The engine says these
now, from the code that decides them, and a front end only shows them. They are preset
state under ADR 0009, so the protocol version stays.

State replies gain, after `moves`, in this order:

- The map of the chosen set (each `-` with no set chosen; they change only when a set
  is chosen or the data folder is read again): `set-title <title>`, `tempo <bpm>`,
  `channel <n>`, `levels <name…>` (from the lowest), `break <name>` (`-` without one),
  `variants <name> <title> <move> …` (three arguments for each variant in file order;
  the move of home is `-`) and `starts <note…>` (in the order of `SetFile.cells()`).
- What is being played: `bar <n>` (the bar being played, from 0, while the clock runs),
  `now <K row> <S row> <H row>` (the hits placed so far in that bar, pads 1 to 14 by
  the roles in use, as `read`; while the clock runs), `home-bar <K row> <S row> <H row>`
  (the home bar of #322 once it is found), `away <n>` (the `distance` of the bar last
  read from the base bar it was read against), `hits <n>` (the hits of the bar last
  read, as given to the map) and `hears <what> <sure>`; each `-` when there is nothing
  to give (`hears` `- 0`).

`hears` is a pure function of the feel of the bar last read, the feel that is held, the
map and its last step. The held feel points at the first variant in file order whose
move is in `moves(home, feel)`, else home. The bar last read points at that first
variant, else at home only when its `time` and `four_on_floor` are home's, else
nowhere (#331: a bar read as `double` on a set without a double-time variant was
reported `home 1` while the band was somewhere else). The first rule that applies:
`fill 2` while a start from `Map.early` is in the bar; `listening 1` (0 when that
bar's `time` is `other`) while no feel is held; `sparse 2` when the last step goes
somewhere for a sparse bar; the place the bar last read points at with `1`, when it
points somewhere and that is another variant than the held feel points at; else the
place the held feel points at with `2`. A place is the move of the
variant, or `home`, so a front end finds the variant in `variants` by its move. Words
for a person ("Half-time?") are the front end's.

The state is sent again after every pad hit that changes `now` (`ClockAccess.on_hit`),
besides every bar line and early step. A hit with the role `other`, on pad 15 or 16, or
while the clock does not run sends nothing. A hit played just before a bar line, which
the grid places on step 0 of the next bar, is in `now` of that bar, and `shift-ms`
applies to `now` as to `read`. What `play-set` reads, holds, sends to the DAW and logs
does not change.

**The hits of every pad (#334).** A page of the pads shows which pad was hit, also a
pad whose role is `other`, pads 15 and 16, and hits while the clock does not run. After
`starts` and before `bar` the state replies gain `pad-hits <n1> … <n16>` (for pads 1 to
16, whatever the bank, the number of hits, velocity above 0, since the preset was
loaded; a front end lights a pad when its number goes up) and `last-hit <pad>
<velocity>` (the newest hit, pad 1 to 16; `- -` before the first). The state is sent
once after every pad hit (`ClockAccess.on_pad`), in any clock status, in place of only
after a hit that changes `now`; a hit that changes `now` sends it once too. `hears`
stays the last reply. What `play-set` reads, holds, sends to the DAW and logs does not
change, and the protocol version stays.
