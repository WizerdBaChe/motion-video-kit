<div align="center">

# motion-video-kit

**Make a whole video with code: write one director sheet that fixes the audience, tone, sections, transitions and camera first, then compute every frame, export an MP4, and measure whether the film followed the sheet.**

A Claude Code skill (motion-video, with five method documents) + the director-sheet tool (timeline: validate, resolve times, approve) + render-and-check tools (filmkit) + a review loop (review) + an edit route (edit) + 29 measuring instruments that each carry a self-test + one complete worked example film.

[繁體中文](README.md) · **English**

[![release](https://img.shields.io/github/v/release/WizerdBaChe/motion-video-kit?style=flat-square)](https://github.com/WizerdBaChe/motion-video-kit/releases/latest)
[![code: MIT](https://img.shields.io/badge/code-MIT-22863a?style=flat-square)](LICENSE)
[![docs: CC BY 4.0](https://img.shields.io/badge/docs-CC_BY_4.0-22863a?style=flat-square)](LICENSE-DOCS)
[![Claude Code skill](https://img.shields.io/badge/Claude_Code-skill-1f2328?style=flat-square)](AGENTS.md)
[![Python 3.12](https://img.shields.io/badge/python-3.12_tested-1f2328?style=flat-square)](docs/DEVELOPER.md)
[![Windows 11](https://img.shields.io/badge/Windows_11-tested-1f2328?style=flat-square)](docs/DEVELOPER.md)

[Showcase](#what-it-makes) · [The core: director sheet](#the-core-the-director-sheet-storyboard) · [Use it](#use-it) · [Limits](#limits) · [Developer docs](docs/DEVELOPER.md) · [Agent entry](AGENTS.md) · [Changelog](CHANGELOG.md)

<img src="docs/assets/showcase-hype-ad.gif" alt="Animated excerpt of a 30-second hype ad: headline type, download progress and page cards cut on the beat, with camera push-ins and transitions changing the picture frame by frame. Rendered with this repo's method and tools." width="560">

<sub>An excerpt of a hype ad rendered with this repo's method and tools (animation; the full MP4 is a release asset).</sub>

</div>

## What it solves

Ask an AI for a video and the usual bad outcomes are:

- **It starts drawing at once.** Nobody asked who watches, what they should do afterwards, or how hot the tone is: every section is flashy and the whole has no point.
- **"Does this section flow" is a feeling.** Where a section change sits against the beat, whether narration and picture line up, whether the camera moves: nobody measures; you learn it is wrong only after watching.
- **Each revision forgets the last.** Round two quietly reverts what round one settled.

This kit separates thinking from making and leaves a checkable record at every step:

| Stage | What you get | What guards it |
|---|---|---|
| **Confirm first** | purpose, film type, where it plays, audience, the one thing to remember, energy (calm / lively / hype) | the skill requires these to be asked and written first; with nobody to ask they go to `questions.md`, never guessed |
| **Director sheet** (the core) | one `film.timeline.json`: per section start, duration, freedom, motion intent, key frames | `tl.py` validates format and timing, resolves to seconds, and a sheet is approved before any page is built |
| **Build and export** | a page whose every frame is a pure function of time; filmkit captures frame by frame, encodes, verifies, and publishes the file name only if it passes | `tools/filmkit/check.py` gives a five-line verdict and rule rows (FK-R) on the file |
| **Measure and review** | 29 instruments with a self-test (beat alignment, narration lock, camera, motion density, product-claim truth...); four review gates G0-G3, at most 3 rounds | each of these 29 has `--selftest` (synthetic known-true and known-false inputs); the review loop's refusal rules have self-tests |

## What it makes

Each clip below is an excerpt of a complete film made with this method and these tools, grouped by use. The animations are reduced; full MP4s are on the [v1.0.0 release page](https://github.com/WizerdBaChe/motion-video-kit/releases/tag/v1.0.0) (the five MP4s are attached to that release; the example page and director sheet are unchanged, so later releases do not re-attach them). (On-screen text is mostly Traditional Chinese; products and companies in the films are fictional or the author's own work; no real people. The hype ad shows illustrative badges with fictional account names and platform abbreviations (IG / YT / TH), and no third-party logos.)

<table>
<tr>
<td width="50%" valign="top">

**Hype ad: beat cuts, camera push-ins**<br>
<sub>A 30-second ad for a download tool: headline type, progress and page cards change on the beat. Full MP4: release asset <code>showcase-hype-ad.mp4</code></sub>

<img src="docs/assets/showcase-hype-ad.gif" alt="Hype-ad excerpt: fast-cut headline type and download-progress frames." width="100%">

</td>
<td width="50%" valign="top">

**Product intro: one feature, one screen**<br>
<sub>A section of a product intro: each screen says one thing, and the transition carries the previous screen's shape into the next. Full MP4: <code>showcase-product-intro.mp4</code></sub>

<img src="docs/assets/showcase-product-intro.gif" alt="Product-intro excerpt: one feature per screen with transitions linking them." width="100%">

</td>
</tr>
<tr>
<td width="50%" valign="top">

**Narrated explainer: explaining fan-out concurrency in pictures**<br>
<sub>The worked example fanout-pool-explainer (its page ships here, so you can re-render it). Full MP4: <code>showcase-narrated-explainer.mp4</code></sub>

<img src="docs/assets/showcase-narrated-explainer.gif" alt="Explainer excerpt: one task fans out like a hand fan into many lanes, then queues into a fixed number of slots." width="100%">

</td>
<td width="50%" valign="top">

**WebGL 3D scene**<br>
<sub>A 3D scene built in the page with Three.js; every frame is still computed from time, so it exports frame by frame. Full MP4: <code>showcase-webgl-scene.mp4</code></sub>

<img src="docs/assets/showcase-webgl-scene.gif" alt="3D-scene excerpt: the camera moves among programmatically generated shapes." width="100%">

</td>
</tr>
<tr>
<td colspan="2" valign="top">

**Text motion: one line, different motion vocabularies**<br>
<sub>Each motion name is implemented and described, to check that the name matches what was made. Full MP4: <code>showcase-text-motion.mp4</code></sub>

<img src="docs/assets/showcase-text-motion.gif" alt="Text-motion excerpt: headline type appearing, moving and leaving in different ways." width="560">

</td>
</tr>
</table>

<sub>The animations are cut from the full MP4s by <code>docs/assets/build_showcase.py</code> (commands in the <a href="docs/DEVELOPER.md">developer docs</a>). The explainer can be re-rendered from the page and filmkit shipped here; the page sources of the other four are not in this repo, only the finished films. Audio is removed from the published hype-ad and product-intro MP4s.</sub>

## The core: the director sheet (storyboard)

The core of the method is not the renderer and not the instruments. It is the **director sheet**: the table written and approved before any building starts.

<img src="docs/assets/core-director-sheet.png" alt="The director sheet's view page: a timeline splitting this 57.5-second film into S0 and S1 openings, five feature sections F1-F5, two end cards E1 and E2 and a short end hold; below, decision cards: film type narrated-explainer, audience (people who can code but have not met concurrency), energy lively, rhythm source content, the one thing to remember; each card says whether the user or the model decided it, with its evidence." width="100%">

<sub>A real view page produced by this repo's <code>tl.py</code> from the shipped example film. Labels in the picture are Traditional Chinese.</sub>

What each section of the sheet says is the film's contract:

<img src="docs/assets/core-storyboard.png" alt="The same film's storyboard: nine cells (S0, S1, F1-F5, E1, E2), each with its time span, key-frame stills actually rendered from the page at the key times, a one-line headline, transition and camera goal, a freedom tag and a motion-intent line per moving element." width="100%">

<sub>Built by <code>docs/assets/build_core.py</code>, which renders the key frames of the example film and composes the sheet into this storyboard. Labels are Traditional Chinese and English.</sub>

**Why it is the core:**

1. **It pulls "what this film is for" out of heads into something people and programs can read.** Audience, energy, rhythm source and the one thing to remember each say who decided (user, model or default) and on what evidence; a field with a malformed value is stopped by `tl.py validate`.
2. **It is the baseline of every later check.** Section starts and durations decide where an instrument measures "does the section change land on the beat"; key frames decide which stills a review looks at; motion-intent lines decide whether a moving element has a reason to exist (without one it stays still or goes).
3. **It keeps multi-round revision from regressing.** The review loop raises changes against items on the sheet and has explicit refusal rules (covered by review.py's self-test).
4. **It lets a person judge once.** The user reads the sheet and says yes; building, export and measuring go to tools and agents; what gets looked at again is the sheet and the measurements, not the video again and again.

## Use it

### Hand it to your agent

Paste this into Claude Code (or any agent that can read files and run Python):

```text
Read AGENTS.md at https://github.com/WizerdBaChe/motion-video-kit/tree/v1.2.0 (pin v1.2.0, not main) and follow it:
1. Run verify/run_controls.py first and report how its result compares with verify/controls_run.txt;
2. List the settings in docs/BUILD-SPEC.md that map onto my environment (folders, dependencies) and wait for my confirmation;
3. After I confirm, install the motion-video skill and the tools into my ~/.claude.
Do not change the verdict of any check; report any mismatch to me.
```

### What to say once it is installed

| You say | What happens |
|---|---|
| "make a product intro", "make a hype ad", "make a narrated explainer" | the agent asks purpose, audience and energy first; writes a director sheet for your approval; then builds, exports, measures and reviews |
| "how should sections change, which transition, how should the camera move" | it reads the rhythm, transition and camera rules and answers with evidence-tiered advice |
| "I re-recorded this line", "swap this picture", "fix this subtitle" | it replaces only that, redraws only the seconds that changed and reviews only those (`render.py --revise`, `tl.py voice --swap`, `review.py revise`) |
| "measure whether this film follows the beat" | it calls the matching instrument (beat alignment, narration lock, motion density...) |

### Without an agent: look at a director sheet yourself

Python 3.12 or newer; no API key. Copy the whole example film folder somewhere else (the folder name must stay `fanout-pool-explainer`, equal to its `film_id`) and validate the copy:

```text
python -X utf8 reference-impl/tools/timeline/tl.py validate --static <your copy of the fanout-pool-explainer folder>
```

You see `0 blocking` (plus 1 "need a look" row and a few info rows, none blocking). Now change `decisions.energy.value` in that copy's `film.timeline.json` from `lively` to `frantic` and run it again: `1 blocking`, exit code 2 (the value is outside calm / lively / hype). Change it back.

### Run the full acceptance

```text
python -X utf8 verify/run_controls.py          # about 10 minutes; --full also runs the whole filmkit selftest (10-20 minutes)
```

Every row prints the expected and the actual value; a deliberately broken version must change the value. The recorded run is [`verify/controls_run.txt`](verify/controls_run.txt).

## How it works

<img src="docs/assets/flow.en.png" alt="Ten-step flow: 1 Confirm, 2 Whole film first, 3 Film type, 4 Rhythm source, 5 Director sheet (red border, the core), 6 Devices, 7 Build the page, 8 Export and check, 9 Review, 10 Deliver; a failed review loops back to step 7 on a red dashed edge, at most three rounds. A green band on top is the skill's rule documents; amber cards mark the tools shipped here: timeline, filmkit, instruments and review." width="100%">

<sub>Drawn by <a href="docs/assets/flow.build.mjs"><code>docs/assets/flow.build.mjs</code></a>: each node maps to one step of SKILL.md "Order of work" (mapping table in the <a href="docs/DEVELOPER.md">developer docs</a>), with a geometry self-check and deliberately broken controls.</sub>

<details><summary>Text version (mermaid)</summary>

```mermaid
flowchart LR
  A[1 Confirm] --> B[2 Whole film first] --> C[3 Film type] --> D[4 Rhythm source] --> E[5 Director sheet]
  E --> F[6 Devices] --> G[7 Build the page] --> H[8 Export and check] --> I[9 Review] --> J[10 Deliver]
  I -.->|fails: fix one thing, review again, at most 3 rounds| G
```

</details>

## What is in this release (v1.2.0)

**New in v1.2.0: change one thing, redo only that** (full list in [`CHANGELOG.md`](CHANGELOG.md))

`render.py --revise` draws the film in parallel in 2-second chunks, finds the chunks that changed by itself and draws only those again. Measured on one 108.6 s, 1080x1350 film (Windows 11, 32 threads, n=1; the same film took 324 s frame by frame):

| What changes | Output time | What is touched |
|---|---|---|
| pictures (40 s of the film changed) | 56-64 s | only the sections with new pictures |
| one subtitle | 32-38 s | about 2 s |
| one narration line retaken (0.3 s shorter) | 32 s | that line's 5 s; no other line moves |
| the sound only | 14-17 s | no picture |
| half a second more pause near the start | 65 s | everything after it shifts; 72 s of the film change |

- These are output times, not the time spent on the edit itself. The first output draws everything, about 65 s.
- Every 5th frame is compared, so a change shown for 4 frames or fewer can be missed; use `--revise full` after touching one.
- **Also new:** import of your own recorded narration (`tl.py voice --import`), camera-move kinds and framing fields, light-by-light layers (`light_layers.py`), finer review states (an unfilled or self-reviewed gate is not a pass), and BT.709 colour declared in the output file.

**New in v1.1.0:**

- **Reception check:** `review.py reception` has blind readers report what a finished film actually delivered, then compares that with the theme, story and audience the author declared in the director sheet; it also ships reading checklists for G0 / G2 / G3 (aids only, they never block). The automatic `read` / `judge` dispatch needs an isolated one-shot runner that is not shipped and calls a paid model (about US$0.3-1.5 per review); hand-written reader answers need neither.
- **Footage into films:** `tools/edit/` gains `derive.py` (frames and audio), `mix.py` (narration mix) and `footage_card.py` (a reading card of a screen recording or camera take).
- **Director sheet:** generated images declare their generation route (`gen_route`, TV-25); page-built films are approved from a director brief before they are built; lyric rhythm and a music track for music PVs.
- **Page scan after every render:** now on by default; QF-6 lists a slow idle float, QF-9 / QF-10 thresholds are tunable. These are look rows, never blockers.
- **Shared library** `tools/work-structure/` (relation checks, direction words), installed to `~/.claude/tools/work-structure/` (AGENTS.md install table).
- Every control runs under an empty HOME; numpy 2.5.2 or newer.

**Already in v1.0.0** (numbers in brackets are this release's rerun; v1.0.0 had 201 / 45 / 43 / 16):

- **Skill:** motion-video (router and the ten-step order) + five method documents (whole-film rules, film types, rhythm / transitions / camera, build and export, evidence and instruments) + the element-level motion-parameter table.
- **Director-sheet layer:** `tools/timeline/` (`tl.py` validate / resolve / approve / view / voice; 368 self-test checks).
- **Render and check:** `tools/filmkit/` (`render.py`, `check.py`, `transform.py`, the rules file and FK-R rows; 51 smoke checks).
- **Review loop:** `tools/review/` (G0-G3; 165 self-test checks).
- **Edit route:** `tools/edit/` (EDL / OTIO, asset provenance; 84 controls).
- **29 measuring instruments**, each with `--selftest` (five more helper or comparison scripts have none; see [`docs/EVIDENCE.md`](docs/EVIDENCE.md)).
- **Worked example:** `films/fanout-pool-explainer/` with its director sheet, page and fonts.
- Acceptance script K1-K10; each row prints the correct value and the deliberately-broken value.

## You want... read...

| You want | Read |
|---|---|
| which rules code enforces and which are process only | the Enforcement map in [`docs/EVIDENCE.md`](docs/EVIDENCE.md) |
| what the acceptance run actually printed | [`verify/controls_run.txt`](verify/controls_run.txt) |
| to adapt it, or see structure diagrams | [`docs/DEVELOPER.md`](docs/DEVELOPER.md) (Traditional Chinese), [`docs/BUILD-SPEC.md`](docs/BUILD-SPEC.md) |
| an agent to install it | [`AGENTS.md`](AGENTS.md) |
| a read-only entry for an agent that executes nothing | the Read-only route in [`llms.txt`](llms.txt) |
| the method itself | [`SKILL.md`](reference-impl/skills/motion-video/SKILL.md), [whole-film rules](reference-impl/skills/motion-video/references/whole-film-rules.md), [film types](reference-impl/skills/motion-video/references/film-types.md) |
| how the director sheet works | [`timeline-layer-design.md`](reference-impl/docs/timeline-layer-design.md) |

## Limits

- **Instruments are sieves, not judges:** they tell you whether a section change lands on the beat or whether the picture moves; whether the film is good or moving no instrument can rule on, and a person must watch. Which rules code enforces and which are process only: [`docs/EVIDENCE.md`](docs/EVIDENCE.md).
- **Guards against carelessness, not against an evasive agent:** the gates stop missing fields, malformed values, a broken file and publishing without verification; they do not stop an agent that deliberately routes around them (the sheet's "approved" is a field in a file, unsigned).
- **Rules carry an evidence tier:** user (the user judged it watching films), measured (an instrument read it on reference films), verified (a blinded A/B moved the result) or unvalidated (measured, never tested by imitation). Do not state an unvalidated rule as proven.
- **Many dependencies:** Python 3.12 plus numpy (2.5.2 or newer; 2.2.6 fails the `screenlines` selftest), scipy, matplotlib (required by the footage reading card), opencv-python-headless, pillow, playwright (with Chromium), OpenTimelineIO, and ffmpeg; list and licences in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). The edit route's generated assets need a local ComfyUI, and the footage reading card can also use local-transcript-maker (`LTM_REPO`), Windows OCR language packs and a SAPI voice; without them the matching controls print `[skip] ... NOT DONE` (5 lines in a clean home, so "84/84" does not include running them). Apart from a loopback probe of the local ComfyUI at `127.0.0.1:8188` the controls make no network calls. No API key is needed.
- **Not shipped:** case library and external-video analyses, imitation-experiment outputs, vendored library tarballs (GSAP, three.js and others must be obtained separately), the origin environment's works folder and its works-contract tool, `effects.py`, `pagescan_feedback.py` (with its labels) and the reception check's isolated runner. Cited but unshipped paths are listed in [`verify/unshipped_paths.txt`](verify/unshipped_paths.txt).
- **Tested only on Windows 11 + Python 3.12;** macOS and Linux were not run. A few checks of the full filmkit selftest need the origin environment's works-contract folder and report "cannot determine" on a clean machine, so its counts differ from the origin's.
- **Audio:** the published hype-ad and product-intro MP4s have their audio removed.
- More limits and the manual acceptance list: [`docs/DEVELOPER.md`](docs/DEVELOPER.md).

## Author

巴哲 BaChe · [GitHub](https://github.com/WizerdBaChe) · [Website](https://wizerdbache.com/) · [YouTube](https://www.youtube.com/@wizerdbache) · [Threads](https://www.threads.com/@wizerd.bache)

## Licence

Code [MIT](LICENSE); documentation and images [CC BY 4.0](LICENSE-DOCS); third-party material in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
