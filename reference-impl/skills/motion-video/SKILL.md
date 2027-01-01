---
name: motion-video
description: >-
  Making a whole code-rendered video (every frame computed by a program): intro ads, hype ads, product tours, showreels, narrated explainers — audience,
  tone, sections, transitions, camera moves, export. Trigger on
  「做一支產品介紹片/宣傳片/廣告」「酷炫、抓眼球的廣告」「做 showreel」「做旁白說明動畫」「影片怎麼分段、換段、轉場、運鏡」「這支片的基調/受眾」.
  NOT one UI animation's easing (→ motion-design), studying reference videos
  (→ case-library).
---

# motion-video — making a whole code-rendered film

Router skill for FILM-level work. Element-level motion (duration, easing, springs,
colour swaps inside one component) stays in `motion-design`; read
`~/.claude/skills/motion-design/local/element-motion-params.md` for the measured spring
numbers. Evidence lives in the lab `<lab>` (cards `techniques/Tnn`,
docs, measurements); the tools stay there too (user 2026-09-30), so this skill cites
their paths instead of copying them.

Every rule in the references carries an evidence tier (`references/evidence-and-instruments.md`
§Tiers): **user** (the user judged it watching films), **measured** (a calibrated
instrument read it on source films), **verified** (a blinded A/B round moved it, ranges
disjoint), **unvalidated** (measured on sources, never tested by imitation). Do not
state an unvalidated rule as a proven one.

## Routing table

| If the task is about… | Read |
|---|---|
| What to decide first; audience, tone, ground colour, what info belongs; device-tone pairing; materials and text | `references/whole-film-rules.md` |
| Which film type; section skeletons (intro ad, hype ad, product tour, data showreel, narrated explainer); storyboard vs one paragraph | `references/film-types.md` |
| Section changes on the bar or on the narration line; beat alignment; transitions (shape-to-shape, dim, wipe); camera moves | `references/rhythm-transitions-camera.md` |
| Building the page, time-driven rendering, export to MP4, product fidelity (claims file), filming a live interactive component (§4 item 9), cover, review loop, music sourcing and licences (§5); placing an asset in the page vs joining clips after the render (§1c) | `references/build-and-export.md` |
| Evidence tiers; which lab instrument measures what; where each number comes from | `references/evidence-and-instruments.md` |
| Footage or generated media (local ComfyUI images, clips), cutting to music beats, an exchangeable EDL — the edit route, not a time-driven page (user ruling 2026-10-18); every asset carries a provenance file or the render is refused. A generated image declares its route in the timeline asset AND in the run (`gen_route`, timeline TV-25, user ruling 2026-12-08). Use `cutout-green` (green-screen generation + cutout) for an object used on its own, and `native-ground` (generated straight onto the film's ground colour, keeping the model's own shading and contact shadow) for a whole frame. A cutout with a code-drawn shadow reads as a flat sticker (comfyui-model-lab E15). Use `light-layers` (user 2026-12-12) when the lights of a locked frame are driven one by one: generate a base, a change-nothing edit and one light-off edit per light (`set` / `role` / `light`), then let `tools/edit/light_layers.py split` turn them into per-light layers whose intensities the page drives. The camera never moves on it, and a depth-driven view change over one image stays shelved (memory `single-photo-to-3d-scene-shelved`) | lab `tools/edit/README.md`, design lab `docs/edit-route-design.md` |
| A screen recording, camera clip or screenshot shown INSIDE a code-rendered film (user 2026-11-26: recordings and screenshots are one source; a still is a one-frame sequence): register it as `footage`, read it first with its reading card (`tools/edit/footage_card.py card`; cut and picture decisions cite `sample:`/`cue:`/`cut:` refs), derive frames at the film fps and install them into the page (`derive.py frames` / `install-js` / `install-frames`, frame-exact via `footage.js`), and mix its audio with the narration (`mix.py`: muted unless the plan names it, ducking, refuses > 0 dBFS). Keep one clip near 10 s per page (preload time grows faster than frame count) | lab `tools/edit/README.md` 〈Footage into films〉〈F2 footage reading card〉 |
| A continuous physical or algorithmic process (a front growing, a field spreading, a wave travelling) — a manim ASSET (PNG sequence + provenance) composed into the time-driven page, never a whole manim film. Whole-film production and edit-and-compose (assets that must be used) are separate layers (user ruling 2026-10-20); compose rules: `references/build-and-export.md` §1c. Read the probe's pitfall list first (frame count, `file://` data, picking check frames by number) | lab `experiments/probe-manim-insert-ow2010/README.md`; proposal `~/.claude/outputs/manim-explainer-route-20261020/` |
| Spring / colour-swap parameters for one element | `motion-design/local/element-motion-params.md` |
| **Before the storyboard, every film**: the shared design layer as this film's own copy — the fail list in it is binding (author-rejected work; never repeat it) | `<item>/inputs/design-axes.md`, copied by `works_contract.py open` (step 0); a lab arm gets the same file from `run_arm.py` |
| The same principle in posts, decks or web pages (cross-medium form, axes A–I, generation axes J/K, named schools) — theory, read when choosing | `~/.claude/references/design-axes/` |

## Order of work (each step before the next)

0. **Confirm before anything** (`whole-film-rules.md` §0): purpose / film type (intro
   ad, hype ad, product tour, explainer, profile), where it will be shown, what the viewer
   should do after watching, the audience, the ONE thing to remember, the ENERGY (calm /
   lively / hype; asked, never inferred from the product alone) and ground, the
   materials and limits, the content voice (marketing vs light technical), the
   presentation form (paged vs continuous-stage), the MAIN VISUAL (what carries the whole film:
   one object, place or way of drawing; asked, never inferred) and what this production is FOR
   (`deliver` / `standalone-test` / `imitation` / `probe`, by use, never by length; §0 items 10-11,
   user 2026-11-29). A user present → ask these and wait. Unattended → write each
   open one to `build/questions.md` and take the request's most literal reading, stated
   in `build/plan.md`. "產品介紹片" alone does not settle ad vs tour (user r14); "廣告" alone does not settle intro
   vs hype (user r15). A genre or form name in the request (MAD, PV, showreel, …) is a film type
   AND the product name the film serves its topic under: resolve it against `film-types.md`
   §Naming and confirm that definition with the user before the storyboard; a name with no entry
   there is asked, never inferred — an unconfirmed name is the wrong-target / under-expectation
   failure (user 2026-10-19: one-line MAD request whose first round came back a pure-code MV).
   **Formal item or lab round?** (formal = something the author will send out or hand to someone; the one
   definition lives in `<works>/README.md`). Formal → the FIRST write of the task is
   `python -X utf8 ~/.claude/tools/design-axes-mount/works_contract.py open <works>/films/<film_id> --medium video --actor main-loop --production-use deliver|standalone-test|imitation|probe [--toolbox PATH:ROLE:FACET ...]` (item 11 is written as `state.json.production_use`; a film without it is refused),
   whatever folder the request came from; paste the 創作輸入 line it prints into the boundary contract, and
   build inside the item. A generator, component or page from ANOTHER deliverable (a book's illustration
   script, a previous film) is a toolbox entry with its role and facet, never a default (a book project 2026-10-11:
   the book's line-art generator scaled to 1080p was rejected, now a negative reference). Lab round →
   `run_arm.py` mounts the same layer.
1. **Whole film first** (`whole-film-rules.md` §1): name the ONE audience, what that
   audience needs to know, the tone (the energy named in step 0; only if none, from product + audience), and the ONE
   ground colour (a hype ad loosens it, `whole-film-rules.md` §6).
   These four are fixed before any device is chosen. If the product's documents do not
   say what a feature solves, ask the owner (`build-and-export.md` §4 item 7); unattended, write
   `build/questions.md` instead of inventing a pain point.
2. **Film type** (`film-types.md`): intro ad, hype ad, product tour, data showreel, narrated explainer,
   or profile reel — from step 0's purpose, never from which skeleton is closest to hand. Pick the skeleton; decide storyboard (fixed content) vs one paragraph
   (screen many runs).
3. **Rhythm source** (`rhythm-transitions-camera.md` §1): music only → section changes on
   bar lines; narration or lyrics present → section changes on line starts, and the music
   is not also hard-locked. Whether a film gets narration at all follows the film type and
   tone (step 1-2); a quiet film may still use music with slow sections. A music PV's timeline
   takes `rhythm_source: lyrics` with `tracks.music: {asset, lyrics}` (measured line starts; lab
   `tools/timeline/README.md` 〈Lyric-driven films〉), so its storyboard lives in `film.timeline.json`
   like any other film; "the tool cannot carry a music PV" is no longer true (2026-11-29).
4. **Storyboard before code**: read `inputs/design-axes.md` first (routing table, "Before the storyboard" row).
   Then `python -X utf8 ~/.claude/tools/work-structure/ws.py find`: why earlier works joined their key places as
   they did. Record each one read as used or set aside in this film's `review/relations.json` `consulted` (`[]` when
   nothing fits), and give this film's own key joins a `why` (user 2026-12-27; fields: that tool's README).
   Name where the film refers again to its most important change: S9 v3's strings break was understood by 6 of 6
   readers shown that moment, and mentioned by 0 of 10 who read the whole film (AI readers, stills). A formal film
   also reads the lab's `waiting/POOL.md` rows that wait for 「下一支正式片」, and asks the user whether to try the
   parked `docs/提案單_預覽頁點選留意見_20261227.md` on its preview page.
   Who writes what is `rules/creative-brief.md` CB-7 (one copy). The words of a film that speaks as the author
   (narration, title, on-screen text) are written by Sonnet from the author's own words, never by the director or the
   maker: `<post-format-project>\library\brand\voice\VOICE.md` «Who writes, and what the writer gets», read before the
   first line is written (user 2026-12-30: 「你的稿子請給sonnet low寫 跟文章那邊一樣 這不是規範嗎」); in such a film the
   director's `headline` says what the line must tell, and the writer words it. The director (blind) writes per section
   at, dur, headline, data, `covers` (CB-8 points, when the film has `structure.json`), freedom, **motion
   intent** as what each motion SAYS (never where it goes), key frames as what must be read, the ONE thing
   to look at and how the rest gives way (`look_at`, user 2026-12-31; two of them = two shots), and K.
   Visual, layout, transition in/out and camera goal / method are the maker's G0 picture concept
   (`build-and-export.md` §3 item 10); the director fills one only with the author's quote and
   `locked` / `guided`. **Motion intent** (one line per moving element and per
   stacked effect layer: what the motion says; an element with no line stays still or
   goes, `whole-film-rules.md` §2a; a named effect gets that line as a description, since
   a name alone whose catalogue and industry meanings collide is built as the industry
   meaning — lab r28, 3/3 runs, blinded reader; lab `docs/text-motion-vocabulary.md` §3/§5), **key frames**
   (timeline `keys[]`: at least one `role: key` per section — the moment a viewer must read or see clearly,
   with an optional `hold`; `role: breakdown` for an in-section pose that decides how motion travels; the
   seams between sections are derived, never written; lab `docs/agent-review-kbt-design.md` §3), and **參考角色 K／工具箱** (`none` by default; a reused
   generator or component names its role K and the facet borrowed, and must match a
   `--toolbox` entry of `open`). Named moves: before writing motion intent, list the lab roster
   (`python -X utf8 <lab>/tools/effects.py roster [--kind camera,transition,..]` (origin tool, not shipped);
   candidates = external names with what each says and what is free, no code) and take a move only when
   the script calls for it, built this film's own way (user 2026-11-29: 「不能完全照搬程式碼 因為需要確保創意」;
   CB-1). A lab round mounts it through the round's `inputs`, never by default. Show it to the user and wait for confirmation when a
   user is present. A camera move's shelf entries: `roster --camera-kind <D0 value>`. When the
   user must rule on a picture that words cannot carry (a device, a light, a move, one of several ways),
   the optional **visual-mockup node** applies (user 2026-12-12; lab `docs/production-order.md` H 〈畫面示意協作〉).
   Generate the candidates in Flow, measure them with the lab instruments, and cut a comparison film
   with planned-versus-actual labels for the user to watch and rule on.
   Its second use is a trial, never a default (one outside case; lab r43's blind ranking is still open): an original
   three.js film with no reference picture and no settled look may first draw 4-6 concept pictures of the same scene
   facts, pick one as the style base (the user picks on a formal film) and derive the others from it. The pictures are
   looked at, never used as textures (same lab section, 〈先定畫風基準〉). Record each design decision you make yourself with
   `python ~/.claude/tools/process-ledger/ledger.py add` at the moment you make it.
   The table's carrier is ruled (user 2026-10-08, lab `docs/production-order.md` last
   section): a JSON `film.timeline.json` plus a generated read-only timeline page;
   required at approval = film_type, audience, energy, rhythm_source and per section
   at, dur, freedom (locked / guided / free), motion_intent; camera goal / method take
   the fixed D1 / D2 vocabularies. The tool is built (lab `tools/timeline/tl.py` validate /
   resolve / view / approve; TV-23 checks `covers` against `structure.json`, TV-24 warns on
   position words in director fields). Approval comes before any build, and the user approves the
   design from `build/brief.md`, the director brief `view` writes (one row per clip: seconds, lyric
   or narration line, motion intent, key frames): its rows go into the reply that asks for approval,
   so the user never has to open the timeline (user ruling 2026-11-29: 「出片前就要定義與核可，並且要特別
   列出來給我看」). `approve --by user` refuses a missing or stale brief; a film built as one page
   declares `meta.build: page` and needs no clip programs. "The user can open the timeline page" is
   the excuse: the ruling asks for the listing in front of them. Before the timeline exists the director may hand a
   `分鏡*.md` table with the same field names; `review.py new <film> G0` takes it.
   Structure (CB-8): optional; a single-line film is reviewed as text, a combined multi-line or
   long-form film carries `structure.json` (`~/.claude/tools/work-structure`).
5. **Devices**: each device has its own tone; a device that clashes with step 1's tone is
   dropped, the tone is never changed to fit the device (user 2026-09-30). A stock device
   (particle burst, tunnel, floating card pile, glitch, big-text-as-design, fake HUD
   numbers) is used only with a motion-intent line tying it to content (§2a).
5a. **The text a picture, video or music generator receives for a film is the user's own, first time**
   (user 2026-12-30: 「純粹第一組提示詞啊」, 「不是說這種製作影片或shot的都只用原句嗎」), typed in a browser
   box, a file or a job alike. A tool that plans the film itself gets the whole brief pasted; a tool that takes one
   shot at a time gets the brief's own sentences for that shot. It is not translated, and no style, mood or look
   word is added. A fact the shot cannot be drawn without (hair, clothes, who stands where) is allowed and is kept
   apart from the copied text in the record. **A shot whose move is big** (whole body, upper body, a hand handling a
   thing) may carry our action words AFTER the user's sentence from the first time on, once a message has shown them
   word for word as ours (user 2026-12-31: 「大動作才接配詞，其他只送原句」, 「"你要給我看"，因為多半是你加字，而這邊的你的與法跟內容不見得是我的用法和所想」).
   After the first result, a word of ours goes in only once the user has seen it named in a message. "The prompt box is not a prompt file, so the rule did not load" and "image models get
   another form" were the excuses: Nano Banana 3 took the Chinese text as typed.
   How a brief is cut into generated shots, and which moment the start picture of a shot shows (the one BEFORE the
   action, never its end pose), is `<image-model-lab>\docs\圖生影片_一鏡寫法.md`: tag the shot first (size, what
   moves, how big, camera), then choose words by what moves; plot (intent, how shots join) is written apart from the
   shot text, which is concrete prose that reads as a picture (user 2026-12-31). It changes no word of the user's.
   What the tool really sent is read back where it shows it: Flow's agent rewrote the pasted brief into English and
   added "Pixar and modern 3D animation aesthetic" by itself, which the delivery reports as the tool's doing; told
   to use quoted text 「原封不動」, the same agent's prompt field held the Chinese sentence unchanged.
   Scope: films. Elsewhere `~/.claude/rules/prompt-for-its-reader.md` «Whose words they are» holds.
6. **Build** (`build-and-export.md` §1): one HTML page whose every frame is a pure
   function of time (`window.__setTime(t)`); no timers, no CSS transitions.
7. **Export** (`build-and-export.md` §2): export with filmkit, the lab's `tools/filmkit/render.py`
   (profile `lab-round`), never a hand-written capture script. It captures frame by frame,
   encodes, verifies, and only then publishes the output name; its `check.py` decides whether
   the FILE is deliverable. Formal films bundle their fonts with `@font-face` (one openly
   licensed sans family that covers CJK and Latin, e.g. Noto Sans TC; never rely on the
   fonts installed on the exporting or viewing machine, lab D26). A formal film exports
   with `--profile delivery-web` (format fields, plus FK-R-18 / FK-R-19 blocking when the
   film is not a works item opened with `open` or its mount is stale). Loudness and true peak are reported
   by `check.py` as a fact (FK-R-17, info). To judge them against a platform, pass
   `--rules <rules file> --target <name>`; a target is a claim in the rules file with its
   source and `review_when`, never assumed by the skill.
8. **Review** (`build-and-export.md` §3): 1 fps whole-film sheet first, then details;
   feedback as "second / where / change"; one change at a time; at most 3 rounds. A formal
   film is then reviewed SIDE BY SIDE: `works_contract.py review <item>` puts the candidate's
   sheet beside an approved film of the same type (or writes `reference: none`; then name one with `--ref`), and
   the reviewer is not the builder (§3 item 9) — in a single session a clean-context
   subagent reads `deliver/_review/side-by-side.png` and the verdict's first line is
   `reviewer: subagent-clean-context`. `works_contract.py deliver <item>` refuses until
   a verdict file (`deliver/_review/verdict.md`, or `verdict-dispatcher.md` beside it) is newer than the candidate (a filmkit `final.mp4` with its
   `render.json` records as its last success, same sha256, or a done loudness transform of it; an
   explicit `--candidate` obeys the same rule) AND four formal steps read from files by the lab's own
   code: the latest `tl.py approve` version still hashes like the current timeline, clips, lines and
   assets; `review/G0-concept.md` passes `review.py`'s CB-10 concept check; the verdict names its
   `reviewer:`; on the agent-review path every gate G0-G3 is PASSED (or PASSED_WITH_OPEN). A missing
   step passes only with a `state.json` `waivers` entry {step, why, user_quote, at, candidate_sha256}
   for THIS candidate, and the delivery is then recorded `partial` (2026-11-29, lab
   `docs/formal-flow-audit-2026-11-29.md` M1). Steps 0-3 and 5-7 and the director log are not
   machine-checked; the revision rule in step 9 is convention.
   **Reception check** (user 2026-11-29, lab `docs/reception-check-design.md`), before the review
   verdict: `production_use: deliver` runs `review.py reception pack <item> --edition lite`, then
   `read`, `judge`, `compare`; `standalone-test` runs `--edition full`; `imitation` / `probe` none.
   First write `review/reception/declared.json` (per field the home file and a verbatim quote of
   step 0's answer, null where step 0 has none). The author then decides each miss / partial row in
   `decision.json` (keep / revise-film / revise-declaration + reason). The reviewer reads
   `comparison.json` as a reference, never a BLOCKER; `deliver` only reminds when it is missing.
   **Agent-review path** (user 2026-10-19, lab `docs/agent-review-kbt-design.md`; the user gives
   direction and design content only): a maker (Opus fork, see "Models") builds, the dispatching main-loop session
   reviews and never edits the film; they talk through files (`tools/review/review.py`), gates
   G0 storyboard (maker reviews the director) → G1 key stills (hard items only) → G2 K/T windows
   (feel = POLISH) → G3 whole film, at most 3 rounds each; only the fail list, filmkit blocking
   rows, product fidelity and seen-once defects may BLOCK; after round 3 the best version ships
   with the open items listed; what the maker's dispatch packet carries and never carries is
   `rules/creative-brief.md` CB-9 (for a film: the author's words, tagged and checked with
   `python -X utf8 ~/.claude/tools/user-words/user_words.py check <packet>` (origin tool, not shipped: compare the quotes by hand), which exits 0 before the packet goes out;
   storyboard, `inputs/design-axes.md`, assets with K,
   narration and timing data, this film's own rejected rounds, the series frame, and
   `inputs/carried-rulings.md` — the lab rulings `works_contract.py open` writes so the maker reads
   them BEFORE building, the same list review checks as POLISH rows); the verdict says `reviewer: dispatcher-main-loop`,
   `user_watched: no` (`build-and-export.md` §3 item 10).
9. **Deliver** with the acceptance shape below. A film narrated as the author (their voice, or 「我」): the
   delivery message lists which narration lines the session wrote, those that say what the author did, thinks or
   advises first. A yes to the script does not make a line theirs, so it is still listed; nothing approved is cut for it. Destination: a works item
   (`<works>/films\<film_id>\`, predicate in `<works>/README.md`); the project
   the user named keeps a pointer (`_MOVED_<date>.txt`) or only its own book / data. A film built
   in its own project and adopted (generator foreign) re-enters with `works_contract.py adopt <same
   root> --id <id> --revise` after each accepted round. Where every item stands:
   `<works>/STATUS.md` (read it first). A lab round goes to
   `<lab>\experiments\<round>\`.
   **A new version of a formal film (v2, v3, a redo after the user's review) is a full film,
   never a delta:** it starts from a copy of the previous version's COMPLETE step-0 table,
   timeline and G0 concept and rewrites every row; every step 0-8 is re-run or, for the four
   machine-checked steps, waived with the user's quote (the waiver above); the director log names,
   per step, re-run or skipped and why (not machine-checked). "Only
   the storyboard changed" is the usual excuse: S9 v2/v3 were written as deltas, skipped steps
   1-3, 5 and G0 with nothing marked, and still rendered with 0 blocking rows (user 2026-11-29:
   「不管怎樣都是從最完整的表下去改才對」).
   **A change to part of a delivered film is a revision, not a new version** (user 2027-01-02:
   「做完整快線 只重畫改到的秒數，審查也只看改到的地方」, 「應該是要能只換掉一點東西其他都不動到也不用動才對」):
   a picture, a narration take, a subtitle, a pause, with the concept, the look and the section order kept.
   Opens no gate round. Table of the cases, commands and times: `references/build-and-export.md` §2a. The
   change is made in the film's own complete table and files, never beside them. A small one goes to a FRESH
   maker with the files to touch and the user's words, not to the maker that carries the whole film's history.

Models (user 2026-10-10, lab CLAUDE.md Rulings; causes `experiments/r22-haiku/REPORT.md`):
Haiku never makes a film, neither as conductor nor as worker on any step above; a
component's fixed content counts as production (lab D-T12).
Maker (user 2026-11-26, standing: 「總之之後改用OPUS分身跑，之前測試出效果比較好」): the agent-review
maker runs on Opus, a fork of an Opus main loop or an agent with `model: 'opus'`, dispatched with
`[standing-ruling:mv-maker-2026-11-26]` from a session in the works folder or the lab (elsewhere ask
the user for this film, then mark `[user-approved-top-tier]`). The id is for the maker only: reviewers,
researchers and helpers stay on the capped models. A model-cap deny is never answered by switching the maker to a lower model ("the deny
suggested sonnet" is the excuse: that exit is for helpers, not the film's maker); Sonnet 5.6 high only
on an Opus quota shortage, said to the user.

## Verdicts this skill may give, and how each is verified

- "Section changes sit on the bar / line" → `tools/measure_product.py` or
  `tools/narrlock.py` on the rendered MP4 (lab paths).
- "Motion is continuous under narration" → `tools/density.py` moving share and still runs.
- "Every number / feature is real" → `tools/fidelity.py` + `build/claims.json` (T05).
- "There is a camera move" → `tools/camflow.py`; `at_boundary` runs need a frame look.
- "The file is deliverable" (readable, the expected length, size and codec, sound present
  when expected, written by filmkit from the inputs now on disk) → `tools/filmkit/check.py`
  (`render.py` runs it itself). Exit 0 means no blocking row, nothing about the picture.
- "Looks good / matches the reference" → NEVER from numbers. A model-read frame sheet
  AND the user's own viewing (lab INV-6). Numbers prove the data path, not the picture.
  On the agent-review path this verdict is never given: the film is "delivered under agent
  review, not watched by the user" (verdict `user_watched: no`).
- "Loudness is on target" → `check.py --rules F --target NAME`; an UNDET for a target
  without a tolerance is a rules-file gap, not a pass.

## Delivery shape (a human must watch the film)

Paste `check.md` sections 1-4 (blocking / confirmed / needs a look / undetermined) verbatim
(section 5, the author's declared exemptions, stays in the file) — for a formal film from
the `--profile delivery-web` check, so the FK-R-18 (design-axes mount) and FK-R-19 (works
stamp) rows are among them, plus the `reference:` line of `deliver/_review/report.md`,
including the `rerun` lines, before the checklist; the session's own questions follow
separately and are never mixed into the pasted sections. Any `transform.py` operation
(`normalize` exists since filmkit M3: `transform.py normalize <in> --out <new> --target-lufs X --true-peak Y`
or `--rules F --target NAME`; duck and convert are not built) on a formal film is
asked first, naming the new file it would write (BR-14, D21). Then end every delivery with
an unasked checklist, ranked by consequence:

- `A 必驗` (≤ 7): audience right; energy is the one asked for (a hype ad stops the eye
  in the first second); ground colour locked (hype ad: only hit runs may alternate); a
  separate cover delivered; every on-screen number and feature traceable and meaningful
  to the viewer; nothing unreadable (text held long enough — a titled page/level ~3.2 s
  and up, user r19 — labels large and high-contrast, nothing cut at the frame edge); end card resolves the logo fully and holds 1.5-2.5 s (user W30 2026-10-10, replacing
  r14's 2.5-3.5 s).
- `B 體驗`: transitions feel smooth; pace fits the tone; camera moves read as intended;
  demos do not drag (waits sped up, `build-and-export.md` §1 speed map); nothing moves
  for the sake of moving (each motion matches its storyboard intent line).

Name the likely runtime failures and what the user would see: fonts not loaded (fallback
glyphs in early frames; filmkit reports a missing font family as a "needs a look" row), a
background render that ended early (filmkit never publishes the output name for it), a
blank frame from a failed asset (filmkit stops with `asset_load`). The page itself announces load failures on screen, not silently.

## Extensions (not scope)

Unvalidated items worth an imitation round, only when a film needs them: T08 line-locked
sections, T09 camera parameters, T10 shape-to-shape, T11 guide character with concept
cards and screenshots (r18, n=1; user rulings in `whole-film-rules.md` §2), and C19
click-and-grow inside a full product film (never tried). Each needs a blinded A/B before its tier is raised.

## Prior art consulted when this skill was made (2026-09-30)

`motion-design` (hub; its `local/extending.md` split criterion), `case-library` (studies
streams of cases; this skill makes films), `<prompt-shelf>` (library of past
prompts + test videos; point the user there to reuse a prompt), a post-format project
`docs/video-design.md` (carousel-to-video; its cover ruling matches §2 here), memory
`promo-video-core-rules` (now a pointer to this skill).
