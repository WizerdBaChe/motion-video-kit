"""Footage into code-rendered films (work card F1): frames and audio derived from a registered asset.

    derive.py frames <film> <asset_id> [--fps N] [--in S] [--out S] [--size WxH] [--fit contain|cover] [--png] [--force]
    derive.py verify <film> <asset_id>
    derive.py audio <film> <asset_id> [--in S] [--out S] [--force]
    derive.py install-js <page_dir>
    derive.py install-frames <film> <asset_id> <page_dir> [--sub footage]

Frames land in <film>/assets/<id>.frames/NNNNN.jpg with <id>.frames.json (the manifest, authoritative) and
<id>.frames.js (a script copy of the same manifest: a file:// page cannot fetch() JSON, and filmkit fails a render on
a failed request, so the page helper loads the manifest with a <script> tag). Audio lands in <id>.audio.wav
(48 kHz, 32-bit float, stereo) with <id>.audio.json (source sha in it). Every derivation first runs assets.verify, so a
file changed after registration refuses (the provenance sha is the only source of truth).

Exit 0 done, 1 refused or verify problems.
"""
import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import assets as A

HERE = Path(__file__).resolve().parent
FRAMES_SCHEMA = "footage-frames/1"
AUDIO_SCHEMA = "footage-audio/1"
AUDIO_RATE = 48000
EPS_FRAME = 1e-3          # a request is whole frames when within this fraction of a frame
EPS_END = 2e-3            # seconds of slack when comparing --out with the probed source duration


class Refused(Exception):
    pass


# ---- paths

def frames_dir(film, asset_id) -> Path:
    return Path(film) / "assets" / f"{asset_id}.frames"


def manifest_path(film, asset_id) -> Path:
    return Path(film) / "assets" / f"{asset_id}.frames.json"


def manifest_js_path(film, asset_id) -> Path:
    return Path(film) / "assets" / f"{asset_id}.frames.js"


def audio_path(film, asset_id) -> Path:
    return Path(film) / "assets" / f"{asset_id}.audio.wav"


def audio_sidecar(film, asset_id) -> Path:
    return Path(film) / "assets" / f"{asset_id}.audio.json"


# ---- helpers

def probe(path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=codec_type,width,height,duration,nb_frames,sample_rate,channels",
                        "-of", "json", str(path)], capture_output=True, text=True)
    if r.returncode:
        raise Refused(f"ffprobe failed on {path.name}: {r.stderr.strip()[-300:]}")
    doc = json.loads(r.stdout or "{}")
    streams = doc.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        dur = float(doc.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        dur = None
    return {"duration": dur, "video": v, "audio": a}


def _ffmpeg(args):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y"] + [str(a) for a in args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"ffmpeg failed: {r.stderr.strip()[-600:]}")


def _check_asset(film, asset_id):
    probs = A.verify(film, asset_id)
    if probs:
        raise Refused("asset does not verify: " + "; ".join(probs))
    rec = A.load(film, asset_id)
    return rec, A.asset_file(film, asset_id)


def _list_sha(directory: Path, names: list[str]) -> str:
    h = hashlib.sha256()
    for n in names:
        h.update(f"{n} {A.sha256(directory / n)}\n".encode("utf-8"))
    return h.hexdigest()


def _parse_size(s: str) -> tuple[int, int]:
    try:
        w, h = s.lower().split("x")
        w, h = int(w), int(h)
    except ValueError:
        raise Refused(f"--size {s!r}: expected WxH")
    if w < 2 or h < 2:
        raise Refused(f"--size {s!r}: too small")
    return w, h


def _whole_frames(seconds: float, fps: int, what: str) -> int:
    n = seconds * fps
    if abs(n - round(n)) > EPS_FRAME:
        lo, hi = math.floor(n) / fps, math.ceil(n) / fps
        raise Refused(f"{what} = {seconds} s is not whole frames at {fps} fps (nearest: {lo!r} s or {hi!r} s)")
    return int(round(n))


# ---- frames

def derive_frames(film, asset_id, fps=None, in_s=None, out_s=None, size=None, fit="contain", png=False,
                  force=False) -> dict:
    film = Path(film)
    if fit not in ("contain", "cover"):
        raise Refused(f"--fit {fit!r}: contain or cover")
    rec, src = _check_asset(film, asset_id)
    kind = A.media_kind(src)
    if kind not in ("video", "image"):
        raise Refused(f"{asset_id}: {kind} asset has no picture to derive (video or image only)")
    info = probe(src)
    v = info["video"]
    if v is None:
        raise Refused(f"{asset_id}: no video stream")
    sw, sh = int(v["width"]), int(v["height"])
    W, H = _parse_size(size) if size else (sw, sh)
    ext = "png" if png else "jpg"

    if kind == "image":
        if fps is not None or in_s is not None or out_s is not None:
            raise Refused(f"{asset_id}: a still takes no --fps/--in/--out")
        req = {"kind": "still", "fps": None, "in_s": None, "out_s": None, "count": 1, "size": f"{W}x{H}",
               "fit": fit, "ext": ext}
    else:
        if fps is None or fps < 1:
            raise Refused("a video needs --fps N (the film's fps)")
        dur = info["duration"] or 0.0
        a = 0.0 if in_s is None else float(in_s)
        if a < 0:
            raise Refused(f"--in {a} is negative")
        if out_s is None:
            n = math.floor((dur - a) * fps + EPS_FRAME)
            b = a + n / fps
        else:
            b = float(out_s)
            if b > dur + EPS_END:
                raise Refused(f"--out {b} s is beyond the source duration {dur:.3f} s")
            n = _whole_frames(b - a, fps, "out - in")
        if a >= b or n < 1:
            raise Refused(f"--in {a} must be below --out {b} (at least one frame)")
        if a > dur - 1.0 / fps + EPS_END:
            raise Refused(f"--in {a} s is beyond the source duration {dur:.3f} s")
        req = {"kind": "video", "fps": int(fps), "in_s": a, "out_s": b, "count": int(n), "size": f"{W}x{H}",
               "fit": fit, "ext": ext}

    fdir, mpath = frames_dir(film, asset_id), manifest_path(film, asset_id)
    if fdir.exists() or mpath.exists():
        old = _read_json(mpath) if mpath.is_file() else None
        same = old is not None and old.get("request") == req and old.get("source_sha256") == rec["sha256"]
        if same:
            probs = verify_frames(film, asset_id)
            if not probs:
                return {"status": "unchanged", **old}
            raise Refused("existing frames match the request but do not verify (" + "; ".join(probs) +
                          "); re-derive with --force")
        if not force:
            raise Refused(f"{asset_id}.frames already exists and its manifest does not match this request "
                          f"(existing {None if old is None else old.get('request')}); use --force to re-derive")
        shutil.rmtree(fdir, ignore_errors=True)
        for p in (mpath, manifest_js_path(film, asset_id)):
            p.unlink(missing_ok=True)

    tmp = fdir.with_name(fdir.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    if fit == "contain":
        fit_vf = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black"
    else:
        fit_vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    quality = [] if png else ["-q:v", "2"]
    try:
        if kind == "video":
            vf = f"fps={fps}:round=near,{fit_vf},setsar=1"
            _ffmpeg(["-ss", f"{req['in_s']:.6f}", "-i", src, "-an", "-vf", vf, "-frames:v", req["count"],
                     "-start_number", 0] + quality + [tmp / f"%05d.{ext}"])
        else:
            _ffmpeg(["-i", src, "-an", "-vf", f"{fit_vf},setsar=1", "-frames:v", 1, "-start_number", 0]
                    + quality + [tmp / f"%05d.{ext}"])
        names = sorted(p.name for p in tmp.iterdir())
        if len(names) != req["count"]:
            raise RuntimeError(f"ffmpeg wrote {len(names)} frames, expected {req['count']}")
        tmp.rename(fdir)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    names = [f"{i:05d}.{ext}" for i in range(req["count"])]
    man = {"schema": FRAMES_SCHEMA, "asset_id": asset_id, "source_file": rec["file"], "source_sha256": rec["sha256"],
           "kind": req["kind"], "fps": req["fps"], "in_s": req["in_s"], "out_s": req["out_s"], "count": req["count"],
           "size": req["size"], "fit": fit, "ext": ext, "frames_dir": fdir.name,
           "frames_sha256": _list_sha(fdir, names), "request": req, "made_by": "tools/edit/derive.py"}
    _write_manifest(film, asset_id, man)
    return {"status": "derived", **man}


def _write_manifest(film, asset_id, man):
    text = json.dumps(man, ensure_ascii=False, indent=2) + "\n"
    manifest_path(film, asset_id).write_text(text, encoding="utf-8")
    manifest_js_path(film, asset_id).write_text(_js_of(man), encoding="utf-8")


def _js_of(man: dict) -> str:
    return ("(window.__footageManifests = window.__footageManifests || {})[document.currentScript.src] = "
            + json.dumps(man, ensure_ascii=False, sort_keys=True) + ";\n")


def _read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def verify_frames(film, asset_id) -> list[str]:
    film = Path(film)
    mpath, fdir = manifest_path(film, asset_id), frames_dir(film, asset_id)
    if not mpath.is_file():
        return [f"{asset_id}: no frames manifest"]
    man = _read_json(mpath)
    if not isinstance(man, dict) or man.get("schema") != FRAMES_SCHEMA:
        return [f"{asset_id}: frames manifest unreadable or wrong schema"]
    out = [f"{asset_id}: {p}" for p in A.verify(film, asset_id)]
    if not out:
        if man.get("source_sha256") != A.load(film, asset_id)["sha256"]:
            out.append(f"{asset_id}: manifest source sha256 differs from the provenance sha256")
    if not fdir.is_dir():
        return out + [f"{asset_id}: frames folder missing"]
    ext, count = man.get("ext"), man.get("count")
    want = [f"{i:05d}.{ext}" for i in range(count or 0)]
    have = sorted(p.name for p in fdir.iterdir() if p.is_file())
    missing = [n for n in want if n not in have]
    extra = [n for n in have if n not in want]
    if missing:
        out.append(f"{asset_id}: gap in frames, missing {missing[:5]}{'...' if len(missing) > 5 else ''} "
                   f"({len(have)} files, manifest count {count})")
    if extra:
        out.append(f"{asset_id}: unexpected files {extra[:5]}")
    if not missing and not extra and _list_sha(fdir, want) != man.get("frames_sha256"):
        out.append(f"{asset_id}: frame files differ from the manifest list sha256 (a frame changed after derivation)")
    js = manifest_js_path(film, asset_id)
    if not js.is_file() or js.read_text(encoding="utf-8") != _js_of(man):
        out.append(f"{asset_id}: {js.name} missing or differs from the manifest")
    return out


# ---- audio

def derive_audio(film, asset_id, in_s=None, out_s=None, force=False) -> dict:
    film = Path(film)
    rec, src = _check_asset(film, asset_id)
    if A.media_kind(src) not in ("video", "audio"):
        raise Refused(f"{asset_id}: {A.media_kind(src)} asset carries no audio")
    info = probe(src)
    if info["audio"] is None:
        raise Refused(f"{asset_id}: no audio stream")
    dur = info["duration"] or 0.0
    a = 0.0 if in_s is None else float(in_s)
    b = dur if out_s is None else float(out_s)
    if a < 0 or a >= b:
        raise Refused(f"--in {a} must be >= 0 and below --out {b}")
    if b > dur + EPS_END:
        raise Refused(f"--out {b} s is beyond the source duration {dur:.3f} s")
    wav, side = audio_path(film, asset_id), audio_sidecar(film, asset_id)
    req = {"in_s": a, "out_s": b}
    if wav.exists() or side.exists():
        old = _read_json(side) if side.is_file() else None
        if old is not None and old.get("in_s") == a and old.get("out_s") == b and old.get("source_sha256") == rec["sha256"] \
                and not verify_audio(film, asset_id):
            return {"status": "unchanged", **old}
        if not force:
            raise Refused(f"{asset_id}.audio.wav already exists for a different request (existing "
                          f"{None if old is None else {k: old.get(k) for k in ('in_s', 'out_s')}}); use --force")
        wav.unlink(missing_ok=True)
        side.unlink(missing_ok=True)
    n = int(round((b - a) * AUDIO_RATE))
    af = (f"atrim=start={a:.6f}:end={b:.6f},asetpts=PTS-STARTPTS,aresample={AUDIO_RATE},"
          f"apad=whole_len={n},atrim=end_sample={n}")
    tmpw = wav.with_name(wav.stem + ".tmp.wav")
    _ffmpeg(["-i", src, "-vn", "-af", af, "-ac", 2, "-ar", AUDIO_RATE, "-c:a", "pcm_f32le", tmpw])
    tmpw.replace(wav)
    meta = {"schema": AUDIO_SCHEMA, "asset_id": asset_id, "source_file": rec["file"], "source_sha256": rec["sha256"],
            "in_s": a, "out_s": b, "sample_rate": AUDIO_RATE, "channels": 2, "samples": n,
            "wav_sha256": A.sha256(wav), "made_by": "tools/edit/derive.py"}
    side.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "derived", **meta}


def verify_audio(film, asset_id) -> list[str]:
    film = Path(film)
    wav, side = audio_path(film, asset_id), audio_sidecar(film, asset_id)
    if not side.is_file() or not wav.is_file():
        return [f"{asset_id}: no derived audio (run derive.py audio)"]
    meta = _read_json(side)
    if not isinstance(meta, dict) or meta.get("schema") != AUDIO_SCHEMA:
        return [f"{asset_id}: audio sidecar unreadable or wrong schema"]
    out = [f"{asset_id}: {p}" for p in A.verify(film, asset_id)]
    if not out and meta.get("source_sha256") != A.load(film, asset_id)["sha256"]:
        out.append(f"{asset_id}: audio sidecar source sha256 differs from the provenance sha256")
    if A.sha256(wav) != meta.get("wav_sha256"):
        out.append(f"{asset_id}: {wav.name} differs from its sidecar sha256")
    return out


# ---- page side files

def install_js(page_dir) -> Path:
    page_dir = Path(page_dir)
    if not page_dir.is_dir():
        raise Refused(f"page folder {page_dir} does not exist")
    dst = page_dir / "footage.js"
    shutil.copyfile(HERE / "web" / "footage.js", dst)
    return dst


def install_frames(film, asset_id, page_dir, sub="footage") -> dict:
    film, page_dir = Path(film), Path(page_dir)
    if not page_dir.is_dir():
        raise Refused(f"page folder {page_dir} does not exist")
    probs = verify_frames(film, asset_id)
    if probs:
        raise Refused("frames do not verify: " + "; ".join(probs))
    dst = page_dir / sub
    dst.mkdir(exist_ok=True)
    tgt = dst / frames_dir(film, asset_id).name
    if tgt.exists():
        shutil.rmtree(tgt)
    shutil.copytree(frames_dir(film, asset_id), tgt)
    for p in (manifest_path(film, asset_id), manifest_js_path(film, asset_id)):
        shutil.copyfile(p, dst / p.name)
    return {"url": f"{sub}/{manifest_path(film, asset_id).name}", "dir": str(dst)}


# ---- CLI

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("frames")
    f.add_argument("film")
    f.add_argument("asset_id")
    f.add_argument("--fps", type=int)
    f.add_argument("--in", dest="in_s", type=float)
    f.add_argument("--out", dest="out_s", type=float)
    f.add_argument("--size")
    f.add_argument("--fit", default="contain")
    f.add_argument("--png", action="store_true")
    f.add_argument("--force", action="store_true")
    v = sub.add_parser("verify")
    v.add_argument("film")
    v.add_argument("asset_id")
    a = sub.add_parser("audio")
    a.add_argument("film")
    a.add_argument("asset_id")
    a.add_argument("--in", dest="in_s", type=float)
    a.add_argument("--out", dest="out_s", type=float)
    a.add_argument("--force", action="store_true")
    j = sub.add_parser("install-js")
    j.add_argument("page_dir")
    i = sub.add_parser("install-frames")
    i.add_argument("film")
    i.add_argument("asset_id")
    i.add_argument("page_dir")
    i.add_argument("--sub", default="footage")
    ns = ap.parse_args(argv)
    try:
        if ns.cmd == "frames":
            res = derive_frames(ns.film, ns.asset_id, ns.fps, ns.in_s, ns.out_s, ns.size, ns.fit, ns.png, ns.force)
            print(f"{res['status']}: {res['count']} frame(s) {res['size']} {res['kind']} -> "
                  f"{frames_dir(ns.film, ns.asset_id)}")
        elif ns.cmd == "audio":
            res = derive_audio(ns.film, ns.asset_id, ns.in_s, ns.out_s, ns.force)
            print(f"{res['status']}: {res['samples']} samples [{res['in_s']}, {res['out_s']}) -> "
                  f"{audio_path(ns.film, ns.asset_id)}")
        elif ns.cmd == "verify":
            probs = []
            found = False
            if manifest_path(ns.film, ns.asset_id).exists() or frames_dir(ns.film, ns.asset_id).exists():
                found = True
                probs += verify_frames(ns.film, ns.asset_id)
            if audio_sidecar(ns.film, ns.asset_id).exists() or audio_path(ns.film, ns.asset_id).exists():
                found = True
                probs += verify_audio(ns.film, ns.asset_id)
            if not found:
                probs.append(f"{ns.asset_id}: nothing derived to verify")
            for p in probs:
                print("PROBLEM:", p)
            if probs:
                return 1
            print(f"verified: {ns.asset_id}")
        elif ns.cmd == "install-js":
            print("installed", install_js(ns.page_dir))
        elif ns.cmd == "install-frames":
            print(json.dumps(install_frames(ns.film, ns.asset_id, ns.page_dir, ns.sub)))
    except Refused as e:
        print(f"REFUSED: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
