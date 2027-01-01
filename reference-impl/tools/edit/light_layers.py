"""Light layers: split one locked frame into per-light layers (gen_route light-layers, user 2026-12-12).

    python -X utf8 tools/edit/light_layers.py split <film> --base ID --null ID --off near=ID --off mid=ID \
        --out-prefix alley-lyr [--roi mid=0.47,0.37,0.18,0.28,0.58] [--sigma 2] [--floor 0.06] [--max-shift 0.5]
    python -X utf8 tools/edit/light_layers.py --selftest

Inputs are registered image assets of one set (provenance params.gen_route: route light-layers, the same set,
role base / null / off, and light on each off edit). Method (idea from C79's source write-up, code our own; probe
experiments/probe-flow-p4-demo-2026-12-12/): in linear light, r = blur(off) / blur(null), attenuation 1 - r,
attenuations below --floor dropped as noise, optional soft region per light; layer = base * attenuation.
Comparing with the change-nothing control, never with the base, cancels the generator's whole-frame drift.
The frame at intensities k is  base - sum((1 - k_i) * layer_i)  in linear light (k = 1 gives the base).

Writes assets <prefix>-<light>.png (16-bit RGB, LINEAR light, not sRGB) registered as source `motion`, and
assets/<prefix>.layers.json (the manifest a page reads: base asset, layer assets, encoding, formula, params);
each layer's provenance carries that manifest's sha256. Refuses before writing when an input is not a member of
the set, roles are wrong, or an off edit is shifted from the control by more than --max-shift px (phase
correlation): a shifted edit cannot be divided pixel by pixel.
Not covered: the reflection repair of the source write-up, and the page-side compositor (built per film).
"""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assets as A  # noqa: E402

MADE_BY = "tools/edit/light_layers.py"


def lin(a8):
    a = a8.astype(np.float32) / 255
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def read_lin(path):
    im = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if im is None:
        raise ValueError(f"cannot read image {path}")
    return lin(im[:, :, ::-1])


def shift_px(a, b):
    g = lambda x: cv2.cvtColor(x.astype(np.float32), cv2.COLOR_RGB2GRAY)
    (dx, dy), _ = cv2.phaseCorrelate(g(a), g(b))
    return float(np.hypot(dx, dy))


def roi_mask(h, w, spec):
    """spec = (cx, cy, rx, ry_up, ry_down) as fractions of width / height: soft ellipse, longer downward."""
    cx, cy, rx, ru, rd = spec
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dy = np.where(yy > cy * h, (yy - cy * h) / (rd * h), (yy - cy * h) / (ru * h))
    return np.exp(-(((xx - cx * w) / (rx * w)) ** 2 + dy ** 2) * 2)[:, :, None]


def split_arrays(base, null, offs, sigma=2.0, floor=0.06, rois=None):
    rois = rois or {}
    den = np.maximum(cv2.GaussianBlur(null, (0, 0), sigma), 1e-4)
    layers = {}
    for light, off in offs.items():
        att = np.clip(1 - cv2.GaussianBlur(off, (0, 0), sigma) / den, 0, 1)
        att[att.max(axis=2) < floor] = 0
        if light in rois:
            att *= roi_mask(*base.shape[:2], rois[light])
        layers[light] = base * att
    tot = sum(layers.values())
    bmax = base.max(axis=2, keepdims=True)
    over = tot.max(axis=2, keepdims=True)
    scale = np.where(over > bmax, bmax / np.maximum(over, 1e-6), 1).astype(np.float32)
    return {k: v * scale for k, v in layers.items()}   # all lights off never goes below black


def member(film, aid):
    rec = A.load(film, aid)
    gr = ((rec.get("params") or {}).get("gen_route")) if rec.get("source") == "generated" else None
    return rec, gr


def split(film, base_id, null_id, offs, prefix, sigma=2.0, floor=0.06, rois=None, max_shift=0.5):
    film = Path(film)
    probs, sets = [], set()
    want = [(base_id, "base", None), (null_id, "null", None)] + [(aid, "off", light) for light, aid in offs.items()]
    for aid, role, light in want:
        probs += A.verify(film, aid)
        _, gr = member(film, aid)
        if not isinstance(gr, dict) or gr.get("route") != "light-layers":
            probs.append(f"{aid}: not a light-layers member (generated, params.gen_route.route light-layers)")
            continue
        sets.add(gr.get("set"))
        if gr.get("role") != role:
            probs.append(f"{aid}: role {gr.get('role')!r}, used as {role}")
        if light is not None and gr.get("light") != light:
            probs.append(f"{aid}: light {gr.get('light')!r}, used as {light}")
    if len(sets) > 1:
        probs.append(f"inputs come from different sets {sorted(map(str, sets))}")
    if probs:
        raise ValueError("; ".join(probs))
    base, null = read_lin(A.asset_file(film, base_id)), read_lin(A.asset_file(film, null_id))
    offl = {k: read_lin(A.asset_file(film, v)) for k, v in offs.items()}
    for name, im in [("base", base)] + list(offl.items()):
        if im.shape != null.shape:
            raise ValueError(f"{name}: size {im.shape[1]}x{im.shape[0]} differs from the control")
        s = shift_px(null, im)
        if s > max_shift:
            raise ValueError(f"{name}: shifted {s:.2f} px from the control (max {max_shift}); cannot divide pixel by pixel")
    layers = split_arrays(base, null, offl, sigma, floor, rois)
    manifest = {"schema": 1, "kind": "light-layers", "set": sets.pop(), "base": base_id, "control": null_id,
                "offs": offs, "layers": {k: f"{prefix}-{k}" for k in layers}, "encoding": "png16 rgb linear-light",
                "formula": "frame = base - sum((1 - k_i) * layer_i), linear light, then sRGB encode",
                "params": {"sigma": sigma, "floor": floor, "rois": rois or {}, "max_shift": max_shift},
                "inputs_sha256": {aid: A.load(film, aid)["sha256"] for aid, _, _ in want}}
    mpath = film / "assets" / f"{prefix}.layers.json"
    if mpath.exists():
        raise FileExistsError(f"{mpath.name} exists (never overwritten)")
    text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        recs = []
        for light, L in layers.items():
            p = Path(td) / f"{prefix}-{light}.png"
            cv2.imwrite(str(p), (np.clip(L, 0, 1) * 65535).astype(np.uint16)[:, :, ::-1])
            recs.append(A.register(film, p, f"{prefix}-{light}", "motion",
                                   {"page": f"{MADE_BY} split", "render_record_sha256": hashlib.sha256(text.encode()).hexdigest(),
                                    "light_layers_manifest": mpath.name}, made_by=MADE_BY, move=True))
    mpath.write_text(text, encoding="utf-8", newline="\n")
    return manifest, recs


def compose(base, layers, k):
    return base - sum((1 - k[n]) * L for n, L in layers.items())


def selftest():
    rng = np.random.default_rng(7)
    h, w = 90, 160
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    blob = lambda cx, cy, r: np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r))[:, :, None]
    ambient = np.full((h, w, 3), 0.02, np.float32) + rng.random((h, w, 3)).astype(np.float32) * 0.02
    la = blob(40, 40, 12) * np.array([0.6, 0.15, 0.05], np.float32)
    lb = blob(120, 50, 10) * np.array([0.5, 0.4, 0.1], np.float32)
    base = ambient + la + lb
    drift = lambda x: x * 0.95 + rng.normal(0, 0.002, x.shape).astype(np.float32)   # the generator's own redraw
    null, off_a, off_b = drift(base), drift(ambient + lb), drift(ambient + la)
    lay = split_arrays(base, null, {"a": off_a, "b": off_b})
    corr = lambda x, y: float(np.corrcoef(x.ravel(), y.ravel())[0, 1])
    res = {"corr_a": corr(lay["a"], la), "corr_b": corr(lay["b"], lb),
           "a_leak_at_b": float(lay["a"][40:60, 110:130].sum() / max(lay["a"].sum(), 1e-9)),
           "all_on_err": float(np.abs(compose(base, lay, {"a": 1, "b": 1}) - base).max()),
           "a_off_err": float(np.abs(compose(base, lay, {"a": 0, "b": 1}) - (ambient + lb)).mean())}
    okp = res["corr_a"] > 0.95 and res["corr_b"] > 0.95 and res["a_leak_at_b"] < 0.02 and res["all_on_err"] < 1e-6 \
        and res["a_off_err"] < 0.01
    # end to end through registered assets: positive, then a shifted edit and a wrong role are refused
    to8 = lambda x: (np.where(np.clip(x, 0, 1) <= 0.0031308, x * 12.92, 1.055 * np.clip(x, 1e-9, 1) ** (1 / 2.4) - 0.055)
                     .clip(0, 1) * 255).round().astype(np.uint8)[:, :, ::-1]
    out = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        film = Path(td) / "film"
        (film / "assets").mkdir(parents=True)

        def reg(aid, arr, role, light=None):
            p = Path(td) / f"{aid}.png"
            cv2.imwrite(str(p), to8(arr))
            gr = {"route": "light-layers", "set": "s", "role": role, **({"light": light} if light else {})}
            A.register(film, p, aid, "generated", {"provider": "fixture", "model": "fixture", "prompt": aid, "seed": None,
                                                   "params": {"gen_route": gr}, "cost": None, "job_id": None,
                                                   "adapter": "fixture", "adapter_version": "0", "inputs": []})
        reg("b", base, "base"); reg("n", null, "null"); reg("oa", off_a, "off", "a"); reg("ob", off_b, "off", "b")
        reg("oa-shift", np.roll(off_a, 4, axis=1), "off", "a"); reg("ob-wrong", off_b, "base")
        m, recs = split(film, "b", "n", {"a": "oa", "b": "ob"}, "lyr")
        out["e2e_ok"] = len(recs) == 2 and (film / "assets" / "lyr.layers.json").is_file() \
            and not A.verify(film, "lyr-a") and m["layers"] == {"a": "lyr-a", "b": "lyr-b"}
        for name, offs in (("shift_refused", {"a": "oa-shift"}), ("role_refused", {"b": "ob-wrong"})):
            try:
                split(film, "b", "n", offs, "lyr-" + name[:5])
                out[name] = False
            except ValueError as e:
                out[name] = ("shifted" in str(e)) if name == "shift_refused" else ("role" in str(e))
        out["refused_wrote_nothing"] = not any((film / "assets").glob("lyr-shift*")) and not any((film / "assets").glob("lyr-role-*"))
    res.update(out)
    good = okp and all(out.values())
    print(json.dumps({"pass": good, **res}))
    return 0 if good else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", choices=["split"])
    ap.add_argument("film", nargs="?")
    ap.add_argument("--base"); ap.add_argument("--null"); ap.add_argument("--off", action="append", default=[])
    ap.add_argument("--out-prefix"); ap.add_argument("--roi", action="append", default=[])
    ap.add_argument("--sigma", type=float, default=2.0); ap.add_argument("--floor", type=float, default=0.06)
    ap.add_argument("--max-shift", type=float, default=0.5)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.cmd != "split" or not (a.film and a.base and a.null and a.off and a.out_prefix):
        ap.error("split <film> --base ID --null ID --off LIGHT=ID [...] --out-prefix P")
    offs = dict(x.split("=", 1) for x in a.off)
    rois = {k: tuple(float(v) for v in s.split(",")) for k, s in (x.split("=", 1) for x in a.roi)}
    m, _ = split(a.film, a.base, a.null, offs, a.out_prefix, a.sigma, a.floor, rois, a.max_shift)
    print(json.dumps(m, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
