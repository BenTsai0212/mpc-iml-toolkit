# The screen of play-set

The screen shows, on a page on your computer, what the built-in preset `play-set`
reads from your drums and where the band is going
([RFC 0007](rfcs/0007-a-set-to-play-through.md) step 5,
[ADR 0017](adr/0017-the-screen-of-play-set.md)). It is made for playing, not for
reading a log: you can read it from a step back.

It only shows. It changes nothing in the engine: the set (the control `set`), the pad
roles and the settings are chosen as before
([ADR 0016](adr/0016-set-files.md)); a control sent to the engine's control port 6450
does not need the reply port, so it can be sent while the screen runs.

## Start it beside the engine

Start the engine with the clock and `play-set`, without the Pure Data patch, then the
screen in a second terminal:

```bash
uv run mpc-iml --no-patch --preset play-set --clock
```

```bash
uv run python -m mpc_iml.screen
```

The screen prints the address of the page (`http://127.0.0.1:6452/`) and opens it in
the browser. It may be started before the engine: the page says that the engine does
not answer and goes on by itself once the engine is there. If the engine stops and
starts again, neither the screen nor the page needs a restart.

| Option | Default | |
| --- | --- | --- |
| `--port` | 6452 | the HTTP port of the page |
| `--engine-port` | 6450 | the engine's control port |
| `--reply-port` | 6451 | the port the screen listens on for the engine's replies |
| `--no-browser` | | do not open the page |

The page is served on `127.0.0.1` only, and it loads nothing from the network.

### One front end at a time

The screen is a front end, like the Pure Data patch and the Max for Live device: it
listens on the reply port 6451, so only one of them runs at a time
([ADR 0006](adr/0006-engine-protocol-1-2-layout-and-front-ends.md)). When the port is
taken, the screen stops with one line that names the port. Close the other front end
first (start the engine with `--no-patch`).

## What it shows

The page has three tabs at the top: **Play**, **Pads** and **Live** (keys 1, 2 and 3).
The browser remembers the one you chose. The tempo, the bar and the lights of the
phrase stay at the top on every page.

### Play

- **The band hears**: what the band takes your drums for, and how sure it is (one
  light: "heard once"; two: "sure"). "On your groove", "Coming back?", "Playing
  around", "Starting to play?", the move ("Half-time", "Four on the floor", …, with a
  question mark after one bar), "Fill", "Loosening up" or "Listening", with a line
  under it for the musician ("the band stays with you", "one more bar", …). Under
  that, the status line: "Band follows in 3 bars: …" when the band is about to go somewhere (it
  goes at the start of the next phrase of four bars), else where the band holds.
- **The band plays**: the map of the set. One column for each variant, with its
  colour and the way there ("your groove" for home), and one row for each level, the
  highest on top (the break is not shown). The cell the band is in says `on` and fills
  along its bottom as the meter rises; the cell it is going to blinks `in N`.
- **Your drums**: kick, snare and hats, 16 steps each. A dimmed step with a dot is in
  your groove (the home bar, once it is found); a step lights white when you hit it in
  this bar, and amber when you hit a step that is not in your groove. Under it, after
  the label "Last bar", the last bar against your groove, in a drummer's words: "exactly your groove", or "+1
  snare", "−2 hats", "1 kick moved", "kick on every beat", "snare on beat 3", "snare
  pickup", "no hats", "hats on every 8th". A hit one step early or late is the same
  hit.
- **Variation**: the steps each of the last 16 bars was off your groove; past the
  line (2) a bar is varied.
- **Density**: the hits of each of the last 16 bars; with `down` `sparse`, the line
  is `sparse-hits`.
- **Hold**: the meter, the bars held without a change, out of `meter-bars`. It shows
  0 and no lights while the clock is stopped or the engine does not answer.
- **Take**: where the band was in each of the last 64 bars (colour of the variant,
  height of the level), and the last time it went somewhere: the bar, why and where.
- At the top: the tempo the engine reports, the bar (from 0, as in the log) and the
  bar of the phrase.

When there is less to show, the page says why: the engine does not answer, another
preset is loaded, no set is chosen, the engine has no clock (`--clock`), or the clock
is not running (the map and the set are shown, the drums are empty).

### Pads

- **MPC pads**: the sixteen pads as on the controller (pad 1 bottom left, pad 16 top
  right), each with its number and what it is by the roles in use: Kick, Snare or Hat
  (read by the band), Free (yours: the band does not read it), and pads 15 and 16,
  which are never read. A pad lights for a moment each time it is hit, whatever its
  role and whether or not the clock runs. Nothing lights for the hits made before the
  page connected.
- **What each pad is**: the pads of each role in words ("Kick: pad 1", "Free: pads
  4–14", "15–16: never read"). The roles come from the set file, or the defaults when
  it names none, and change with the control `role` as before.
- **What the band reads from them**: the three rows of your drums, as on Play.

### Live

- **Connections**, each with a light (green: up; amber: needs attention; dark: off)
  and one line:
  - the engine: answering, or not;
  - the MPC pads: the newest hit (pad and velocity), the light blinking on each hit;
    with an engine that reports its input port, also that port, or what it waits for;
  - the clock from Live: running (with the bar), stopped, waiting, lost, or that the
    engine was started without `--clock`;
  - the tempo: Live's and the set's; amber when they differ by more than half a BPM,
    unknown while Live sends no clock;
  - the set: its title and name, or that none is chosen with the names there are;
    amber when set files were skipped;
  - the starts: the MIDI channel they go out on.
- **Scenes in Live**: the map of the set (variants by levels, the highest on top, and
  the break below when the set has one), each cell with the note that starts it, and
  the cell the band is in. The engine cannot see inside Live: the page shows what the
  engine sent, not which scene Live plays.

Live is drawn whatever is missing (no engine, another preset, no set, no clock): that
is when you read it. Neither page changes anything in the engine.
