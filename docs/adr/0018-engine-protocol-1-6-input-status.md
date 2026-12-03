# ADR 0018: Engine protocol 1.6, the engine waits for the MPC and says which

- Status: Proposed
- Date: 2026-12-03
- Related: ADR 0002, ADR 0004, ADR 0006, ADR 0008, ADR 0009, #335

## Context

The engine opened the MPC's MIDI input once, when it started. With no input whose
name contained `--port` (`MPC` by default) it stopped with `no MIDI input port
contains …`, so a musician who started the engine before switching the MPC on had to
start it again. When the cable came out while the engine ran, nothing said so, and
the MPC was not read again when it was back: the engine had to be started again, and
a preset and a set chosen again. On a stage that is a silence with no hint of why.

No front end can tell either: the protocol has no reply about the gesture input.

## Options

### 1. Who waits

- **The engine's live source, asked for by the engine (chosen).** `LiveSource` gets
  a `wait` mode; only the engine's `run()` uses it. `record`, `demo` and `trial`
  keep failing with `PortNotFoundError`: there a missing MPC is a mistake to fix
  before a take, not something to wait for.
- Every user of `LiveSource` waits: a recording or a trial would start and record
  nothing, without an error.
- A wrapper source around `LiveSource`: two clocks to keep on one time base.

### 2. How it notices

- **A thread looks at the system's input ports about once a second, each time with
  a new backend object (chosen).** A port that is no longer listed is lost; the
  first port that matches is opened. A new `rtmidi.MidiIn` for each look sees a
  device plugged in later, which an object made earlier may not. Looking happens
  outside the lock that reading holds, so a hit that arrives during a look is
  stamped as early as before.
- Look where messages are read: a slow look (CoreMIDI can take tens of
  milliseconds) would delay the stamp of a hit.
- Device notifications from the MIDI library: `python-rtmidi` has none.

### 3. What a front end learns

- **A new reply `/mpciml/input` (chosen).** A minor change under ADR 0004.
- A new error code: the input coming and going is a state, not an error of a
  message.
- The engine's log only: a front end cannot show it.

## Decision

### Protocol 1.6

The protocol version becomes **1.6** (`PROTOCOL_VERSION = (1, 6)`); the engine
prints and sends 1.6. ADR 0004 to ADR 0009 stay as they are; this ADR adds one
reply and lengthens the full state, which is a minor change (ADR 0004,
Versioning). There is no new message, error code, state rule or port.

| Reply | Arguments | When |
| --- | --- | --- |
| `/mpciml/input` | `s` status, `s` text | In the full state, right after `clock` and before the preset's state replies; whenever the status changes |

| Status | Text | Meaning |
| --- | --- | --- |
| `ok` | the name of the open port | The engine reads the MPC |
| `waiting` | the text looked for (`--port`, `MPC` by default) | No input port matches; the engine looks again about once a second |
| `replay` | `-` | The gestures come from a recording (`--replay`) |

- **Full state**: `state`, `preset`, `layout`, `names`, `kit`, `pads`, `counts`,
  `trained`, `clock`, `input`, then the active preset's state replies, so the full
  state still ends with the preset's state (ADR 0009). An engine without gesture
  input (only in tests and embedding) sends no `input`.
- The Pure Data and Max front ends ignore the new reply and are not changed. Showing
  the status in the screen of `play-set` (ADR 0017) is later work.

### The engine waits for the MPC

- `python -m mpc_iml.engine` and `mpc-iml` with live input start when no input port
  matches: one line says that the engine waits for a port whose name contains that
  text and lists the input ports there are. Control messages, the MIDI clock,
  presets and the state work as with the MPC; only pad input is missing. `--replay`
  is unchanged.
- While waiting the engine looks about once a second (`LOOK_INTERVAL`); when a port
  matches it opens it, logs `MPC input: reading '<name>'`, and reads it from then on.
- **Never its own ports.** The engine's port for notes is called `mpc-iml`, which
  contains `MPC`, and once it is open the system lists it among the input ports.
  Each look leaves out the ports the engine makes, by the names it gives them at
  that moment: the port for notes and the presets' MIDI outputs while open, and the
  clock input with `--clock`. A port name that contains one of them is left out (on
  ALSA the name has a client name and numbers around it). Ports opened with
  `--midi-port` or `--clock-port` belong to another program and are not left out.
  The line that says the engine waits lists the engine's own ports too, marked
  `(this program's own)`. This does not depend on the order in which `start()`
  opens the ports.
- While a port is open each look checks that its name is still among the system's
  input ports; when it is not (within about two seconds), the engine closes it, logs
  one line, and waits again. Every pad that was down is released then: note-off
  events for those pads enter the stream at that time, so frames, a running model,
  a preset's clock hook and a take see the release.
- **One time base.** The `t` of events begins when the source starts, not when a port
  is opened, and a port opened later does not begin it again: events before and
  after a reconnect are on one clock (ADR 0008's clock and the take of `--takes`
  included), and `t` never goes backwards. MIDI clock arriving while the MPC is
  away is handled as before, so the position in the song stays right.
- Never two ports open at once, and no message is read twice. A look that fails is
  logged once and looking goes on.

## Consequences

- A musician can switch the MPC on after the engine, and pull and put back the cable
  while playing; the preset, the set, the kit and `run` stay as they were.
- A front end can show whether the MPC is read; none does yet.
- A cable pulled and put back between two looks is not noticed. Whether the MPC is
  then read again depends on the MIDI system keeping the port; the check with the
  MPC (#335, `needs-human`) shows it.
- The engine makes a MIDI input object about once a second for as long as it runs.
- Front ends written for 1.0 to 1.5 keep working.
