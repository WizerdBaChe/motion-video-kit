# Changelog

All notable changes to this repository. Versions follow semantic versioning: minor = new capability,
patch = fix. Format after Keep a Changelog.

## [1.2.0] - 2027-01-02

Refresh from the origin, a new minor because the tools gained capabilities. The worked example film is unchanged.

### Added

- Revision lane for changing part of a finished film. `render.py --revise` draws in parallel in 2 s chunks and redraws
  only the chunks that changed since the last `--revise` render; `render.json` `revise` lists the changed seconds; the page
  scan reads only those. `tl.py voice --import <dir> --swap` replaces single narration takes and keeps the start of every
  other line unless a longer take has to push the next ones. `review.py revise` writes before/after sheets of the changed seconds only. Measured times: EVIDENCE.
- `tl.py voice --import`: recorded narration with its measured length, tied to the words it was recorded from (TV-12).
- `tools/storyboard_build.py`: a storyboard JSON whose key frames name narration lines, not seconds, to
  `film.timeline.json`.
- Timeline: `camera.kind` (13 camera moves) with one checkable `camera.constraint`; the `shot` framing object.
- Edit route: `light_layers.py` and the `light-layers` generation route (one layer per light of a locked frame).
- Work-structure: a relation can carry its reason; `ws.py find` and `ws.py usage` (`reluse.py`).
- Skill: §1b shot brief, §1c compose and edit layers, §2a changing part of a film, step 5a (a generator gets the user's
  own words first), playback-rate HUD, pixel-art and black-and-white dot looks, sound bridge and speed ramp (the last two
  untested).
- Controls K9 (with a mutant) and K10.

### Fixed

- Colour: films and edits are converted with BT.709 and the file says so. Files rendered before had BT.601 values and no
  tag; six flat test colours were up to 12 of 255 off in players that read HD as BT.709.
- Review: an unfilled round (`UNFILLED`), an unanswered blocker of an earlier round (`OPEN`) and a gate whose last round
  the maker wrote (`SELF_REVIEWED`) no longer read as PASSED; a gate whose blockers are answered but not looked at again
  reads `ANSWERED`, not `OPEN`; the three-round cap counts per author; another
  reviewer's `verdict.md` is kept.
- Page scan: rows that could not be read print `undetermined`, not 0; `--gpu` reaches the scan.
- Timeline: a recording missing from a version folder reads as unverified, not tampered; only product film types are asked
  for identity strings.

### Changed

- Controls: 17 of 17 rows (timeline selftest 368, review 165, edit 84, filmkit smoke 51, 160 shipped files).
- The filmkit kit hash moved: the first `--revise` render after an update draws everything.
- Declared edits E20 and E21 and three path rules (spec section 9).

### Not claimed

- The measured times come from one film on one machine. A change shown for 4 frames or fewer can be missed by the probe;
  `--revise full` draws every frame.

## [1.1.0] - 2026-12-10

Refresh from the origin (skill, lab tools and design documents; the worked example film is unchanged), a new minor because the tools
gained capabilities. Origin commits read: `~/.claude` skill, the film lab and the works folder at their HEAD of
2026-12-10 (the shas are in the release record, not in shipped text).

### Added

- Review: `review.py reception` subcommand (blind readers report what a finished film delivered; a judge compares
  it with the author's declarations; hand-written answers work without any dispatcher) with `reception.py`,
  its controls `selftest_reception.py`, and `checklists.json` (G0 story and G2 / G3 feedback-layer reading aids
  copied into a new findings skeleton).
- Edit route: footage into films: `derive.py` (frames and audio from a registered screen recording or camera
  take), `mix.py` (narration mix), `footage_card.py` (a reading card of what is in a footage asset), and the
  page helper `tools/edit/web/footage.js`.
- Timeline: `_tl/brief.py` (a director brief; page-built films are approved before they are built), `gen_route`
  for generated image assets (TV-25), lyric rhythm and a music track for music PVs, clip `covers` and the
  structure and direction-word checks (TV-23, TV-24).
- Filmkit: page scan (pagescan) now runs after every render by default (`--no-pagescan` turns it off); QF-6 lists a
  slow idle float of position (float-y / float-x); QF-9 and QF-10 thresholds are tunable with a labelled
  evaluation stage; glyph fallback in DOM and canvas text (FK-R-21); a delivery render reminds of the review
  gates that precede it (FK-R-20, warn only).
- Shared `tools/work-structure/` library (relation kinds and shape check, CB-2 direction words) that the review and
  timeline tools import by path; install it to `~/.claude/tools/work-structure/` (AGENTS.md install table).
- Skill text: camera position (機位) meaning, QF-6 float rows, T01 and T21 scoping, the works-contract verbs
  (the contract tool itself is still not shipped), the reception step before the step-8 verdict.

### Not shipped (read this before relying on them)

- `effects.py`, `pagescan_feedback.py` and its labels, the reception check's isolated one-shot runner (automatic
  `read` / `judge` needs it and calls a paid model, about US$0.3-1.5 per review; hand-written answers work), the
  works-contract tool, and the `tools/work-structure/` selftest with its Q012 calibration pair.
- A clean-home edit selftest prints 5 `[skip]` lines (ComfyUI, transcript x2, real media x2) and still says
  "81/81": a skip is not a pass. Optional inputs: `LTM_REPO`, Windows OCR language packs, a SAPI voice.
- numpy must be 2.5.2 or newer; the recorded runs used 2.5.2 supplied through PYTHONPATH because the machine's
  installed 2.2.6 fails the screenlines selftest.

### Changed

- Controls: 14 of 14 rows, numbers refreshed (timeline selftest 257, review 113, edit 81, filmkit smoke 51,
  155 shipped files). Every control now runs under an empty HOME with the work-structure library installed
  there, so none can read an installed `~/.claude`.
- `verify/requirements.txt`: numpy 2.5.2 or newer (`screenlines.py --selftest` fails on numpy 2.2.6).
- Declared edits E8 to E19 and new path tokens (spec section 9): optional third-party test media paths, the
  one-shot runner folder (now overridable by `ONESHOT_LAB`, stubbed by the selftest), one session id removed.
- The edit selftest's earlier failing-control behaviour is fixed at the origin (a failed control no longer ends or
  hides the run).

## [1.0.0] - 2026-11-10

First public release.

### Added

- Skill `motion-video`: router, the ten-step order of work, five method documents (whole-film rules, film
  types, rhythm / transitions / camera, build and export, evidence and instruments) and the element-level
  motion-parameter table, as a byte copy of the origin (`reference-impl/`).
- `tools/timeline/`: the director-sheet layer (`tl.py` validate --static / resolve / validate --timed / view /
  approve), schema, components and a selftest (201 checks).
- `tools/filmkit/`: `render.py`, `check.py`, `transform.py`, the rules file with its selftest (43 checks) and
  the filmkit smoke selftest (45 checks).
- `tools/review/`: the review loop (gates G0-G3, refusal rules) with a selftest (43 checks).
- `tools/edit/`: the edit route (EDL / OTIO, asset provenance) with a selftest (16 controls).
- 29 measuring instruments with `--selftest` (five helper scripts have none).
- Worked example film `films/fanout-pool-explainer/` (director sheet, page, bundled fonts).
- Design and production documents under `reference-impl/docs/`.
- README (Traditional Chinese and English), `docs/DEVELOPER.md`, `docs/BUILD-SPEC.md`, `docs/EVIDENCE.md`,
  `AGENTS.md`, `llms.txt`.
- `docs/assets/`: scripts that regenerate every README image (workflow diagram, director sheet and storyboard,
  showcase animations).
- `verify/run_controls.py`: eight two-sided control groups K1-K8; `verify/controls_run.txt`: the recorded run.

### Changed from the origin (declared edits, spec section 9)

- Machine paths of the origin environment are replaced by neutral tokens; project and round names that
  identify a third party or a private location are replaced by a neutral description.
- One selftest expectation that reads the git history of the origin (a 40-hex commit id) is conditioned on a git
  checkout being present, so it holds in a plain archive.
