# filmkit

Upgrade condition: when a second project (not motion-video-lab and not one of its arms) actually calls filmkit,
evaluate moving it to `~/.claude/tools/` or AssetVault. Until then it lives in motion-video-lab.

filmkit turns a time-driven HTML page into a verified MP4 and states facts about the file. It never judges
pixels, pacing, colour or quality; exit 0 means "no blocking row", nothing more.

## Requirements

Python 3.12, Playwright for Python with Chromium (`python -m playwright install chromium`), `ffmpeg` and
`ffprobe` on PATH. Only the standard library and Playwright are imported; the folder is self-contained.

## The page contract

- `window.__setTime(t)` sets the picture for time `t` in seconds. The picture must depend on `t` only
  (no timers, no running CSS animations, no `Math.random()` without a fixed seed).
- `window.__ready` is optional: a Promise, `true`, or `false` that later becomes `true`.
- Only files inside the page folder load; any other request (other folders, the network) stops the render.
  Bundle fonts with `@font-face` and a file in the page folder; do not rely on fonts installed on the machine.
  The bundled file must be openly licensed (for example Noto Sans TC, SIL Open Font License). Never copy a file
  out of the operating system's font folder (`C:\Windows\Fonts` and the like): those licences do not allow
  shipping the file with your page.

## Render

```
python -X utf8 kit/filmkit/render.py build/index.html -o build/final.mp4 --duration 30 --size 1280x720
python -X utf8 kit/filmkit/render.py build/index.html -o build/final.mp4 --duration 30 --size 1280x720 --audio build/mix.wav
python -X utf8 kit/filmkit/render.py build/index.html -o build/final.mp4 --plan build/film_plan.json
```

- The output must sit directly in the page folder (one output per page folder). Drafts or a second version
  are rendered from a copy of the page in another folder.
- `--duration` times `--fps` (default 30) must be a whole number of frames; `--size` must be even. A refused duration
  is answered with the nearest whole-frame length written out in full (`e.g. 62.06666666666667 s = 1862 frames`), a
  value this check accepts; paste it as given, never a rounded copy.
- `--audio` attaches the file unchanged (re-encoded to the profile's audio codec, channels and rate kept).
- Colours: the page's sRGB is converted with the BT.709 matrix and the file declares it, so a player shows the
  page's colours (measured within 3 of 255 on six flat colours). A file rendered before 2026-12-24 has no tag and
  BT.601 values; players that read HD as BT.709 show saturated colours up to 12 of 255 off (same six colours).
- `--start S` renders a window: frame i shows page time S + i/fps, so `--start 12 --duration 3` is seconds
  12–15 of the film. Silent only (refused with `--audio`); used for review windows, where a still is a one-frame
  window with `--keep-frames`. Under any profile but `delivery-web` its end-hold and length rows are information.
- `--gpu` captures on the hardware GPU (Direct3D 11, high-performance adapter) instead of the default software
  renderer. Use it for heavy WebGL shading. `render.json` `env.webgl_renderer` records which adapter WebGL
  actually used; without `--gpu` it names the software renderer.
- `--revise` is the lane for changing a film that is already rendered: the page is drawn by several processes at once,
  in 2 s chunks, and a chunk that did not change keeps its encoded bytes. The first `--revise` render draws everything.
  After that: nothing changed but the sound → no frame is drawn; anything else → every 5th frame is drawn and compared
  with the last render, and a chunk with a difference is redrawn with its two neighbours. The re-seek sample also visits
  reused chunks; one mismatch there and every frame is drawn. `render.json` `revise` lists `changed` (seconds that differ
  from the last render) and `new` (those outside every stretch that only moved to another moment). A render without
  `--revise` in between, other settings or an edited kit: nothing is compared and every frame is drawn.
  It can miss a change that shows only between two compared frames (4 frames or fewer): after touching a flash that
  short, use `--revise full`, which draws every frame, still in parallel. `--jobs N` sets the number of processes
  (default: half the processors, 12 at most, fewer when memory is short). An edit of the kit starts over.
  Measured on a 108.6 s, 1080x1350 canvas film (2027-01-02, 32 threads): frame by frame 324 s; `--revise` first 65 s,
  a sound swap 14-17 s, one subtitle 32-38 s, 62 % of the chunks 56-64 s; frames identical to the serial render (3,259 of 3,259).
- Run in the foreground and give your own command timeout more time than the render needs.
- The output name is written only after the file is verified. A failed or interrupted run keeps the previous
  output untouched; it is then reported as stale until a run succeeds.
- Next to the output: `render.json` (how the file was made), `check.json`, `check.md`, `sheet_1fps.png`,
  and a `.filmkit/` folder for the lock and partial files.

stdout is always five lines: `Done:` or `Failed: <kind> — <message>`, `Steps:`, `Check:`, `Look:`, `Notes:`.
`--json` prints one JSON document instead.

Exit codes: 0 published, no blocking row; 2 published with a blocking row; 3 published, some rows could not
finish; 1 nothing new published.

## Check

```
python -X utf8 kit/filmkit/check.py build/final.mp4 --duration 30 --size 1280x720 --audio-expected yes
```

Writes `check.json`, `check.md` and `sheet_1fps.png` beside the file (`<name>.check.*` when the file is not the
output named by a same-folder `render.json`). It never changes the checked file and refuses to overwrite
outputs it did not write. Expected values that are not given make the matching rows "undetermined".

One decode pass reads black picture, still picture and silence as intervals (open at the end of the film is
closed at the film's end and flagged), the peak level of the audio, and frame 0 against the frame one second in.
`render.json` supplies the per-frame animation counts and the re-seek sample (after the last frame the render
visits twelve frames again in a shuffled order and compares hashes). Detected intervals are matched against the
`holds`, `blacks` and `silences` of a `film_plan.json` given with `--plan`; a declared interval is reported as
declared, an undeclared one needs a look. The summary carries two look counts, with and without the declarations.
`narration_lines` in the plan are read only to find a `silences` declaration that lies over a spoken line.

`check.md` sections: blocking, confirmed by the machine, needs a look, undetermined, declared exemptions. One row states whether the
file was written by this kit with the `render.json` beside it, and whether the inputs and the kit still match
what that record says (`--mounted-kit-hash` names the kit the caller mounted, or `none`). A format failure carries a
re-render command (`rerun`) with absolute paths; placeholders such as `<page>` or `<new-out>` must be replaced
before running it.

Loudness: every file with audio gets one information row with its integrated loudness (LUFS), loudness range and true
peak (dBTP), read by ffmpeg's `ebur128` filter. Nothing is compared unless the caller names a target: `--rules F
--target NAME` compares against the entry NAME of the rules file's `targets` (the loudness, the true-peak ceiling and,
when the entry gives one, a tolerance in LU). The comparison is a look (WARN) when the loudness is outside the
tolerance or the true peak is above the ceiling; it is undetermined when the entry gives no tolerance, is malformed,
is missing, or the file has no audio. `--target` without `--rules` is refused.
`narration_lines` in the plan are also read against the audio: a line whose time span has a peak at or below the
profile's silence level is listed as a look.

Formal path (2026-10-11, `~/.claude/references/formal-path-governance-design.md` §4.4): two rows say whether the
shared design layer reached this film and whether the act that made it is stamped. They read files beside the page,
never pixels. The page folder is the folder of the `render.json` (else of the checked file); the works item is the
first folder at or above it that holds a `state.json`.

- FK-R-18 `provenance_mount`: `<item>/inputs/design-axes.md` (without an item: `../inputs/design-axes.md` or
  `design-axes.md` beside the page) must exist and equal the current `mount/video.md` (the shared layer's
  `digest.py check --medium video`). Missing or stale is a failure; an unknown current mount is undetermined. A
  plan or `state.json` carrying `mount_design_axes: false` with `mount_design_axes_why` gives an info row quoting
  the why (a control arm).
- FK-R-19 `provenance_stamp`: the item's last `made_by` row of stage open / generate / build / adopt carries every
  W-2 key plus `actor` and `toolbox`. No `state.json` above the page is "not a works item".

- FK-R-20 `review_gates` (M3 reminder, warn only by decision): under `--profile delivery-web`, when the works item has a
  `review/` folder (the agent review loop, `tools/review/README.md`) and that folder holds no `G0-<n>.findings.json`
  or no `G1-<n>.findings.json`, one `WARN` row of severity `info` names the missing gate(s). It is never blocking and
  never changes the exit code: the render proceeds. No `review/` folder (a film that does not run the loop), both
  rounds present, or any other profile: no row.

Glyph fallback (FK-R-21 `glyph_fallback`, F2): FK-R-6 only asks whether a page's `@font-face` family loads. FK-R-21 asks
whether every character is drawn BY it. A font file subset for an earlier text loads fine and still lacks the
characters a later text uses; Chromium then draws those in a system font, so words look half bold and half thin.
Render time, for every page that declares at least one `@font-face`:

- Every text node of the DOM whose computed `font-family` starts with a page `@font-face` family is asked
  `CSS.getPlatformFontsForNode` (Chrome DevTools Protocol): it returns each font that drew the node (`familyName`,
  `isCustomFont`, `glyphCount`). Glyphs drawn by a font with `isCustomFont` false are fallback. The characters that
  fell back are then named by probing each distinct character of the text in the same font stack.
- Sampling: the first frame, every whole second of page time (frame index a multiple of fps) and the last frame, not
  every frame. A text run (same text and style) already seen drawn is not asked again; a run the browser did not lay
  out (e.g. `display: none`) is asked again at the next sample. A text that is on screen only between two samples is
  not seen (`render.json` `glyph_fallback.dom_moments` lists the moments read). Text in shadow roots and
  pseudo-elements is not read.
- Canvas text has no DOM node to ask, so it is read another way: when a page is opened, `CanvasRenderingContext2D`
  (and `OffscreenCanvasRenderingContext2D`) `fillText` / `strokeText` are wrapped by a logger that records, per font
  string (size normalised away), each distinct character with the text that held it, then calls the original; the
  page's drawing is unchanged. Unlike the DOM pass this sees every frame of the render, not a sample. After the last
  frame each font string whose first family is a page `@font-face` family is probed in the browser as a span set in
  that font (`CSS.getPlatformFontsForNode`), per character when part of it fell back. The fallback font named for
  canvas text is the one the probe span got, which is the font the canvas draws it with. Text on a canvas made by
  another route (WebGL, an image, a worker's `OffscreenCanvas` transferred out) is not read.
- The facts go to `render.json` `last_success.load_report.glyph_fallback` (`families`, `dom_moments`, `dom_text_runs`,
  `canvas_text_calls`, `canvas_fonts`, `hits` (each with `source` dom or canvas), `error`); `check.py` reads them from there, so a check of a file with its `render.json` beside it carries
  the row, and a record from before this row (no `glyph_fallback`) gives none.
- The row: no `@font-face` on the page, no row (system fonts are the page's choice). Otherwise one row per check:
  PASS when nothing fell back; a failure naming the page family, the missing characters, the fallback font and a
  short text excerpt when something did; UNDET when the CDP probe errored (the render itself never fails for it) or
  when no text set in a page font was found at all (a declared font that nothing read is not a pass).
  A `font-family` stack that names a system font after the page font (`"NSTC", "Noto Sans TC"`) still counts: glyphs
  drawn by the system font are fallback however the stack was written.

Severity: `--profile delivery-web` makes FK-R-18, FK-R-19 and FK-R-21 blocking; any other profile reports FK-R-18 and
FK-R-19 as information (a lab round does not live in works) and FK-R-21 as a look (WARN, "needs a look": the defect is
in the picture, so it is not demoted to information, and a look never changes the exit code). `render.py` writes `render.json.provenance = {item, mount_sha, canon_sha, actor, toolbox}`
(nulls without an item), and the Notes line names the item and mount when the formal path is in play. A works item
is opened by `~/.claude/tools/design-axes-mount/works_contract.py open` (or `adopt` for a finished foreign film).

## Page scan

```
python -X utf8 kit/filmkit/pagescan.py build/index.html --duration 30 --size 1080x1350 --plan film_plan.json
```

Reads the page itself (never the MP4) at every frame and writes `<page>.pagescan.json`, `.md` and
`.raw.json` (the per-frame reads; `--from-raw` re-analyses them without a browser). Fix what it lists before
the film is shown.

`render.py` runs it by default after the check (user ruling 2026-12-08: a trial film must not reach the
viewer with a defect the scan can list). It scans the rendered window (`--start` included), passes `--plan` and
`--rules`, and writes `<out>.pagescan.json` / `.md` / `.raw.json` beside the MP4. The Look line ends with
`PAGESCAN LISTED n: QF-6 2 (float-x, float-y) — read before showing: <md>`, or `pagescan: nothing listed`. Steps
gain `pagescan`, and `render.json.pagescan` records status, counts and file names. The exit code is unchanged
because the rows are look rows. `--no-pagescan` skips it, and the Look line says so. It costs one more browser
pass over every frame. `render.py --gpu` forwards `--gpu` to the scan, so the scan seeks on the same adapter as the
capture; `<out>.pagescan.json` `env` records the adapter. Before 2026-12-18 the scan always ran on software GL: on
r41's WebGL pages it took 400-900 s after a 100 s capture (60 frames of r41 B1: 95 s software, 14 s GPU, same rows). Control `render-pagescan`. Every row says what was read; none says whether the picture is good, and
none blocks. Exit 0 read, 3 a row is undetermined, 1 the page did not load.

- QF-1c `slow_scale_on_text`: a text element whose effective scale keeps changing at a slow rate (0.2 % to 15 %
  per second, 5-frame mean) for at least 1 s. This is the "breathing" stage push; under this kit's seek-and-capture
  every frame re-rasterises the glyphs at a new scale and they jump (`experiments/probe-text-shimmer-2026-10-24`).
- QF-1 `text_shimmer`: inside each QF-1c segment, the glyphs' ink centroid relative to their box, minus a smooth
  trend; listed at a median of 0.25 px or more (provisional, one real page).
- QF-2 `one_frame_pop`: a text element going from absent or opacity < 0.1 to opacity >= 0.9 between two frames.
  A hard cut declared in the plan's `cuts` (`t0`, `t1`, `why`) is reported as declared. Needs `--stride 1`.
- QF-3 `font_node`: for every visible text element every `--font-stride` frames, the platform font that renders
  most of its glyphs, against the first family of its `font-family` (an `@font-face` family must be rendered by a
  custom font). Generic first families are undetermined.
- QF-6 `pulse`: an element whose scale (>= 1 %), opacity (>= 0.1) or box-centre position (`shift-y` / `shift-x`,
  >= 2 px, provisional; added 2026-11-29 for r38's beat-locked translate bob, which the scale/opacity channels never
  saw) swings back and forth at least 3 cycles within 4 s. A content-driven pulse declared in the plan's `pulses` is
  reported as declared. `period_s` is coarse (the window starts at the first extremum: a 0.5 s pulse reads ~0.41 s).
  A parent's bob is listed on each moving descendant too; a bob drawn inside a canvas is not seen.
  Idle float (`float-y` / `float-x`, added 2026-12-07 after the user's 「老毛病，怎麼物件又在上下飄動」 on
  `experiments/probe-object-occlusion-2026-12-07` v1, a 6 px sine bob with a 4.8 s period that the 3-cycles-in-4-s
  rule never saw): a position channel that turns around once (series ends count as turning points) within 10 s,
  each leg >= 0.5 s and >= 2 px, the two legs within a factor of 2, moving on at least 70 % of the frames. Controls:
  selftest QF-FLOAT (slow x/y float listed; enter-hold-exit slide and a damped spring not). Real reads: the v1 page
  lists one hero; its fixed twin (o1, o3), `probe-snap-vs-twos-2026-11-23` a/b/c, r31 A1 and r33 A1 list no float.
  Provisional: one real positive; `period_s` is the turnaround span, not a period. A content float (a balloon,
  a boat on water) is declared in the plan's `pulses`.

With `--timeline <film folder>` (its `film.timeline.json`, and `build/timeline.resolved.json` from `tl.py resolve`)
two more rows appear:

- QF-7 `state_text`: for each clip with `shows_state`, every string or number fact of those `product_state` entries
  must appear in the page text read inside the clip's resolved window (case and whitespace ignored, substring
  match). Without resolved times the row is undetermined; a window no frame fell into is reported as unread.
- QF-8 `required_asset`: for each asset with `required`, the elements carrying `data-asset="<id>"`: seconds visible
  (opacity >= 0.5, some of the box inside the frame), the smallest visible share of the box, the aspect drift against
  the image's natural size. Listed below `min_visible_s`, cropped under `no_crop`, or drift over 1 %. Mark every
  placement of a required asset with `data-asset`; an unmarked one reads as never on screen.
- QF-9 `text_readability` (2026-11-29, borrow note `docs/research/x-post-eight-video-repos-borrow-2026-11-29.md`
  E1): each visible text element's box is the union of its own text-node line boxes (not the element box). Listed
  for >= 0.4 s: `out_of_frame` (opacity >= 0.15, less than 98 % inside the frame while resting, centre moving
  <= 3 px per frame), `clipped` (opacity >= 0.15, less than 98 % left by an `overflow` / `clip-path` ancestor while
  that share holds within 0.02 per read), `overlap` (opacity >= 0.5, two different texts, not one nested in the
  other, intersecting by >= 15 % of the smaller box, each line box first trimmed by 15 % of its height at top and
  bottom so stacked lines with tight leading do not count). Text under an opaque non-text box at the centre of its
  visible part (`elementsFromPoint`: image, canvas, video, a background colour with alpha >= 0.5 or a background
  image) is covered and skipped. Entrances, slides and wipes move or change and are not listed; identical
  decorative twins are skipped. A raw read made before 2026-11-29 has no text boxes: the row is undetermined,
  re-read the page. Calibration: `docs/research/x-post-eight-video-repos-borrow-2026-11-29.md` E1.
- QF-10 `counter_hold_zero`: a number shown as zero (`0`, `0.0`, `$0`, `0 %`) for >= 0.3 s on a text track that
  later shows a non-zero number (a counter frozen before its count). A track that returns to zero more than once
  is a flicker (binary-digit rain), not a counter, and is skipped. A page that rebuilds the node with new text
  every frame is not followed.
- QF-9/QF-10 thresholds are tunable, never pinned (user 2026-11-29: 「之後可因後期案例補正的回授設計而不是釘死（但要有評估階段）」).
  The numbers above are the code defaults (`_fk/pagescan.py` `QF_PARAM_DEFAULTS`; an arm's kit has no rules file and
  uses them). In the lab, `pagescan.py` loads `tools/filmkit_rules.json` `params.pagescan` when present
  (`--rules F` names another file, `--params F` overlays a candidate); the result records `qf_params` and
  `qf_params_source`. The rules values change only through the evaluation stage `tools/pagescan_feedback.py`
  (outside the kit): a register `measurements/pagescan-labels/labels.json` of read cases and labelled hits
  (`true` = a defect, `false` = a misread, `design` = intended), `eval` re-analyses every case's cached raw read,
  and `promote` writes a candidate only if every `true` label still fires, labelled `false` hits do not grow and
  no new unlabelled hit appears (label it first); every attempt is logged in `promotions.jsonl`. A new case: `case
  add`, `scan`, `label add` for each hit it shows. Real controls 2026-11-29: a loosened candidate (no ink inset,
  bit cells counted) revives 4 labelled false hits and 578 unlabelled ones; a tightened faint floor (0.3) loses
  all 4 true labels; both refused.

Blind spots: text painted into canvas or WebGL has no DOM node (the text rows read undetermined when canvas covers
half the frame or more); a pulse made by a filter or a canvas is not seen; QF-1 reads pixels only where QF-1c found
a drift; QF-9 does not see low contrast (a headline on a busy picture), ellipsis truncation, or text inside images,
reads covering at one point only (a box over half a word is missed), and is blind to an element with
`pointer-events: none` stacked above text.

## Profiles

`--profile NAME` picks a named group of format fields (codec arguments, detection thresholds, timeouts) from
`profiles.json`. `lab-round` is the default; `delivery-web` carries format fields only. A profile holds no target
value and no design rule.

## Transform

```
python -X utf8 kit/filmkit/transform.py normalize build/final.mp4 --out build/final.norm.mp4 --target-lufs -20 --true-peak -2
python -X utf8 kit/filmkit/transform.py normalize build/final.mp4 --out build/final.norm.mp4 --rules rules.json --target NAME
```

`transform.py <operation> <input> --out <new file> ...` runs one explicitly named operation and always writes a new
file, never over the input; `--out` is required and must differ from the input. `render.py` and `check.py` never call
it. Nothing about an operation is a default: `normalize` has no target of its own, so the caller gives both
`--target-lufs` and `--true-peak`, or a named entry of a rules file. The video stream is copied unchanged; the audio
is measured with `ebur128`, then brought to the target by the `loudnorm` filter in linear mode, and the new file is
measured again (the figures go to the transform record, not to a verdict).

Beside the new file it writes `<out>.transform.json` (input path and hash, parameters, kit hash, the measured
loudness before and after, status). The record, the lock and the publishing steps are the same as `render.py`'s:
the file is written under `.filmkit/`, verified, then renamed; a stopped run leaves the previous output in place
and `check.py` reads it as stale. `check.py` on the new file reports the transform record and whether the input
file is still the one it was made from. A format failure on a new file names the transform record instead of a
re-render command.

An operation is one module under `_fk/ops/` plus one line in `_fk/ops/__init__.py` (the table); `transform.py` and
`_fk/transform_core.py` do not change. The module protocol is in that file's docstring.

Exit codes: 0 new file published; 1 nothing new published (`--json` prints one document instead of the five lines).

## Rules files

`--rules F` names a rules file kept outside this folder; the kit ships no rules of its own. It evaluates the entries
whose owner is filmkit with one generic comparison (a detected interval selected by source and anchor, measured
against a range) and takes the sentence, the basis and the provisional mark from the file. An entry of another
kind or another owner is not evaluated. `--film-type T` (or `film_type` in the plan) picks the entries that apply.
Loudness targets are read by name from the file's `targets`; the kit holds no target value.

## Known blind spots

- The content scan reports what ffmpeg's detectors report with the profile's thresholds, which are not calibrated.
  A still picture shorter than the threshold plus one frame is not reported. A black picture ended by a single
  bright last frame reads as black to the end (one frame of error). A still that runs shorter than the general
  floor is kept only when it starts inside the start window at the head (the profile's `start_window_s`) or runs to
  the end of the film (each has its own floor in the profile). So a short still of 1 to 2 seconds in the first few
  seconds is seen, and one of the same length later in the film is not.
- A span in the middle of the film that the detector reads as a still gets one more pass: the picture is cut into a
  16 x 9 grid, the largest tile's frame-to-frame change is taken for every frame, and the median over the span is
  compared with the profile's limit. A span over the limit is not counted as a still; it is listed as an info row
  (`FK-R-8L`) with its median. A span that starts at the head or runs to the end of the film never goes through this
  pass and is never left out: a held head or end is a hold whatever moves in a corner of it. Motion that stays under
  the limit in the median (a small element that moves now and then, a slow change) is still read as a still. When
  the pass fails or runs out of time the span is kept as a still and a note says so.
- Silence and "all samples zero" are read from the audio only; words spoken or music playing are not recognised.
- Loudness is the file's own audio as ffmpeg's `ebur128` reads it (gated integrated loudness, 4x oversampled true peak
  from the first audio stream only). A file with digital silence measures at the filter's floor and a true peak of
  minus infinity. Whether a number is right for a delivery platform is the rules file's claim, not the kit's.
- `normalize` aims at a target; it does not promise to reach it. The measurement of the new file is in the record, and
  `check.py --target` is the comparison. Only stereo sources with one audio stream have been exercised.
- The re-seek sample checks twelve frames. A page that differs only on other frames passes.
- The animation count sees animations the browser lists (CSS animations and transitions, Web Animations); a
  canvas or timer that keeps running is not seen.

- Font check (fingerprint against a missing-family baseline, Latin and CJK probes, family level): an operating
  system alias to another installed font (for example `Helvetica` mapped to Arial on Windows) reads as present.
- On a machine where the Latin baselines coincide but the CJK ones do not, a Latin-only family used in CJK
  text reads as substituted.
- Fonts are sampled at the first frame, the middle frame and the last frame only; text shown only between
  those moments is not checked. `check.md` names the moments.
- The selftest's bundled-font control copies `NotoSansTC-VF.ttf` from `C:\Windows\Fonts` at run time (the file
  is not part of the kit); when that font is not installed the control reports `skipped (font not installed)`.

## Selftest

```
python -X utf8 kit/filmkit/selftest.py
python -I -X utf8 selftest.py --smoke
```

The second form, run from a copy of this folder, checks that the kit is self-contained.
