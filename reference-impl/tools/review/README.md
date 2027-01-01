# tools/review — agent review loop

Design: `docs/agent-review-kbt-design.md`. The maker subagent builds the film, and the dispatching main-loop session (the director) reviews it. The two talk only through files under `<film>/review/`; the director never edits the film's code. This tool renders what gets reviewed from the film's own page, stamps each findings file with the artefacts it judges, and refuses files that break the design's rules. It never judges a picture.

## Commands

```
python -X utf8 tools/review/review.py stills  <film>             # G1: one still per key frame (role key)
python -X utf8 tools/review/review.py windows <film> [--only ID] # G2: K windows (key ±1.5 s), T windows (boundary −1.0/+1.5 s), R windows (relations)
python -X utf8 tools/review/review.py revise  <film>             # after `render.py --revise`: before/after sheets of the changed seconds, key frames inside them
python -X utf8 tools/review/review.py new     <film> G0|G1|G2|G3 [--storyboard F] # opens round n: findings skeleton + artefact hashes
python -X utf8 tools/review/review.py check   <film>             # refuses any file breaking INV-R4/R5/R6/R9/R10, P-4
python -X utf8 tools/review/review.py status  <film>             # per gate: NOT_STARTED / UNFILLED / OPEN / ANSWERED / SELF_REVIEWED / PASSED / PASSED_WITH_OPEN
python -X utf8 tools/review/review.py log     <film>             # writes review/LOG.md (generated)
python -X utf8 tools/review/review.py verdict <film> --note F    # deliver/_review/verdict.md (reviewer: dispatcher-main-loop); verdict-dispatcher.md when verdict.md is another reviewer's, which is kept
```

- **Inputs.** The film folder must have `build/timeline.resolved.json`, written by `tl.py resolve` with `keys[]` on its clips, and a time-driven page. The page defaults to `build/index.html`; pass `--page` to use another.
- **Rendering.** Each window or still is rendered from a temporary sibling copy of the page folder, because filmkit allows one output per folder. It uses `render.py --start`, is silent, and keeps its frames.
- **A change to a film that already passed (`revise`).** Opens no gate round. It reads `render.json` `revise`, cuts the pictures from the two finished files (the last version is kept at `<page>/.filmkit/previous-<output>`) and writes `review/revise-<n>/`: one sheet per changed stretch, before over after at the same seconds, and the key frames inside at full size. A stretch whose pictures the last version already held elsewhere (a section that only moved) is counted and not shown; its sound and pace still need an ear. Judge the sheets, then `verdict --note`.
- **Strips.** A strip is the window sampled at 8 fps, six thumbnails per row, with the key or boundary frame boxed in red. Strips and stills are named by their content hash (`strip-<sha8>.png`). A re-render therefore never changes a picture an earlier round already judged.
- **G0 and G3 snapshots.** At G0 the artefact is a copy of the storyboard at `review/storyboard/<stem>-<sha8>.<ext>` (for `film.timeline.json`: `film.timeline-<sha8>.json`), because the director edits the live storyboard in answer to the findings. At G3 the artefacts are copies of `check.md`, `sheet_1fps.png` and the page scan report `<output stem>.pagescan.md` from the newest render folder (`build/` in a lab round, `page/` in a works item, `page_v<n>/` for a later version of it: the folder whose `render.json` is newest), plus `deliver/_review/side-by-side.png`, under `review/film/<name>-<sha8>.<ext>`, because a re-render rewrites them. The page scan is taken only when `render.json` records it as read; `new … G3` prints how many items it lists by kind, a reading aid that never blocks the round (user ruling R-G3, 2026-12-12).
- **Checklists (reading aids).** `new` copies the lists of `tools/review/checklists.json` that fit the gate and the film's `decisions.film_type.value` into the skeleton as `checklists` and prints one `checklist <id>` line each. G0: `G0-EMO` emotion gap (what the viewer knows and feels per clip, which set-up shot is missing) and `G0-CONT` character continuity across cuts, for story films (`story_film_types`: music-video, mad, animation, story, short-film, drama); a film with no film_type yet (markdown storyboard) gets them marked `unknown-film-type` and the reviewer decides; `G0-OBJ` recurring object (one question: which object besides the lead is the main thing most often, and what each appearance says), every film, on trial until waiting-pool W65 is ruled. G2/G3: `FX-LAYERS` event feedback layers (anticipation, body, trail, impact, target reaction, aftermath, sound, number/text, light), every film. Answers are ordinary findings; `check` never asks for them and never refuses a round over them. Sources: link-batch 2026-12-07 proposals `提案單_導演表故事型片欄位_20261207.md` option 1 and `提案單_事件回饋疊層檢查表_20261207.md` option A (<survey-batch>/).
- **G0 output.** The maker's G0 is three files: the storyboard findings (`G0-<n>.findings.json`), the picture concept `review/G0-concept.md` (what the maker intends the picture to be, M5) and the declared `review/relations.json`. `check` reports an error when any G0 round exists and `G0-concept.md` is missing or empty.
- **G0 from a markdown storyboard.** A film that has no `film.timeline.json` yet but has a storyboard in markdown opens G0 with `new <film> G0 --storyboard F`; without the flag the tool takes the one `分鏡*.md` in the film folder, and refuses when there are several (it names them) or none. The file is snapshotted and sha256-stamped like the timeline. The CB-2 direction-word scan of the shared library (`wslib.scan_markdown`) is printed as `warn <file>:<line>` rows; it is a reading aid and never refuses the round. `--storyboard` is for G0 only.
- **Shared library.** Relation kinds, sources and the shape check (`wslib.check_relations`) and the direction-word list come from `~/.claude/tools/work-structure/wslib.py` (format `work-structure/1`), imported by path and never copied. If the folder is missing, `check` and `new` print `notice: work-structure library not found ...` and skip those checks instead of failing.
- **Window lengths.** The window lengths are provisional (design §8 Q3).
- **R windows (inter-shot relations, design §7b).** A K or T window shows one place in the film; a relation joins two places far apart (a callback, a bookend, a replay, a motif, a setup and its payoff), so neither window shows it. `review/relations.json` declares them: `{"relations": [{"id", "a", "b", "kind", "source", "what"}]}` with `a` < `b` in seconds, `kind` one of `callback|bookend|replay|motif|setup-payoff`, `source` `declared` (the maker's intent, written at G0) or `detector` (a candidate from `experiments/probe-inter-shot-relation-2026-11-03/relsim.py` / `textrec.py`), and `what` = what B answers in A. `a` and `b` may also be anchors `key:<id>` (a key frame of `keys[]`, its film time) or `clip:<id>` (the clip's start, picture or overlay), resolved through `build/timeline.resolved.json` when `windows` runs; the window index keeps the anchor beside the seconds (`a_anchor`, `b_anchor`). Anchors that resolve to `a` >= `b`, or that name nothing, are refused. A film with none writes `{"relations": [], "none_reason": "..."}`. `new G2` refuses without the file (default-on). `check` and `new G0` also validate an existing file against the shared format (the old `a_s` / `b_s` / `intent` fields, unknown kinds, empty `what`, and, when a resolved timeline exists, unknown anchors and times past the film end), so a malformed file is refused when it is written, not only at G2. `windows` renders each relation as `R-<id>/pair-<sha8>.png`: row A = frames at a −0.5 / 0 / +0.5 s, row B = the same at b. The director reads the pair and answers it like any window (INV-R9): does B still answer A after the build, and is the change between them the intended one (shrunk, relit, new ground)? A small figure inside a frame (a chart, a label) is easy to miss at this size; name it in `what` so the reader looks for it.

## Files

- **`G<g>-<n>.findings.json`.** Round n of gate g. At G0 the maker writes it about the storyboard; at G1–G3 the director writes it. It holds:
  - `artefacts`, stamped by `new`;
  - `findings[]`: `id`, `window`, `at_s`, `where`, `change`, `severity BLOCKER|POLISH`, `basis {kind, ref}`;
  - `none[]`: `window`, `looked_at`.
- **`G<g>-<n>.response.json`.** `responses[]`: `id`, `status fixed|declined|rebutted`, `note`.

## What `status` says when a gate is not simply passed

- `ANSWERED`: every BLOCKER has an answer, and nobody has looked again. Draw the picture again and open the next round. Until 2026-12-27 this read as `OPEN`.
- `SELF_REVIEWED`: a G1–G3 gate would pass, but the maker wrote its last round, so nobody else has seen those pictures. The director opens the next round, which lists everything no director round has seen. Until 2026-12-27 this read as `PASSED`. `works_contract.py deliver` refuses it: the director reviews G1–G3 (design §3.3). A maker who opens a round passes `--author maker`: the tool only knows who the file says wrote it.
- `new G1` and `new G2` print `warn:` for each picture drawn before the page or the timeline changed, or drawn before the page was recorded (`cannot tell`), and write the same lines into the round as `stale`. They do not refuse. A page's `.json` data is not watched.

## What `check` refuses

- A BLOCKER whose basis is not `fail_list`, `filmkit_row`, `fidelity` or `seen_once` (INV-R4).
- A declined BLOCKER, or a declined/rebutted finding with no reason (INV-R5).
- A fourth round by the same author (INV-R6): a maker's own rounds never use up the director's three. After the third, `PASSED_WITH_OPEN` needs an answer to every BLOCKER (`fixed`, or `rebutted` with a reason); `status` names the response file that lacks one.
- A window with no line, meaning no finding and no `none` entry with `looked_at` (INV-R9). R windows included. A G0 or G3 round has no windows: it needs at least one line. `status` calls such a gate `UNFILLED` and names the file to fill in; every round counts, because a later round lists only what changed (INV-R7).
- A G2 round with no `review/relations.json`.
- An existing `review/relations.json` that breaks the shared format: an empty list without `none_reason`, a relation with `b` ≤ `a`, past the film end, an unknown `kind` or `source`, an empty `what`, the old `a_s` / `b_s` / `intent` fields, or an anchor that names nothing.
- A G0 round while `review/G0-concept.md` is missing or empty, or breaks CB-10: no `## Treatments` (or `## 動態處理`) table with one row per class `camera`, `transition`, `text-motion`, `object-motion`, `sound`, `colour` as `| class | use or omit | what it serves | reason |` (a missing class, a decision other than use/omit, an empty reason, or a `use` naming nothing it serves: no purpose means hold), or no `promise:` / `payoff:` line naming its point (`none` does not count). Concept from the Editkin borrow note, `docs/借鏡筆記_Editkin_20261126.md`.
- A finding whose `where` is empty or names the whole film, or whose `change` is empty (INV-R10).
- An artefact whose bytes changed after the findings were written (P-4).

## Reception check (`reception`)

Design: `docs/reception-check-design.md`. Blind readers report what a finished film delivered; a judge codes each answer against the author's declarations. It never blocks and never says a film is good (INV-RC-4). Edition by step 0 item 11 `production_use`: `deliver` → `lite`, `standalone-test` → `full`, `imitation` / `probe` → none.

```
python -X utf8 tools/review/review.py reception pack    <film> --edition lite|full [--candidate F] [--transcript F] [--force]
python -X utf8 tools/review/review.py reception read    <film> [--candidate F] [--only R01,..] [--dry-run]
python -X utf8 tools/review/review.py reception judge   <film> [--candidate F] [--dry-run] [--force]
python -X utf8 tools/review/review.py reception compare <film> [--candidate F]
python -X utf8 tools/review/review.py reception status  <film> [--candidate F]
```

- **Declarations.** The author writes `<film>/review/reception/declared.json`: `{"schema": "reception-declared/1", "fields": {"RF-THEME": {"home": "<file of the film>", "quote": "<verbatim>"}, "RF-VISUAL": null, ...}, "ban": ["<extra words readers must not see>"]}`. Homes are the existing declaration places (step 0 #3/#4/#5/#7/#9/#10 wherever the film wrote them, `structure.json`, `review/G0-concept.md`, `review/relations.json`). Every action re-reads each home and refuses a quote it no longer holds (INV-RC-3). A null field is coded `no-declaration`, whatever the judge says. The `RF-AUDIENCE` quote is the declared reader's persona; that field is scored from the other readers only.
- **Candidate.** `--candidate`, else the same choice the delivery reminder makes: `works_contract.py candidate <film> --json` run as a subprocess (supply proposal G2, contract row C3 in `~/.claude/tools/cross-contracts/contracts.json`). When that script is missing, exits other than 0/3 or answers without JSON, the command is refused and asks for `--candidate`; there is no local newest-mp4 fallback (it could pick another film than the reminder). Outputs go to `<film>/review/reception/<cand8>/`; a new candidate makes older folders `stale` (INV-RC-5).
- **Readers.** `lite`: one declared and one cold reader. `full`: three each of declared, cold and off-target, plus one cold reader with `--transcript` (the leak contrast; without a transcript it is skipped with a notice). Inputs are 1 fps 6×5 sheets from `tools/sheets.py`. `pack` refuses a prompt that carries a declaration (INV-RC-1) and removes the half-built packets.
- **Dispatch.** `read` and `judge` run each reader and the judge as an isolated `<oneshot-lab>/run.py` arm (Sonnet 5.5, effort medium, US$1 cap each; the calibrated route of `experiments/probe-reception-2026-11-29`). A reader whose tool calls left its workspace is not kept; an arm run with a leaked user skill is kept with `contaminated: true` in `pack.json`. Answers may instead be written by hand to `answers/<reader>.json` (`{"answers": [{window, field, text, evidence_s, confidence}], "title_suggestion"}`), and a judge result to `coded.json`.
- **Outputs.** `reader-<id>.json` (`reception-reader/1`, stamped by `judge`), `comparison.json` (`reception-comparison/1`: one row per window × field with the declared quote, the received texts, the majority code with ties going to the lower code, agreement, `unexpected`, `previous.changed_codes`, `leak_contrast` in `full`), `summary.md` (one line per field for the user). The author records `decision.json` (`reception-decision/1`: each `miss` / `partial` row `keep`, `revise-film` or `revise-declaration` with a reason); `status` reads `none` → `packet_built` → `read` → `compared` → `decided`.
- **Cost.** About US$0.3 for `lite` (two readers and a judge), about US$1.5 for `full`.

## Selftest

`python -X utf8 tools/review/selftest.py` renders real windows and stills of a two-colour page. It then runs a known-good file and a known-bad file for every refusal. Run it after any edit here, before committing.
