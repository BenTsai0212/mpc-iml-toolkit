# The screen of play-set

The screen shows, on one page on your computer, what the built-in preset `play-set`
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
