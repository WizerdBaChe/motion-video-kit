# tools/edit — the edit route

Footage and generated assets -> an OpenTimelineIO edit decision list -> ffmpeg -> filmkit check. Design and the user ruling
behind it: `docs/edit-route-design.md`. Code-rendered pages still go through `tools/filmkit/render.py`; a rendered page
enters an edit as an asset with `source: motion`.

Dependency: `opentimelineio==0.18.1` (pip). ffmpeg/ffprobe on PATH (same as filmkit).

## Film folder

```
<film>/assets/<id>.<ext>               media (video, image, audio)
<film>/assets/<id>.provenance.json     sha256, source, created_at, made_by + per-source keys (assets.py BY_SOURCE)
<film>/edit/<name>.otio                EDL: V1 clips/gaps, A1 one music clip, integer frames
<film>/build/<name>.mp4                render output, plus <name>.mp4.edit.json and filmkit check.*
```

## Gates

- `register` refuses an incomplete provenance record and leaves no file behind; it never overwrites an id.
- `render` runs `edl.plan` first: every asset must verify (file present, sha256 unchanged, generation inputs unchanged),
  times must be whole frames at the timeline rate, no transitions (v1), and a video clip's range must fit its source.
  Any problem refuses before ffmpeg starts.
- `render` then runs `tools/filmkit/check.py` with the EDL's own duration, size, fps and audio expectation.

## Beat-cut

`beatcut` reads the music's grid with `tools/beatgrid.py`'s estimator and cuts every N beats (`--beats-per-cut`,
default 2). The default is unmeasured, not a recommendation: `techniques/T01-beat-alignment.md` 「做片時」(a) locks
strong beats only (bar or phrase starts) and leaves the cap N unset until a round varies the lock count; every 2 beats
also cuts on non-bar beats. A film states the value it uses and why. `verify-beat` measures a
rendered film's cuts against its audio grid (`beatgrid.analyse`, limits in its output). Selftest: a 120 BPM synthetic
track reads 120.01 BPM; cuts read 12/12 at median 12.9 ms (1 frame = 33.3 ms); the half-beat-shifted control reads
246 ms. The ~13 ms constant offset is unexplained (candidates: AAC priming, onset hop 11.6 ms); it is inside one frame.
scdet misses cuts between stills of one palette (ComfyUI pastel stills: 0 of 7); with `--edl` the declared cuts are
known, and below 80 % scdet recall the verifier switches to motion onsets (7 of 7, median 11.2 ms) and says so in
`detector`. `recall` (declared cuts with an event within 2 frames) keeps a blind detector from passing (control N6).

## Limits (v1)

Hard cuts only; one music clip; no overlays, titles or transitions; stills are held, not animated. The check states
facts and never judges pictures (INV-6).

## Adapters

- `mock`: deterministic colour clip with a moving bar (tests).
- `comfyui`: local ComfyUI HTTP API (checked on 0.25.1). Workflow = API-format graph in `comfy/*.api.json` with
  `$prompt $seed $width $height $prefix` placeholders; default `flux2_klein_4b_t2i.api.json` (FLUX.2 klein 4B
  distilled, 4 steps, built from the user's own Klein workflow's subgraph). Images only: no video model is installed.
  About 8 s per 1280x720 image on the RTX 5070 laptop GPU after a 27 s first load. Start the server with
  `<ComfyUI portable folder>/python_embeded/python.exe -s ComfyUI/main.py --windows-standalone-build --listen 127.0.0.1 --port 8188 --disable-auto-launch`
  (from that folder). Provenance records the graph's sha256, every loader's file, the ComfyUI version and the device.
- Generation route (user ruling 2026-12-08): `edit.py gen --kind image` requires `--gen-route cutout-green|native-ground`
  (`--ground #rrggbb` with native-ground). The route is written to provenance `params.gen_route`. Any adapter refuses an
  unknown route, or native-ground without a ground, before it writes a file. The film's timeline asset declares the
  same route (timeline TV-25). Use `cutout-green` for an object used on its own: generate on green, then cut it with
  comfyui-model-lab `tools/cutout_green.py`. Use `native-ground` for a whole frame generated straight onto the film's
  ground colour, which keeps the model's own shading and contact shadow. E15 showed that a cutout with a code-drawn
  shadow reads as a flat sticker.

## F2 footage reading card

Work card F2 (`docs/footage-f1-f2-workcards.md`). Before an agent cuts a footage asset it reads a card that shows what
is in it and gives every item a reference it can cite. Code and CLI: `tools/edit/footage_card.py`. (The card first
named it `inspect.py`; that name shadows the standard library for every tool here, which runs with `tools/edit` first on
`sys.path`, so no module in this folder may carry a standard-library name: control F2-N9.)

```
python -X utf8 tools/edit/footage_card.py card <film> <asset_id> [--every S] [--kind screen|camera]
        [--ocr zh-Hant-TW|zh-Hans-CN|en-US|ja|none] [--transcript auto|none] [--max-width PX] [--force]
python -X utf8 tools/edit/footage_card.py cite <film> <asset_id> <ref> [<ref> ...] [--range S:E]
```

`card` writes `<film>/assets/<asset_id>.read/`: `samples/s_<t>.png` (every `--every` s, default 2, plus the middle frame
of each shot), `sheet_NN.png` (20 thumbs per sheet, time code under each), `card.json` (`footage-card/1`: asset id and
sha256, duration, kind, `samples[{ref,t,png,ocr,why}]`, `cuts[{ref,t,kind}]`, `cues[{ref,start,end,text}]`,
`silent_spans`, `tools`, `skipped[{what,why}]`), `card.md` (short, human) and `ltm/` (the transcript tool's root, the
SRT is under it). References: `sample:<t>` (3 decimals; `cite` also takes `sample:2`), `cue:<n>`, `cut:<n>` (1-based).

- Cuts: `--kind screen` (default) = `tools/segments.py` events (typing, scrolls and popups are not cuts; a montage
  span is one entry at its start); `--kind camera` = `tools/shotstats.py` hard cuts and dips. Neither says what an event
  is: read the sheet.
- OCR: `tools/winocr.ps1` (Windows.Media.Ocr, the route `tools/screenlines.py` uses). `ocr: null` = NOT read (reason in
  `skipped`), `ocr: []` = read, no text. A language pack that is missing skips OCR with the engine's message. Lines are
  stored verbatim: Windows OCR puts a space between CJK characters and also reads burned-in subtitles and platform
  watermarks as text (a reader decides what is page content).
- Transcript: local-transcript-maker, `intake` + `decode` only (default per-window language detection), through
  `PYTHONPATH=<repo>/src python -m ltm --json`, so no `pip install -e .` is needed; repo from env `LTM_REPO` (default
  `<ltm-repo>`). The consent-gated LLM correction is never called; nothing leaves the machine.
  Cues are machine text: the decode's `health`, `findings` and `notes` are copied into `transcript_run`. Zero cues is
  not proof of silence; `silent_spans` (ffmpeg silencedetect, -40 dB, >= 0.5 s) is the other reading. No GPU or no
  `ltm`: transcript skipped with the reason, the rest of the card is still written.
- Refusals (exit 1, nothing written): unregistered asset, provenance or sha mismatch, audio-only asset. An existing card
  made from another asset sha is never overwritten; `--force` writes the new card and keeps the old as
  `<id>.read.old-<sha8>`. A card of the same sha is replaced as a whole. A card is built in `<id>.read.tmp` and moved
  into place, so a failed run leaves no half card.
- `cite` exits 0 when every ref exists in the card and (with `--range S:E`) lies inside it (a cue overlapping the
  range counts); exit 1 and one `bad <ref>: <why>` line per bad ref otherwise, also when the card is for another asset
  sha. This is the hook later cards wire into `mix.py` and the EDL; nothing calls it yet.

Controls (selftest block `# ---- F2`): `F2-P1/P1b` cuts within 1 frame (camera and screen instruments), `F2-P2` the
sample plan, `F2-P3` OCR reads burned-in text vs `F2-N2` blank clip (OCR ran, found nothing) vs `F2-N2b` `--ocr none`
(null, not empty), `F2-P4` a synthesised voice gives cues vs `F2-N3` a tone gives none, `F2-N3b` silent span,
`F2-P5/P6/N4/N5` cite, `F2-N6..N8b/P7` refusals and `--force`, `F2-N9/N9b` no standard-library module names, `F2-R1` a 12 s excerpt
of a real case recording. About 60 s of the selftest (three ltm decodes; each prints `[skip]` loudly and counts as NOT
DONE when `ltm`, the voice or the media is missing).
## Footage into films (work card F1)

A registered footage asset (`source: footage`, a screen recording, camera clip or screenshot) shows inside a code-rendered
page frame-exact at film time t, and its audio, if kept, is mixed with the narration into the one wav `render.py --audio`
takes. Card: `docs/footage-f1-f2-workcards.md`.

```
derive.py frames <film> <id> --fps N [--in S] [--out S] [--size WxH] [--fit contain|cover] [--png] [--force]
derive.py verify <film> <id>
derive.py audio  <film> <id> [--in S] [--out S] [--force]
derive.py install-js <page_dir>                       # copies web/footage.js (a copy, never a link, CB-4)
derive.py install-frames <film> <id> <page_dir>       # copies the frames folder + manifest into <page_dir>/footage/
mix.py <film> <plan.json> --out <wav>
```

- **Frames.** Video: the range [in, out) at the film fps (`fps=N:round=near`), JPEG q2 (`--png` for PNG), into
  `assets/<id>.frames/NNNNN.jpg` plus `<id>.frames.json` (schema `footage-frames/1`: source sha256 = the provenance sha,
  fps, in/out, count, size, fit, list sha256 of the frame files, the normalised request). A still (png/jpg/webp) is a
  one-frame sequence of the same shape (`kind: still`, no fps range). `out` must be whole frames; default `out` is the source
  end floored to whole frames. Refuses: asset not registered or any `assets.verify` problem (a source changed after
  registration), `out` beyond the source, `in >= out`, a still given `--fps/--in/--out`, and an existing frames folder
  whose manifest does not match the request (same request again is a no-op `unchanged`; `--force` re-derives).
  `verify` reads count, gaps, the list sha256 and the source sha.
- **Page.** `install-js` puts `footage.js` in the page folder; `install-frames` puts the frames next to it. The page does
  `const clip = Footage.load("footage/<id>.frames.json"); window.__ready = Footage.ready();` and draws
  `clip.frameAt(t - clipStart)` (index `floor(t*fps + 1e-6)` clamped to the range; a still returns its one image for any t).
  The manifest reaches the page through `<id>.frames.js` (a script copy written by `derive.py`; `verify` checks it equals the
  json) because a `file://` page cannot `fetch()` JSON and filmkit fails a render on a failed request. filmkit loads only
  files inside the page folder, so the frames must be copied in (`install-frames`).
- **Audio.** `derive.py audio` writes `assets/<id>.audio.wav` (48 kHz, stereo, 32-bit float, exactly `(out-in)*48000`
  samples) and `<id>.audio.json` with the source sha. `mix.py` plan:
  `{"base": "voice/narration.wav", "clips": [{"asset": id, "at": film_s, "in": s, "out": s, "gain_db": x, "duck_base_db": y?, "fade_s": z?}]}`.
  `in`/`out` are source seconds inside the derived range. A footage clip that is not in the plan is silent (default mute, the
  base stays bit-identical when it is 48 kHz stereo). `duck_base_db` (<= 0) lowers the base across the clip span with ramps of
  `fade_s` inside the span; overlapping ducks use the deepest, they do not stack. `fade_s` fades the clip itself (default 0).
  Output: a 48 kHz stereo 16-bit wav of max(base, last clip end) plus `<out>.mix.json` (sha256 of the plan, base, every
  asset's source and derived wav). Refuses: unknown asset, missing derived audio, a clip outside the derived range (past its
  source), overlapping clips that do not both state `gain_db`, an output over 0 dBFS (the text names the trim in dB), a
  source changed since derivation, an existing output without `--force`.
- **Timeline.** `film.timeline.json` assets accept `kind: footage` (`path` = the registered file); a film without it hashes and
  resolves as before (`tools/timeline/selftest.py` pins that).
- **Preload cost (measured 2026-11-26, Chromium via filmkit, 720x1280 JPEG, this machine).** `Footage.ready()` decodes every
  image before the first frame: 90 frames 1.7 s; 300 frames 2.8 s (27 MB); 900 frames 18.2 s (76 MB; 360x640: 10.3 s). The
  profile's page-ready timeout is 30 s (`--ready-timeout`), so keep a clip to about 10 s or less per page, derive at the size
  the page draws (`--size`), or split a long recording across scenes.
- **Not in F1:** no EDL (otio) step takes footage frames; `render.py` (ffmpeg route) already plays video clips directly.

## Controls

`python -X utf8 tools/edit/selftest.py` (81 controls in the v1.1.0 run: the base block, the `# ---- F1` block and the footage-card block; optional
live inputs skip with a `[skip]` line): positive and negative for the provenance gate,
tamper detection, exact frame count, missing provenance, source-range overrun, beat alignment, cut recall, the
ComfyUI graph; P8 generates one real image and is printed `[skip]` when the server is not running.
