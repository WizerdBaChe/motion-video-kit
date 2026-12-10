"""Mix footage audio under or over the narration into the one wav filmkit takes (work card F1).

    mix.py <film> <plan.json> --out <wav> [--force]

plan.json:
    {"base": "voice/narration.wav",                      # path relative to the film folder
     "clips": [{"asset": "cam1", "at": 2.0,              # film seconds where the clip starts
                "in": 1.0, "out": 3.5,                   # source seconds of the asset (inside its derived audio range)
                "gain_db": -3, "duck_base_db": -12, "fade_s": 0.05}]}   # last three optional

A footage clip that is not in the plan is silent (default mute). gain_db defaults to 0 dB; duck_base_db (<= 0) lowers the
base by that many dB across the clip span, ramping over fade_s at both ends of the span (never outside the span; clips
whose spans overlap use the deepest duck, they do not stack); fade_s is a linear fade of the clip itself (default 0).
Output: <wav> (48 kHz stereo 16-bit; the length is max(base, last clip end)) and <wav>.mix.json (sha256 of every input,
the plan, peak, placements). With no clip the base is written back sample for sample (a 48 kHz stereo base is
bit-identical).

Refuses (exit 1, one REFUSED line listing every problem): unknown asset (no verifying provenance), missing derived audio
(run derive.py audio), a clip outside the derived range or past its source, overlapping clips that do not both state
gain_db, and an output that would clip (peak above 0 dBFS; the line names the trim in dB).
"""
import argparse
import hashlib
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

import assets as A
import derive as D

SR = D.AUDIO_RATE
CLIP_KEYS = {"asset", "at", "in", "out", "gain_db", "duck_base_db", "fade_s"}
EPS = 2.5 / SR * 4          # seconds of slack when a clip end meets the derived range end (a few samples)


class Refused(Exception):
    pass


def _isnum(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def load_f32(path) -> np.ndarray:
    """Any audio file -> float32 array (n, 2) at 48 kHz."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True)
    if r.returncode:
        raise Refused(f"cannot decode {path}: {r.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    return np.frombuffer(r.stdout, dtype="<f4").reshape(-1, 2).copy()


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def read_plan(path):
    try:
        plan = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Refused(f"plan unreadable: {e}")
    probs = []
    if not isinstance(plan, dict) or set(plan) - {"base", "clips"}:
        raise Refused("plan must be an object with keys base, clips only")
    if not isinstance(plan.get("base"), str) or not plan["base"]:
        probs.append("plan.base must be a path string")
    if not isinstance(plan.get("clips", []), list):
        probs.append("plan.clips must be a list")
    for i, c in enumerate(plan.get("clips") or []):
        if not isinstance(c, dict):
            probs.append(f"clips[{i}] is not an object")
            continue
        extra = sorted(set(c) - CLIP_KEYS)
        if extra:
            probs.append(f"clips[{i}] unknown keys {extra}")
        for k in ("asset", "at", "in", "out"):
            if k not in c:
                probs.append(f"clips[{i}] lacks {k}")
        for k in ("at", "in", "out", "gain_db", "duck_base_db", "fade_s"):
            if k in c and not _isnum(c[k]):
                probs.append(f"clips[{i}].{k} is not a number")
    if probs:
        raise Refused("; ".join(probs))
    return plan


def mix(film, plan_path, out, force=False) -> dict:
    film, out = Path(film), Path(out)
    plan = read_plan(plan_path)
    probs = []
    base_path = film / plan["base"]
    if not base_path.is_file():
        raise Refused(f"base {plan['base']} not found under the film folder")
    out_side = Path(str(out) + ".mix.json")
    if (out.exists() or out_side.exists()) and not force:
        raise Refused(f"{out.name} already exists; use --force to replace it")

    clips = plan.get("clips") or []
    placed = []                                   # per clip: samples + envelope numbers
    meta_of: dict[str, dict] = {}
    for i, c in enumerate(clips):
        aid, tag = c["asset"], f"clips[{i}] ({c['asset']})"
        if aid not in meta_of:
            ap = A.prov_path(film, aid)
            if not ap.exists():
                meta_of[aid] = None
                probs.append(f"{tag}: unknown asset {aid!r} (no provenance; register it first)")
            else:
                ap_probs = D.verify_audio(film, aid)
                if ap_probs:
                    meta_of[aid] = None
                    if any("no derived audio" in p for p in ap_probs):
                        probs.append(f"{tag}: missing derived audio for {aid} (run derive.py audio)")
                    else:
                        probs.append(f"{tag}: " + "; ".join(ap_probs))
                else:
                    meta_of[aid] = D._read_json(D.audio_sidecar(film, aid))
        m = meta_of[aid]
        at, a, b = float(c["at"]), float(c["in"]), float(c["out"])
        if at < 0:
            probs.append(f"{tag}: at {at} is negative")
        if not a < b:
            probs.append(f"{tag}: in {a} must be below out {b}")
        if m is not None and a < b:
            if a < m["in_s"] - EPS or b > m["out_s"] + EPS:
                probs.append(f"{tag}: source range [{a}, {b}) is outside the derived audio range "
                             f"[{m['in_s']}, {m['out_s']}) (the clip is past its source; re-derive with a wider --in/--out)")
        gain = float(c.get("gain_db", 0.0))
        duck = c.get("duck_base_db")
        if duck is not None and float(duck) > 0:
            probs.append(f"{tag}: duck_base_db {duck} must be <= 0 (a duck lowers the base)")
        fade = float(c.get("fade_s", 0.0))
        n = int(round((b - a) * SR)) if a < b else 0
        if fade < 0 or 2 * round(fade * SR) > n > 0:
            probs.append(f"{tag}: fade_s {fade} does not fit twice into the {b - a:.3f} s clip")
        placed.append({"i": i, "asset": aid, "at": at, "in": a, "out": b, "n": n, "start": int(round(at * SR)),
                       "gain_db": gain, "gain_stated": "gain_db" in c,
                       "duck_db": None if duck is None else float(duck), "fade": int(round(fade * SR))})
    order = sorted(placed, key=lambda p: p["start"])
    for x, y in zip(order, order[1:]):
        if y["start"] < x["start"] + x["n"]:
            missing = [f"clips[{p['i']}]" for p in (x, y) if not p["gain_stated"]]
            if missing:
                probs.append(f"clips[{x['i']}] and clips[{y['i']}] overlap in film time; both must state gain_db "
                             f"({', '.join(missing)} do not)")
    if probs:
        raise Refused("; ".join(probs))

    base = load_f32(base_path)
    total = max([len(base)] + [p["start"] + p["n"] for p in placed])
    base_gain = np.ones(total, dtype=np.float64)
    clip_inputs = {}
    for p in placed:
        side = D._read_json(D.audio_sidecar(film, p["asset"]))
        if p["asset"] not in clip_inputs:
            clip_inputs[p["asset"]] = {"asset": p["asset"], "source_sha256": side["source_sha256"],
                                       "wav_sha256": side["wav_sha256"], "derived_in_s": side["in_s"],
                                       "derived_out_s": side["out_s"], "_pcm": load_f32(D.audio_path(film, p["asset"])),
                                       "_off": side["in_s"]}
        if p["duck_db"] is not None:
            sl = slice(p["start"], p["start"] + p["n"])
            base_gain[sl] = np.minimum(base_gain[sl], _duck_shape(p))
    y = _assemble(base, total, placed, clip_inputs, base_gain)

    q = np.rint(y * 32768.0)
    hi, lo = float(q.max()) if q.size else 0.0, float(q.min()) if q.size else 0.0
    if hi > 32767 or lo < -32768:
        need = 20 * np.log10(max(hi / 32767.0, -lo / 32768.0))
        raise Refused(f"output would clip: peak {20 * np.log10(max(hi, -lo) / 32768.0):+.2f} dBFS is above 0 dBFS; "
                      f"trim by at least {need:.2f} dB (lower gain_db of the clips, or the base)")
    pcm16 = q.astype("<i2")
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm16.tobytes())
    peak = float(np.max(np.abs(pcm16))) / 32768.0 if pcm16.size else 0.0
    rec = {"schema": "footage-mix/1", "plan": plan, "plan_sha256": _sha_bytes(Path(plan_path).read_bytes()),
           "base": {"path": plan["base"], "sha256": A.sha256(base_path)},
           "clips": [{"asset": p["asset"], "at_s": p["at"], "at_sample": p["start"], "in_s": p["in"], "out_s": p["out"],
                      "samples": p["n"], "gain_db": p["gain_db"], "duck_base_db": p["duck_db"],
                      "fade_samples": p["fade"]} for p in placed],
           "assets": [{k: v for k, v in ci.items() if k != "_pcm"} for ci in clip_inputs.values()],
           "sample_rate": SR, "channels": 2, "samples": int(total), "duration_s": total / SR,
           "peak_dbfs": None if peak == 0 else 20 * np.log10(peak), "out_sha256": A.sha256(out),
           "made_by": "tools/edit/mix.py"}
    out_side.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rec


def _duck_shape(p) -> np.ndarray:
    """Base gain across one clip span: ramps down over fade samples, holds, ramps back up; never leaves the span."""
    d = 10 ** (p["duck_db"] / 20)
    shape = np.full(p["n"], d)
    if p["fade"]:
        ramp = np.linspace(1.0, d, p["fade"], endpoint=False)
        shape[:p["fade"]] = ramp
        shape[p["n"] - p["fade"]:] = ramp[::-1]
    return shape


def _assemble(base, total, placed, clip_inputs, base_gain):
    y = np.zeros((total, 2), dtype=np.float64)
    nb = len(base)
    b64 = base.astype(np.float64)
    # the base is scaled only where a duck applies, so an unducked base stays bit-identical
    y[:nb] = np.where(base_gain[:nb, None] == 1.0, b64, b64 * base_gain[:nb, None])
    for p in placed:
        ci = clip_inputs[p["asset"]]
        off = int(round((p["in"] - ci["_off"]) * SR))
        seg = ci["_pcm"][off:off + p["n"]].astype(np.float64)
        if len(seg) < p["n"]:
            short = p["n"] - len(seg)
            if short > 8:
                raise Refused(f"clips[{p['i']}] ({p['asset']}): derived audio is {short} samples shorter than asked")
            seg = np.concatenate([seg, np.zeros((short, 2))])
        env = np.ones(p["n"])
        if p["fade"]:
            ramp = np.linspace(0.0, 1.0, p["fade"], endpoint=False)
            env[:p["fade"]] = ramp
            env[p["n"] - p["fade"]:] = ramp[::-1]
        y[p["start"]:p["start"] + p["n"]] += seg * ((10 ** (p["gain_db"] / 20)) * env[:, None])
    return y


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("film")
    ap.add_argument("plan")
    ap.add_argument("--out", required=True)
    ap.add_argument("--force", action="store_true")
    ns = ap.parse_args(argv)
    try:
        rec = mix(ns.film, ns.plan, ns.out, ns.force)
    except (Refused, D.Refused) as e:
        print(f"REFUSED: {e}")
        return 1
    pk = rec["peak_dbfs"]
    print(f"mixed: {rec['duration_s']:.3f} s, {len(rec['clips'])} clip(s), peak "
          f"{'silent' if pk is None else f'{pk:.2f} dBFS'} -> {ns.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
