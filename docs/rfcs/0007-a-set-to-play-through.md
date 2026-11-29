# RFC 0007: A set to play through

- Status: Accepted
- Date: 2026-11-29
- Related: RFC 0004, RFC 0005, RFC 0006
- Accepted: 2026-11-29 (#293)

## Summary

A musician asks for a style in a sentence and gets a Live set made for finger
drumming: everything but the drums, arranged as clips the musician can start from
the pads. Making that set happens before playing and outside this repository.

This RFC proposes the part that happens while playing. The set is a small **map**.
Up and down are **levels** of energy (intro, verse, chorus). Left and right are
**variants** of the same song in neighbouring styles, in the same key, tempo and
chord progression. The drums are the only controller. The engine reads three things
from them and starts the matching clips in Live:

- a **move**: the musician changes the feel and holds it (for example to half-time).
  The band goes to the variant tied to that feel.
- a **fill**: the band goes up or down a level.
- **no change**: a **meter** rises bar by bar and shows that the music wants to move.

The engine reads moves. It does not try to name the style being played.

This RFC becomes the direction of work. The steps of RFC 0005 that are not built yet
are paused, not removed. What is already on `main` is reused where it fits.

## Problem and users

**Users.** A finger drummer with an MPC Sample, a Mac and Ableton Live, and the
people watching.

**What was learned so far.**

- Playing over a set of looping sections, started from spare pads, was the most
  enjoyable way to play found so far. But one loop gets dull, and someone has to
  decide when to change. If that is always a pad press, listening adds nothing.
- In RFC 0005 the band changes notes inside one loop. The musician found the result
  too plain and the response hard to notice.
- Moving only along the levels gives the same shape every time: the musician goes
  where they already expect to go, and the system agrees.

**Why moves, and not styles.** A check on a public set of drum performances (the
Groove MIDI Dataset: 10 drummers, about 21,800 bars in 4/4, styles named by the
drummers; run outside this repository) found:

- For a drummer it has not seen, a classifier given one to eight bars of kick, snare
  and timekeeping names one of eight styles with a balanced accuracy of 0.30 (chance
  0.12). Adding swing, ride, toms, dynamics or tempo does not help.
- The bar similarity of `grooves` does not see style: two bars of the same style
  from different performances score a median of 0.53, two bars of different styles
  0.50.
- Changes of feel are plain in the same measures: half-time (snare on beat 3 in 76%
  of bars against 6%), a shuffle, four on the floor with 16th hats, timekeeping on
  the ride, playing softly.
- Inside one performance the skeleton hardly moves (hat subdivision, backbeat, four
  on the floor, how many kicks and snares), while fills, crashes and open hats come
  and go. A fill is easy to tell from a groove bar.

The drummers in that data play a drum kit, not pads. Whether the same readings work
on pads is found by playing (see Phases and gates).

## Proposal

### The set (made before playing)

A set is made by the musician, with whatever help they choose, in Live. This
repository does not make it and does not call a model for it. The engine needs only
a description of its layout:

- **Levels**, in order, for example intro, verse, chorus. A break is kept apart
  from the order.
- **Variants**: the home variant and a small number of neighbours. All variants
  share the key, the tempo and the chord progression, so a change of variant sounds
  like the same song with another accent.
- For each neighbour, the **move** that leads to it.
- For each cell of the map (a level in a variant), what the engine sends to start
  it.

The layout is written in a **set file**. Its format, and how a start reaches Live,
are decided in an ADR (see Open questions).

### What the engine reads (while playing)

All three readings are taken from whole bars, at a bar line, as in RFC 0005. A
change lands at the start of a phrase. One reading moves the band in one direction
at a time.

1. **Move.** A move is a change of the skeleton, compared with the musician's own
   playing in this set, that is held long enough for the groove tracker to confirm
   it as a groove. The first moves:
   - half-time (the snare leaves beats 2 and 4 for beat 3), and back;
   - four on the floor (a kick on every beat);
   - hats in 16ths, and back to 8ths;
   - lighter or heavier (velocity).

   The variant follows the feel that is held: back to the home feel means back to
   the home variant. Swing needs the timing offset of each hit and comes later.
2. **Fill.** A bar that leaves a held groove and returns is a fill (`grooves`
   already marks it). A fill moves the band along the levels.
3. **No change.** Every bar without a move or a fill raises the meter. An accepted
   move or fill empties it. The meter never changes the music by itself; it shows
   and invites.

### Settings to compare by playing

These are not decided here. They are settings chosen before playing, so that a
musician can play each combination and say which works. None is a control to adjust
while playing; this RFC adds no such control (RFC 0005, principle of two controls).

- How the band goes **down** a level: a fill at the top level goes back down, or a
  sparse bar goes down.
- Whether a move or a fill counts while the meter is **low**.
- Whether half-time is a **move** (a variant) or a **level**.
- How many bars fill the meter, and how many bars a move must be held.

### What to build, in order

1. **Reading moves.** A module that takes the bars of a groove and says which feel
   it is, without I/O, with tests on hand-written patterns.
2. **The set file and the map.** The format (ADR), its check, and the state of the
   map: where the band is, where it is about to go, the meter, and the settings
   above. Without I/O.
3. **Playing it.** A preset that joins the clock, the pad roles and the groove
   tracker to the map and sends the starts to Live, with a status line and a log of
   every bar.
4. **Without hardware.** The same preset run offline on a recording made with
   `record --clock`, printing where the band would have been in each bar, so that
   agents and CI can test it.
5. **The screen.** The map, the position, where the band is about to go, and the
   meter. Its design follows the first time a person has played steps 1 to 3.
6. **A set to start from.** What a musician needs to prepare a set for the engine,
   written down, and checked by a person in Live.

### What is reused

- `sources` and `clock` for pads and MIDI clock; `frames` for pad roles.
- `grooves`: `pattern`, `Tracker` (grooves, fills, free bars) and
  `rhythm_descriptors`.
- `midi_out` for what is sent to Live; the preset plugin interface and the state
  replies of ADR 0009.
- `webdemo.sim` and the offline replay of recordings.
- The trial tool, for comparing settings.

### Rules

- The drums are the only controller. Nothing new to adjust while playing.
- The engine and its texts say what they read (a move, a fill, no change). They do
  not claim to recognise a style.
- A set, its clips and its sounds belong to the musician and stay on their machine.
  They are never committed or uploaded (RFC 0005, scope rules). Tests use
  hand-written patterns.
- With this feature off, `ensemble` plays exactly as before.
- The scope rule of RFC 0005 on new interfaces is lifted for one preset, one file
  format and one screen.

## Non-goals

- Making the set inside this package, or calling a model.
- Naming the style from the drums.
- Learning one musician's own moves from their demonstrations. The data suggests
  this would work better than a general map; it is a later proposal.
- Changing tempo or key between variants.
- More parts, longer forms, or a melody of its own.

## Phases and gates

One phase. Its gate is a person playing: a set with two levels and at least one
neighbour, with the engine moving the band, played once under each combination of
the settings above, with what was heard and felt written down. The settings that
stay, and whether the readings work on pads, are decided from that. Steps 5 and 6
are finished after it.

## Open questions

- How a start reaches Live: MIDI notes the musician maps to scenes once, or the Max
  for Live device. To be decided in an ADR with step 2.
- How the band goes down a level.
- Whether moves count while the meter is low.
- Whether half-time is a move or a level.
- How the meter is heard, not only seen: the musician's eyes are on the pads.
- Whether these moves are comfortable on pads, and which pads a set needs.
