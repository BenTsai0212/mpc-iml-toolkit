# Play a set from the drums

English | [繁體中文](play-set.zh-TW.md)

This guide takes you from an empty Live set to a band that follows your finger
drums: you play the pads of the MPC Sample, and the built-in preset `play-set`
launches the scenes of your Live set ([RFC 0007](rfcs/0007-a-set-to-play-through.md),
[ADR 0016](adr/0016-set-files.md)). Do the steps in order; each one is done once for
a set, except the last two.

What `play-set` does, and no more: at every bar line it reads the bar you just
played by fixed rules (a **move**, a **fill**, or **no change**) and, at the end of a
phrase, sends Live the MIDI note of the scene to play next. Nothing in it is trained
or learned, it does not tell which style you play, and it makes no sound of its own:
everything you hear besides your drums is in your Live set.

You need the MPC Sample connected over USB and set up as in step 3 of the
[reference example](../README.md#reference-example) (**MIDI Port** USB, **Pad MIDI
Out** Always), this repository installed on the Mac, and Ableton Live (any edition).

## 1. The Live set

Make the set in Live, with whatever help you choose. The engine needs four things
from it.

**A scene for each cell.** The set is a small map: **levels** of energy up and down
(for example verse, then chorus) and **variants** of the same song left and right
(your home version, and neighbours you reach by a move of the drums). Make one scene
for each variant at each level. All variants share the key, the tempo and the
chords, so that a change of variant sounds like the same song with another accent.
The example set in this repository has two levels and two variants, so four scenes:

| Scene | Variant | Level |
| --- | --- | --- |
| 1 | home | verse |
| 2 | home | chorus |
| 3 | slow (half-time) | verse |
| 4 | slow (half-time) | chorus |

If the set has a break, give it one scene in each variant too. The set file names
it and gives it a note, but the band does not go there yet: you can launch it
yourself.

The clips of a scene loop. Leave Live's global launch quantisation at **1 Bar** (the
menu next to the tempo in the control bar): the engine sends each start during the
bar before the one it is meant for, and another quantisation makes the change land
early or late.

**The tempo.** Set Live's tempo to the tempo of the set. The engine follows Live's
MIDI clock; the tempo you write in the set file is for you and for the screen,
which warns when the two differ.

**A drum rack played from the pads.** Your drums are not in the scenes: you play
them. Make a MIDI track with a Drum Rack, its MIDI From set to the MPC Sample (or All
Ins) and its Monitor set to In (or Auto with the track armed). Pads 1 to 16 of bank A
send the notes from C1 up, so they play the rack's pads from C1 up.

**Which pads are the kick, the snare and the hats.** `play-set` reads only those
three parts. Unless the set file says otherwise (`roles`, below), it reads:

| Role | Pads |
| --- | --- |
| kick | 1 and 5 |
| snare | 2 and 6 |
| hats | 3, 4 and 7 |
| free (not read) | 8 to 14 |
| never read | 15 and 16 |

Pad 1 is the bottom left pad, pad 16 the top right. Put your kick, snare and hat
sounds on those pads, or write the pads you use in the set file.

## 2. The set file

The set file tells the engine the layout of your Live set: which scenes there are
and which note starts each. It is a JSON file in the `sets` folder of the engine's
data folder (`mpc-iml-data` by default, which git ignores). Your set file, like the
Live set, its clips and its sounds, stays on your machine: do not commit or upload
it.

Start from the example, `examples/sets/harbour-lights.json` (its names are
invented), copied under the name of your set:

```bash
mkdir -p mpc-iml-data/sets
```

```bash
cp examples/sets/harbour-lights.json mpc-iml-data/sets/my-set.json
```

Then edit it. Here is the example, with its `name` changed to match the file:

```json
{
  "format": "mpc-iml-set",
  "format_version": 1,
  "name": "my-set",
  "title": "Harbour lights",
  "description": "An invented set: a verse and a chorus at home, and a half-time neighbour in the same key, tempo and chords.",
  "tempo": 92,
  "channel": 16,
  "levels": ["verse", "chorus"],
  "variants": [
    {"name": "home", "title": "Home"},
    {"name": "slow", "title": "Slow", "move": "half-time"}
  ],
  "starts": {
    "home": {"verse": 36, "chorus": 37},
    "slow": {"verse": 38, "chorus": 39}
  }
}
```

Every field, and what it changes when you play
([ADR 0016](adr/0016-set-files.md) has the full rules):

| Field | What it is | What it changes when you play |
| --- | --- | --- |
| `format`, `format_version` | always `mpc-iml-set` and `1` | nothing |
| `name` | lower case letters, digits and hyphens; the same as the file name | the name you choose the set by |
| `title`, `description` | text; `description` is optional | shown on the screen |
| `tempo` | the tempo of the set, 20 to 300 BPM | nothing: the engine follows Live's clock; the screen warns when Live's tempo is not this one |
| `channel` | 1 to 16, 16 when left out | the MIDI channel the starts are sent on |
| `levels` | 2 to 4 names, from the lowest | the band begins on the lowest; a fill takes it one level up |
| `break` | optional, a name that is not a level | nothing yet: it has a note, but the band does not go there |
| `variants` | 1 to 6; the first is home and has no `move`, every other has a `move` (each move once) | a move you hold takes the band to the variant of that move: the first one in the list whose move is read |
| `starts` | for every variant, a note (0 to 127) for every level (and the break); no note twice | the note sent to start that scene; you map each note to its scene in Live |
| `roles` | optional: `kick`, `snare` and `hat`, each a list of pads 1 to 14, for example `{"kick": [1], "snare": [3], "hat": [7]}` | the pads read as each part; every pad not listed is free. Without it, the pads in the table above |
| `settings` | optional: the settings the set is played with, for example `{"down": "sparse", "sparse-hits": 5}` | applied each time you choose the set; a setting not named goes back to its default (table below) |
| `home` | optional: `{"time": "normal"}`, `"half"` or `"double"`, and `"four-on-the-floor": true` or `false` (false when left out) | the time of your home groove. Without it, home is the first feel you hold after Live starts, so begin with your home groove |

The moves a variant can name, and what the engine reads as each (steps count 16th
notes from 0, so beats 1 to 4 are steps 0, 4, 8 and 12):

| Move | What you play, compared with home |
| --- | --- |
| `half-time` | the snare on beat 3 instead of 2 and 4 |
| `double-time` | the snare on at least three of the "and"s (steps 2, 6, 10, 14), and not on beats 2, 3 or 4 |
| `four-on-the-floor` | a kick on every beat |
| `hats-16ths` | hats in 16ths (at least three hats between the 8ths) |
| `hats-8ths` | back to fewer hats, when home has 16ths |
| `lighter`, `heavier` | hitting softer or harder: a mean velocity 16 below or above home |
| `varied` | playing around your home bar: at least two steps differ from it (a hit one step early or late counts as the same hit), without thinning out |

Put a variant for `varied` last in the list: while you play a move like half-time,
the bars also differ from the home bar.

The settings a set file can name (each is also a control, below):

| Setting | Values (default) | What it does |
| --- | --- | --- |
| `down` | `fill` or `sparse` (`fill`) | how the band goes down a level: a fill at the top level, or a sparse bar |
| `sparse-hits` | a whole number (2) | with `down` `sparse`, a bar with at most this many hits is sparse |
| `fill-bars` | `last` or `any` (`last`) | a fill counts only in the last bar of a phrase, or in any bar |
| `fill-hits` | a whole number (2) | the fewest hits for a bar to be a fill |
| `fill-more` | 0 to 8 (0) | a fill needs this many more kicks and snares before beat 4 than your groove |
| `gate` | `fills`, `all` or `off` (`fills`) | what waits until the meter is at least `gate-bars`: fills, fills and moves, or nothing |
| `gate-bars` | 0 to `meter-bars` (4) | how many bars |
| `meter-bars` | 1 or more (8) | the bars the meter counts up to |
| `half-time` | `variant` or `level` (`variant`) | half-time leads to its variant, or one level down |

Check the file:

```bash
uv run python -m mpc_iml.sets check mpc-iml-data/sets/my-set.json
```

It prints one line with the levels, the variants and their moves, the channel and
the tempo (and the home, roles and settings when the file names them), or the error
with the field it is in, for example `starts.slow.chorus: note 37 is also
starts.home.chorus`. The engine reads the set files when it starts: after editing a
file, stop the engine and start it again. A file with an error is skipped.

## 3. Connect

**Start the engine first**, so that its MIDI ports exist when Live opens, and leave
the terminal open:

```bash
uv run mpc-iml --no-patch --preset play-set --clock
```

The engine opens two MIDI ports, which Live lists as an output `mpc-iml clock` (Live
sends its clock there) and an input `mpc-iml` (the starts arrive there). The MPC
Sample may be connected and switched on before or after: without it the engine
prints `MPC input: … waiting for one`, looks about once a second, and prints `MPC
input: reading …` when it reads it. To keep each run, add `--takes
mpc-iml-data/takes` (see [Run the engine](../README.md#run-the-engine)).

**Start the screen** in a second terminal (step 5 says what it shows):

```bash
uv run python -m mpc_iml.screen
```

It prints the address of its page, `http://127.0.0.1:6452/`, and opens it in the
browser. Open the page at that address, not at `localhost`: the buttons that set up
answer only there. After the screen restarts, reload the page.

**In Live**, open Settings > Link, Tempo & MIDI, in the MIDI Ports table:

- the output `mpc-iml clock`: **Sync** on, and MIDI Clock Type **Song**;
- the input `mpc-iml`: **Remote** on (Track off), so that its notes launch scenes;
- the input of the MPC Sample: **Track** on, for the drum rack.

Live keeps these settings. If Live was opened before the engine, turn the ports off
and on again (or restart Live).

**Choose the set** (Live must be stopped). On the screen's **Live** page, turn on
**Set up** and click the name of your set under **Set**. Or, from a terminal: the
engine takes controls as OSC messages on port 6450, and this command sends the control
`set` with the name of your set file:

```bash
uv run python -c "from pythonosc.udp_client import SimpleUDPClient; SimpleUDPClient('127.0.0.1', 6450).send_message('/mpciml/preset/play-set/set', 'my-set')"
```

Every control of `play-set` can be sent the same way: the address
`/mpciml/preset/play-set/<control>` and its values. The screen shows the set that is
chosen, or, when none is, the names it can choose from. Choose it again after each
start of the engine.

**Map each scene to its note.** With Live stopped, enter MIDI Map Mode (the **MIDI**
button at the top right of Live) and click the launch button of a scene. Then send
the start of that cell: on the screen's **Live** page with **Set up** on, click
**Map** on that cell under **Scenes in Live**; or, from a terminal, send the control
`learn-start <variant> <level>`:

```bash
uv run python -c "from pythonosc.udp_client import SimpleUDPClient; SimpleUDPClient('127.0.0.1', 6450).send_message('/mpciml/preset/play-set/learn-start', ['home', 'verse'])"
```

Live maps the note to the scene. Do the same for every cell (`home chorus`, `slow
verse`, `slow chorus`, and the break if the set has one), then leave MIDI Map Mode.
Live saves the mapping with the set, so this is done once.

**Begin.** Launch the scene of home at the lowest level (in the example, home verse)
with Live's arrangement at its start, so that Live sends Start: the engine counts
bars from there (bar 0) and the band begins at home, on the lowest level. The engine
does not send that first start.

## 4. Play

Begin with your home groove. The band answers what it reads at the bar lines:

- **A move.** Change the feel and hold it, for example half-time. Once two bars
  agree, the move is held, and the band goes to the variant of that move. Go back to
  your home groove and the band goes back home. With `half-time` set to `level`,
  half-time takes the band one level down instead.
- **A fill.** In the last bar of a phrase, leave your groove from beat 3 on. At beat 4
  the engine reads that the bar leaves the groove; the band goes one level up. At the
  top level a fill takes it one level down again (`down` `fill`), or does nothing
  (`down` `sparse`). A fill counts only when the meter (below) is at least
  `gate-bars` (4), and, with `fill-bars` `last`, only in the last bar of a phrase: a
  fill in another bar does nothing.
- **No change.** Every bar on your groove raises the meter, up to `meter-bars` (8).
  A change empties it. The meter never changes the music by itself: it shows how long
  you have stayed.
- **Thinning out**, with `down` `sparse`: a bar with at most `sparse-hits` hits (for
  example your groove without its hats) takes the band one level down. A fill then
  only takes it up. A set played this way names it in the file:
  `"settings": {"down": "sparse", "sparse-hits": 5}`.

How soon the band answers. A phrase is four bars, counted from bar 0. A change lands
at the start of a phrase: the engine sends the start during the last bar of the
phrase, and Live launches the scene at the next bar line.

- A fill in the last bar of a phrase, read at beat 4, lands on the next bar line.
- A new pattern held steadily is held after two bars. Begun in the first or second
  bar of a phrase, it is answered at the start of the next phrase, 4 or 3 bars after
  it begins. Begun in the third or fourth bar, it misses that phrase and is answered
  at the start of the one after, 6 or 5 bars after it begins; its bars in the last bar
  of the phrase can also be read as a fill there, and the band goes up a level
  first.
- One change at a time: when a level and a variant are both asked for, the level goes
  first and the variant waits for the next phrase.

Settings are changed between takes, with Live stopped, by a command like the one for
`set` (the screen does not send them), for example the control `down` with `sparse`:

```bash
uv run python -c "from pythonosc.udp_client import SimpleUDPClient; SimpleUDPClient('127.0.0.1', 6450).send_message('/mpciml/preset/play-set/down', 'sparse')"
```

A setting sent this way lasts until you choose the set again, which applies the
file's settings. `shift-ms` (-100 to 100, default 0) is not in the set file: if your
hits are read early, it places every hit as if it had arrived that many ms later.
The part of one pad changes until you choose the set again: on the screen's **Pads**
page, turn on **Edit roles**, click the pad, then Kick, Snare, Hat or Free; or send
the control `role <pad> <kick|snare|hat|other>`. When Live plays another scene than
the band is in (you launched one by hand), send the start of the cell the band is in
while Live plays: **Resend** on the **Live** page with **Set up** on, or the control
`resend`.

## 5. The screen

The screen, started in step 3, is a page on your computer that shows what the band
hears from your drums and where it is going. It has three pages: **Play** (what
the band hears, the map of the set with where the band is and where it goes, your
drums against your home bar, the meter), **Pads** (the sixteen pads and what each is)
and **Live** (the connections and the scenes with their notes); keys 1, 2 and 3 switch
between them. Play only shows. Pads and Live can also set up, behind the switches
**Edit roles** and **Set up** (off whenever the page loads): the role of a pad, the
set, the mapping of each scene and resend, as in steps 3 and 4. Settings are sent as
commands.

The screen is a front end, like the Pure Data patch: only one front end runs at a
time, which is why the engine starts with `--no-patch`. The commands that send
controls are not front ends and can be sent while the screen runs. All of it is in
[docs/screen.md](screen.md).

## 6. When the band does not follow

The terminal where the engine runs prints one line at every bar line, for example
`play-set: bar 7: home/verse -> slow/verse (move); start note 38; meter 0; read K
… S … H …; offset -12 ms; feel half, …; held half, …; moves half-time`: where the
band is and goes and why, the note sent, the meter, what was read and which moves
are held. The screen shows the same in words, and its **Live** page shows every
connection with a light.

| What you see | Where to look | What to do |
| --- | --- | --- |
| No clock | Live page, Clock from Live: waiting, stopped, lost, or "the engine was started without --clock"; in the terminal `play-set: needs MIDI clock (start the engine with --clock); nothing is sent` or `MIDI clock lost` | Start the engine with `--clock`. In Live, Sync on for `mpc-iml clock`, Clock Type Song; if Live was opened first, turn the port off and on. Press Play. |
| No set | Play shows "No set chosen" with the names there are; Live page, Set: "none chosen", amber when files were skipped; in the terminal `play-set: skipped a set file: …` | Choose the set again (it is not kept when the engine restarts). Check a skipped file with `python -m mpc_iml.sets check`, then restart the engine. |
| The tempo | Live page, Tempo: Live's and the set's, amber when they differ by more than half a BPM | Set Live's tempo to the set's. The engine places your hits on Live's bars. |
| The mapping | The terminal says `start note 38` and the band (Play, Live page) is in the new cell, but Live plays the old scene | Map the scene again (Live stopped): **Map** on the Live page with **Set up** on, or `learn-start`. Check Remote on for the input `mpc-iml` and the set's `channel`. If Live and the band disagree, send the start again while Live plays: **Resend** on the Live page, or `resend`. |
| The controller is not read | The terminal says `MPC input: … waiting for one` or `is gone`; the Pads page lights nothing and the Live page, MPC pads, says what the engine waits for | Check the USB cable and that the MPC Sample is on. The engine looks about once a second and prints `MPC input: reading …` when it reads it; the set and the map stay as they were. If it keeps waiting while the MPC is on, find the MPC's name in the list of inputs it printed and start the engine with `--port <part of that name>`. |
| The band hears something else | Play: "The band hears" and "Last bar"; Pads: which pads are the kick, the snare and the hats; the terminal: `read K … S … H …` | Check the pads against the roles (`roles` in the set file; **Edit roles** on the Pads page, or the control `role`). Name `home` in the set file if you do not begin with your home groove. If the hits are read a step early, try `shift-ms`. |
| The band began somewhere else | The bar on the screen does not start at 0 | Stop Live, put the arrangement at its start and launch the home scene again. |
