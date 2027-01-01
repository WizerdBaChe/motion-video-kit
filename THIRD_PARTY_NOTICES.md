# Third-party notices

Checked on 2026-12-10 (v1.1.0) and again for v1.2.0 on 2027-01-02 (idea sources added below; the shipped third-party files are unchanged since v1.0.0). Everything else in this repository is the author's own work (see `LICENSE`,
`LICENSE-DOCS`). Facts below were checked against the shipped files of `reference-impl/` and against the
installed package metadata on the machine that produced `verify/controls_run.txt`.

## Shipped third-party files

| file | what | licence | where the licence text is |
|---|---|---|---|
| `reference-impl/films/fanout-pool-explainer/page/fonts/NotoSansTC-VF-subset.woff2` | Noto Sans TC (variable, subset) | SIL Open Font License 1.1 | `reference-impl/films/fanout-pool-explainer/page/fonts/LICENSE-OFL-NotoSansTC.txt` |
| `reference-impl/films/fanout-pool-explainer/page/fonts/IBMPlexMono-500-latin.woff2`, `IBMPlexMono-600-latin.woff2` | IBM Plex Mono (latin subset, i.e. a modified version; the OFL permits modification and redistribution under the same licence) | SIL Open Font License 1.1 | `reference-impl/films/fanout-pool-explainer/page/fonts/LICENSE-OFL-IBMPlexMono.txt` |

Both fonts are embedded by the example page with `@font-face`, so the render does not depend on fonts
installed on the exporting machine.

## Libraries the origin used but this repository does not ship

The vendored tarballs of the origin environment are NOT included. Pages of the origin's films load them from
a local folder; the shipped example page uses none of them. If you build a film that needs one, obtain it
from its project and check its licence yourself.

| library | version used at the origin | licence |
|---|---|---|
| GSAP | 3.15.0 | GSAP's own "Standard" licence (free of charge since the project's move to Webflow; not an OSI licence; the origin's design notes call it Webflow's free licence; read its current text before use) |
| three.js | 0.170.0 and 0.186.1 | MIT |
| glTF Transform | 4.5.1 | MIT |
| glTF Validator | 2.0.0-dev.3.10 | Apache-2.0 |

## Ideas and methods re-implemented, no code copied

- `reference-impl/tools/shotstats.py`: the hard-cut detector re-implements, in numpy and OpenCV, the published
  method of PySceneDetect's AdaptiveDetector (a content score from HSV frame differences, compared with the
  average of the neighbouring frames). No PySceneDetect source is included and `scenedetect` is not a dependency.
  PySceneDetect is BSD-3-Clause (version or commit not recorded, because no code was taken); the file states the one change made to the method (hue compared only where
  both pixels are saturated). The colour-barcode idea is credited in the file's docstring to the tool
  CadensView; no code of it is used.
- `reference-impl/docs/timeline-layer-design.md` (and the PSM beside it) record prior-art surveys of existing
  video-from-code tools. Ideas taken as concepts only, with no code or text copied: HyperFrames (Apache-2.0
  according to the survey) for registry fields such as `license` / `requires` and the idea that clips tile a film
  without gaps; lemo-opuscar (MIT according to the survey) for a reading-time rule of thumb behind rule TV-6;
  reelmimic is named in `tools/camflow.py` only as a zoom threshold that this kit did NOT adopt (its own is
  calibrated). Remotion is surveyed and not used. The surveys state
  facts about those projects (licences, open-issue counts) as of the date written; they were not re-checked at
  release, and the licence was not checked at a specific borrowed commit because nothing was copied.
- `reference-impl/skills/motion-video/references/rhythm-transitions-camera.md` and `reference-impl/docs/production-order.md`:
  the sound bridge (J-cut, L-cut), the speed ramp and the one-subject-per-shot field were taken as ideas, no text copied, from
  iart-ai/motion-design-skills (MIT at commit `1af52293e16d104cf95e2f56f8b13b73a1e5d476`, read 2026-12-31).
- Public posts taken as ideas only, no text, picture or code copied (read 2026-12-12):
  the light-by-light subtraction behind `reference-impl/tools/edit/light_layers.py` from a Threads post
  (https://www.threads.com/share/BAEYRgQ0I0); the camera-move names in `reference-impl/docs/production-order.md` D0 from an X
  post by linlin454136 (https://x.com/linlin454136/status/2131412646390018081); the framing fields and the tonality row from
  seeconvm's X article "Motion Design with Fable 5.2".
- `reference-impl/tools/filmkit_rules.json`: the loudness target values cite the published EBU R128
  recommendation and platform documents as sources, each with a `review_when` line; they are numbers, not copied text.

## Runtime dependencies you install yourself (not included)

| package | role | licence (as installed when the controls were run) |
|---|---|---|
| Python 3.12 | interpreter | PSF License |
| numpy 2.5.2 | all measurement tools; 2.5.2 or newer (the machine's installed 2.2.6 fails the `screenlines` selftest, so the recorded runs supplied 2.5.2 through PYTHONPATH, stated in each transcript) | BSD-3-Clause |
| scipy 1.18.0 | two instruments (filters, statistics) | BSD-3-Clause |
| matplotlib 3.11.1 | figures of some instruments; required by the footage reading card (`footage_card.py`) | Matplotlib licence (PSF-based) |
| opencv-python-headless 4.12.0.88 | frame reading and image maths | Apache-2.0 (the wheel bundles FFmpeg libraries under LGPL-2.1+) |
| pillow 12.3.0 | image composition | MIT-CMU (HPND) |
| playwright 1.62.0 | drives Chromium for frame capture and README images | Apache-2.0 |
| Chromium (installed by `playwright install chromium`) | page renderer | BSD-3-Clause and bundled components |
| OpenTimelineIO 0.18.1 | edit route (EDL / OTIO) | Apache-2.0 |
| ffmpeg (on PATH) | encoding, probing, GIF cutting | LGPL-2.1+ or GPL-2+ depending on the build you install |
| pytest 9.1.1 | not required by the controls | MIT |

Optional tools the edit route and the footage reading card call when they are present; none is included and the
controls print a skip line when one is absent:

| tool | role | licence / terms |
|---|---|---|
| ComfyUI (local server at `127.0.0.1:8188`) | generated images for the edit route; the edit selftest only probes it | GPL-3.0 (as served by the project's repository on 2026-12-10); you run it yourself |
| local-transcript-maker (checkout named by `LTM_REPO`) | transcripts for the footage reading card | the author's own public tool; its licence is in its own repository |
| Windows OCR (`Windows.Media.Ocr`, read through `reference-impl/tools/winocr.ps1`) and a Windows SAPI voice | on-screen text of footage samples; synthetic speech for the controls | parts of the operating system, not redistributed here; language packs are installed by you |

Versions are those present on the machine that produced the recorded run; other versions were not tested.

## Quoted or paraphrased origin material

The documents under `reference-impl/docs/` and `reference-impl/skills/` are the author's own working documents.
They cite measurements taken on third-party films as numbers and short descriptions (a shot count, a duration,
a ratio); no frames, audio or text of those films are included, and the films themselves are not shipped.
