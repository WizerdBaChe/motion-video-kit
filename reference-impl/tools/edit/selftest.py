"""tools/edit controls: each claim has a known-true and a known-false input (docs/edit-route-design.md).

    python -X utf8 tools/edit/selftest.py
Exit 0 only when every control holds. About 60 s (real ffmpeg renders + beatgrid reads).
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
REPO = HERE.parents[1]

import assets as A  # noqa: E402
import beatcut as B  # noqa: E402
import edl as E  # noqa: E402
import render as R  # noqa: E402
from adapters import ComfyUIAdapter, MockAdapter, Request  # noqa: E402

RESULTS = []


def ok(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(f"[{'ok' if cond else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""), flush=True)


def ltm_absent(tr_skip):
    """A transcript skip is a SKIP only when ltm itself is not on this machine.

    Any other reason (a decode that failed, a GPU the machine cannot use, a timeout) is the engine
    path breaking, and it fails the control: on 2026-12-09 a stopped GPU turned F2-N3 into a quiet
    [skip] and F2-R1 into a pass, because both treated every transcript skip as "not installed".
    """
    return bool(tr_skip) and "not found" in tr_skip[0]["why"]


def block(name, fn, *args):
    """Run one control block; an exception inside it is one FAIL row, never the end of the run.

    2026-12-09: the GPU was stopped (code 43), F2-P4 failed correctly, then F2-P5 indexed the empty cue
    list and the IndexError ended the process -- every later control, the ComfyUI block included, never
    ran and the summary line never printed. A control that fails must leave the others standing.
    """
    import traceback
    try:
        fn(*args)
    except Exception as e:  # noqa: BLE001 - reported as a failed control, with its last frame
        last = traceback.extract_tb(e.__traceback__)[-1]
        ok(f"{name} block ran to its end", False,
           f"{type(e).__name__}: {e} at {Path(last.filename).name}:{last.lineno}")


def frames_of(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                        "stream=nb_read_frames", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip() or 0)


def comfy_controls():
    ad = ComfyUIAdapter()
    g = ad.graph(Request(asset_id="t", prompt="a red kite", kind="image", size="512x384", seed=5))
    vals = [v for n in g.values() for v in n["inputs"].values()]
    ok("P7 comfyui graph: placeholders substituted (prompt text, int seed and size), none left",
       "a red kite" in vals and 5 in vals and 512 in vals and 384 in vals
       and not any(isinstance(v, str) and v.startswith("$") for v in vals))
    try:
        ad.graph(Request(asset_id="t", prompt="x", kind="video"))
        refused = False
    except ValueError:
        refused = True
    ok("N7 comfyui adapter refuses a video request (no video model installed)", refused)
    try:
        ad._get("/system_stats")
    except OSError:
        print("[skip] P8 live ComfyUI generation: server not reachable at 127.0.0.1:8188 (start it to run this control)")
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        film = Path(td)
        (film / "assets").mkdir()
        rec = ad.generate(film, Request(asset_id="k1", prompt="a red kite in a blue sky, flat illustration",
                                        kind="image", size="512x384", seed=5))
        ok("P8 live ComfyUI image registers with workflow hash and model", not A.verify(film, "k1")
           and len(rec["params"]["workflow_sha256"]) == 64 and rec["model"].startswith("flux-2-klein"))


# ---- F2 footage reading card (docs/footage-f1-f2-workcards.md; tools/edit/footage_card.py)

REAL_MEDIA = Path("<case-media>/screen_recording_1080p.mp4")  # screen recording with speech and on-screen text (case media)
SAPI_PS1 = ("param([string]$Out,[string]$Text)\nAdd-Type -AssemblyName System.Speech\n"
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer\n$s.SetOutputToWaveFile($Out)\n"
            "$s.Speak($Text)\n$s.Dispose()\n")


def f2_ins(*args):
    """Run the card CLI exactly as a user does; (exit code, stdout, stderr)."""
    r = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "footage_card.py"), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout, r.stderr


def f2_card(film, aid):
    return json.loads((Path(film) / "assets" / f"{aid}.read" / "card.json").read_text(encoding="utf-8"))


def f2_reg(film, src, aid):
    A.register(film, src, aid, "footage", {"origin": "synthetic clip built by tools/edit/selftest.py F2", "license": "own"})


def f2_mux(video, audio, out, extra=()):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(audio), "-c:v", "copy", "-c:a", "aac",
                    *extra, "-shortest", str(out)], check=True)


def f2_fixtures(td):
    """Synthetic clips with known truth. cuts.mp4: 25 fps, textured shots of 2.0/1.6/2.4/1.0 s (cuts 2.0, 3.6, 6.0),
    no audio. screen.mp4: a UI-like page (tools/segments.py's own layout, typing and a blinking cursor) with two hard
    section swaps at 2.5 s and 6.0 s, 30 fps. text.mp4: 'HELLO WORLD 2026' held 4 s + a synthesised voice. blank.mp4: flat grey 4 s, a 440 Hz tone for
    2 s then silence."""
    import numpy as np
    from PIL import Image, ImageDraw
    sys.path.insert(0, str(REPO / "tools"))
    import shotstats as SS
    rng = np.random.default_rng(11)
    H, W, fps = 180, 320, 25
    frames = []
    for L, base in zip((2.0, 1.6, 2.4, 1.0), ((200, 60, 50), (40, 90, 200), (230, 220, 200), (60, 170, 80))):
        tex = SS._texture(rng, H, W, base)
        for k in range(int(round(L * fps))):
            f = np.roll(tex, k, axis=1).copy()
            f[60:84, (k * 3) % W:(k * 3) % W + 20] = 255
            frames.append(f)
    SS._encode(frames, fps, td / "cuts.mp4")
    import segments as SG
    n = int(8.0 * SG.FPS)
    vid = np.zeros((n, SG.H, SG.W), np.uint8)
    for i in range(n):
        t = i / SG.FPS
        vid[i] = np.clip(SG.local_motion(SG.layout(0 if t < 2.5 else (1 if t < 6.0 else 2)), t), 0, 255).astype(np.uint8)
    SG._encode(vid, td / "screen.mp4")
    img =Image.new("RGB", (640, 360), (20, 30, 90))
    d = ImageDraw.Draw(img)
    try:
        from PIL import ImageFont
        fnt = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 64)
    except OSError:
        fnt = None
    d.text((40, 140), "HELLO WORLD 2026", fill=(255, 255, 255), font=fnt)
    SS._encode([np.asarray(img)] * 40, 10, td / "text_v.mp4")
    ps1 = td / "sapi.ps1"
    ps1.write_text(SAPI_PS1, encoding="utf-8")
    speech = td / "speech.wav"
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), "-Out", str(speech),
                        "-Text", "The quick brown fox jumps over the lazy dog. This is a test of the footage card."],
                       capture_output=True)
    have_voice = r.returncode == 0 and speech.is_file()
    if have_voice:
        f2_mux(td / "text_v.mp4", speech, td / "text.mp4")
    else:
        shutil.copyfile(td / "text_v.mp4", td / "text.mp4")
    SS._encode([np.full((360, 640, 3), 128, np.uint8)] * 40, 10, td / "blank_v.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=440:d=4", "-af",
                    "volume=0:enable='gte(t,2)'", str(td / "tone.wav")], check=True)
    f2_mux(td / "blank_v.mp4", td / "tone.wav", td / "blank.mp4")
    return have_voice


def f2_controls():
    print("# F2 footage reading card")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        td = Path(td)
        film = td / "film"
        (film / "assets").mkdir(parents=True)
        have_voice = f2_fixtures(td)
        for aid in ("cuts", "screen", "text", "blank"):
            f2_reg(film, td / f"{aid}.mp4", aid)

        # cuts: known times, both instruments; a clip with no cuts reads none
        code, out, err = f2_ins("card", film, "cuts", "--kind", "camera", "--ocr", "none")
        c = f2_card(film, "cuts") if code == 0 else {"cuts": [], "samples": [], "skipped": [], "sheets": []}
        ts = [x["t"] for x in c["cuts"]]
        ok("F2-P1 camera kind: 3 cuts read within 1 frame (40 ms) of 2.0 / 3.6 / 6.0 s",
           code == 0 and len(ts) == 3 and all(abs(a - b) <= 0.04 + 1e-6 for a, b in zip(ts, (2.0, 3.6, 6.0))),
           f"exit {code} cuts={ts} {err.strip()[:120]}")
        ok("F2-P2 samples = every 2 s (0, 2, 4, 6) + each shot's middle (1.0, 2.8, 4.8, 6.5), one contact sheet",
           [s["t"] for s in c["samples"]] == [0.0, 1.0, 2.0, 2.8, 4.0, 4.8, 6.0, 6.5] and c["sheets"] == ["sheet_01.png"]
           and all((film / "assets/cuts.read" / s["png"]).is_file() for s in c["samples"]),
           str([s["t"] for s in c["samples"]]))
        code, out, err = f2_ins("card", film, "screen", "--ocr", "none")
        c2 = f2_card(film, "screen") if code == 0 else {"cuts": []}
        ts2 = [x["t"] for x in c2["cuts"]]
        ok("F2-P1b screen kind (segments.py events, default): the two section swaps (2.5, 6.0 s) read within 1 frame "
           "(33 ms); the typing and blinking cursor inside the page read no cut",
           code == 0 and len(ts2) == 2 and all(abs(a - b) <= 1 / 30 + 1e-6 for a, b in zip(ts2, (2.5, 6.0))),
           f"exit {code} cuts={ts2} {err.strip()[:120]}")
        ok("F2-N1 a no-audio clip: transcript skipped with the stated reason (no audio stream)",
           any(s["what"] == "transcript" and "no audio stream" in s["why"] for s in c2.get("skipped", [])))

        # OCR: burned-in text read (positive), blank clip empty (negative), not-read is not empty
        code, out, err = f2_ins("card", film, "text", "--ocr", "en-US", "--transcript", "none")
        t = f2_card(film, "text") if code == 0 else {"samples": [], "skipped": []}
        lines = [x for s in t["samples"] for x in (s["ocr"] or [])]
        ok("F2-P3 OCR reads the burned-in 'HELLO WORLD 2026'", any("HELLO" in x.upper() for x in lines),
           f"exit {code} lines={lines[:3]} skipped={t['skipped'][:2]}")
        code, out, err = f2_ins("card", film, "blank", "--ocr", "en-US", "--transcript", "none")
        b = f2_card(film, "blank") if code == 0 else {"samples": [], "skipped": [], "cuts": [{}]}
        ok("F2-N2 blank clip: OCR ran (not null) and found no text on any sample; no cuts",
           code == 0 and b["samples"] and all(s["ocr"] == [] for s in b["samples"]) and b["cuts"] == [],
           f"exit {code} skipped={b['skipped'][:2]}")
        code, out, err = f2_ins("card", film, "text", "--ocr", "none", "--transcript", "none", "--force")
        n = f2_card(film, "text") if code == 0 else {"samples": [], "skipped": []}
        ok("F2-N2b --ocr none: ocr is null (not read) on every sample and the reason is stated",
           code == 0 and n["samples"] and all(s["ocr"] is None for s in n["samples"])
           and any(s["what"] == "ocr" and "none" in s["why"] for s in n["skipped"]))

        # transcript: synthesised voice gives cues (positive), a tone gives none (negative), silence is reported
        if have_voice:
            code, out, err = f2_ins("card", film, "text", "--ocr", "none", "--force")
            t = f2_card(film, "text") if code == 0 else {"cues": [], "skipped": []}
            words = " ".join(x["text"] for x in t["cues"]).lower()
            tr_skip = [s for s in t["skipped"] if s["what"] == "transcript"]
            if ltm_absent(tr_skip):
                print(f"[skip] F2-P4 transcript: {tr_skip[0]['why']} (NOT DONE on this machine)")
            else:
                ok("F2-P4 voice clip: >= 1 cue, cues carry cue:n refs and the spoken words (fox / dog / test)",
                   len(t["cues"]) >= 1 and t["cues"][0]["ref"] == "cue:1"
                   and any(w in words for w in ("fox", "dog", "test")),
                   f"exit {code} cues={[x['text'] for x in t['cues']][:3]} skipped={tr_skip}")
                if t["cues"]:
                    code, out, err = f2_ins("cite", film, "text", "cue:1", "--range",
                                            f"{t['cues'][0]['end'] - 0.05}:30")
                    ok("F2-P5 a cue overlapping the range counts (range starts 0.05 s before the cue ends)",
                       code == 0, f"exit {code} {out.strip()[:100]}")
                else:
                    # P5 needs P4's cue; with none it cannot run, which is a failure, not a skip
                    ok("F2-P5 a cue overlapping the range counts (range starts 0.05 s before the cue ends)",
                       False, "not run: F2-P4 produced no cue to cite")
        else:
            print("[skip] F2-P4 voice clip transcript: no SAPI voice on this machine (NOT DONE)")
        code, out, err = f2_ins("card", film, "blank", "--ocr", "none", "--force")
        b = f2_card(film, "blank") if code == 0 else {"cues": [1], "silent_spans": [], "skipped": []}
        tr_skip = [s for s in b["skipped"] if s["what"] == "transcript"]
        if ltm_absent(tr_skip):
            print(f"[skip] F2-N3 tone clip transcript: {tr_skip[0]['why']} (NOT DONE on this machine)")
        elif tr_skip:
            ok("F2-N3 tone-only audio: transcript ran and found 0 cues", False,
               f"the transcript did not run: {tr_skip[0]['why'][:160]}")
        else:
            ok("F2-N3 tone-only audio: transcript ran and found 0 cues", code == 0 and b["cues"] == [],
               f"exit {code} cues={b['cues'][:2]}")
        sp = b["silent_spans"]
        ok("F2-N3b silent span read from 2.0 s to the end, and the 440 Hz half is not in one",
           len(sp) == 1 and abs(sp[0]["start"] - 2.0) < 0.15 and sp[0]["end"] >= 3.9, str(sp))

        # cite: positive and negative
        code, out, err = f2_ins("cite", film, "cuts", "sample:2", "sample:2.800", "cut:1", "cut:3", "--range", "0:7")
        ok("F2-P6 cite: existing refs (a sample written as 2 and as 2.800, two cuts) inside 0:7 exit 0", code == 0, out.strip())
        code, out, err = f2_ins("cite", film, "cuts", "sample:2", "cut:9", "cue:1", "sample:3.3", "nonsense")
        ok("F2-N4 cite: each bad ref is named (cut:9, cue:1, sample:3.3, nonsense), the good one is not; exit 1",
           code == 1 and all(x in out for x in ("cut:9", "cue:1", "sample:3.3", "nonsense")) and "bad sample:2:" not in out,
           f"exit {code} {out.strip()[:200]}")
        code, out, err = f2_ins("cite", film, "cuts", "sample:6", "cut:1", "--range", "0:5")
        ok("F2-N5 cite --range: sample:6 is outside 0:5 and named, cut:1 (2.0 s) is inside; exit 1",
           code == 1 and "sample:6" in out and "bad cut:1" not in out, f"exit {code} {out.strip()[:200]}")

        # refusals
        code, out, err = f2_ins("card", film, "nosuch")
        ok("F2-N6 unregistered asset refused (no provenance), nothing written",
           code == 1 and "no provenance" in err and not (film / "assets/nosuch.read").exists(), f"exit {code} {err.strip()[:120]}")
        shutil.copyfile(film / "assets/blank.mp4", td / "blank.bak")
        with open(film / "assets/blank.mp4", "ab") as f:
            f.write(b"tamper")
        code, out, err = f2_ins("card", film, "blank", "--ocr", "none", "--transcript", "none", "--force")
        ok("F2-N7 changed asset file refused (sha256 differs from provenance), even with --force", code == 1 and "sha256" in err,
           f"exit {code} {err.strip()[:120]}")
        shutil.copyfile(td / "blank.bak", film / "assets/blank.mp4")
        cj = film / "assets/blank.read/card.json"
        d = json.loads(cj.read_text(encoding="utf-8"))
        real_sha = d["asset"]["sha256"]
        d["asset"]["sha256"] = "0" * 64
        cj.write_text(json.dumps(d), encoding="utf-8")
        code, out, err = f2_ins("card", film, "blank", "--ocr", "none", "--transcript", "none")
        keep = cj.read_bytes()
        ok("F2-N8 an existing card made from another asset sha is not overwritten without --force",
           code == 1 and "--force" in err and cj.read_bytes() == keep and "0" * 12 in err, f"exit {code} {err.strip()[:160]}")
        code, out, err = f2_ins("cite", film, "blank", "sample:0")
        ok("F2-N8b cite refuses to cite from a card of another sha (bad ref line says so)",
           code == 1 and "another asset sha256" in out, f"exit {code} {out.strip()[:160]}")
        code, out, err = f2_ins("card", film, "blank", "--ocr", "none", "--transcript", "none", "--force")
        d = f2_card(film, "blank") if code == 0 else {"asset": {}}
        olds = sorted(p.name for p in (film / "assets").glob("blank.read.old-*"))
        ok("F2-P7 --force writes the new card for the real sha and keeps the old one beside it",
           code == 0 and d["asset"].get("sha256") == real_sha and olds == ["blank.read.old-00000000"], f"{olds}")

        # every script here runs with tools/edit first on sys.path, so no module may carry a standard-library name
        def shadows(folder):
            return sorted(p.stem for p in Path(folder).glob("*.py") if p.stem in sys.stdlib_module_names)
        ok("F2-N9 no module in tools/edit shadows a standard-library name", shadows(HERE) == [], f"{shadows(HERE)}")
        fake = td / "fake"
        fake.mkdir()
        (fake / "inspect.py").write_text("MARK = 1\n", encoding="utf-8")
        ok("F2-N9b control: a folder holding inspect.py is caught", shadows(fake) == ["inspect"], f"{shadows(fake)}")

        # real media: a 12 s excerpt of a case recording (screen capture with speech and on-screen text)
        if not REAL_MEDIA.is_file():
            print(f"[skip] F2-R1 real media: {REAL_MEDIA} not found (NOT DONE on this machine)")
        else:
            ex = td / "real_excerpt.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "300", "-t", "12", "-i", str(REAL_MEDIA), "-c:v", "libx264",
                            "-crf", "20", "-c:a", "aac", str(ex)], check=True)
            f2_reg(film, ex, "real")
            code, out, err = f2_ins("card", film, "real", "--every", "3", "--ocr", "en-US")
            r = f2_card(film, "real") if code == 0 else {"samples": [], "cues": [], "skipped": [], "cuts": []}
            txt = " ".join(x for s in r["samples"] for x in (s["ocr"] or [])).lower()
            tr_skip = [s for s in r["skipped"] if s["what"] == "transcript"]
            if ltm_absent(tr_skip):
                print(f"[skip] F2-R1 real media transcript: {tr_skip[0]['why']} (NOT DONE on this machine)")
            cues_ok = ltm_absent(tr_skip) or len(r["cues"]) >= 1
            ok("F2-R1 real screen recording (12 s excerpt): >= 4 samples, a sheet, OCR reads on-screen words, "
               "speech gives >= 1 cue", code == 0 and len(r["samples"]) >= 4 and r["sheets"] and cues_ok
               and any(w in txt for w in ("git", "agents", "codex")),
               f"exit {code} samples={len(r['samples'])} cuts={len(r['cuts'])} cues={len(r['cues'])} ocr={txt[:80]!r}")
# ---- F1 footage into films: derived frames, footage.js, derived audio, mix (work card F1)
import time  # noqa: E402
import wave as _wave  # noqa: E402

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import derive as DV  # noqa: E402
import mix as MX  # noqa: E402

F1_REAL = Path("<case-media>/talk_720p.mp4")
F1_SR = 48000
F1_W, F1_H, F1_N = 320, 180, 60


def f1_sync_frame(k):
    """Frame k of the synthetic clip: grey level and a moving bar both depend on k, the top row holds k in 16 binary
    blocks (decodes from a lossy render), so a frame is identified by content, never by its position."""
    f = np.zeros((F1_H, F1_W, 3), np.uint8)
    f[:, :, :] = 60 + 2 * k
    x = (k * 12) % (F1_W - 40)
    f[60:120, x:x + 40] = 255
    for b in range(16):
        f[0:16, b * 16:(b + 1) * 16] = 255 if (k >> b) & 1 else 0
    return f


def f1_decode_index(img):
    return sum((1 << b) for b in range(16) if img[8, b * 16 + 8, :].mean() > 128)


def f1_write_wav(path, arr):
    with _wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(F1_SR)
        w.writeframes(np.asarray(arr, dtype="<i2").tobytes())


def f1_read_wav(path):
    with _wave.open(str(path), "rb") as w:
        assert w.getnchannels() == 2 and w.getsampwidth() == 2 and w.getframerate() == F1_SR
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2).copy()


def f1_make_sync_mp4(path, wav=None):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{F1_W}x{F1_H}", "-r", "30",
           "-i", "-"]
    if wav:
        cmd += ["-i", str(wav)]
    cmd += ["-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p"]
    cmd += ["-c:a", "aac", "-b:a", "192k"] if wav else []
    cmd += ["-t", f"{F1_N / 30}", str(path)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for k in range(F1_N):
        p.stdin.write(f1_sync_frame(k).tobytes())
    p.stdin.close()
    p.wait()


def f1_read_frame(path, n, w, h):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"select=eq(n\\,{n})", "-fps_mode", "passthrough",
                        "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3).astype(np.int16)


def f1_mad(a, b):
    return float(np.abs(a.astype(np.int16) - b.astype(np.int16)).mean())


def f1_refuses(fn, needle):
    try:
        fn()
    except (DV.Refused, MX.Refused) as e:
        return needle in str(e), str(e)[:160]
    return False, "no refusal"


F1_PAGE = """<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#000}canvas{display:block}</style>
<canvas id="c" width="%(W)d" height="%(H)d"></canvas>
<script src="footage.js"></script>
<script>
const cv = document.getElementById('c'), ctx = cv.getContext('2d');
const clip = Footage.load('footage/%(clip)s.frames.json');
%(still_load)s
const T0 = %(t0)s, SHIFT = %(shift)s;
window.__ready = Footage.ready();
window.__setTime = function (t) {
  ctx.fillStyle = '#000'; ctx.fillRect(0, 0, cv.width, cv.height);
  if (t >= T0 - 1e-9) { const im = clip.frameAt(t - T0 + SHIFT); if (im) ctx.drawImage(im, 0, 0, cv.width, cv.height); }
  %(still_draw)s
};
</script>
"""


def f1_page(page_dir, film, clip, W, H, t0=0.5, shift=0.0, still=None):
    page_dir.mkdir(parents=True, exist_ok=True)
    DV.install_js(page_dir)
    DV.install_frames(film, clip, page_dir)
    sl, sd = "", ""
    if still:
        DV.install_frames(film, still, page_dir)
        sl = f"const still = Footage.load('footage/{still}.frames.json');"
        sd = "const s = still.frameAt(999); if (s) ctx.drawImage(s, 240, 130, 64, 36);"
    (page_dir / "index.html").write_text(F1_PAGE % {"W": W, "H": H, "clip": clip, "still_load": sl, "still_draw": sd,
                                                  "t0": t0, "shift": shift}, encoding="utf-8")
    return page_dir / "index.html"


def f1_render(page, dur, W, H, audio=None):
    out = page.parent / "out.mp4"
    cmd = [sys.executable, "-X", "utf8", str(REPO / "tools/filmkit/render.py"), str(page), "-o", str(out),
           "--duration", str(dur), "--size", f"{W}x{H}", "--fps", "30", "--json"]
    if audio:
        cmd += ["--audio", str(audio)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    try:
        doc = json.loads(r.stdout)
    except ValueError:
        doc = {"stdout": r.stdout[-400:], "stderr": r.stderr[-400:]}
    return out, r.returncode, doc


def f1_controls(td):
    film = td / "f1film"
    (film / "assets").mkdir(parents=True)
    own = {"origin": "synthetic, tools/edit/selftest.py", "license": "own"}
    # synthetic sources: a sync clip with an AAC impulse at 0.5 s, the same impulse as a wav, silence, a PNG screenshot
    imp = np.zeros((2 * F1_SR, 2), dtype=np.int16)
    imp[F1_SR // 2, :] = 16000
    f1_write_wav(td / "imp.wav", imp)
    f1_write_wav(td / "sil.wav", np.zeros((2 * F1_SR, 2), dtype=np.int16))
    f1_make_sync_mp4(td / "sync.mp4", wav=td / "imp.wav")
    shot = np.zeros((36, 64, 3), np.uint8)
    shot[:, :] = (200, 30, 160)
    shot[16:20, :] = 255
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "64x36", "-i", "-",
                    "-frames:v", "1", str(td / "shot.png")], input=shot.tobytes(), check=True)
    A.register(film, td / "sync.mp4", "clipa", "footage", own)
    A.register(film, td / "imp.wav", "impw", "footage", own)
    A.register(film, td / "sil.wav", "sil", "footage", own)
    A.register(film, td / "shot.png", "still1", "footage", own)
    src_mp4 = film / "assets/clipa.mp4"

    # -- frames: derive, manifest, verify
    rec = DV.derive_frames(film, "clipa", fps=30, in_s=0.5, out_s=1.5)
    man = json.loads((film / "assets/clipa.frames.json").read_text(encoding="utf-8"))
    ok("F1-P1 derive frames: 30 frames at the film fps, manifest source sha equals the provenance sha, verify clean",
       rec["count"] == 30 and len(list((film / "assets/clipa.frames").glob("*.jpg"))) == 30
       and man["source_sha256"] == A.load(film, "clipa")["sha256"] and man["fps"] == 30 and man["in_s"] == 0.5
       and not DV.verify_frames(film, "clipa"), f"{man['size']} {man['kind']}")
    ok("F1-P1b same request again is a no-op ('unchanged')", DV.derive_frames(film, "clipa", fps=30, in_s=0.5,
                                                                         out_s=1.5)["status"] == "unchanged")
    for name, fn, needle in [
        ("F1-N1a out beyond the source duration", lambda: DV.derive_frames(film, "clipa", fps=30, out_s=3.0),
         "beyond the source duration"),
        ("F1-N1b in >= out", lambda: DV.derive_frames(film, "clipa", fps=30, in_s=1.0, out_s=0.5), "must be below"),
        ("F1-N1c unregistered asset", lambda: DV.derive_frames(film, "nope", fps=30), "no provenance file"),
        ("F1-N1d existing folder with a different request, no --force",
         lambda: DV.derive_frames(film, "clipa", fps=30, in_s=0.5, out_s=1.6), "does not match this request"),
        ("F1-N1e a video without --fps", lambda: DV.derive_frames(film, "clipa", in_s=0.5, out_s=1.5), "needs --fps"),
        ("F1-N1f out not whole frames", lambda: DV.derive_frames(film, "clipa", fps=30, in_s=0.0, out_s=0.51),
         "not whole frames"),
        ("F1-N1g a still given --fps", lambda: DV.derive_frames(film, "still1", fps=30), "takes no --fps"),
    ]:
        good, msg = f1_refuses(fn, needle)
        ok(f"{name} refused with its reason in the text", good, msg)
    with open(src_mp4, "ab") as f:
        f.write(b"x")
    good, msg = f1_refuses(lambda: DV.derive_frames(film, "clipa", fps=30, in_s=0.5, out_s=1.5, force=True),
                           "sha256 differs from provenance")
    ok("F1-N2 provenance sha mismatch (source changed after registration) refuses even with --force", good, msg)
    with open(src_mp4, "r+b") as f:
        f.seek(-1, 2)
        f.truncate()
    ok("F1-P2 source restored: verify clean again", not DV.verify_frames(film, "clipa"))
    f0 = film / "assets/clipa.frames/00007.jpg"
    keep = f0.read_bytes()
    f0.unlink()
    probs = DV.verify_frames(film, "clipa")
    ok("F1-N3 verify finds a missing frame (gap)", any("gap in frames" in p and "00007.jpg" in p for p in probs), str(probs)[:140])
    f0.write_bytes(keep + b"\0")
    probs = DV.verify_frames(film, "clipa")
    ok("F1-N4 verify finds a changed frame file", any("differ from the manifest list sha256" in p for p in probs), str(probs)[:140])
    f0.write_bytes(keep)
    ok("F1-P3 frame restored: verify clean again", not DV.verify_frames(film, "clipa"))
    rec = DV.derive_frames(film, "clipa", fps=30, in_s=0.5, out_s=1.6, force=True)
    ok("F1-P4 --force re-derives a different request (33 frames) and verify is clean", rec["count"] == 33 and not
       DV.verify_frames(film, "clipa"))
    DV.derive_frames(film, "clipa", fps=30, in_s=0.5, out_s=1.5, force=True)
    st = DV.derive_frames(film, "still1")
    sm = json.loads((film / "assets/still1.frames.json").read_text(encoding="utf-8"))
    ok("F1-P5 a screenshot is a one-frame sequence (count 1, kind still, no fps range)",
       st["count"] == 1 and sm["kind"] == "still" and sm["fps"] is None and sm["in_s"] is None
       and not DV.verify_frames(film, "still1"))

    # -- page helper: install-js and a real filmkit render, frame-exact
    pg = td / "page_a"
    index = f1_page(pg, film, "clipa", F1_W, F1_H, t0=0.5, still="still1")
    ok("F1-P6 install-js copies footage.js unchanged into the page folder",
       A.sha256(pg / "footage.js") == A.sha256(HERE / "web/footage.js"))
    good, msg = f1_refuses(lambda: DV.install_js(td / "no_such_page"), "does not exist")
    ok("F1-N5 install-js into a missing folder refused", good, msg)
    out, code, doc = f1_render(index, 2.0, F1_W, F1_H)
    ok("F1-P7 filmkit renders the footage page (published: exit 0, 2 or 3)", code in (0, 2, 3) and out.is_file(),
       f"exit {code} {str(doc)[:200] if code not in (0, 2, 3) else ''}")
    if out.is_file():
        rows = []
        for fi, j in ((15, 0), (30, 15), (44, 29)):
            k = 15 + j                                        # derived frame j = source frame 15 + j
            r = f1_read_frame(out, fi, F1_W, F1_H)
            got = f1_decode_index(r)
            m0 = f1_mad(r, f1_read_frame(src_mp4, k, F1_W, F1_H))
            mn = min(f1_mad(r, f1_read_frame(src_mp4, k - 1, F1_W, F1_H)), f1_mad(r, f1_read_frame(src_mp4, k + 1, F1_W, F1_H)))
            rows.append((fi, k, got, round(m0, 2), round(mn, 2)))
        ok("F1-P8 render frames at the clip's first, middle and last frame show source frames k (decoded index) and match "
           "source k, not k+-1 (mean abs diff)", all(g == k and m0 < 6 and mn > 2 * m0 for _, k, g, m0, mn in rows),
           "film frame, source k, decoded, mad(k), mad(k+-1): " + str(rows))
        late = f1_decode_index(f1_read_frame(out, 55, F1_W, F1_H))
        ok("F1-P9 after the last frame the helper clamps (film frame 55 still shows the last source frame 44)", late == 44, f"decoded {late}")
        pix = f1_read_frame(out, 30, F1_W, F1_H)[130 + 8, 240 + 10]       # above the screenshot's white stripe (rows 16-19)
        ok("F1-P10 a still helper drew the screenshot in the corner (magenta pixel)", abs(int(pix[0]) - 200) < 12 and abs(int(pix[1]) - 30) < 12,
           str(pix.tolist()))
    # negative control: the same page asked for the next frame must read as off by one (the gate can fail)
    pg2 = td / "page_shift"
    idx2 = f1_page(pg2, film, "clipa", F1_W, F1_H, t0=0.5, shift=1 / 30)
    out2, code2, _ = f1_render(idx2, 2.0, F1_W, F1_H)
    if out2.is_file():
        r = f1_read_frame(out2, 30, F1_W, F1_H)
        got = f1_decode_index(r)
        ok("F1-N6 negative control: a page one frame ahead reads source k+1 (decoded 31, not 30) so the gate would fail it",
           got == 31, f"decoded {got}")
    else:
        ok("F1-N6 negative control page rendered", False, f"exit {code2}")

    # -- audio: derive
    ar = DV.derive_audio(film, "impw")
    ok("F1-P11 derive audio: 48 kHz wav with the source sha in a sidecar, 2.000 s exactly, verify clean",
       ar["samples"] == 2 * F1_SR and ar["sample_rate"] == 48000 and ar["source_sha256"] == A.load(film, "impw")["sha256"]
       and not DV.verify_audio(film, "impw"))
    DV.derive_audio(film, "clipa")
    DV.derive_audio(film, "sil")
    good, msg = f1_refuses(lambda: DV.derive_audio(film, "still1"), "carries no audio")
    ok("F1-N7a audio of a still refused", good, msg)
    good, msg = f1_refuses(lambda: DV.derive_audio(film, "impw", in_s=0.0, out_s=5.0), "beyond the source duration")
    ok("F1-N7b audio range beyond the source refused", good, msg)

    # -- mix
    t = np.arange(4 * F1_SR) / F1_SR
    tone = (0.3 * 32768 * np.sin(2 * np.pi * 220 * t)).astype(np.int16)
    base = np.stack([tone, tone], axis=1)
    (film / "voice").mkdir()
    f1_write_wav(film / "voice/narration.wav", base)

    def run_mix(name, clips, **kw):
        plan = film / f"{name}.plan.json"
        plan.write_text(json.dumps({"base": "voice/narration.wav", "clips": clips}), encoding="utf-8")
        out = td / f"{name}.wav"
        rec = MX.mix(film, plan, out, force=True, **kw)
        return out, rec

    def impulse_at(out):
        y = f1_read_wav(out).astype(np.int32)
        b = np.pad(base.astype(np.int32), ((0, max(0, len(y) - len(base))), (0, 0)))[:len(y)]
        return int(np.argmax(np.abs(y - b).max(axis=1)))

    target = int(round(2.0 * F1_SR))
    for tag, aid in (("wav source", "impw"), ("mp4 AAC source", "clipa")):
        out, _ = run_mix("imp_" + aid, [{"asset": aid, "at": 1.5, "in": 0.0, "out": 2.0}])
        off = impulse_at(out) - target
        ok(f"F1-P12 impulse at=2.000 s lands within 1 ms of 2.000 s ({tag})", abs(off) <= 48, f"offset {off} samples = {off / 48:.3f} ms")
    out, _ = run_mix("imp_shift", [{"asset": "impw", "at": 1.52, "in": 0.0, "out": 2.0}])
    off = impulse_at(out) - target
    ok("F1-N8 negative control: an impulse placed 20 ms late reads outside the 1 ms bound", abs(off) > 48, f"offset {off / 48:.3f} ms")

    dur_plan = [{"asset": "sil", "at": 1.0, "in": 0.0, "out": 2.0, "duck_base_db": -12, "fade_s": 0.05}]
    out, _ = run_mix("duck", dur_plan)
    y = f1_read_wav(out)
    a, b = int(1.1 * F1_SR), int(2.9 * F1_SR)
    rms = lambda x: float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))
    delta = 20 * np.log10(rms(y[a:b]) / rms(base[a:b]))
    outside = np.array_equal(y[:int(1.0 * F1_SR)], base[:int(1.0 * F1_SR)]) and np.array_equal(y[int(3.0 * F1_SR):], base[int(3.0 * F1_SR):])
    ok("F1-P13 duck_base_db -12 lowers the base by 12 dB inside the clip span (RMS) and leaves every sample outside it identical",
       abs(delta + 12) < 0.1 and outside, f"inside {delta:.3f} dB; outside identical {outside}")
    out, _ = run_mix("noduck", [{"asset": "sil", "at": 1.0, "in": 0.0, "out": 2.0}])
    y = f1_read_wav(out)
    delta0 = 20 * np.log10(rms(y[a:b]) / rms(base[a:b]))
    ok("F1-N9 negative control: the same clip without duck_base_db leaves the base level unchanged (0 dB)", abs(delta0) < 0.01, f"{delta0:.4f} dB")
    out, rec = run_mix("muted", [])
    with _wave.open(str(out), "rb") as w1, _wave.open(str(film / "voice/narration.wav"), "rb") as w2:
        same = w1.readframes(w1.getnframes()) == w2.readframes(w2.getnframes())
    ok("F1-P14 default mute: a plan without clips returns the base bit-identical (a footage asset not in the plan is silent)", same)

    plan_fn = lambda clips: (lambda: run_mix("refuse", clips))
    for name, clips, needle in [
        ("F1-N10a unknown asset", [{"asset": "ghost", "at": 0, "in": 0, "out": 1}], "unknown asset 'ghost'"),
        ("F1-N10b clip past its source (derived audio is 2 s)", [{"asset": "impw", "at": 0, "in": 0.0, "out": 5.0}], "past its source"),
        ("F1-N10c overlapping clips without gains", [{"asset": "impw", "at": 0.0, "in": 0, "out": 2.0},
                                                    {"asset": "impw", "at": 1.0, "in": 0, "out": 2.0}], "must state gain_db"),
        ("F1-N10d overlapping clips with only one gain", [{"asset": "impw", "at": 0.0, "in": 0, "out": 2.0, "gain_db": -6},
                                                         {"asset": "impw", "at": 1.0, "in": 0, "out": 2.0}], "clips[1] do not"),
        ("F1-N10e positive duck", [{"asset": "sil", "at": 0.0, "in": 0, "out": 1.0, "duck_base_db": 3}], "must be <= 0"),
    ]:
        good, msg = f1_refuses(plan_fn(clips), needle)
        ok(f"{name} refused with its reason in the text", good, msg)
    # missing derived audio: register a video whose audio was never derived
    A.register(film, td / "sync.mp4", "clipb", "footage", own)
    good, msg = f1_refuses(plan_fn([{"asset": "clipb", "at": 0, "in": 0, "out": 1}]), "missing derived audio")
    ok("F1-N10f missing derived audio refused (names derive.py audio)", good, msg)
    out, rec = run_mix("overlap_ok", [{"asset": "impw", "at": 0.0, "in": 0, "out": 2.0, "gain_db": -6},
                                      {"asset": "impw", "at": 1.0, "in": 0, "out": 2.0, "gain_db": -6}])
    ok("F1-P15 overlapping clips that both state gain_db mix", len(rec["clips"]) == 2)
    # peak: hot clip refuses with the trim, applying the trim passes
    hot = [{"asset": "impw", "at": 0.0, "in": 0, "out": 2.0, "gain_db": 20}]
    try:
        run_mix("hot", hot)
        msg = "no refusal"
    except MX.Refused as e:
        msg = str(e)
    import re as _re
    mt = _re.search(r"trim by at least ([0-9.]+) dB", msg)
    ok("F1-N11 an output over 0 dBFS is refused and the text names the trim in dB", "would clip" in msg and mt is not None, msg[:160])
    if mt:
        trimmed = [dict(hot[0], gain_db=20 - float(mt.group(1)) - 0.02)]
        o2, r2 = run_mix("hot_trimmed", trimmed)
        ok("F1-P16 the same plan with the named trim applied mixes (peak <= 0 dBFS)", r2["peak_dbfs"] is not None and r2["peak_dbfs"] <= 0.0,
           f"peak {r2['peak_dbfs']:.2f} dBFS")
    with open(film / "assets/impw.wav", "ab") as f:
        f.write(b"\0")
    good, msg = f1_refuses(plan_fn([{"asset": "impw", "at": 0, "in": 0, "out": 1}]), "sha256 differs")
    ok("F1-N12 a source changed after derivation refuses the mix (stale derived audio)", good, msg)
    with open(film / "assets/impw.wav", "r+b") as f:
        f.seek(-1, 2)
        f.truncate()
    ok("F1-P17 mix.json records every input sha", all(k in rec for k in ("plan_sha256", "base", "assets", "out_sha256"))
       and rec["base"]["sha256"] == A.sha256(film / "voice/narration.wav") and bool(rec["assets"])
       and rec["assets"][0]["source_sha256"] == A.load(film, "impw")["sha256"])

    # -- timeline: the schema and the validator know asset kind footage
    sys.path.insert(0, str(REPO / "tools/timeline"))
    from _tl import model as TLM  # noqa: E402
    schema = json.loads((REPO / "tools/timeline/film.timeline.schema.json").read_text(encoding="utf-8"))
    enum = schema["$defs"]["asset"]["properties"]["kind"]["enum"]
    v = TLM._V()
    TLM._assets(v, [{"id": "cam1", "kind": "footage", "path": "assets/cam1.mp4", "license": "own"}])
    ok("F1-P18 timeline: asset kind footage validates and is in the schema enum (which equals the validator's list)",
       not v.rows and "footage" in enum and set(enum) == set(TLM.ASSET_KINDS), str([r.get("measured") for r in v.rows]))
    v = TLM._V()
    TLM._assets(v, [{"id": "cam1", "kind": "footag", "path": "assets/cam1.mp4"}])
    ok("F1-N13 timeline: a misspelt kind still fails and the row names the kind", any("footag" in str(r.get("measured")) for r in v.rows) and "footag" not in enum)

    f1_real_control(td)


def f1_real_control(td):
    """Real media: a case video with speech stands in for an author recording (card F1 item 5)."""
    if not F1_REAL.is_file():
        print(f"[skip] F1-R real-media control: {F1_REAL} not found (the MediaGrabbed store is not on this machine)")
        return
    film = td / "f1real"
    (film / "assets").mkdir(parents=True)
    A.register(film, F1_REAL, "talk", "footage", {"origin": "a case video (test stand-in for an author recording)",
                                                  "license": "unknown, test input only, never shipped"})
    W, H = 720, 1280
    t0 = time.time()
    DV.derive_frames(film, "talk", fps=30, in_s=2.0, out_s=5.0)
    DV.derive_audio(film, "talk", in_s=2.0, out_s=5.0)
    d_s = time.time() - t0
    n_files = len(list((film / "assets/talk.frames").glob("*.jpg")))
    mb = sum(p.stat().st_size for p in (film / "assets/talk.frames").glob("*.jpg")) / 1e6
    sp = f1_read_wav_any(film / "assets/talk.audio.wav")
    ok("F1-R1 real clip: 90 frames derived at 720x1280 and 3.000 s of 48 kHz audio that is not silent (speech)",
       n_files == 90 and sp.shape[0] == 3 * F1_SR and np.abs(sp).max() > 0.05, f"{n_files} jpg {mb:.1f} MB, audio peak {np.abs(sp).max():.3f}, derive {d_s:.1f} s")
    t = np.arange(3 * F1_SR) / F1_SR
    nar = (0.15 * 32768 * np.sin(2 * np.pi * 180 * t)).astype(np.int16)
    (film / "voice").mkdir()
    f1_write_wav(film / "voice/narration.wav", np.stack([nar, nar], axis=1))
    plan = film / "mix.plan.json"
    plan.write_text(json.dumps({"base": "voice/narration.wav", "clips": [
        {"asset": "talk", "at": 0.0, "in": 2.0, "out": 5.0, "gain_db": -3, "duck_base_db": -9, "fade_s": 0.05}]}), encoding="utf-8")
    mixed = td / "real_mix.wav"
    rec = MX.mix(film, plan, mixed, force=True)
    pg = td / "page_real"
    pg.mkdir()
    DV.install_js(pg)
    DV.install_frames(film, "talk", pg)
    (pg / "index.html").write_text(F1_PAGE % {"W": W, "H": H, "clip": "talk", "still_load": "", "still_draw": "", "t0": 0, "shift": 0},
                                   encoding="utf-8")
    out, code, doc = f1_render(pg / "index.html", 3.0, W, H, audio=mixed)
    rj = {}
    try:
        rj = json.loads((pg / "render.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    timing = rj.get("timings_s") or rj.get("last_success", {}).get("timings_s")
    ok("F1-R2 filmkit publishes the 3 s real-footage page with the mix as --audio (exit 0, 2 or 3)", code in (0, 2, 3) and out.is_file(),
       f"exit {code}; mix peak {rec['peak_dbfs']:.2f} dBFS; timing {timing}")
    if out.is_file():
        derived = [np.asarray(Image.open(film / f"assets/talk.frames/{j:05d}.jpg").convert("RGB"), dtype=np.int16)
                   for j in range(90)]
        res = []
        for j in (0, 45, 89):
            r = f1_read_frame(out, j, W, H)
            m0 = f1_mad(r, derived[j])
            nb = [f1_mad(r, derived[x]) for x in (j - 1, j + 1) if 0 <= x < 90]
            res.append((j, round(m0, 2), round(min(nb), 2)))
        ok("F1-R3 real footage: render frames 0, 45, 89 match derived frames j (mean abs diff) at least as well as j+-1",
           all(m0 <= mn + 1e-9 and m0 < 8 for _, m0, mn in res), "frame, mad(j), min mad(j+-1): " + str(res))
        chk = subprocess.run([sys.executable, "-X", "utf8", str(REPO / "tools/filmkit/check.py"), str(out), "--duration", "3.0",
                              "--size", f"{W}x{H}", "--audio-expected", "yes", "--json"], capture_output=True, text=True, encoding="utf-8")
        try:
            cd = json.loads(chk.stdout)
            summ = cd.get("summary")
            blocking = [x.get("id") for x in cd.get("rows", []) if x.get("verdict") == "blocking" or x.get("bucket") == "blocking"]
        except ValueError:
            summ, blocking = chk.stdout[-300:], ["unparsed"]
        print(f"[info] F1-R4 filmkit check.py on the real-footage render: exit {chk.returncode}; blocking {blocking}; summary {summ}")
        ok("F1-R4 filmkit check.py on the real-footage render has no blocking row", chk.returncode in (0, 3) and not blocking, f"exit {chk.returncode}")
    print(f"[info] F1-R mix: peak {rec['peak_dbfs']:.2f} dBFS, {rec['duration_s']:.3f} s; derived frames {mb:.1f} MB")


def f1_read_wav_any(path):
    """float32 (n, 2) of any wav (the derived audio is 32-bit float)."""
    return MX.load_f32(path)


# ---- end F1


def light_layer_controls():
    """gen_route light-layers (user 2026-12-12): tools/edit/light_layers.py synthetic + end-to-end controls."""
    import subprocess
    r = subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).resolve().parent / "light_layers.py"), "--selftest"],
                       capture_output=True, text=True, encoding="utf-8")
    ok("LL light layers recover each light, refuse a shifted edit and a wrong role", r.returncode == 0,
       (r.stdout or r.stderr).strip()[-300:])


def colour_controls(film, td):
    """One flat colour from an image and from two undeclared videos comes back the same, read by the tag the file carries."""
    from _fk.probe import probe
    from PIL import Image
    want, srcs = (220, 30, 30), {}
    Image.new("RGB", (1280, 720), want).save(td / "red.png")
    srcs["c_img"] = td / "red.png"
    for name, h, m in (("c_hd", 720, "bt709"), ("c_sd", 360, "bt601")):
        srcs[name] = td / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", "1", "-r", "30", "-i", str(td / "red.png"), "-vf",
                        f"scale=-2:{h}:out_color_matrix={m}:out_range=tv,format=yuv420p,setparams=colorspace=unknown",
                        "-c:v", "libx264", str(srcs[name])], check=True)
    tl = E.new("colour", 30)
    for name, p in srcs.items():
        A.register(film, p, name, "footage", {"origin": "selftest flat colour", "license": "own"})
        E.add_clip(tl, film, name, 0, 15)
    E.save(tl, film / "edit/colour.otio")
    out = film / "build/colour.mp4"
    R.render(film, film / "edit/colour.otio", out, size="1280x720", check=False)
    tag = probe(out, time.monotonic() + 30).color
    got = {}
    for i, name in enumerate(srcs):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(i * 0.5 + 0.2), "-i", str(out), "-frames:v", "1", "-vf",
                              "scale=in_color_matrix=bt709:in_range=tv,format=rgb24", "-f", "rawvideo", "-"],
                             capture_output=True).stdout
        mid = (360 * 1280 + 640) * 3
        got[name] = tuple(raw[mid:mid + 3])
    ok("P-CLR the file declares BT.709 and an image, an undeclared HD and an undeclared SD video keep their red",
       tag == "bt709" and all(len(c) == 3 and max(abs(a - b) for a, b in zip(c, want)) <= 4 for c in got.values()),
       f"tag {tag} {got}")


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        td = Path(td)
        film = td / "film"
        (film / "assets").mkdir(parents=True)
        wav = td / "beat120.wav"
        subprocess.run([sys.executable, "-X", "utf8", str(REPO / "tools/make_beat_track.py"), "--bpm", "120",
                        "--bars", "8", "--offset", "0.5", "--out", str(wav)], check=True, capture_output=True)
        A.register(film, wav, "music", "footage", {"origin": "tools/make_beat_track.py --bpm 120 --bars 8 --offset 0.5",
                                                   "license": "own"})
        mock = MockAdapter()
        for k in range(1, 5):
            mock.generate(film, Request(asset_id=f"g{k}", prompt=f"test clip {k}", seconds=4, seed=k))

        # Provenance gate
        ok("P1 generated asset carries prompt, seed, adapter", not A.verify(film, "g1")
           and A.load(film, "g1")["seed"] == 1 and A.load(film, "g1")["adapter"] == "mock")
        try:
            A.register(film, film / "assets/g1.mp4", "bad", "generated", {
                "provider": "x", "model": "m", "prompt": "", "seed": None, "params": {}, "cost": None, "job_id": None,
                "adapter": "x", "adapter_version": "0", "inputs": []})
            refused = False
        except ValueError:
            refused = True
        ok("N1 generated asset with an empty prompt is refused at registration", refused)
        # gen_route run setting (user ruling 2026-12-08, timeline TV-25)
        mock.generate(film, Request(asset_id="gi1", prompt="object on green", kind="image", size="64x64", seed=3,
                                    params={"gen_route": {"route": "cutout-green"}}))
        ok("P-GR generated image records params.gen_route", A.load(film, "gi1")["params"].get("gen_route")
           == {"route": "cutout-green"})
        bad = []
        mock.generate(film, Request(asset_id="gi3", prompt="alley, near lamp off", kind="image", size="64x64", seed=5,
                                    params={"gen_route": {"route": "light-layers", "set": "alley", "role": "off",
                                                          "light": "near"}}))
        ok("P-GR light-layers off edit with set/role/light is accepted (user 2026-12-12)",
           A.load(film, "gi3")["params"]["gen_route"]["light"] == "near")
        for gr in ({"route": "sticker"}, {"route": "native-ground"},
                   {"route": "light-layers", "set": "alley", "role": "off"},
                   {"route": "cutout-green", "set": "alley"}):
            try:
                mock.generate(film, Request(asset_id="gi2", prompt="x", kind="image", size="64x64", seed=4,
                                            params={"gen_route": gr}))
                bad.append(False)
            except ValueError:
                bad.append(True)
        ok("N-GR unknown route / native-ground without ground / light-layers off without light / set on a non-layer "
           "route are refused before any file", len(bad) == 4 and all(bad)
           and not (film / "assets" / "gi2.provenance.json").exists(), str(bad))
        ok("N1b refused registration leaves no file", not (film / "assets/bad.mp4").exists())

        shutil.copyfile(film / "assets/g2.mp4", td / "g2.bak")
        with open(film / "assets/g2.mp4", "ab") as f:
            f.write(b"tamper")
        ok("N2 a file changed after registration fails verify", any("sha256" in p for p in A.verify(film, "g2")))
        shutil.copyfile(td / "g2.bak", film / "assets/g2.mp4")
        ok("P2 restored file verifies again", not A.verify(film, "g2"))

        # Plain EDL render: exact frame count, OTIO round trip
        tl = E.new("plain", 30)
        for k in (1, 2, 3):
            E.add_clip(tl, film, f"g{k}", 0, 45)
        E.save(tl, film / "edit/plain.otio")
        pl, probs = E.plan(E.read(film / "edit/plain.otio"), film)
        ok("P3 OTIO round trip keeps 3 clips and 135 frames", not probs and pl["total_frames"] == 135, str(probs))
        rec = R.render(film, film / "edit/plain.otio", film / "build/plain.mp4", size="640x360")
        n = frames_of(film / "build/plain.mp4")
        ok("P4 rendered plain EDL has exactly 135 frames", n == 135, f"{n} frames")
        ok("P4b filmkit check ran with no blocking row", rec["check"] and rec["check"]["exit"] == 0,
           json.dumps(rec["check"])[:300])

        colour_controls(film, td)

        pp = A.prov_path(film, "g3")
        pp.rename(td / "g3.prov")
        try:
            R.render(film, film / "edit/plain.otio", film / "build/never.mp4", size="640x360", check=False)
            refused = False
        except R.Refused as e:
            refused = "g3" in str(e)
        ok("N3 render refuses an EDL whose asset has no provenance, before ffmpeg", refused
           and not (film / "build/never.mp4").exists())
        (td / "g3.prov").rename(pp)

        tl = E.new("long", 30)
        E.add_clip(tl, film, "g1", 60, 90)
        E.save(tl, film / "edit/long.otio")
        try:
            R.render(film, film / "edit/long.otio", film / "build/long.mp4", size="640x360", check=False)
            refused = False
        except R.Refused:
            refused = True
        ok("N4 render refuses a clip range past the source end (4 s source, EDL needs 5 s)", refused)

        # Beat-cut: positive and half-beat-shifted negative
        info = B.beatcut(film, "music", ["g1", "g2", "g3", "g4"], film / "edit/beat.otio", beats_per_cut=2,
                         duration_s=12)
        period = info["grid"]["period_s"]
        ok("P5 music grid reads 120 BPM", abs(info["grid"]["bpm"] - 120) < 1, f"{info['grid']['bpm']:.2f}")
        R.render(film, film / "edit/beat.otio", film / "build/beat.mp4", size="640x360")
        v = B.verify(film / "build/beat.mp4", declared=info["declared_cuts_s"])
        expect = len(info["declared_cuts_s"])
        ok("P6 beat-cut film: detected cuts within 1 frame of the beat (median), recall >= 0.9",
           v["recall"] >= 0.9 and v["median_abs_ms"] is not None and v["median_abs_ms"] <= v["frame_ms"] + 1,
           f"{v['detector']} n={v['n_cuts']}/{expect} recall={v['recall']:.2f} median_abs={v['median_abs_ms']} ms")
        B.beatcut(film, "music", ["g1", "g2", "g3", "g4"], film / "edit/shift.otio", beats_per_cut=2, duration_s=12,
                  shift_s=period / 2)
        R.render(film, film / "edit/shift.otio", film / "build/shift.mp4", size="640x360")
        tl = E.new("one", 30)
        E.add_clip(tl, film, "g1", 0, 120)
        E.set_music(tl, film, "music", 0, 120)
        E.save(tl, film / "edit/one.otio")
        R.render(film, film / "edit/one.otio", film / "build/one.mp4", size="640x360", check=False)
        z = B.verify(film / "build/one.mp4", declared=[1.0, 2.0, 3.0])
        ok("N6 a film with no cuts cannot pass on declared cuts (recall stays low)", z["recall"] < 0.5,
           f"{z['detector']} recall={z['recall']:.2f}")
        w = B.verify(film / "build/shift.mp4")
        ok("N5 half-beat-shifted control reads far off the beat (>= 0.4 period)",
           w["n_cuts"] >= expect - 2 and w["median_abs_ms"] is not None and w["median_abs_ms"] >= 400 * period,
           f"n={w['n_cuts']} median_abs={w['median_abs_ms']} ms")
        block("F1", f1_controls, td)  # ---- F1 call
    block("F2", f2_controls)
    block("ComfyUI", comfy_controls)
    block("LightLayers", light_layer_controls)
    bad =[n for n, c in RESULTS if not c]
    print(f"{len(RESULTS) - len(bad)}/{len(RESULTS)} controls hold" + (f"; failing: {bad}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
