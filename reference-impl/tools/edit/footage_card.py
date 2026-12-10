"""Footage reading card (work card F2, docs/footage-f1-f2-workcards.md): what is IN a registered footage asset, with
stable references a cutting agent cites, so a decision about footage rests on frames seen or words heard.

    python -X utf8 tools/edit/footage_card.py card <film> <asset_id> [--every S] [--kind screen|camera]
                                              [--ocr zh-Hant-TW|en-US|ja|zh-Hans-CN|none] [--transcript auto|none]
                                              [--max-width PX] [--force]
    python -X utf8 tools/edit/footage_card.py cite <film> <asset_id> <ref> [<ref> ...] [--range S:E]

The card first named the CLI `inspect.py`; that name shadows the standard library on this folder's sys.path, so the
module is its own CLI (selftest F2-N9 keeps standard-library names out of tools/edit).

card -> `<film>/assets/<asset_id>.read/`
    samples/s_<t>.png   one frame every --every seconds (default 2) plus the middle frame of each shot
    sheet_NN.png        contact sheets, the time code under each thumb
    card.json           schema footage-card/1: asset id + sha256, duration, kind, samples[{ref,t,png,ocr}],
                        cuts[{ref,t}], cues[{ref,start,end,text}], silent_spans, tools, skipped[{what,why}]
    card.md             short human card (data stays verbatim)
    ltm/                the local-transcript-maker root of this card (the SRT lives under it)

References: `sample:<t>` (t in seconds, 3 decimals), `cue:<n>` and `cut:<n>` (1-based). `cite` accepts a sample
time written with any number of decimals. A reference is only ever valid for the asset sha it was made from.

Instruments and what each cannot determine
    cuts   --kind screen (default) = tools/segments.py events (a scroll or a slide swap is not a cut; a transition
           event is its centre, a montage span its start); --kind camera = tools/shotstats.py hard cuts and dips.
           Both are blind to what an event IS; read the sheet.
    OCR    Windows.Media.Ocr through tools/winocr.ps1 (the route tools/screenlines.py uses). `ocr: null` on a sample
           means NOT READ (skipped, the reason is in `skipped`); `ocr: []` means read and no text found. Small or
           stylised text, vertical writing and motion blur are missed.
    cues   local-transcript-maker (`python -m ltm`, `intake` + `decode` only). The LLM correction step is never
           called; no audio or text leaves the machine. A machine transcript can be wrong where it sounds fluent:
           the decode's own `notes`/`findings` counts are copied into the card. A stretch with no speech gives no
           cues, which is not proof of silence (see silent_spans, ffmpeg silencedetect -40 dB, >= 0.5 s).
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import assets as A  # noqa: E402

SCHEMA = "footage-card/1"
LTM_REPO = Path(os.environ.get("LTM_REPO", "<ltm-repo>"))
OCR_LANGS = ("zh-Hant-TW", "zh-Hans-CN", "en-US", "ja")
SAMPLE_DEDUP_S = 0.1  # a shot-middle frame this close to a periodic sample is that sample
THUMB_W, COLS, ROWS = 240, 5, 4


class Refused(Exception):
    pass


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, **kw)


def probe(path: Path) -> dict:
    r = _run(["ffprobe", "-v", "error", "-show_entries",
              "format=duration:stream=codec_type,width,height,r_frame_rate,nb_frames", "-of", "json", str(path)])
    if r.returncode:
        raise Refused(f"ffprobe failed on {path.name}: {r.stderr.decode('utf-8', 'replace')[:200]}")
    d = json.loads(r.stdout)
    vs = [s for s in d["streams"] if s["codec_type"] == "video"]
    au = [s for s in d["streams"] if s["codec_type"] == "audio"]
    if not vs:
        raise Refused(f"{path.name} has no picture stream: a footage card reads frames (audio-only assets are not carded)")
    v = vs[0]
    n, dn = (v["r_frame_rate"].split("/") + ["1"])[:2]
    fps = float(n) / float(dn) if float(dn) else 0.0
    dur = float(d["format"].get("duration") or 0.0)
    return {"width": int(v["width"]), "height": int(v["height"]), "fps": round(fps, 3), "duration_s": round(dur, 3),
            "has_audio": bool(au)}


def tool_versions(extra: dict) -> dict:
    out = {"python": sys.version.split()[0]}
    r = _run(["ffmpeg", "-version"])
    out["ffmpeg"] = (r.stdout.decode("utf-8", "replace").splitlines() or ["?"])[0][:60]
    out.update(extra)
    return out


def file_tag(p: Path) -> str:
    return "sha256:" + hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]


# ---------- samples, cuts ----------

def find_cuts(video: Path, kind: str, duration: float, work: Path) -> tuple[list[dict], dict]:
    """Cut list [{ref,t,...}] and the tool stamp. Raises Refused when the instrument fails."""
    if kind == "screen":
        tool = REPO / "tools" / "segments.py"
        out = work / "segments"
        r = _run([sys.executable, "-X", "utf8", str(tool), str(video), "--out", str(out)])
        f = out / "segments.json"
        if r.returncode or not f.is_file():
            raise Refused("segments.py failed: " + r.stderr.decode("utf-8", "replace")[-300:])
        ev = json.loads(f.read_text(encoding="utf-8"))["events"]
        cuts = [{"t": e["start"] if e["kind"] == "span" else e["t"], "kind": e["kind"], "coverage": e["coverage"]}
                for e in ev]
        if any(e["kind"] == "span" for e in ev):
            for c, e in zip(cuts, ev):
                if e["kind"] == "span":
                    c["end"] = e["end"]
    else:
        tool = REPO / "tools" / "shotstats.py"
        out = work / "shotstats"
        r = _run([sys.executable, "-X", "utf8", str(tool), str(video), "--out", str(out)])
        f = out / "shotstats.json"
        if r.returncode or not f.is_file():
            raise Refused("shotstats.py failed: " + r.stderr.decode("utf-8", "replace")[-300:])
        shots = json.loads(f.read_text(encoding="utf-8"))["shots"]
        cuts = [{"t": s["t0"], "kind": s["starts_with"]} for s in shots[1:]]
    cuts.sort(key=lambda c: c["t"])
    for n, c in enumerate(cuts, 1):
        c["ref"] = f"cut:{n}"
        c["t"] = round(float(c["t"]), 3)
    cuts = [{"ref": c["ref"], "t": c["t"], **{k: v for k, v in c.items() if k not in ("ref", "t")}} for c in cuts]
    return cuts, {"cuts": f"{tool.name} {file_tag(tool)}"}


def plan_samples(duration: float, every: float, cuts: list[dict], fps: float) -> list[dict]:
    """Periodic times + the middle of each shot (shot = between cuts); a middle within SAMPLE_DEDUP_S of a periodic
    sample is folded into it (`why` lists both)."""
    last = max(duration - max(1.0 / (fps or 25.0), 0.04), 0.0)
    times = []
    t = 0.0
    while t <= last + 1e-9:
        times.append(round(t, 3))
        t += every
    pts = [{"t": x, "why": ["periodic"]} for x in times] if duration > 0 else [{"t": 0.0, "why": ["periodic"]}]
    bounds = [0.0] + [c["t"] for c in cuts] + [duration]
    for n in range(len(bounds) - 1):
        if duration <= 0:
            break
        mid = round(min((bounds[n] + bounds[n + 1]) / 2, last), 3)
        near = [p for p in pts if abs(p["t"] - mid) < SAMPLE_DEDUP_S]
        if near:
            near[0]["why"].append(f"shot-mid:{n + 1}")
        else:
            pts.append({"t": mid, "why": [f"shot-mid:{n + 1}"]})
    pts.sort(key=lambda p: p["t"])
    return pts


def grab(video: Path, t: float, dst: Path, max_w: int, is_image: bool) -> bool:
    vf = f"scale='min({max_w},iw)':-2"
    cmd = ["ffmpeg", "-v", "error", "-y"]
    if not is_image:
        cmd += ["-ss", f"{t:.3f}"]
    cmd += ["-i", str(video), "-frames:v", "1", "-vf", vf, str(dst)]
    r = _run(cmd)
    return r.returncode == 0 and dst.is_file() and dst.stat().st_size > 0


# ---------- contact sheets ----------

def tc(t: float) -> str:
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:05.2f}"


def _font(size):
    from PIL import ImageFont
    for f in ("C:/Windows/Fonts/msjh.ttc", "C:/Windows/Fonts/arial.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def contact_sheets(samples: list[dict], cdir: Path) -> list[str]:
    from PIL import Image, ImageDraw
    per = COLS * ROWS
    names = []
    fnt = _font(15)
    for k in range(0, len(samples), per):
        chunk = samples[k:k + per]
        thumbs = []
        for s in chunk:
            im = Image.open(cdir / s["png"]).convert("RGB")
            h = max(1, round(THUMB_W * im.height / im.width))
            thumbs.append(im.resize((THUMB_W, h)))
        th = max(t.height for t in thumbs)
        cell_h = th + 22
        rows = (len(chunk) + COLS - 1) // COLS
        sheet = Image.new("RGB", (COLS * (THUMB_W + 6) + 6, rows * (cell_h + 6) + 6), (24, 24, 24))
        d = ImageDraw.Draw(sheet)
        for i, (s, im) in enumerate(zip(chunk, thumbs)):
            x, y = 6 + (i % COLS) * (THUMB_W + 6), 6 + (i // COLS) * (cell_h + 6)
            sheet.paste(im, (x, y))
            mark = " mid" if any(w.startswith("shot-mid") for w in s["why"]) else ""
            d.text((x + 2, y + th + 2), f"{tc(s['t'])}{mark}", fill=(235, 235, 235), font=fnt)
        name = f"sheet_{k // per + 1:02d}.png"
        sheet.save(cdir / name)
        names.append(name)
    return names


# ---------- OCR ----------

def run_ocr(samples_dir: Path, lang: str) -> tuple[dict | None, str | None]:
    """{png file name: [text lines]} or (None, reason)."""
    ps = REPO / "tools" / "winocr.ps1"
    if sys.platform != "win32" or not shutil.which("powershell"):
        return None, "PowerShell / Windows.Media.Ocr unavailable on this machine"
    r = _run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps), "-Dir", str(samples_dir),
              "-Lang", lang])
    out = {}
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if line.startswith("{"):
            d = json.loads(line)
            ls = d["lines"] if isinstance(d["lines"], list) else ([d["lines"]] if d["lines"] else [])
            out[d["file"]] = [x["text"] for x in ls]
    if r.returncode and not out:
        return None, f"winocr.ps1 exited {r.returncode} for {lang}: " + r.stderr.decode("utf-8", "replace").strip()[:200]
    return out, None


# ---------- audio: silence + transcript ----------

def silent_spans(video: Path, duration: float) -> list[dict]:
    r = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-vn", "-af", "silencedetect=n=-40dB:d=0.5",
              "-f", "null", "-"])
    txt = r.stderr.decode("utf-8", "replace")
    spans, start = [], None
    for m in re.finditer(r"silence_(start|end): (-?[\d.]+)", txt):
        v = max(float(m.group(2)), 0.0)
        if m.group(1) == "start":
            start = v
        elif start is not None:
            spans.append({"start": round(start, 3), "end": round(v, 3)})
            start = None
    if start is not None:
        spans.append({"start": round(start, 3), "end": round(duration, 3)})
    return spans


def parse_srt(text: str) -> list[dict]:
    cues = []
    for block in re.split(r"\r?\n\r?\n+", text.strip()):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", lines[1] if "-->" in lines[1]
                      else lines[0])
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        body = lines[2:] if "-->" in lines[1] else lines[1:]
        cues.append({"start": round(a, 3), "end": round(b, 3), "text": " ".join(x.strip() for x in body)})
    return cues


def run_ltm(media: Path, duration: float, ltm_root: Path) -> tuple[dict | None, str | None]:
    """intake + decode through the local ltm CLI. LLM correction is a separate, consent-gated verb that is never
    called here. Returns ({cues, ltm}, None) or (None, reason)."""
    if not (LTM_REPO / "src" / "ltm").is_dir():
        return None, f"local-transcript-maker not found at {LTM_REPO} (set LTM_REPO)"
    env = dict(os.environ, PYTHONPATH=str(LTM_REPO / "src"), PYTHONIOENCODING="utf-8")
    base = [sys.executable, "-X", "utf8", "-m", "ltm", "--json", "--root", str(ltm_root)]
    try:
        r = subprocess.run(base + ["intake", str(media)], capture_output=True, env=env, timeout=120)
        if r.returncode:
            return None, "ltm intake failed: " + (r.stdout + r.stderr).decode("utf-8", "replace").strip()[:300]
        run = json.loads(r.stdout)["run"]
        r = subprocess.run(base + ["decode", run], capture_output=True, env=env, timeout=max(600, int(duration * 2)))
    except subprocess.TimeoutExpired:
        return None, "ltm timed out"
    except (ValueError, KeyError) as e:
        return None, f"ltm answered something unreadable ({e})"
    out = r.stdout.decode("utf-8", "replace")
    if r.returncode:
        return None, f"ltm decode failed (exit {r.returncode}): " + (out + r.stderr.decode("utf-8", "replace")).strip()[:400]
    d = json.loads(out)
    srt = [p for p in d.get("paths", []) if str(p).lower().endswith(".srt")]
    if not srt:
        return None, "ltm decode wrote no .srt"
    cues = parse_srt(Path(srt[0]).read_text(encoding="utf-8"))
    g = subprocess.run(["git", "-C", str(LTM_REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return {"cues": cues, "rev": d.get("rev"),
            "ltm": {"commit": g.stdout.strip() or "?", "llm_correction": "off (never called)",
                    "health": d.get("health"), "findings": d.get("findings"), "notes": d.get("notes"),
                    "degenerated_spans": d.get("degenerated_spans")}}, None


# ---------- the card ----------

def card_dir(film, asset_id) -> Path:
    return Path(film) / "assets" / f"{asset_id}.read"


def build_card(film, asset_id, every=2.0, kind="screen", ocr="zh-Hant-TW", transcript="auto", max_width=1280,
               force=False) -> dict:
    film = Path(film)
    probs = A.verify(film, asset_id)
    if probs:
        raise Refused("; ".join(probs))
    if kind not in ("screen", "camera"):
        raise Refused("--kind must be screen or camera")
    if every <= 0:
        raise Refused("--every must be positive")
    rec = A.load(film, asset_id)
    media = A.asset_file(film, asset_id)
    mk = A.media_kind(media)
    if mk not in ("video", "image"):
        raise Refused(f"{asset_id} is {mk}: a footage card reads video or still images")
    final = card_dir(film, asset_id)
    if final.exists():
        old = final / "card.json"
        old_sha = None
        if old.is_file():
            try:
                old_sha = json.loads(old.read_text(encoding="utf-8")).get("asset", {}).get("sha256")
            except ValueError:
                old_sha = None
        if old_sha != rec["sha256"] and not force:
            raise Refused(f"{final.name} exists for a different asset sha256 ({str(old_sha)[:12]} vs "
                          f"{rec['sha256'][:12]}); a new card needs --force (the old one is kept beside it)")
    info = probe(media)
    is_image = mk == "image"
    skipped = []
    stamp = {}
    tmp = final.with_name(final.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    (tmp / "samples").mkdir(parents=True)
    try:
        # cuts
        if is_image:
            cuts = []
            skipped.append({"what": "cuts", "why": "a still image has no cuts"})
        else:
            cuts, st = find_cuts(media, kind, info["duration_s"], tmp)
            stamp.update(st)
            for d in ("segments", "shotstats"):
                shutil.rmtree(tmp / d, ignore_errors=True)
        dur = 0.0 if is_image else info["duration_s"]
        plan = plan_samples(dur, every, cuts, info["fps"]) if not is_image else [{"t": 0.0, "why": ["periodic"]}]
        samples = []
        for p in plan:
            name = f"s_{p['t']:09.3f}.png"
            if not grab(media, p["t"], tmp / "samples" / name, max_width, is_image):
                skipped.append({"what": f"sample:{p['t']:.3f}", "why": "ffmpeg returned no frame"})
                continue
            samples.append({"ref": f"sample:{p['t']:.3f}", "t": p["t"], "png": f"samples/{name}", "why": p["why"],
                            "ocr": None})
        if not samples:
            raise Refused("no frame could be extracted")
        sheets = contact_sheets(samples, tmp)
        # OCR
        if ocr == "none":
            skipped.append({"what": "ocr", "why": "--ocr none"})
        else:
            got, why = run_ocr(tmp / "samples", ocr)
            if got is None:
                skipped.append({"what": "ocr", "why": why})
            else:
                stamp["ocr"] = f"Windows.Media.Ocr via tools/winocr.ps1 {file_tag(REPO / 'tools/winocr.ps1')} lang={ocr}"
                for s in samples:
                    s["ocr"] = got.get(Path(s["png"]).name)
                    if s["ocr"] is None:
                        skipped.append({"what": f"ocr:{s['ref']}", "why": "OCR returned no record for the frame"})
        # audio
        cues, spans, tr = [], [], {}
        if is_image or not info["has_audio"]:
            skipped.append({"what": "transcript", "why": "no audio stream"})
            skipped.append({"what": "silent_spans", "why": "no audio stream"})
        else:
            spans = silent_spans(media, info["duration_s"])
            if transcript == "none":
                skipped.append({"what": "transcript", "why": "--transcript none"})
            else:
                got, why = run_ltm(media, info["duration_s"], tmp / "ltm")
                if got is None:
                    skipped.append({"what": "transcript", "why": why})
                else:
                    cues = got["cues"]
                    tr = {"engine": "ltm", "rev": got["rev"], **got["ltm"]}
                    g = subprocess.run(["git", "-C", str(LTM_REPO), "rev-parse", "--short", "HEAD"],
                                       capture_output=True, text=True)
                    stamp["transcript"] = f"local-transcript-maker {g.stdout.strip()} (decode only, LLM correction off)"
        for n, c in enumerate(cues, 1):
            c["ref"] = f"cue:{n}"
        cues = [{"ref": c["ref"], "start": c["start"], "end": c["end"], "text": c["text"]} for c in cues]
        card = {"schema": SCHEMA,
                "asset": {"id": asset_id, "sha256": rec["sha256"], "file": rec["file"], "source": rec["source"],
                          "origin": rec.get("origin")},
                "created_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                "kind": "image" if is_image else kind, "duration_s": dur, "fps": info["fps"],
                "size": f"{info['width']}x{info['height']}", "has_audio": info["has_audio"],
                "params": {"every_s": every, "ocr": ocr, "transcript": transcript, "max_width": max_width},
                "samples": samples, "sheets": sheets, "cuts": cuts, "cues": cues, "silent_spans": spans,
                "transcript_run": tr, "tools": tool_versions(stamp), "skipped": skipped}
        (tmp / "card.json").write_text(json.dumps(card, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        (tmp / "card.md").write_text(render_md(card), encoding="utf-8")
        if final.exists():
            try:
                osha = json.loads((final / "card.json").read_text(encoding="utf-8"))["asset"]["sha256"]
            except (OSError, ValueError, KeyError):
                osha = "nocard"
            if osha == rec["sha256"]:  # same asset: the card is a derived file, replaced as a whole
                shutil.rmtree(final)
            else:  # another asset sha: never destroyed, kept beside the new card
                keep = base = final.with_name(f"{final.name}.old-{osha[:8]}")
                n = 1
                while keep.exists():
                    n += 1
                    keep = base.with_name(f"{base.name}-{n}")
                os.replace(final, keep)
        os.replace(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return card


def render_md(c: dict) -> str:
    a = c["asset"]
    L = [f"# 素材閱讀卡 {a['id']}", "",
         f"- sha256: `{a['sha256']}`  |  schema `{c['schema']}`  |  kind `{c['kind']}`",
         f"- 長度 {c['duration_s']} s，{c['size']}，{c['fps']} fps，聲音：{'有' if c['has_audio'] else '無'}",
         f"- 取樣 {len(c['samples'])} 張（每 {c['params']['every_s']} s ＋ 每個鏡頭的中間幀），"
         f"切點 {len(c['cuts'])}，字幕 cue {len(c['cues'])}，靜音段 {len(c['silent_spans'])}", ""]
    if c["skipped"]:
        L += ["## 沒做的部分與原因", ""] + [f"- {s['what']}: {s['why']}" for s in c["skipped"][:12]]
        if len(c["skipped"]) > 12:
            L.append(f"- … 另 {len(c['skipped']) - 12} 項，見 card.json")
        L.append("")
    L += ["## 切點", ""]
    L += [f"- `{x['ref']}` {tc(x['t'])} ({x['t']} s, {x['kind']})" for x in c["cuts"][:40]] or ["- (none)"]
    L += ["", "## 逐字稿 cue", ""]
    L += [f"- `{x['ref']}` {x['start']}-{x['end']} s: {x['text']}" for x in c["cues"][:40]] or ["- (none)"]
    L += ["", "## 畫面文字 (OCR)", ""]
    shown = 0
    for s in c["samples"]:
        if s["ocr"]:
            L.append(f"- `{s['ref']}`: " + " / ".join(s["ocr"][:3])[:140])
            shown += 1
            if shown >= 40:
                break
    if not shown:
        L.append("- (none read)")
    L += ["", f"完整資料在 card.json；contact sheet：{', '.join(c['sheets'])}。"]
    return "\n".join(L) + "\n"


# ---------- cite ----------

def parse_range(s: str) -> tuple[float, float]:
    try:
        a, b = s.split(":")
        lo, hi = float(a), float(b)
    except ValueError:
        raise Refused(f"--range wants S:E in seconds, got {s!r}")
    if not hi > lo:
        raise Refused(f"--range needs E > S, got {s!r}")
    return lo, hi


def cite(film, asset_id, refs: list[str], rng: tuple[float, float] | None = None) -> list[str]:
    """Problems with the refs; [] means every ref exists in the card (and lies inside `rng` when given)."""
    cj = card_dir(film, asset_id) / "card.json"
    if not cj.is_file():
        raise Refused(f"no card for {asset_id}: run `footage_card.py card` first")
    card = json.loads(cj.read_text(encoding="utf-8"))
    probs = A.verify(film, asset_id)
    if probs:
        raise Refused("; ".join(probs))
    if A.load(film, asset_id)["sha256"] != card["asset"]["sha256"]:
        return [f"{r}: the card is for another asset sha256 ({card['asset']['sha256'][:12]}), cite nothing from it"
                for r in refs]
    out = []
    for ref in refs:
        m = re.fullmatch(r"(sample|cue|cut):(.+)", ref)
        if not m:
            out.append(f"{ref}: not a reference (sample:<t> | cue:<n> | cut:<n>)")
            continue
        kind, v = m.groups()
        try:
            num = float(v)
        except ValueError:
            out.append(f"{ref}: {v!r} is not a number")
            continue
        if kind == "sample":
            hit = [s for s in card["samples"] if abs(s["t"] - num) < 0.0005]
            if not hit:
                out.append(f"{ref}: no such sample in the card ({len(card['samples'])} samples)")
            elif rng and not (rng[0] <= hit[0]["t"] <= rng[1]):
                out.append(f"{ref}: t={hit[0]['t']} is outside range {rng[0]}:{rng[1]}")
        else:
            if num != int(num) or num < 1:
                out.append(f"{ref}: {kind} numbers are whole numbers from 1")
                continue
            items = card["cues"] if kind == "cue" else card["cuts"]
            hit = [x for x in items if x["ref"] == f"{kind}:{int(num)}"]
            if not hit:
                out.append(f"{ref}: no such {kind} in the card ({len(items)} {kind}s)")
            elif rng:
                x = hit[0]
                if kind == "cue":
                    inside = x["start"] <= rng[1] and x["end"] >= rng[0]
                    pos = f"{x['start']}-{x['end']}"
                else:
                    inside = rng[0] <= x["t"] <= rng[1]
                    pos = f"t={x['t']}"
                if not inside:
                    out.append(f"{ref}: {pos} is outside range {rng[0]}:{rng[1]}")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="footage_card.py", description="footage reading card (work card F2)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("card", help="write <film>/assets/<id>.read/")
    c.add_argument("film")
    c.add_argument("asset_id")
    c.add_argument("--every", type=float, default=2.0, help="seconds between periodic samples (default 2)")
    c.add_argument("--kind", default="screen", choices=("screen", "camera"),
                   help="screen: cuts from segments.py events; camera: from shotstats.py (default screen)")
    c.add_argument("--ocr", default="zh-Hant-TW", help="|".join(OCR_LANGS) + "|none (default zh-Hant-TW)")
    c.add_argument("--transcript", default="auto", choices=("auto", "none"))
    c.add_argument("--max-width", type=int, default=1280, help="sample png width cap in px (default 1280)")
    c.add_argument("--force", action="store_true", help="make a new card when the asset sha differs (old one kept)")
    k = sub.add_parser("cite", help="check references against the card")
    k.add_argument("film")
    k.add_argument("asset_id")
    k.add_argument("refs", nargs="+")
    k.add_argument("--range", help="S:E seconds; a cue overlapping the range counts")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "card":
            if a.ocr != "none" and a.ocr not in OCR_LANGS:
                raise Refused(f"--ocr must be one of {', '.join(OCR_LANGS)}, none")
            card = build_card(a.film, a.asset_id, a.every, a.kind, a.ocr, a.transcript, a.max_width, a.force)
            print(f"card {card_dir(a.film, a.asset_id)}: {len(card['samples'])} samples, {len(card['cuts'])} cuts, "
                  f"{len(card['cues'])} cues, {len(card['silent_spans'])} silent spans, {len(card['skipped'])} skipped")
            for s in card["skipped"][:6]:
                print(f"  skipped {s['what']}: {s['why']}")
            return 0
        rng = parse_range(a.range) if a.range else None
        bad = cite(a.film, a.asset_id, a.refs, rng)
        for b in bad:
            print(f"bad {b}")
        if not bad:
            print(f"ok: {len(a.refs)} reference(s) in the card" + (f" and inside {a.range}" if a.range else ""))
        return 1 if bad else 0
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
