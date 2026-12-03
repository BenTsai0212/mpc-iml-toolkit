# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Until 1.0, interfaces may still change between 0.x releases.

## [Unreleased]

### Added

- The READMEs open with playing a set from the drums, and a guide in both languages,
  `docs/play-set.md`, takes a musician from an empty Live set to playing (#341,
  RFC 0007 step 6, the text).
- The screen of `play-set` (#330, ADR 0017, RFC 0007 step 5):
  `python -m mpc_iml.screen` (`--port`, `--engine-port`, `--reply-port`,
  `--no-browser`) is a front end beside the engine that serves a page on `127.0.0.1`
  only. Its page **Play** shows what the band hears, the map of the set, the drums
  against the home bar, the meter and the take; the pages **Pads** and **Live** (#338)
  show the pads and their roles, and the connections and the scenes with their notes.
  Behind a switch, **Pads** changes the role of a pad and **Live** chooses the set,
  sends the start of a cell for mapping and resends (#340); settings are still sent
  as commands. See `docs/screen.md`.
- The state of `play-set` for a screen (#328, #331, #334, ADR 0016 amendment): the
  map of the chosen set, the bar being played and its hits so far, the home bar, what
  the band hears and how sure, and the hits of every pad, sent after every pad hit
  too.
- A set file can name the `home` it is written for, its `time` and four on the floor
  (#326): the map takes them from the file instead of from the first feel the drums
  hold.
- A set file can name the `settings` it is played with (#324): choosing the set
  applies them, and a setting it does not name goes back to its default. `shift-ms`
  is not one of them.
- The engine option `--takes <folder>` keeps each run as a take (#314): a recording of
  what the engine read and a log of every line it printed, and with a clock input the
  time stamp of each clock message (#316).
- The move `varied` (#320, #322): playing around the home bar is a move that a
  variant may name; it is read against the home bar, found once when the map begins.
- The preset `play-set` (#304, ADR 0016 amendment, RFC 0007 step 3) plays a set from
  the drums with `--clock`: at every bar line it reads the bar, gives the map the
  feel that is held, and sends the start of the next cell as a MIDI note during the
  last bar of a phrase; a fill is read at step 12 of that bar (#298) and its start
  sent at once. Controls `set`, the settings of the map, `resend` and `learn-start`.
  It reads with the set's pad `roles` and the control `role`, and its log and state
  say what was read (#308); it gains `shift-ms` and `fill-more`, and holds each part
  of the feel by itself (#310); a bar whose time cannot be read says nothing about
  the time that is held (#312).
- The map of a set (#297, #302, `mpc_iml.setmap`, RFC 0007 step 2): where the band is,
  where it is about to go and why (a move, a fill, a sparse bar, half-time), and the
  meter, with the settings `down`, `fill-bars`, `fill-hits`, `gate`, `gate-bars`,
  `half-time`, `meter-bars` and `sparse-hits`; a fill is told from the first bar of a
  move and from silence (#302). No I/O.
- The feel of a groove and the moves between two feels (#294,
  `mpc_iml.grooves.feel`, RFC 0007 step 1): `half-time`, `double-time`,
  `four-on-the-floor`, `hats-16ths`, `hats-8ths`, `lighter` and `heavier`.
- Set files (#297, ADR 0016, RFC 0007 step 2): `mpc_iml.sets` reads and checks
  the format `mpc-iml-set`, the layout of a Live set written by the musician
  (levels from the lowest, an optional break, home and up to five neighbour
  variants each reached by a move of `grooves.feel.MOVES`, and the MIDI note that
  starts each cell). `python -m mpc_iml.sets check <file>…`; an example with
  invented names in `examples/sets/`. Nothing is sent to Live yet.

- `ensemble` control `learn-cc` (#159, ADR 0009 amendment): sends only the
  brightness CC (`filter-cc` on `melody-channel`) as a sweep 0-127, downwards on
  every other call, so Live's MIDI Map Mode maps the CC instead of a melody note;
  refused while the clock is running or `filter-cc` is 0. Group 8 **Ensemble** of
  the Pure Data patch gains a `learn_CC` button with the CC and channel next to it.
  The READMEs' mapping steps now stop Live and use it.

- The Ableton Live starter set (#104, RFC 0003): `assets/ableton/mpc-iml-starter.als`,
  one MIDI track with an Instrument Rack of built-in Live 12 devices whose eight
  macros are named after the `pressure` outputs and stored mapped to CC 20-27 from
  the port `mpc-iml`, and the rack alone as `assets/ableton/mpc-iml-starter.adg`
  (without the mappings). Built and played in Live 12 Standard, no Max for Live; the
  READMEs explain its use ("Ableton Live starter set"). Not yet opened on a clean
  Live installation.
- Engine protocol 1.3 (ADR 0007, #100): `/mpciml/kit/list`, `/mpciml/kit/load`,
  `/mpciml/module/list`, `/mpciml/pad/module`, `/mpciml/pad/select/start` and
  `/mpciml/pad/select/stop`; the replies `/mpciml/names`, `/mpciml/kits`,
  `/mpciml/modules`, `/mpciml/kit`, `/mpciml/pads` and `/mpciml/pad/hit`. The full
  state is `state`, `preset`, `layout`, `names`, `kit`, `pads`, `counts`,
  `trained`. `kit/load` and `pad/module` train automatically (refused with
  `wrong_state` while a retrain runs); `examples/clear` clears the kit;
  `examples/save` and `examples/load` keep the kit and pad assignments in recording
  format version 2. Front ends for 1.0 to 1.2 keep working; the Pure Data patch and
  the Max for Live device do not use the new messages yet.
- The data layer for kits and modules (ADR 0007, #99), with no engine messages yet:
  `Preset.output_names` (optional; `pressure` names its outputs `brightness`,
  `resonance`, `drive`, `space`, `motion`, `pitch`, `texture`, `level`); module
  and kit JSON files with loaders and validation (`mpc_iml.content`), the built-in
  module `none`, 9 modules and the kits `filter-play` (default), `texture-lab` and
  `ambient-space` for `pressure` (resting values provisional until a hardware
  playtest); the entry point group `mpc_iml.content` for content from other
  packages; example generation (`mpc_iml.generation`: 4 takes per pad, a rest
  take, additive combined takes, per-pad amount, clamping, replacing one pad's
  takes). Fitting the built-in model on a full kit (3,400 frames) took about 0.8 s
  on a 4-core cloud runner.
- Recording `format_version` 2 (ADR 0007): `example_start` may carry `module`,
  `pad` and `amount`, the header `kit` and `combine`. The toolkit writes version 2
  only for files with generated takes and reads versions 1 and 2; version 1 files
  are unchanged.
- Engine protocol 1.2 (ADR 0006, #66): the reply `/mpciml/layout <targets>
  <controllers>`, sent after `/mpciml/preset` on `preset/load` and in the full state,
  tells a front end the active preset's number of target values (0 when not
  declared) and MIDI controllers (0 without MIDI output). ADR 0006 also records the
  shared spec for the Pure Data and Max for Live front ends (groups, button names
  and order, the status line for errors). Front ends for 1.0 and 1.1 keep working.
- The general Pure Data front end `patches/mpc-iml.pd` (#66, ADR 0006) for every
  preset: it connects on open, lists the installed presets as buttons, shows class
  buttons or as many target sliders and learn buttons as `/mpciml/layout` reports,
  covers every control of ADR 0004 and ADR 0005 that a musician needs, and shows
  engine errors on a status line in the patch. Pd vanilla 0.54, no externals; not
  yet checked in Pure Data or on hardware.
- The launch command `uv run mpc-iml` (#66, `mpc_iml.launch`): starts the engine
  with the data folder `./mpc-iml-data` and opens `patches/mpc-iml.pd` with the
  system's default app for `.pd` files (it prints the path when it cannot).
  `--no-patch` starts only the engine, for the Max for Live device or another front
  end; the other options are the engine's. The READMEs have a step-by-step
  walkthrough for musicians, "Play in 20 minutes", not yet timed on hardware.
- The Max for Live device's source `patches/mpc-iml.maxpat` (#86, ADR 0006): a Max
  MIDI Effect that passes MIDI through and has the same groups and controls as
  `patches/mpc-iml.pd`, generated by `tools/m4l/build_device.py` and checked by
  structure tests. The READMEs explain building the device in Max and playing with
  it ("Use the Max for Live device"); not yet checked in Live.
- `mpc_iml.engine.run` and `add_engine_options`, so other commands can start the
  engine with its options.
- `mpc_iml.examples.pressure_features`: 16 values, per pad, pressure (0-1), without
  velocity or the held flag (#76).

### Changed

- With a clock input, the engine opens its own MIDI output for notes when it starts,
  before the DAW plays, not on the first note (#318): a port that appeared while Live
  played could stall Live's MIDI clock.
- The presets `demo` and `pressure` name `patches/mpc-iml.pd` as their front end
  (#66).
- The preset `pressure` uses `pressure_features` instead of `played_features`
  (#76): a press rises from 0 with pressure, a very light hold that retriggers on
  the MPC Sample no longer drops to rest, and strike velocity has no effect. Its
  model input goes from 32 to 16 values, so retrain existing models; saved example
  files load unchanged. `played_features`, the preset `demo`, `/wek/inputs` and
  ADR 0002 do not change.

### Removed

- `patches/pressure.pd`, the first front end of the preset `pressure` (#92). It was
  kept as the hardware-checked fallback until `patches/mpc-iml.pd` passed the
  20-minute walkthrough on hardware (#66); use `uv run mpc-iml --preset pressure`
  and `patches/mpc-iml.pd`, which has the same controls (`t1`-`t8`, `record`,
  `stop_recording`, `train`, `run`, `stop`, `clear`, `save`, `load`, `l1`-`l8`).

## [0.1.0] - 2026-11-16

First release: the shared plumbing of the interactive machine learning loop with an
Akai MPC Sample and a Mac.

### Added

- Input: live MIDI input from the MPC over `python-rtmidi` and replay of
  recordings, interchangeable downstream (`mpc_iml.sources`), with MIDI decoding
  (`mpc_iml.midi`) and a typed event model for MIDI messages and example markers
  (`mpc_iml.events`).
- Recording: recordings as JSON Lines (`mpc_iml.recording`, format in ADR 0002)
  and a recorder for live input (`python -m mpc_iml.record`).
- Frames: pad mapping and frames computed from events, 49 OSC input values per
  frame, with a real-time frame clock for live input (`mpc_iml.frames`).
- OSC: a sender that follows Wekinator's defaults, `/wek/inputs` on port 6448 and
  `/wek/outputs` on port 12000 (`mpc_iml.osc`).
- IML loop: training examples from the marked segments of recordings
  (`mpc_iml.examples`), a model extension point (`mpc_iml.model.Model`), built-in
  scikit-learn models (`mpc_iml.sklearn_backend`), and the loop that trains, runs
  and retrains without restarting, or sends only `/wek/inputs` so Wekinator can
  act as the model (`mpc_iml.loop.IMLLoop`).
- Practice-repository template: `python -m mpc_iml.new <directory>` creates a
  project that pins this toolkit to the git tag of the running version.
- Reference example: `python -m mpc_iml.demo`, with an optional Pure Data receiver
  (`examples/reference/receiver.pd`).
- `CITATION.cff` for citing the toolkit.

### Known gaps

- The one-hour README test (#27) has not been done yet.
- The Pure Data patch of the reference example has not been verified (#24).
- Light holds retrigger on the MPC (#43).

[Unreleased]: https://github.com/BenTsai0212/mpc-iml-toolkit/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/BenTsai0212/mpc-iml-toolkit/releases/tag/v0.1.0
