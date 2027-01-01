# Rhythm, transitions, camera

Evidence: lab cards T01, T04, T08 (rhythm), T10 + T04 (transitions), T09 (camera) under
`<lab>\techniques\`. Tiers: `evidence-and-instruments.md` §Tiers.

## §1 Rhythm source — pick ONE primary

| Source | Rule | Tier |
|---|---|---|
| Music | Section CHANGES on bar lines (C08 bar-level R 0.918, n=14); motion inside a section need not be on the beat (C08 R 0.34) | measured (T04) |
| Narration / lyrics | The most violent frame of a section's transition within ±0.15 s of the new section's first line start (sources: 0.00-0.14 s after the start; C11 C13 C14 p < 0.0005, C20 p 0.012) | unvalidated (T08) |
| Both present | Change on lines; do not also hard-lock bars (C14) | measured |

Beat alignment for motion and cuts (T01):
- Measure the music's real BPM (`tools/beatgrid.py`); a declared BPM can be wrong (C06).
- Put the PEAK velocity of a motion that is to lock on the beat; start it ~30-40 ms early (~2 frames
  at 60 fps). This says HOW a locked motion lands, never that every motion locks: which ones lock is
  the strong-beats bullet below (r38: beat times without that scope made every object bob). Verified (r2, 3 runs each): peak -14..+4 ms with the rule vs +37..+60 ms without;
  it moves the mean onto the beat, it does not make every hit tighter.
- Hard cuts exactly on the beat (C06 spread ±12 ms); section lengths in powers of two beats
  (2-2-4-2-2-8-4-4-4).
- Lock only strong beats (bar or phrase starts); the cap N on hard locks is UNSET (the
  round that would set it was closed unrun, user 2026-09-30). A tool's default count (the edit
  route's `beatcut` every 2 beats) is an unmeasured starting value, cited as such. Readability beats a lock.
- Annotate every locked event in the generated HTML: `// beat-locked: <t>s`, and a header
  `// beat-grid: <BPM> BPM, <beats_per_bar>/4, offset <s> s`, so measurement can compare
  claimed and measured locks.
- Music-only films. With a voice, the time anchor is the line, not the beat.

## §2 Transition kinds

| Kind | Numbers (30 fps frame counts from sources) | Fits |
|---|---|---|
| Dim to ground (C07) | whole frame 0.20 s down, ~0.17 s empty, headline per character ~0.3 s, UI fades in; anchor never moves; <= 0.7 s total | fixed-skeleton product tour; tone fit not judged (not the same device as the dark dim OVERLAY in `whole-film-rules.md` §2); for a calm film the fade is the safe default |
| Blur swap (C08) | old blur + fade + slide 0.10 s, new blur-to-sharp 0.07 s, cards rise ~0.2 s; ~0.35 s | fastest; product tour |
| Black wipe card (C09) | wipe in 0.37 s, words masked up ~0.3 s, hold ~2 s, wipe out | chapter cards |
| Shape to shape (T10) | below | profile reel, UI morph, illustrated story |
| Fade | — | disturbs least (user, r12) |
| Impact frames (lab probe 2026-11-01) | a few abstract stills replacing the frames just before the impact; 3 stills x 2 frames (0.2 s) read as too long, not a burst (user) | ONLY a physically intuitive impact shown in the picture (strike, heavy blow, slash, shatter), synced to it: punch lands → black-white flash → target breaks. Music PV, film, animation PV. Not a transition and not a beat device: a UI hype ad was unsuitable (once barely registers, every accent is excessive). Keep apart: hit effect (drawn impact graphic) / black-white flash (whole-frame technique) / hit-stop (time freeze, objects react); colour is not the point. Ordinary films use visual-effect cards instead (user 2026-11-01) |

Two devices taken in by the user on 2026-12-31 (「都收」), claim tier, never tried on a film of ours; source and limits:
`<lab>\docs\research\借鏡筆記_motion-design-skills_20261231.md`.
- **Sound bridge (J-cut, L-cut)**: at a section change the sound arrives before the picture, or stays on over the next
  picture. No frame count has evidence: the first film that uses it shows the user two lengths. In a narrated film the
  new section's picture still lands on its first line (§1).
- **Speed ramp**: slow into the one moment that must be read, slowest frame on it, spring back to full speed. Once per
  film, on its most important moment. A code-rendered frame needs no interpolation: bend the time curve.

One transition kind for a whole product tour (an ad may use more, whole-film §3 still applies); 3-4 kinds for a data showreel. The dim
transition in an imitation stretched its empty frame to 0.4-0.5 s and left an empty product
window: cap empty time at 0.2 s and fade the window out fully (r3).

## §3 Shape to shape (T10) — measured, unvalidated by imitation

The dominant shape before the transition BECOMES the dominant shape after it, on the same
spot, so the eye never leaves that point.

```
anchor        : centroid drift <= 0.02 of the frame diagonal for a UI shape (C05),
                <= 0.065 for an illustrated subject (C03)
size / outline: free to change a lot (C05 area ratio 0.18-0.67) as long as it is the same spot
continuity    : the shape is on screen and changing in EVERY frame of the morph; no frame missing it,
                no frame where its contrast to the ground collapses (< 0.4 of the ends), no single
                frame carrying > 0.83 of the total change
morph length  : UI shapes 0.15-0.25 s; illustrated subjects 0.33-0.67 s
ground        : constant through the morph; a one-frame ground swap reads as a cut
pairing       : pick shapes that already share a centre and rough extent (band->band, disc->disc)
```

Ways to build it (names only, not measured in the lab; check the library's current docs):
SVG path interpolation (equal point counts), FLIP layout animation, shared-element
transitions (`view-transition-name`, `layoutId`). In a frame-rendered film, compute every
style from `t` (closed-form springs, `motion-design/local/element-motion-params.md`); do not
rely on the browser's live tweening.

Dim-to-ground + fixed skeleton (C07) and shape-to-shape are two different roads, not two
spellings of one device.

## §4 Camera moves (T09) — measured on 2 cross-checked films, unvalidated

A camera move = one transform on a container holding two or more unrelated elements, so
the whole picture pushes, pulls, pans or rotates. An element growing, shrinking or sliding
in is NOT a camera move. A page scroll or shrink-to-card driven by the on-screen operation
is a TRANSITION, not a camera move (user 2026-09-30).

Decide the goal first: guide the eye to a subject; change section; show the product
screen; opening lead-in; ambience (slow drift, no information). Parameters differ by goal:

- Punctuation: 1.1-1.7 s, x1.7-x1.8 push (or x0.55 pull), ease-out (C09).
- Breathing: 3.5-4.5 s, x1.3 push or x0.75-x0.8 pull, near-linear; a slow pull is common
  at the end (C14). NEVER on a layer holding live text (DOM/SVG glyphs): under the lab's
  seek-and-capture every frame re-rasterises the glyphs at a new scale and they jump (r33 B2
  push: glyph centroid off its smooth path by 0.54 px median, 0 with the push removed;
  `will-change` changes nothing; lab `experiments/probe-text-shimmer-2026-10-24`). The user saw
  it as 「字體都一直在抖同時也在緩慢zoom in」 (r33) and 「抽動」 (r32). Breathe text-free layers
  only; a hold keeps its text still (user 2026-10-20). filmkit `pagescan.py` QF-1c lists it.
- Measurable floor: zoom >= 0.03/s (ln scale per second), pan >= 0.02 frame widths/s,
  rotation >= 2 deg/s. A 1%/s drift reads as still: call it "breathing", never "a camera move".
- Build: one `.stage` wrapping everything, `transform: translate() scale() rotate()`,
  `transform-origin` on the target; `ln s(t) = ln(S) * ease(u)` per frame from `t`, never a
  CSS transition. three.js: `zoom`/`fov` = uniform scale (no parallax); a dolly gives
  parallax. A dolly zoom (dolly in while the focal length shrinks so the subject keeps
  its size) reads in camflow as a clean pull-out (synthetic probe x0.563, explained 0.987,
  lab `experiments/probe-dolly-zoom-2026-11-29`): confirm it with a separate subject-size
  check, never from camflow alone. Raster text blurs when pushed: draw at the largest
  scale or keep vectors.
- Move kinds (lab `docs/production-order.md` D0, user 2026-12-12, from case C80): name the
  move with one `camera.kind` from push-in, pull-out, truck, pedestal, pan, tilt, roll, orbit,
  follow, dolly-zoom, rack-focus, handheld, locked, and give it ONE checkable constraint
  (`camera.constraint`: "foreground moves faster than background", "subject stays centred",
  "subject size unchanged"). truck/pedestal show parallax, pan/tilt do not; a flat 2D stage's
  horizontal slide is `pan`. camflow cannot tell these pairs apart: read the code or the
  foreground/background speed. The same "kind + start->end + pace + constraint" sentence is
  the prompt shape for generated video (`edit.py gen`). handheld and dolly-zoom are stylistic
  devices: all the way or not at all; never handheld on a layer with live text.
- Place = shot (lab PO D1 note, user 2026-12-12, case C78, n=1 measured, no imitation yet):
  on one persistent stage (map, big picture) the camera moves only when the narration's
  place changes, starting near that clause's onset (C78: -0.15..+0.6 s, 9 of 9 moves); a new
  fact at the same place is stacked as a prop, no move. Travel distance follows semantic
  distance ("half a world away" -> both places in frame). Two phases: fast travel 0.9-1.6 s
  (x0.33-x1.39 with pan), props land after arrival, optional slow push ~0.04-0.05/s. Captions
  stay off the moving layer (`single-layer`).
- Verify with `tools/camflow.py`: the move appears in `moves`, `scale_x` in range,
  `explained` >= 0.5; look at frames for any run flagged `at_boundary`.
