# timeline layer (`tools/timeline/`)

Lives in motion-video-lab until a second project calls it; then it moves out into its own repository (design §3.1 upgrade condition).
Format and timing checked, pictures not judged: no command here looks at a rendered frame.

One file (`films/<film_id>/film.timeline.json`) holds a film's decisions and timing. `tl.py` checks it, resolves every
anchor to frames, shows it as a page, and approves a version. Stdlib only; Python 3.12; Windows first (the film lock is
a Windows byte lock). Contract: `docs/timeline-layer-psm.md` (§3–§7); design: `docs/timeline-layer-design.md`.

## Commands (TL-0)

```
python -X utf8 tools/timeline/tl.py voice <film> --import <dir>  # recorded narration -> voice/*.wav copies + voice/lines.json
python -X utf8 tools/timeline/tl.py validate <film> --static    # TV-1/3/4a/5/8/9a/12/15/17 -> build/validate.json, candidate files
python -X utf8 tools/timeline/tl.py resolve <film>              # anchors -> frames -> build/timeline.resolved.json
python -X utf8 tools/timeline/tl.py validate <film> --timed     # TV-2/4b/7/10/12/14/19/20 on the resolved file
python -X utf8 tools/timeline/tl.py view <film>                 # build/timeline.html (data-page-class="dashboard")
python -X utf8 tools/timeline/tl.py approve <film> --by user --note "<the user's words>"
python -X utf8 tools/timeline/tl.py approve <film> --by model --questions build/questions.md
python -X utf8 tools/timeline/tl.py at <film> <seconds> [--version n]   # which clip and line at that second (read-only)
python -X utf8 tools/timeline/tl.py mark <film> --abandoned --note "<why>" [--version n]
python -X utf8 tools/timeline/tl.py readback <film> <n> <m>     # versions n vs m, per clip/line -> appends 作者修改紀錄.md
python -X utf8 tools/timeline/tl.py index [--check]             # rebuild components/INDEX.md and index.json
python -X utf8 tools/timeline/selftest.py [--only NAME,..] [--list] [--keep] [--verbose]
```

Common flags: `--rules F` (default `tools/filmkit_rules.json`; a missing file is not an error, the rows that need it
become `undetermined`), `--components DIR` (default `tools/timeline/components`), `--json` (one JSON document instead of
the five lines).

Order: `validate --static` → `resolve` → `validate --timed` → `view` → `approve`. A command never runs a missing step
itself; it refuses with `not_current` and names the step to run. Any edit to the timeline, `clips/`, `voice/lines.json`
or the component index turns a `VALID` draft back into `DRAFT`.

`<film>` is the film **folder**. Passing `film.timeline.json` itself is refused with the folder to pass instead (before
2026-12-24 it ended in `FileExistsError [WinError 183]` from the film lock).

## Recorded narration (`voice --import`, PSM 8.1.3)

- Input: `<dir>/<line_id>.wav` for every narration line, 48 kHz mono 16-bit PCM WAV only. A missing, empty, truncated or
  differently formatted file, or one with bytes after the `data` chunk that are not a well-formed chunk (LIST, bext and
  other ordinary trailing chunks pass), refuses the whole import: every such file is named and nothing is written.
- Nothing is converted or trimmed: the voice tool already trims, and a copy identical to its source keeps one hash and one
  length. Convert or trim before importing.
- Each file is copied to `voice/<line_id>-imp<sha8>.wav` and `voice/lines.json` gets
  `{"state": "imported", "wav", "wav_nsha", "dur_s", "key": null, "words_nsha"}`; `dur_s` is frames / 48000 to 6 decimals.
  Entries of lines that left the timeline are dropped and named. A second import of the same files changes no byte. Older
  copies stay in `voice/`.
- A recording belongs to the words it was recorded from: `words_nsha` is the hash of what the line had the voice say
  (`say` when it has one, else `text`; NFC, stripped). Change those words and the line is a blocking TV-12 row until you
  import again. Importing again accepts the current words; when the words changed but the wav did not, the output names
  those lines, so a forgotten retake shows. Nothing listens to the audio: the hash says which words a file was imported
  for, not that it says them.
- **Retaking one line: `voice <film> --import <dir> --swap`.** `<dir>` holds only the retaken line(s); the other lines
  keep their recording, and every line gets `at`, its start in `build/timeline.resolved.json`, which `resolve` then keeps.
  A shorter retake moves nothing. A longer one pushes the lines after it only as far as it must (0.1 s is left between
  them) and the gaps take the push up; the notes name each pushed line. While `at` is there, `line_gap`, `section_gap`
  and `gap_after` move nothing: to change the pace on purpose, import the whole folder again without `--swap`.
- `resolve` uses `dur_s` (`estimated: false`). A recording that is missing, differs from `wav_nsha`, or no longer has the
  length `dur_s` says is a blocking TV-12 row in `validate --static` and `validate --timed`; `resolve` and `approve` refuse
  it too, because a wav changed after validation does not make `validate.json` stale.
- `approve` copies the recordings to `versions/<n>/voice/` and fingerprints them; a film with any estimated line is still
  refused.
- The works repo ignores `*.wav`, so a fresh checkout has a version without its recordings. That is not tampering:
  commands go on and each says the version is NOT fully verified; copy the recordings back into `versions/<n>/voice/`
  under the same names (the 8 hex digits in a name are the start of the file's sha256). A recording that is there and
  differs refuses, as does any other missing or changed file; `mark <film> --abandoned --version n` works on a failing
  version.
- A measured length is not a whole number of frames. When the last picture clip's authored end covers an imported line and
  half-up snapping would round that end back below it, the end takes the next frame up (a note in the resolved file), and
  so does an overlay whose end is anchored to that clip's end with no offset; TV-19 then does not fire on rounding alone.
  `dur_s` keeps the true length. Estimated lines keep half-up.

## Output

Every command prints five lines (filmkit's shape):

```
Done: <command> <film> — <result>        |  Failed: <kind> — <message>
Steps: <step> -> <step> ...
Check: <n> blocking, <n> need a look, <n> undetermined — <validate.json>
Look: <page to open, or "not needed">
Notes: <notes>; format and timing checked; pictures not judged
```

Exit codes: 0 ok; 1 refused (`spec_invalid`, `not_current`, `not_approved`, `missing_required`, `fingerprint_mismatch`,
`edited_output`, `voice_mismatch`, `env`, `busy`, `illegal_transition`, `instrument_unavailable`, `internal`);
2 blocking rows; 3 a check started but did not finish.

## Files

- `film.timeline.schema.json` documents the format; `_tl/model.py` is the authoritative validator (selftest keeps the two in
  agreement on every fixture of `schema_fixtures()`).
- `versions/<n>/` of a film is read-only and fingerprinted in its `approval.json`; an edited or missing version file stops
  every command that works on the film state with `fingerprint_mismatch` until it is restored or the version is marked
  abandoned (an absent recording is the exception, above).
- Films live in the production root `<works>/films/<film_id>/` (2026-10-11); `<film>` is that path.
  `state.json` carries an append-only `made_by[]` (works contract W-2: stage, lab commit, dirty flag, inputs) written by
  `resolve` and `approve`; a re-resolve on unchanged inputs and an unchanged lab adds no row. `readback` (W-5) appends a
  draft to `<film>/作者修改紀錄.md`; it is evidence, never a rule by itself.
- A Claim (`<asset id>:<text>`) is checked against its `claims_ref` file (TV-9a, 2026-10-14): the text, with `**`
  removed and whitespace collapsed on both sides, must appear on one line of the source. Not found -> `look` at
  `validate`, blocking at `approve`; an unreadable source -> `undetermined`, never a pass. The row that asks for a
  product's identity strings (`portrays`) applies to `intro-ad`, `hype-ad`, `product-tour` and `data-showreel` only, not to
  a film that cites claims for its numbers without being one of those.
- Product state and required assets (2026-10-24, `docs/convergence-build-design.md` §3), all optional:
  top-level `product_state: [{id, facts, source}]`, clip `shows_state: [ids]`, asset `required: {min_visible_s,
  no_crop}`. TV-20: a product film that declares `product_state` names a state on every `feature` clip and gives each
  state facts and a source (`look` at `validate`, blocking at `approve`; without the table one `info` row). TV-21:
  unknown state ids or non-scalar facts, blocking. TV-22: a required asset no clip names (`device.params`, `visual`,
  `what`, `speed.asset`), blocking. The page side is `filmkit/pagescan.py --timeline <film>` (QF-7, QF-8).
- Work structure (2026-11-26, shared format `work-structure/1`, library `~/.claude/tools/work-structure/wslib.py`, imported
  by path and never copied; if that folder is missing TV-23 and TV-24 each give one `undetermined` row and nothing else):
  - Clip field `covers: [node ids]` (`^n-[a-z0-9][a-z0-9-]{0,39}$`), optional on picture and overlay clips. It is part of
    `CLIP_KEYS` and of the schema; it never reaches `build/timeline.resolved.json`, so a film without it hashes and resolves
    exactly as before (the selftest pins both hashes from lab de6fc04).
  - TV-23 (static): when `structure.json` exists at the film root, `wslib.check_structure` runs with anchors = every
    `key:<keys[].id>` and `clip:<clip id>` of the timeline, then `wslib.check_coverage` over `{clip id: covers}` in
    picture-track order (an overlay counts as a unit only when it declares `covers`). Library level error -> `blocking`,
    warn -> `look`, info -> `info`; a `structure.json` that is not valid JSON is `blocking`. No `structure.json`: no row,
    except one `info` row when the film resolves to `wslib.LONG_FORM_S` (180 s) or longer. The file is optional by user
    ruling; its absence never blocks.
  - TV-24 (static, `look` only): the CB-2 direction words (`wslib.direction_hits`, the one shared list) in the
    director-owned fields `headline`, `data`, each `motion_intent` item and each `keys[].what`. `visual`, `layout`, `what`,
    `camera` and `transition_in` belong to the maker after the storyboard split and are not scanned. The word list is
    the library's; widen or narrow it there, never here.
  - TV-25 (static) covers the generation route of a generated image (user ruling 2026-12-08, from the E15 shadow verdict).
    A `kind: image` asset whose `assets/<id>.provenance.json` says `source: generated` declares
    `gen_route {route, why, ground?}` in the director sheet. `cutout-green` is for an object used on its own:
    green-screen generation plus cutout. `native-ground` is for a whole frame generated directly on the film's ground
    colour, so the model's own shading and shadow stay; it needs `ground #rrggbb`. Each of these is blocking: a missing
    route, native-ground without `ground`, or a provenance `params.gen_route` (the run setting, written by
    `tools/edit/edit.py gen --gen-route`) that disagrees with the sheet. A provenance that has no route recorded is a
    `look` row.
- `MANIFEST.txt` lists every library file; an unlisted file fails the selftest.
- After any edit under `tools/timeline/`, run `selftest.py` before committing (lab INV-8); an edit to `params.timeline` in
  `tools/filmkit_rules.json` also runs INV-7.

## Lyric-driven films (formal-flow fix M3, 2026-11-29)

A music PV takes `decisions.rhythm_source: lyrics` and `tracks.music: {asset, lyrics}` — `asset` a `kind: music`
asset (the song), `lyrics` a `kind: data` asset holding `{"lines": [{"id", "t0", "t1"?, "text"?}]}` with MEASURED
absolute film seconds, `t0` strictly increasing (`docs/formal-flow-audit-2026-11-29.md`). The two come together or not
at all (`tv1.lyrics`). `resolve` copies the lines into `timeline.resolved.json` (`lyrics`, or `lyrics_error`); timed
SEM-4L blocks a non-first `feature` clip whose cut moment is more than 0.15 s from every lyric `t0`, and an unusable
file (`tv2.lyrics_file`). Bar and beat anchors are still TL-4; lyric lines are not anchors (`at` stays a number or a
clip anchor). Controls: `tv1_lyrics_pairing`, `tv2_sem4l`, schema fixtures `lyrics rhythm + music track` /
`music extra key`.

## Page-built films and the director brief (user ruling 2026-11-29)

User ruling: 「出片前就要定義與核可，並且要特別列出來給我看，讓我即使不點開導演表的完整內容也可以知道怎麼設計」.
`meta.build` is `clips` (default: every guided/free clip has `clips/<id>.js` before approve) or `page` (the film is
built as one time-driven page AFTER approve, so TV-18 asks for no clip programs and the version holds none). `view`
also writes `build/brief.md`, the director brief: a Traditional Chinese one-page summary of the whole film (length,
build, decisions, music) and one row per clip (seconds, the lyric or narration lines starting inside it, the motion
intent, key frames with absolute seconds). The text is deterministic. `approve --by user` refuses (TV-18 item
`director brief: ...`) when `build/brief.md` is missing or differs from a fresh render of the current draft; the
approver shows that file to the user before asking. Approve copies it to `versions/<n>/brief.md` and records
`approval.json` `build` and `brief {path, nsha, current}`. The gate proves the brief matches what is approved, not
that the user read it. Controls: `tv18_page_build_and_brief`.

## Not in TL-0

Clip programs are not executed (TV-6 and TV-9b are always `undetermined`), nothing is compiled or rendered, no narration is
synthesized or listened to (recordings are imported and tied to their words, above; no speech recognition checks that a
recording says them) and there is no component in the library yet (TL-1 onward); the music track carries lyric timing only
(above), never bars or beats.
