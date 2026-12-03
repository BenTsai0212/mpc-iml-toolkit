# The screen of play-set

The screen shows, on a page on your computer, what the built-in preset `play-set`
reads from your drums and where the band is going
([RFC 0007](rfcs/0007-a-set-to-play-through.md) step 5,
[ADR 0017](adr/0017-the-screen-of-play-set.md)). It is made for playing, not for
reading a log: you can read it from a step back.

Play only shows. Pads and Live can also set up, behind a switch: the role of a pad,
the set, the mapping of each scene in Live and `resend` (#340). These are the controls
`role`, `set`, `learn-start` and `resend` of `play-set`, sent from the page in place of
a terminal; the engine decides, as before, whether each is allowed. The settings are
chosen as before ([ADR 0016](adr/0016-set-files.md)); a control sent to the engine's
control port 6450 does not need the reply port, so it can be sent while the screen
runs.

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

The page is served on `127.0.0.1` only, and it loads nothing from the network. Open
it at the address the screen prints: a control is sent only for a request from the
page the screen served (its own address, its own origin, and a token made at random
each time the screen starts), so a page opened as `localhost`, an old tab from before
a restart, or another site cannot send one; reload the page after the screen
restarts.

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
is when you read it.

## Setting up from the page

Each of Pads and Live has a switch at the top of its first panel, off whenever the
page loads: **Edit roles** and **Set up**. The buttons that change something are shown
only while it is on. Play has no control.

- **Pads, Edit roles**: click a pad (1 to 14; pads 15 and 16 cannot be chosen), then
  one of Kick, Snare, Hat or Free. That sends `role` once. A role set here holds until
  the set is chosen again (it is not written to the set file), and it begins the map
  again.
- **Live, Set up**:
  - **Set**: the names in the data folder's `sets/`; click one to send `set`.
  - **Map**: one button on each scene (and on the break when the set has one) sends
    `learn-start` for that cell: its note once, for Live to learn. Put Live in MIDI map
    mode first, choose the scene's launch button, then click Map; outside MIDI map
    mode a note that is already mapped starts its scene.
  - **Resend**: sends `resend`, the start of the cell the band is in, when Live and the
    band disagree.

A control that cannot be used now is drawn dimmed, sends nothing, and says why:
"stop Live first" (`set`, `role` and Map while the clock runs), "start Live first"
(Resend while it does not), "no set chosen", "start the engine with --clock", "play-set
is not loaded", or "the engine does not answer". When the engine refuses a control,
its words are shown in red on the page it was sent from until the next control or 5
seconds; when it does what was asked, the page shows the new state the engine sends.
