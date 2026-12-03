# ADR 0017: The screen of play-set

- Status: Proposed
- Date: 2026-12-03
- Related: RFC 0007 (step 5), ADR 0004, ADR 0006, ADR 0009, ADR 0016, #328, #330, #340

## Context

RFC 0007 step 5 is the screen: the map of the set, where the band is and is about to
go, and the meter. Since #328 `play-set` reports in its state replies (ADR 0009)
everything a screen needs. A person chose the look from a prototype (#330). The
screen must not make the sound late or uneven, must not need a new dependency, and
must not control the engine (RFC 0007: the drums are the only controller).

## Options

### Where the screen runs

- **A separate program beside the engine, a front end like the others (chosen).**
  `python -m mpc_iml.screen` speaks ADR 0004 on UDP; the engine and `play-set` are
  not changed, and nothing it does runs on the engine's threads.
- Inside the engine (an HTTP server in the engine process): no second command, but
  page requests would share the process that places hits on the grid, and the engine
  would change for one preset.
- Inside the Pure Data or Max front end: their drawing is too limited for this
  layout, and the work would be done twice.

### How the page is served

- **The standard library's `http.server` (chosen).** No new dependency;
  `pyproject.toml` and `uv.lock` are unchanged.
- Gradio, already the optional `demo` extra: not in the core install, and made for
  forms, not for a panel that changes on every hit.
- A web framework (aiohttp, FastAPI): a new dependency for one page.

### How the page learns of changes

- **Server-Sent Events (chosen).** One response that stays open; the browser's
  `EventSource` reconnects by itself, and the standard library can write it.
- WebSocket: needs a handshake and framing the standard library does not have, and
  the page never sends anything.
- Polling: late by up to the period, or many requests for nothing.

### Where the view is made

- **In Python, as one JSON object with the words for a person in it (chosen).**
  `screen.view.view` is pure: tests can check every line of the page without a
  browser, and the words sit next to the rules they describe (`grooves.feel`,
  `setmap`). The page only draws the object.
- In the page's script from the raw replies: the rules and the words would be in
  JavaScript, which CI does not test.

## Decision

- `python -m mpc_iml.screen` (`--port`, default 6452; `--engine-port`, 6450;
  `--reply-port`, 6451; `--no-browser`) listens for replies on `127.0.0.1` at the
  reply port and serves the page on `127.0.0.1` only. It is a front end under ADR 0006:
  one front end at a time; when the reply port is taken it stops with one line that
  names the port.
- It sends `hello` with its reply port until the engine answers `version`, then `ping`
  every half second, and `state/get` every 5 seconds while the clock does not run.
  When nothing comes back for 2 seconds the engine does not answer, and it sends
  `hello` again. Under `/mpciml/preset/` it sends only the four controls of the
  amendment below (#340).
- It keeps the newest arguments of every reply. A snapshot of `play-set` ends with
  `hears`; at that moment it keeps a short history (where the band was in the last 64
  bars, `away` and `hits` of the last 16 bars read, the last time the band went
  somewhere), which begins again when `bar` goes back or the set changes.
- `/` is one HTML file with its styles and script, which loads nothing from another
  host (system fonts in place of web fonts). `/events` is the view as Server-Sent
  Events: the whole view when a page connects, then again whenever it changes.
- The view says which case it is when there is less to show: the engine does not
  answer, another preset is loaded, no set is chosen, no clock, or the clock is not
  running.
- The page has three tabs (#338): Play; Pads (the sixteen pads by their roles, lit
  when their number in `pad-hits` goes up, and the pads of each role in words); and
  Live (the engine, the pads in, the clock, the tempo, the set and the starts, each
  with a light and its words, and the scenes with the note that starts each). Both new
  pages come from `view.view` as Play does, and only show; the moment a pad lights is
  the page's.

## Consequences

Benefits:

- `ensemble`, `play-set` and the engine are unchanged; the screen can be closed or
  started at any time without touching what plays.
- No new dependency, and the page works without a network.
- Every word on the page is tested in pytest.

Costs:

- A second command beside the engine, and the Pure Data patch cannot run at the same
  time (one front end at a time).
- UDP may lose a reply; the next snapshot (at the next bar line, or the next
  `state/get` while the clock does not run) mends it.
- The page is one large file that CI only checks for being served and for loading
  nothing from another host; how it looks is checked by a person.

## Amendment (#340): four controls from the page

Setting up for a set meant typing controls of `play-set` in a terminal, among them one
`learn-start` with a variant and a level for each scene while Live waits in its MIDI
map mode. The screen already shows the result of each on Pads and Live, so those
pages may now send them:

- **Only these**: `set <name>`, `role <pad> <role>`, `learn-start <variant>
  <level-or-break>` and `resend`, besides `hello`, `ping` and `state/get`; nothing else
  under `/mpciml/`. They are controls there were, sent from another place: **nothing
  new to adjust while playing**, so RFC 0007's rule stands. The engine decides, as for
  any front end, whether one is allowed: it refuses `set`, `role` and `learn-start`
  while the clock runs, and `resend` while it does not; the drums stay the only
  controller while playing. The settings of `play-set` stay out of the page.
- **The server checks the shape** before it sends (`view.control`): a pad 1 to 14 as a
  whole number, one of the four roles, a set, variant, level or break that is in the
  replies it holds, the right number of arguments. Anything else is refused and
  nothing is sent.
- **Three checks on a request** (`POST /control`; never a `GET`): its `Host` is the
  screen's own address (`127.0.0.1:<port>`), its `Origin`, when it has one, is the
  screen's own, and it carries (`X-Screen-Token`) the token the screen made at random
  when it started and wrote into the page it served. Another page in the same browser,
  or a name that resolves to `127.0.0.1` (DNS rebinding), cannot make the screen send.
  A refused request sends nothing. The server still listens on `127.0.0.1` only.
- **Two switches, off when the page loads**: "Edit roles" on Pads and "Set up" on Live;
  the buttons that act are shown only while one is on. Play has no control.
- The view says for each control whether it can be used now and, if not, why in a few
  words ("stop Live first", "start Live first", "no set chosen", "the engine does not
  answer"); a button that cannot be used is drawn as such and sends nothing. An
  `/mpciml/error` for the control last sent is shown, in the engine's words, on the
  page it was sent from until the next control or 5 seconds; after a control that
  worked, the state the engine sends shows the change.

Options not taken: a control port of the page's own beside the engine's (the engine
already checks and answers every control); controls on Play (it is for playing); no
token, trusting `127.0.0.1` alone (any page the browser opens can post to it).

Follow-up work:

- A person plays with the screen beside the engine (#330, `needs-human`): the drums
  light as they are hit, the line and the map follow the log of the same take, and
  the sound is not late or uneven.
- Out of scope here: the settings of `play-set` from the page, a page for making a set, writing roles to a set file, replaying a take, a light that runs over the steps, starting the
  screen from `mpc-iml`.
