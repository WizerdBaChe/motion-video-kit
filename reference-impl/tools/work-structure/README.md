---
layer: cross-round instrument
audience: builder
---

# work-structure — the one shared structure format for works

Machine-read build doc. The rule this tool serves is `rules/creative-brief.md` CB-2 and CB-7; field definitions live in `wslib.py` (constants at the top), never restated here.

## What it holds

| File | What |
|---|---|
| `wslib.py` | The format `work-structure/1` and every check: structure shape, relations, coverage, deviations, CB-2 direction words. Labs import it (add this folder to `sys.path`); they never copy it. |
| `ws.py` | CLI: `check`, `relations`, `directions`, `find`, `usage`. Exit 0 = no error rows (warns allowed), 1 = error rows, 2 = unreadable input. |
| `direction_words.json` | The one CB-2 word list. a post-format project `script_check.py`, motion-video-lab timeline and review read it here. |
| `reluse.py` | The reader side: finds recorded reasons across the repositories under the works root and audits who used them. Counts are computed, never stored. |
| `deviations.json` | The proviso register (但書登記): a medium that must differ from the shared format registers one row (`id`, `medium`, `keys`, `differs`, `why`, `quote`, `session`, `status`); the differing file carries `"x-deviation": ["DV-n"]`. An `x-` key without a registered deviation is an error. |
| `selftest.py` | Positive and negative control for every check; calibration pair = Q012 round-1 storyboard (must warn) and round-2 (must not). |

## Relation and why (2026-12-27)

A relation may carry its reason: `feel`, `why` (`text`, `basis`, `ref`), `rejected`, `owner`, `outcome`. All optional; the constants and the shape are in `wslib.py` (`check_reason`). Who writes and reads them, and what the usage record is for: `<lab>/docs/設計_關係與理由紀錄_20261227.md`.

- The model drafts `why`; `owner` exists only once the user has read it, with their words and a ref. A supplement outranks `why`.
- `outcome.note` says what was seen and what limits it; `find` prints it, so a failed join is read with its cause.
- `outcome` is separate from agreement: a reason the user agrees with is still unproven until someone watched or tested the result.
- A work that read other works' reasons writes `consulted` in its own relations file; `[]` means it looked and nothing fitted, no key means nobody recorded looking.
- `ws.py find` before deciding a seam; `ws.py usage` to audit.

## Where the pieces of a work live

- `structure.json` beside the work's storyboard (film: film root): `nodes` (kind `point`: what the work must say; `required: true` for must-include). Optional; the rule says when it is required.
- Relations (callback, bookend, replay, motif, setup-payoff): the same `relations` array. A film keeps them in `review/relations.json` because the maker writes them at G0; the shape is this format's either way. `a` / `b` are seconds or anchors `key:<id>`, `clip:<id>`, `line:<id>`, `card:<n>`, `page:<n>`, `section:<id>`.
- `covers`: in the telling, not here: a timeline clip's `covers: [node ids]`, or a markdown storyboard table column named `covers` / `涵蓋`.

## Parked

Layers A (world: entity, event, version, branch), B (argument: claim, evidence, supports) and C (prerequisite: requires) are refused with a "parked" error until a work needs one (user ruling 2026-11-26). Opening one = add its kinds to `wslib.py` with a selftest pair, in its own commit.

## Change

Edit `wslib.py` or a JSON file, run `python -X utf8 selftest.py`, commit with the selftest output. A consumer that breaks is fixed in its own repository, not by loosening a check here.
