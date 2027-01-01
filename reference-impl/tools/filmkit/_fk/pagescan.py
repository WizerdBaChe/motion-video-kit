"""Page scan: per-frame DOM + pixel reads of a time-driven page for build errors (convergence design §2).

Rows (all look/info; nothing blocks, INV-6):
  QF-1c slow_scale_on_text  a text element's effective scale drifts slowly (the T09 "breathing" push); DOM only
  QF-1  text_shimmer        inside a QF-1c segment, the glyphs' ink centroid departs from a smooth trend
  QF-2  one_frame_pop       a text element goes from absent/transparent to opaque between two frames
  QF-3  font_node           the platform font rendering most glyphs is not the element's first family
  QF-6  pulse               an element's scale, opacity or box-centre position (x or y: a translate bob or shake)
                            alternates >= 3 cycles within 4 s; or a slow idle float of position (float-y/-x)
  QF-7  state_text          declared state facts missing from the DOM text of their clip window (M2)
  QF-8  required_asset      a required asset shown too briefly, cropped, or stretched (M2)
  QF-9  text_readability    text resting partly outside the frame, partly clipped by an ancestor, or over another
                            text for >= 0.4 s (idea: an external kit's layout probe, borrow note 2026-11-29 E1)
  QF-10 counter_hold_zero   a number held at zero >= 0.3 s on a track that later counts to a non-zero number

Analysis functions are pure (lists of numbers in, findings out) so the selftest can drive them with
synthetic series; `read_page` is the only part that needs a browser.
"""
from __future__ import annotations

import math
from fractions import Fraction
from pathlib import Path

# ------------------------------------------------------------------ provisional thresholds (design §2)
SHIMMER_MIN_FRAMES = 12
SHIMMER_PX = 0.25            # median centroid residual (px) that lists a run
SLOW_SCALE_MAX = 0.15        # /s: below this an ongoing scale change is a drift, not a move
SLOW_SCALE_MIN = 0.002       # /s: below this it is numerical noise
SLOW_SCALE_MIN_S = 1.0
POP_LOW, POP_HIGH = 0.1, 0.9
PULSE_SCALE_AMP = 0.01
PULSE_OPACITY_AMP = 0.1
PULSE_SHIFT_PX = 2.0         # px swing of an element's box centre (translate bob / shake); provisional, r38 2026-11-29
PULSE_CYCLES, PULSE_WINDOW_S = 3, 4.0
# idle float (user 2026-12-07, "老毛病，怎麼物件又在上下飄動"): a slow sine bob (6 px, 4.8 s period) is under
# 3 cycles in 4 s, so the pulse rule above never sees it. One turnaround (3 alternating turning points, the
# series' ends included when the leg to them is a full swing) inside
# FLOAT_WINDOW_S, every half-period >= FLOAT_MIN_HALF_S (a spring settle is faster), consecutive swings within
# FLOAT_SWING_RATIO of each other (a spring decays), and the element moving on most frames of the cycle
# (an enter-hold-exit slide rests; a float never does). Provisional, one real positive (probe-object-occlusion v1).
FLOAT_WINDOW_S = 10.0
FLOAT_MIN_HALF_S = 0.5
FLOAT_SWING_RATIO = 0.5
FLOAT_STILL_PX = 0.05         # px/frame: slower than this counts as resting
FLOAT_MAX_REST = 0.3          # share of the cycle's frames at rest above which it is a hold, not a float
OPAQUE = 0.95

READ_JS = r"""() => {
  window.__qfn = window.__qfn || 0;
  const vw = innerWidth, vh = innerHeight, out = {text: [], xf: [], asset: [], canvas: 0, tr: []};
  const rg = document.createRange();
  function textBox(el) { let l = Infinity, t = Infinity, r = -Infinity, b = -Infinity;
    for (const c of el.childNodes) { if (c.nodeType !== 3 || !c.nodeValue.trim()) continue;
      rg.selectNodeContents(c);
      for (const q of rg.getClientRects()) { if (q.width < 0.5 || q.height < 0.5) continue;
        l = Math.min(l, q.left); t = Math.min(t, q.top); r = Math.max(r, q.right); b = Math.max(b, q.bottom); } }
    return l < r && t < b ? [l, t, r, b] : null; }
  function boxShare(el, l, t, r, b, ancestors) { let x0 = l, y0 = t, x1 = r, y1 = b;
    if (!ancestors) { x0 = Math.max(0, x0); y0 = Math.max(0, y0); x1 = Math.min(vw, x1); y1 = Math.min(vh, y1); }
    else for (let a = el.parentElement; a && a.nodeType === 1; a = a.parentElement) {
      const cs = getComputedStyle(a); if (cs.overflow === 'visible' && cs.clipPath === 'none') continue;
      const q = a.getBoundingClientRect(); x0 = Math.max(x0, q.left); y0 = Math.max(y0, q.top);
      x1 = Math.min(x1, q.right); y1 = Math.min(y1, q.bottom); }
    const full = (r - l) * (b - t);
    return full > 0 ? Math.max(0, x1 - x0) * Math.max(0, y1 - y0) / full : 0; }
  const skip = new Set(['SCRIPT','STYLE','NOSCRIPT','TEMPLATE','TITLE','HEAD']);
  function eff(el) { let o = 1; for (let a = el; a && a.nodeType === 1; a = a.parentElement) {
      const cs = getComputedStyle(a); if (cs.display === 'none' || cs.visibility === 'hidden') return 0;
      o *= parseFloat(cs.opacity); if (o < 0.005) return 0; } return o; }
  function clipFrac(el, r) { let x0 = Math.max(0, r.left), y0 = Math.max(0, r.top),
      x1 = Math.min(vw, r.right), y1 = Math.min(vh, r.bottom);
    for (let a = el.parentElement; a && a.nodeType === 1; a = a.parentElement) {
      const cs = getComputedStyle(a); if (cs.overflow === 'visible' && cs.clipPath === 'none') continue;
      const q = a.getBoundingClientRect(); x0 = Math.max(x0, q.left); y0 = Math.max(y0, q.top);
      x1 = Math.min(x1, q.right); y1 = Math.min(y1, q.bottom); }
    const a = Math.max(0, x1 - x0) * Math.max(0, y1 - y0), full = r.width * r.height;
    return full > 0 ? a / full : 0; }
  function covered(el, l, t, r, b) {   // QF-9: an opaque non-text box above the centre of the visible text
    const x0 = Math.max(0, l), y0 = Math.max(0, t), x1 = Math.min(vw, r), y1 = Math.min(vh, b);
    if (x1 <= x0 || y1 <= y0) return 0;
    for (const s of document.elementsFromPoint((x0 + x1) / 2, (y0 + y1) / 2)) {
      if (s === el || s.contains(el) || el.contains(s)) return 0;
      let txt = false; for (const c of s.childNodes) if (c.nodeType === 3 && c.nodeValue.trim()) { txt = true; break; }
      if (txt) continue;
      const cs = getComputedStyle(s), m = cs.backgroundColor.match(/[\d.]+/g);
      const solid = ['IMG','CANVAS','VIDEO'].includes(s.tagName) || cs.backgroundImage !== 'none'
        || (m && (m.length < 4 ? 1 : parseFloat(m[3])) >= 0.5);
      if (solid && eff(s) >= 0.5) return 1; }
    return 0; }
  function stamp(el) { if (!el.dataset.qf) el.dataset.qf = 'q' + (window.__qfn++); return el.dataset.qf; }
  const all = document.body ? document.body.querySelectorAll('*') : [];
  for (const el of all) {
    if (skip.has(el.tagName)) continue;
    const isHtml = el instanceof HTMLElement;
    let own = '';
    for (const c of el.childNodes) if (c.nodeType === 3) own += c.nodeValue;
    own = own.replace(/\s+/g, ' ').trim();
    const cs = getComputedStyle(el);
    const hasXf = cs.transform !== 'none';
    const asset = el.dataset ? el.dataset.asset : undefined;
    if (el.tagName === 'CANVAS') { const r = el.getBoundingClientRect(); if (eff(el) > 0)
      out.canvas += Math.max(0, Math.min(vw, r.right) - Math.max(0, r.left)) * Math.max(0, Math.min(vh, r.bottom) - Math.max(0, r.top)); }
    if (!own && !hasXf && !asset) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    const o = eff(el); if (o <= 0) continue;
    const ow = isHtml ? el.offsetWidth : 0;
    const sc = ow > 0 ? r.width / ow : null;
    const id = stamp(el);
    if (own) out.text.push([id, own.slice(0, 60), r.left, r.top, r.width, r.height, o, sc, cs.fontFamily]);
    if (own) { const tb = textBox(el); if (tb) { const anc = [];
      for (let a = el.parentElement; a && a.nodeType === 1; a = a.parentElement) if (a.dataset && a.dataset.qf) anc.push(a.dataset.qf);
      out.tr.push([id, tb[0], tb[1], tb[2], tb[3], boxShare(el, tb[0], tb[1], tb[2], tb[3], false),
                   boxShare(el, tb[0], tb[1], tb[2], tb[3], true), o, anc,
                   o >= 0.15 ? covered(el, tb[0], tb[1], tb[2], tb[3]) : 0]); } }
    if (hasXf && !own) out.xf.push([id, r.left, r.top, r.width, r.height, o, sc]);
    if (asset) { const nw = el.naturalWidth || el.videoWidth || 0, nh = el.naturalHeight || el.videoHeight || 0;
      out.asset.push([id, asset, r.width, r.height, o, clipFrac(el, r), nw, nh]); }
  }
  out.canvas = out.canvas / (vw * vh);
  return out;
}"""


# ------------------------------------------------------------------ pure analysis
def quad_resid(ys: list[float]) -> list[float]:
    """Absolute residuals of ys against its least-squares quadratic in the index (n >= 3)."""
    n = len(ys)
    xs = list(range(n))
    # normal equations for a + b x + c x^2
    s = [sum(x ** k for x in xs) for k in range(5)]
    t = [sum((x ** k) * y for x, y in zip(xs, ys)) for k in range(3)]
    m = [[s[0], s[1], s[2]], [s[1], s[2], s[3]], [s[2], s[3], s[4]]]
    coef = _solve3(m, t)
    if coef is None:
        mu = sum(ys) / n
        return [abs(y - mu) for y in ys]
    a, b, c = coef
    return [abs(y - (a + b * x + c * x * x)) for x, y in zip(xs, ys)]


def _solve3(m, v):
    m = [row[:] + [v[i]] for i, row in enumerate(m)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(3):
            if r != col:
                f = m[r][col] / m[col][col]
                m[r] = [a - f * b for a, b in zip(m[r], m[col])]
    return [m[i][3] / m[i][i] for i in range(3)]


def median(xs):
    s = sorted(xs)
    n = len(s)
    return (s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2) if n else float("nan")


def p90(xs):
    s = sorted(xs)
    return s[min(len(s) - 1, int(math.ceil(0.9 * len(s))) - 1)] if s else float("nan")


def runs_of(samples: list[tuple], ok) -> list[list[tuple]]:
    """Split a per-frame sample list [(k, ...), ...] into runs of consecutive k where ok(sample) holds."""
    out, cur = [], []
    for s in samples:
        if ok(s) and cur and s[0] == cur[-1][0] + 1:
            cur.append(s)
        else:
            if len(cur) >= 2:
                out.append(cur)
            cur = [s] if ok(s) else []
    if len(cur) >= 2:
        out.append(cur)
    return out


def drift_segments(samples: list[tuple], fps: int) -> list[list[tuple]]:
    """Segments of ONE text element in which its effective scale changes at a slow, sustained rate:
    the 5-frame mean of the per-frame relative rate stays in [SLOW_SCALE_MIN, SLOW_SCALE_MAX) /s for at
    least SLOW_SCALE_MIN_S, with unchanged text and opacity >= OPAQUE. Pure DOM facts."""
    def ok(s):
        return s[6] >= OPAQUE and s[7] is not None and s[4] >= 6 and s[5] >= 6

    out = []
    for run in runs_of(samples, ok):
        rates = [None] + [(b[7] - a[7]) / a[7] * fps if a[7] else None for a, b in zip(run, run[1:])]
        sm = []
        for i in range(len(run)):
            win = [r for r in rates[max(1, i - 2):i + 3] if r is not None]
            sm.append(sum(win) / len(win) if win else None)
        cur = []
        for s, r, prev in zip(run, sm, [None] + run[:-1]):
            good = r is not None and SLOW_SCALE_MIN <= abs(r) < SLOW_SCALE_MAX
            same = prev is None or not cur or s[1] == cur[-1][1]
            if good and same:
                cur.append(s)
            else:
                if len(cur) / fps >= SLOW_SCALE_MIN_S:
                    out.append(cur)
                cur = [s] if good else []
        if len(cur) / fps >= SLOW_SCALE_MIN_S:
            out.append(cur)
    return out


def drift_findings(samples: list[tuple], fps: int) -> list[dict]:
    """QF-1c per drift segment, with the QF-1 pixel residual measured inside it."""
    found = []
    for seg in drift_segments(samples, fps):
        rate = (seg[-1][7] - seg[0][7]) / seg[0][7] / ((len(seg) - 1) / fps)
        px = [s for s in seg if s[8] is not None]
        c_med = d_med = None
        if len(px) >= SHIMMER_MIN_FRAMES:
            rx = quad_resid([s[8] / s[4] for s in px])
            ry = quad_resid([s[9] / s[5] for s in px])
            c_med = round(median([math.hypot(a * s[4], b * s[5]) for a, b, s in zip(rx, ry, px)]), 4)
            dens = [s[10] / (s[4] * s[5]) for s in px]
            mu = sum(dens) / len(dens)
            d_med = round(median([v / mu for v in quad_resid(dens)]), 5) if mu > 0 else None
        found.append({"t0": round(seg[0][0] / fps, 3), "t1": round(seg[-1][0] / fps, 3), "frames": len(seg),
                      "text": seg[0][1], "scale_rate_per_s": round(rate, 5),
                      "centroid_resid_px_median": c_med, "density_resid_rel_median": d_med,
                      "shimmer_listed": c_med is not None and c_med >= SHIMMER_PX})
    return found


def in_windows(t: float, wins: list[dict], pad: float = 0.0) -> dict | None:
    for w in wins:
        if w["t0"] - pad <= t <= w["t1"] + pad:
            return w
    return None


def pops(series: dict[str, dict[int, tuple]], frames: list[int], fps: int, cuts: list[dict]) -> list[dict]:
    """series: id -> {k: (text, opacity)}; frames: sampled frame numbers in order (stride 1 needed).
    One finding per frame at which >= 1 text element jumps from < POP_LOW to >= POP_HIGH."""
    by_k: dict[int, list[str]] = {}
    for el, pts in series.items():
        for a, b in zip(frames, frames[1:]):
            if b != a + 1 or b not in pts:
                continue
            prev = pts.get(a, (None, 0.0))[1]
            if prev < POP_LOW and pts[b][1] >= POP_HIGH:
                by_k.setdefault(b, []).append(pts[b][0])
    out = []
    for k in sorted(by_k):
        t = k / fps
        w = in_windows(t, cuts, pad=1.0 / fps)
        out.append({"t": round(t, 4), "frame": k, "elements": len(by_k[k]), "texts": by_k[k][:6],
                    "declared": None if w is None else w.get("why"), "listed": w is None})
    return out


def extrema_cycles(vals: list[float], amp: float, rel: bool) -> list[int]:
    """Indices of alternating extrema whose swing from the previous extremum is at least amp
    (relative to the value when rel). A pulse of one cycle has two such swings."""
    def swing(a, b):
        return (b - a) / abs(a) if rel and a else b - a

    idx: list[int] = []
    if not vals:
        return idx
    direction = 1                          # tracking a maximum first; a fall from the start marks index 0
    ci, cv = 0, vals[0]
    for i, v in enumerate(vals[1:], 1):
        if direction > 0:
            if v >= cv:
                ci, cv = i, v
            elif -swing(cv, v) >= amp:
                idx.append(ci)
                direction, ci, cv = -1, i, v
        else:
            if v <= cv:
                ci, cv = i, v
            elif swing(cv, v) >= amp:
                idx.append(ci)
                direction, ci, cv = 1, i, v
    return idx


def pulses(series: dict[str, dict[int, tuple]], fps: int, declared: list[dict]) -> list[dict]:
    """series: id -> {k: (label, scale or None, opacity[, centre y, centre x])}. One finding per element and
    channel whose scale, opacity or box-centre position alternates >= PULSE_CYCLES cycles inside any
    PULSE_WINDOW_S window. The position channels (supply proposal D, r38: beat-locked translate bob, which the
    scale/opacity channels never saw) swing by >= PULSE_SHIFT_PX px; a 3-tuple series has no position."""
    out = []
    for el, pts in series.items():
        ks = sorted(pts)
        if len(ks) < 6:
            continue
        chans = [("scale", 1, PULSE_SCALE_AMP, True), ("opacity", 2, PULSE_OPACITY_AMP, False)]
        if all(len(pts[k]) >= 5 for k in ks):
            chans += [("shift-y", 3, PULSE_SHIFT_PX, False), ("shift-x", 4, PULSE_SHIFT_PX, False)]
        for what, pos, amp, rel in chans:
            vals = [pts[k][pos] for k in ks]
            if any(v is None for v in vals):
                continue
            ex = [ks[i] for i in extrema_cycles(vals, amp, rel)]
            need = 2 * PULSE_CYCLES
            best = None
            for i in range(len(ex) - need + 1):
                if (ex[i + need - 1] - ex[i]) / fps <= PULSE_WINDOW_S:
                    best = (ex[i], ex[i + need - 1])
                    break
            if best:
                t0, t1 = best[0] / fps, best[1] / fps
                w = in_windows((t0 + t1) / 2, declared)
                period = (best[1] - best[0]) / fps / PULSE_CYCLES
                out.append({"element": pts[ks[0]][0], "what": what, "t0": round(t0, 3), "t1": round(t1, 3),
                            "period_s": round(period, 3), "declared": None if w is None else w.get("why"),
                            "listed": w is None})
            elif what.startswith("shift-"):
                f = idle_float(ks, vals, fps)
                if f:
                    w = in_windows((f[0] + f[1]) / 2, declared)
                    out.append({"element": pts[ks[0]][0], "what": "float-" + what[-1], "t0": round(f[0], 3),
                                "t1": round(f[1], 3), "period_s": round(f[2], 3),
                                "declared": None if w is None else w.get("why"), "listed": w is None})
    return out


def idle_float(ks: list[int], vals: list[float], fps: int) -> tuple[float, float, float] | None:
    """(t0, t1, period_s) of the first full slow cycle of a position channel that reads as an idle float, else
    None. Rules in the FLOAT_* comment: one cycle within FLOAT_WINDOW_S, slow half-periods, non-decaying swings,
    moving on most frames."""
    ix = extrema_cycles(vals, PULSE_SHIFT_PX, False)
    # the series' own ends count as turning points when the leg to them is a full swing: in a film each element
    # is often on screen for only half a float cycle (probe-object-occlusion v1: one turnaround per hero)
    if ix and ix[0] != 0 and abs(vals[ix[0]] - vals[0]) >= PULSE_SHIFT_PX:
        ix = [0] + ix
    if ix and ix[-1] != len(vals) - 1 and abs(vals[-1] - vals[ix[-1]]) >= PULSE_SHIFT_PX:
        ix = ix + [len(vals) - 1]
    for i in range(len(ix) - 2):
        a, b, c = ix[i], ix[i + 1], ix[i + 2]
        if (ks[c] - ks[a]) / fps > FLOAT_WINDOW_S:
            continue
        if min(ks[b] - ks[a], ks[c] - ks[b]) / fps < FLOAT_MIN_HALF_S:
            continue
        s1, s2 = abs(vals[b] - vals[a]), abs(vals[c] - vals[b])
        if min(s1, s2) < FLOAT_SWING_RATIO * max(s1, s2):
            continue
        steps = [abs(vals[j + 1] - vals[j]) / max(1, ks[j + 1] - ks[j]) for j in range(a, c)]
        if not steps or sum(v < FLOAT_STILL_PX for v in steps) / len(steps) > FLOAT_MAX_REST:
            continue
        return ks[a] / fps, ks[c] / fps, (ks[c] - ks[a]) / fps
    return None


def font_majority(fonts: list[dict]) -> dict | None:
    """CDP getPlatformFontsForNode list -> the entry rendering most glyphs."""
    return max(fonts, key=lambda f: f.get("glyphCount", 0)) if fonts else None


GENERIC = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-sans-serif", "ui-serif",
           "ui-monospace", "math", "emoji", "fangsong"}


def font_verdict(first: str | None, face_families: set[str], major: dict | None) -> str:
    """present / substituted / undetermined for one node."""
    if not first or major is None or first.lower() in GENERIC:
        return "undetermined"
    if first in face_families:
        return "present" if major.get("isCustomFont") else "substituted"
    return "present" if major.get("familyName", "").lower() == first.lower() else "substituted"


# ------------------------------------------------------------------ browser part
def png_gray(data: bytes) -> list[list[float]]:
    """Decode an 8-bit, non-interlaced PNG (grey, grey+alpha, RGB, RGBA) to rows of luma (BT.601).
    Standard library only: the kit imports nothing but the standard library and Playwright (FK-INV-7)."""
    import struct
    import zlib
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, w, h, bpp = 8, [], None, 0, 0
    while pos < len(data):
        n, t = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if t == b"IHDR":
            w, h, depth, ctype, _c, _f, inter = struct.unpack(">IIBBBBB", body)
            if depth != 8 or inter != 0 or ctype not in (0, 2, 4, 6):
                raise ValueError(f"unsupported PNG depth {depth} type {ctype} interlace {inter}")
            bpp = {0: 1, 2: 3, 4: 2, 6: 4}[ctype]
        elif t == b"IDAT":
            idat.append(body)
        elif t == b"IEND":
            break
        pos += 12 + n
    if w is None:
        raise ValueError("PNG without IHDR")
    raw = zlib.decompress(b"".join(idat))
    stride = w * bpp
    prev = bytearray(stride)
    rows = []
    for r in range(h):
        f = raw[r * (stride + 1)]
        cur = bytearray(raw[r * (stride + 1) + 1:(r + 1) * (stride + 1)])
        if f == 1:
            for i in range(bpp, stride):
                cur[i] = (cur[i] + cur[i - bpp]) & 255
        elif f == 2:
            for i in range(stride):
                cur[i] = (cur[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                cur[i] = (cur[i] + ((cur[i - bpp] if i >= bpp else 0) + prev[i]) // 2) & 255
        elif f == 4:
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b, c = prev[i], (prev[i - bpp] if i >= bpp else 0)
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                cur[i] = (cur[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        if bpp >= 3:
            rows.append([0.299 * cur[i] + 0.587 * cur[i + 1] + 0.114 * cur[i + 2] for i in range(0, stride, bpp)])
        else:
            rows.append([float(cur[i]) for i in range(0, stride, bpp)])
        prev = cur
    return rows


def clip_box(x, y, w, h, vw: int, vh: int):
    """The integer box read around a text rect (1 px margin), or None when it leaves the viewport."""
    x0, y0 = int(math.floor(x)) - 1, int(math.floor(y)) - 1
    x1, y1 = int(math.ceil(x + w)) + 1, int(math.ceil(y + h)) + 1
    if x0 < 0 or y0 < 0 or x1 > vw or y1 > vh or x1 - x0 < 4 or y1 - y0 < 4:
        return None
    return x0, y0, x1, y1


def ink_centroid(rows: list[list[float]], x0: int, y0: int, x, y):
    """rows: luma of the box whose top-left is (x0, y0). Ink = |pixel - border median| of at least 24 levels.
    Returns (cx, cy, mass) relative to the rect origin (x, y), or (None, None, 0)."""
    border = rows[0] + rows[-1] + [r[0] for r in rows] + [r[-1] for r in rows]
    bg = median(border)
    m = sx = sy = 0.0
    for j, r in enumerate(rows):
        for i, v in enumerate(r):
            d = abs(v - bg)
            if d >= 24:
                m += d
                sx += d * i
                sy += d * j
    if m <= 0:
        return None, None, 0.0
    return sx / m + x0 - x, sy / m + y0 - y, m


def _read_dom(b, fps: int, ks: list[int], k0: int, font_stride: int, frames: list, fonts: list) -> None:
    """Pass 1 over the frames ks: the DOM of each and, every font_stride frames from k0, the fonts per node."""
    from .capture import first_family
    pg = b.page
    face_families = set(pg.evaluate(
        "() => [...document.fonts].map(f => f.family.replace(/^[\"']|[\"']$/g, ''))"))
    cdp = pg.context.new_cdp_session(pg)
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    for k in ks:
        b.seek(Fraction(k, fps))
        dom = pg.evaluate(READ_JS)
        texts = [el + [None, None, 0.0] for el in dom["text"]]
        frames.append({"k": k, "text": texts, "xf": dom["xf"], "asset": dom["asset"], "canvas": dom["canvas"],
                       "tr": dom["tr"]})
        if (k - k0) % font_stride == 0:
            root = cdp.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
            for el in dom["text"][:300]:
                q = cdp.send("DOM.querySelector", {"nodeId": root, "selector": f'[data-qf="{el[0]}"]'})
                nid = q.get("nodeId")
                if not nid:
                    continue
                fl = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": nid}).get("fonts", [])
                first = first_family(el[8])
                fonts.append({"k": k, "id": el[0], "text": el[1], "first": first,
                              "major": font_majority(fl), "verdict": font_verdict(first, face_families, font_majority(fl))})
    cdp.detach()


def _read_part(part: tuple) -> tuple[list, list]:
    """One piece of pass 1 in its own process and its own browser."""
    from .capture import PlaywrightBackend
    page, size, fps, ks, k0, font_stride, timeout_s, gpu, piece = part
    b = PlaywrightBackend("pagescan")
    b.gpu = gpu
    frames: list = []
    fonts: list = []
    b.open(Path(page), *size)
    try:
        b.load(timeout_s)
        b.page.evaluate("""(piece) => { let n = 0; for (const el of document.body.querySelectorAll('*')) el.dataset.qf = 'q' + n++;
            window.__qfn = piece * 1000000; }""", piece)
        _read_dom(b, fps, ks, k0, font_stride, frames, fonts)
    finally:
        b.close()
    return frames, fonts


def read_page(page: Path, duration: float, size: tuple[int, int], fps: int, stride: int, font_stride: int,
              t0: float = 0.0, t1: float | None = None, timeout_s: float = 30.0, gpu: bool = False,
              info: dict | None = None, jobs: int = 1, keep: dict | None = None,
              changed: list[int] | None = None):
    """Pass 1 seeks every stride-th frame in [t0, t1] and reads the DOM and, every font_stride frames, the
    per-node fonts. Pass 2 re-seeks only the frames inside a QF-1c drift segment and reads the ink centroid
    of those text rects from a clipped screenshot (a page is a pure function of time, so the rect read in
    pass 1 is the rect painted in pass 2). Raises the kit's typed errors on load failure. jobs > 1: pass 1 is split
    over that many processes; each stamps the page's elements in document order first, so an id means the same
    element in all of them, and elements the page makes later get ids of their own (track_ids joins those by text). keep = the raw read of the
    render before this one: only the frames in `changed` are read again and the rest come from it, when it was read in
    stamped pieces of a page with the same elements; otherwise everything is read."""
    import copy
    from .capture import PlaywrightBackend
    w, h = size
    b = PlaywrightBackend("pagescan")
    b.gpu = gpu   # same adapter as the render it follows: software GL is 4-9x slower on WebGL pages (r41)
    frames, fonts = [], []
    b.open(page, w, h)
    if info is not None:
        info["gpu_requested"] = gpu
        info["webgl_renderer"] = getattr(b, "webgl_renderer", None)
    try:
        b.load(timeout_s)
        pg = b.page
        if pg is None:
            raise RuntimeError("pagescan: the backend opened no page")
        k0 = round(t0 * fps)
        k1 = round((duration if t1 is None else t1) * fps) - (1 if t1 is None else 0)
        ks = list(range(k0, k1 + 1, stride))
        dom = pg.evaluate("() => [...document.body.querySelectorAll('*')].map(e => e.tagName + '#' + e.id).join()")
        if info is not None:
            info["stamped_dom"] = dom if jobs > 1 else None
        if jobs > 1 and keep and changed is not None and keep.get("stamped_dom") == dom:
            held = {f["k"] for f in keep["frames"]} - set(changed)
            frames = [f for f in keep["frames"] if f["k"] in held and k0 <= f["k"] <= k1]
            fonts = [f for f in keep["fonts"] if f["k"] in held and k0 <= f["k"] <= k1]
            ks = [k for k in ks if k not in held]
        if jobs > 1 and ks:
            import concurrent.futures as cf
            size_ = max(30, -(-len(ks) // (jobs * 3)))            # short pieces: a heavy section does not hold one process
            parts = [(str(page), (w, h), fps, ks[i:i + size_], k0, font_stride, timeout_s, gpu, 1 + i // size_)
                     for i in range(0, len(ks), size_)]
            with cf.ProcessPoolExecutor(min(jobs, len(parts))) as ex:
                for fr, fo in ex.map(_read_part, parts):
                    frames += fr
                    fonts += fo
            frames.sort(key=lambda f: f["k"])
            fonts.sort(key=lambda f: f["k"])
        elif ks:
            _read_dom(b, fps, ks, k0, font_stride, frames, fonts)
        # pass 2: pixels only where the DOM shows a drift (design §2 correction)
        tracked = copy.deepcopy(frames)
        track_ids(tracked)
        series: dict[str, list[tuple]] = {}
        for fi, f in enumerate(tracked):
            for ei, el in enumerate(f["text"]):
                series.setdefault(el[0], []).append((f["k"], el[1], el[2], el[3], el[4], el[5], el[6], el[7], fi, ei))
        need: dict[int, list[int]] = {}
        for s in series.values():
            for seg in drift_segments(s, fps):
                for smp in seg:
                    need.setdefault(smp[8], []).append(smp[9])
        for fi in sorted(need):
            f = frames[fi]
            b.seek(Fraction(f["k"], fps))
            for ei in need[fi]:
                el = f["text"][ei]
                box = clip_box(el[2], el[3], el[4], el[5], w, h)
                if box is None:
                    continue
                x0, y0, x1, y1 = box
                png = pg.screenshot(type="png", clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0})
                el[9], el[10], el[11] = ink_centroid(png_gray(png), x0, y0, el[2], el[3])
    finally:
        b.close()
    return frames, fonts


def track_ids(frames: list[dict]) -> None:
    """Give each text element a track id that survives a page rebuilding its DOM every frame (innerHTML):
    an element whose stamped id is new inherits the track of an unmatched element of the previous frame
    with the same text whose centre lies within max(24 px, its height). Rewrites el[0] in place."""
    prev: dict[str, tuple] = {}            # stamped id -> (track, text, cx, cy, h)
    for f in frames:
        cur: dict[str, tuple] = {}
        used = set()
        for el in f["text"]:
            if el[0] in prev:
                used.add(el[0])
        for el in f["text"]:
            sid, txt, x, y, w, h = el[0], el[1], el[2], el[3], el[4], el[5]
            cx, cy = x + w / 2, y + h / 2
            if sid in prev:
                track = prev[sid][0]
            else:
                track, best = sid, None
                for psid, (ptrack, ptxt, pcx, pcy, ph) in prev.items():
                    if psid in used or ptxt != txt:
                        continue
                    dd = math.hypot(cx - pcx, cy - pcy)
                    if dd <= max(24.0, ph) and (best is None or dd < best[0]):
                        best = (dd, psid, ptrack)
                if best:
                    used.add(best[1])
                    track = best[2]
            cur[sid] = (track, txt, cx, cy, h)
            el[0] = track
        prev = cur


def analyse(frames: list[dict], fonts: list[dict], fps: int, plan: dict | None, tl: dict | None = None,
            params: dict | None = None) -> dict:
    """`tl` = timeline_inputs(...) or None (QF-7/QF-8 then absent: no director table given).
    `params` = QF-9/QF-10 threshold overrides (use_params); the values used are returned as `qf_params`."""
    qf_params = use_params(params)
    plan = plan or {}
    stamped = [[el[0] for el in f["text"]] for f in frames]
    track_ids(frames)
    track_of = [dict(zip(ids, (el[0] for el in f["text"]))) for ids, f in zip(stamped, frames)]
    cuts, declared_pulses = plan.get("cuts", []), plan.get("pulses", [])
    text_series: dict[str, list[tuple]] = {}
    pop_series: dict[str, dict[int, tuple]] = {}
    pulse_series: dict[str, dict[int, tuple]] = {}
    canvas = []
    for f in frames:
        k = f["k"]
        canvas.append(f["canvas"])
        for el in f["text"]:
            eid, txt, x, y, w, h, o, sc, _fam, cx, cy, m = el
            text_series.setdefault(eid, []).append((k, txt, x, y, w, h, o, sc, cx, cy, m))
            pop_series.setdefault(eid, {})[k] = (txt, o)
            pulse_series.setdefault(eid, {})[k] = (txt, sc, o, y + h / 2, x + w / 2)
        for eid, x, y, w, h, o, sc in f["xf"]:
            pulse_series.setdefault(eid, {})[k] = (f"<{eid}>", sc, o, y + h / 2, x + w / 2)
    drift = []
    for eid, s in text_series.items():
        for r in drift_findings(s, fps):
            r["element"] = eid
            drift.append(r)
    ks = [f["k"] for f in frames]
    stride1 = all(b - a == 1 for a, b in zip(ks, ks[1:]))
    canvas_share = median(canvas) if canvas else 0.0
    subst = [x for x in fonts if x["verdict"] == "substituted"]
    rows = {
        "QF-1c": {"name": "slow_scale_on_text", "listed": drift},
        "QF-1": {"name": "text_shimmer", "listed": [r for r in drift if r["shimmer_listed"]],
                 "measured_in": "QF-1c segments only (pixels are read where the DOM shows a drift)"},
        "QF-2": ({"name": "one_frame_pop", "listed": [p for p in pops(pop_series, ks, fps, cuts) if p["listed"]],
                  "declared": [p for p in pops(pop_series, ks, fps, cuts) if not p["listed"]]}
                 if stride1 else {"name": "one_frame_pop", "undetermined": "stride > 1: consecutive frames not read"}),
        "QF-3": {"name": "font_node", "listed": _dedupe_fonts(subst), "nodes_read": len(fonts),
                 "undetermined_nodes": sum(1 for x in fonts if x["verdict"] == "undetermined")},
        "QF-6": {"name": "pulse", "listed": [p for p in pulses(pulse_series, fps, declared_pulses) if p["listed"]],
                 "declared": [p for p in pulses(pulse_series, fps, declared_pulses) if not p["listed"]]},
    }
    if any("tr" in f for f in frames) or not frames:
        tr = text_boxes(frames, track_of)
        rows["QF-9"] = {"name": "text_readability", "listed": readability(tr, fps)}
    else:
        rows["QF-9"] = {"name": "text_readability", "undetermined": "raw read predates text boxes: re-read the page"}
    rows["QF-10"] = {"name": "counter_hold_zero", "listed": counter_zero(text_series, fps)}
    if tl is not None:
        if tl["windows"] is None:
            rows["QF-7"] = {"name": "state_text", "undetermined": "no resolved times (run tl.py resolve on the film)"}
        else:
            st = state_text(tl["windows"], frames, fps)
            rows["QF-7"] = {"name": "state_text", "listed": [x for x in st if x.get("listed")],
                            "read": [x for x in st if not x.get("listed")]}
        ra = required_assets(tl["required"], frames, fps)
        rows["QF-8"] = {"name": "required_asset", "listed": [x for x in ra if x["listed"]],
                        "read": [x for x in ra if not x["listed"]]}
    if canvas_share >= 0.5:
        for key in ("QF-1", "QF-1c", "QF-2", "QF-3", "QF-9", "QF-10") + (("QF-7",) if "QF-7" in rows else ()):
            rows[key]["undetermined"] = f"canvas covers {canvas_share:.0%} of the frame (median): its text has no DOM node"
    return {"rows": rows, "frames_read": len(frames), "canvas_share_median": round(canvas_share, 3),
            "qf_params": qf_params}


ASPECT_DRIFT = 0.01
VISIBLE_O = 0.5


def timeline_inputs(timeline: dict, resolved: dict | None) -> dict:
    """From a director table and its resolved times: state windows for QF-7, required assets for QF-8.
    Without resolved times the windows are unknown (QF-7 undetermined); required assets need no times."""
    states = {s.get("id"): s for s in timeline.get("product_state") or [] if isinstance(s, dict)}
    tr = timeline.get("tracks") or {}
    shows = {c.get("id"): c.get("shows_state") for c in (tr.get("picture") or []) + (tr.get("overlay") or [])
             if isinstance(c, dict) and c.get("shows_state")}
    out = {"windows": None, "required": {a["id"]: a["required"] for a in timeline.get("assets") or []
                                        if isinstance(a, dict) and isinstance(a.get("required"), dict)}}
    if resolved is not None:
        wins = []
        for c in (resolved.get("picture") or []) + (resolved.get("overlay") or []):
            sids = shows.get(c.get("id"))
            if not sids:
                continue
            facts = {}
            for sid in sids:
                for k, v in ((states.get(sid) or {}).get("facts") or {}).items():
                    if isinstance(v, str) or (isinstance(v, (int, float)) and not isinstance(v, bool)):
                        facts[f"{sid}.{k}"] = v
            wins.append({"clip": c["id"], "t0": c["t0"], "t1": c["e"], "facts": facts})
        out["windows"] = wins
    return out


def _norm(s: str) -> str:
    return "".join(s.split()).casefold()


def _fact_text(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return _norm(str(v))


def state_text(windows: list[dict], frames: list[dict], fps: int) -> list[dict]:
    """QF-7: per clip window, each declared string/number fact must appear in the DOM text read inside it
    (whitespace and case ignored). A window no frame fell into is reported as unread, not as missing."""
    out = []
    for w in windows:
        texts = [el[1] for f in frames if w["t0"] <= f["k"] / fps < w["t1"] for el in f["text"]]
        if not texts:
            out.append({"clip": w["clip"], "t0": round(w["t0"], 3), "t1": round(w["t1"], 3), "unread": True})
            continue
        joined = _norm(" ".join(texts))
        missing = [k for k, v in w["facts"].items() if _fact_text(v) not in joined]
        out.append({"clip": w["clip"], "t0": round(w["t0"], 3), "t1": round(w["t1"], 3),
                    "checked": len(w["facts"]), "missing": missing, "listed": bool(missing)})
    return out


def required_assets(required: dict, frames: list[dict], fps: int) -> list[dict]:
    """QF-8: per required asset id (elements carrying data-asset): visible seconds (opacity >= 0.5 and some
    box inside the viewport), the smallest visible fraction of its own box, the largest aspect drift against
    its natural size. Listed when below min_visible_s, cropped under no_crop, or drift > 1 %."""
    ks = [f["k"] for f in frames]
    step = min((b - a for a, b in zip(ks, ks[1:])), default=1) or 1
    out = []
    for aid, req in required.items():
        vis, min_frac, drift = 0, None, 0.0
        for f in frames:
            els = [e for e in f.get("asset", []) if e[1] == aid and e[4] >= VISIBLE_O and e[5] > 0]
            if not els:
                continue
            vis += 1
            e = max(els, key=lambda x: x[5] * x[2] * x[3])
            min_frac = e[5] if min_frac is None else min(min_frac, e[5])
            if e[6] > 0 and e[7] > 0 and e[3] > 0:
                drift = max(drift, abs((e[2] / e[3]) / (e[6] / e[7]) - 1))
        secs = vis * step / fps
        why = []
        if vis == 0:
            why.append("never on screen (no visible element with data-asset)")
        elif "min_visible_s" in req and secs + 1e-9 < req["min_visible_s"]:
            why.append(f"visible {secs:.2f} s < {req['min_visible_s']} s")
        if req.get("no_crop") and min_frac is not None and min_frac < 0.999:
            why.append(f"cropped: smallest visible share {min_frac:.3f}")
        if drift > ASPECT_DRIFT:
            why.append(f"aspect drift {drift:.1%}")
        out.append({"asset": aid, "visible_s": round(secs, 3), "min_visible_share": None if min_frac is None
                    else round(min_frac, 4), "aspect_drift": round(drift, 4), "why": why, "listed": bool(why)})
    return out


READ_HOLD_S = 0.4        # QF-9: a condition shorter than this is an entrance/exit, not a resting defect
READ_SHARE = 0.98        # QF-9: share of the text box that must stay visible
READ_STILL_PX = 3.0      # QF-9: centre drift per frame that still counts as resting (a slow float is read as
#                          resting: r17 H's ghost "URL" drifts ~2 px/frame off the left edge, user: 「URL 跑得太旁邊，
#                          一下子邊緣就被切斷」; slides and entrances move >= 10 px/frame)
READ_FAINT_O = 0.15      # QF-9 out_of_frame/clipped: a faint ghost word is still read (r17 H "URL" at 0.22);
#                          overlap keeps VISIBLE_O so a ghost behind a headline is not an overlap
READ_CLIP_STABLE = 0.02  # QF-9: clip-share change per read that still counts as a resting clip (not a wipe)
READ_OVERLAP = 0.15      # QF-9: intersection / smaller text box (ink bands)
READ_INK_INSET = 0.15    # QF-9 overlap: each line box loses this share of its height at top and bottom
ZERO_HOLD_S = 0.3        # QF-10
ZERO_RETURNS = 1         # QF-10: non-zero -> zero returns a counter track may make (one reset) before it is a flicker
ZERO_MIN_VALUES = 3      # QF-10: distinct numbers a track must show to be a counter (s9's 0 -> 1 bit cells show two)
# QF-9/QF-10 thresholds are tunable, never pinned: the values above are the code defaults (the kit has no rules
# file); the lab's tools/filmkit_rules.json `params.pagescan` overrides them, and it changes only through
# tools/pagescan_feedback.py promote, which re-runs every labelled case first (true hits must still fire,
# labelled false hits must not grow). analyse() records the values it used.
QF_PARAM_KEYS = ("READ_HOLD_S", "READ_SHARE", "READ_STILL_PX", "READ_FAINT_O", "READ_CLIP_STABLE", "READ_OVERLAP",
                 "READ_INK_INSET", "ZERO_HOLD_S", "ZERO_RETURNS", "ZERO_MIN_VALUES")
QF_PARAM_DEFAULTS = {k: globals()[k] for k in QF_PARAM_KEYS}


def use_params(params: dict | None = None) -> dict:
    """Set the QF-9/QF-10 thresholds for the next analyse(): code defaults overlaid with `params`.
    Unknown keys and wrong types are refused (a typo must not silently keep the default)."""
    params = params or {}
    bad = sorted(set(params) - set(QF_PARAM_DEFAULTS))
    if bad:
        raise ValueError(f"pagescan: unknown params {bad}; known: {list(QF_PARAM_KEYS)}")
    eff = dict(QF_PARAM_DEFAULTS)
    for k, v in params.items():
        d = QF_PARAM_DEFAULTS[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (isinstance(d, int) and not isinstance(v, int)):
            raise ValueError(f"pagescan: param {k} must be {type(d).__name__}, got {v!r}")
        eff[k] = v
    globals().update(eff)
    return eff


_ZERO = __import__("re").compile(r"^[^\d]*0+(?:[.,]0+)?[^\d]*$")
_NUM = __import__("re").compile(r"\d+(?:[.,]\d+)?")


def text_boxes(frames: list[dict], track_of: list[dict]) -> list[dict]:
    """Per frame: track -> (text, l, t, r, b, viewport share, ancestor-clip share, opacity, ancestor tracks,
    covered). `covered` = an opaque non-text box sits above the centre of the visible text (0 in raw reads that
    predate it).
    Boxes are the union of the element's own text-node line boxes (not the element box: a block is as wide as
    its container while its words may fit)."""
    out = []
    for f, tmap in zip(frames, track_of):
        txt = {el[0]: el[1] for el in f["text"]}
        els = {}
        for row in f.get("tr", []):
            sid, l, t, r, b, vs, as_, o, anc = row[:9]
            tr = tmap.get(sid, sid)
            els[tr] = (txt.get(tr, ""), l, t, r, b, vs, as_, o, {tmap.get(a, a) for a in anc},
                       row[9] if len(row) > 9 else 0)
        out.append({"k": f["k"], "els": els})
    return out


def _runs(samples: list[tuple], step: int, ok) -> list[list[tuple]]:
    """Maximal runs of consecutive reads (k advancing by `step`) for which ok(prev_in_run, cur) holds."""
    runs, cur = [], []
    for s in samples:
        if cur and s[0] - cur[-1][0] == step and ok(cur[-1], s):
            cur.append(s)
        elif ok(None, s):
            if cur:
                runs.append(cur)
            cur = [s]
        else:
            if cur:
                runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return runs


def _cov(c: tuple) -> bool:
    return len(c) > 10 and bool(c[10])


def _ink(e: tuple) -> tuple[float, float]:
    """Vertical ink band of a line box: a font's content area is taller than its glyphs, so stacked lines with
    tight leading (s9 「嗨，我是」 over 「巴哲！」) touch as boxes while their glyphs do not."""
    h = e[4] - e[2]
    return e[2] + READ_INK_INSET * h, e[4] - READ_INK_INSET * h


def readability(tr_frames: list[dict], fps: int) -> list[dict]:
    """QF-9: text that rests partly outside the frame, rests partly clipped by an overflow/clip-path ancestor,
    or overlaps another text, for >= READ_HOLD_S. Entrances, exits and wipes (moving or changing) are not
    listed; nested text (an ancestor's own words around a child) and identical decorative twins are skipped."""
    ks = [f["k"] for f in tr_frames]
    step = min((b - a for a, b in zip(ks, ks[1:])), default=1) or 1
    need = max(1, math.ceil(READ_HOLD_S * fps / step - 1e-9))
    series: dict[str, list[tuple]] = {}
    for f in tr_frames:
        for tr, e in f["els"].items():
            series.setdefault(tr, []).append((f["k"],) + e)
    out = []

    def centre(s):
        return ((s[2] + s[4]) / 2, (s[3] + s[5]) / 2)

    for tr, s in series.items():
        def oof(p, c):
            if not (c[8] >= READ_FAINT_O and 0 < c[6] < READ_SHARE and not _cov(c)):
                return False
            if p is None:
                return True
            (px, py), (cx, cy) = centre(p), centre(c)
            return math.hypot(cx - px, cy - py) <= READ_STILL_PX * step

        def clip(p, c):
            if not (c[8] >= READ_FAINT_O and c[6] > 0 and c[7] < READ_SHARE and not _cov(c)):
                return False
            return p is None or abs(c[7] - p[7]) <= READ_CLIP_STABLE

        for kind, ok, col in (("out_of_frame", oof, 6), ("clipped", clip, 7)):
            for run in _runs(s, step, ok):
                if len(run) >= need:
                    out.append({"kind": kind, "element": tr, "text": run[0][1],
                                "t0": round(run[0][0] / fps, 3), "t1": round((run[-1][0] + step) / fps, 3),
                                "min_visible_share": round(min(x[col] for x in run), 3)})
    pairs: dict[tuple, list[tuple]] = {}
    for f in tr_frames:
        vis = [(tr, e) for tr, e in f["els"].items() if e[7] >= VISIBLE_O and e[5] > 0
               and not (len(e) > 9 and e[9])]
        for i in range(len(vis)):
            for j in range(i + 1, len(vis)):
                (a, ea), (b, eb) = vis[i], vis[j]
                if a in eb[8] or b in ea[8] or _norm(ea[0]) == _norm(eb[0]):
                    continue
                ta, ba = _ink(ea)
                tb, bb = _ink(eb)
                iw = min(ea[3], eb[3]) - max(ea[1], eb[1])
                ih = min(ba, bb) - max(ta, tb)
                if iw <= 0 or ih <= 0:
                    continue
                small = min((ea[3] - ea[1]) * (ba - ta), (eb[3] - eb[1]) * (bb - tb))
                ov = iw * ih / small if small > 0 else 0
                if ov >= READ_OVERLAP:
                    key = (a, b) if a < b else (b, a)
                    pairs.setdefault(key, []).append((f["k"], ov, ea[0], eb[0]))
    for (a, b), s in pairs.items():
        for run in _runs(s, step, lambda p, c: True):
            if len(run) >= need:
                out.append({"kind": "overlap", "elements": [a, b], "text": [run[0][2], run[0][3]],
                            "t0": round(run[0][0] / fps, 3), "t1": round((run[-1][0] + step) / fps, 3),
                            "max_overlap": round(max(x[1] for x in run), 3)})
    out.sort(key=lambda x: (x["t0"], x["kind"]))
    merged: list[dict] = []          # one element's run broken by a single odd read (r17 H "0" split at each second)
    for x in out:
        prev = next((m for m in reversed(merged) if m["kind"] == x["kind"]
                     and m.get("element", m.get("elements")) == x.get("element", x.get("elements"))), None)
        if prev is not None and x["t0"] - prev["t1"] <= 2 * step / fps + 1e-6:
            prev["t1"] = max(prev["t1"], x["t1"])
            for k in ("min_visible_share",):
                if k in x:
                    prev[k] = min(prev[k], x[k])
            if "max_overlap" in x:
                prev["max_overlap"] = max(prev["max_overlap"], x["max_overlap"])
            continue
        merged.append(x)
    return merged


def counter_zero(text_series: dict[str, list[tuple]], fps: int) -> list[dict]:
    """QF-10: a number shown as zero (0, 0.0, $0, 0 %) for >= ZERO_HOLD_S on a text track that later shows a
    non-zero number: a counter frozen at zero before its count starts. Only a count that keeps its DOM node
    (or the same text track) is followed. A track that returns to zero after leaving it more than once is a
    flicker (s9's binary-digit rain), not a counter, and is skipped; so is a track showing fewer than
    ZERO_MIN_VALUES distinct numbers (a bit cell turning 0 -> 1)."""
    out = []
    for tr, s in text_series.items():
        s = sorted(s)
        ks = [x[0] for x in s]
        step = min((b - a for a, b in zip(ks, ks[1:])), default=1) or 1
        need = max(1, math.ceil(ZERO_HOLD_S * fps / step - 1e-9))
        nums = [bool(_ZERO.match(x[1].strip())) for x in s if x[6] >= VISIBLE_O and _NUM.search(x[1])]
        if sum(1 for a, b in zip(nums, nums[1:]) if not a and b) > ZERO_RETURNS:
            continue
        if len({_norm(x[1]) for x in s if x[6] >= VISIBLE_O and _NUM.search(x[1])}) < ZERO_MIN_VALUES:
            continue
        zero = [(x[0], x[1]) for x in s if x[6] >= VISIBLE_O and _ZERO.match(x[1].strip())]
        for run in _runs(zero, step, lambda p, c: True):
            if len(run) < need:
                continue
            later = [x for x in s if x[0] > run[-1][0] and x[6] >= VISIBLE_O and _NUM.search(x[1])
                     and not _ZERO.match(x[1].strip())]
            if later:
                out.append({"element": tr, "text": run[0][1], "t0": round(run[0][0] / fps, 3),
                            "hold_s": round(len(run) * step / fps, 3),
                            "next_text": later[0][1], "next_t": round(later[0][0] / fps, 3)})
    return out


def _dedupe_fonts(subst: list[dict]) -> list[dict]:
    seen, out = set(), []
    for x in subst:
        key = (x["first"], (x["major"] or {}).get("familyName"), x["text"][:20])
        if key in seen:
            continue
        seen.add(key)
        out.append({"t": None, "frame": x["k"], "text": x["text"], "first_family": x["first"],
                    "rendered_by": (x["major"] or {}).get("familyName")})
    return out
