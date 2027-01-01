"""Agent review loop for a film (docs/agent-review-kbt-design.md): windows, stills, findings files, checks, log, verdict.

The maker subagent and the dispatching main-loop session review each other through files under <film>/review/.
This tool renders what is reviewed (from the film's own page, INV-R2), stamps findings files with the artefacts
they judge, and refuses findings/response files that break the design's invariants. It never judges a picture.

  python -X utf8 tools/review/review.py windows <film> [--only ID,..] [--page P] [--pre-k S --post-k S --pre-t S --post-t S]
      (also R windows, one pair sheet per relation in <film>/review/relations.json when that file exists)
  python -X utf8 tools/review/review.py stills  <film> [--only ID,..] [--page P]
  python -X utf8 tools/review/review.py new     <film> G0|G1|G2|G3 [--author director|maker] [--storyboard F]
      (G0 judges film.timeline.json, or, when the film has none, a markdown storyboard: --storyboard F, else the
       one 分鏡*.md in the film folder)
  python -X utf8 tools/review/review.py check   <film>
  python -X utf8 tools/review/review.py status  <film>
  python -X utf8 tools/review/review.py log     <film>
  python -X utf8 tools/review/review.py verdict <film> --note <file>
      (deliver/_review/verdict.md; verdict-dispatcher.md when verdict.md is another reviewer's, which is kept)

Exit codes: 0 ok; 1 a check failed or the input is refused; 2 usage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reception  # noqa: E402  (the reception subcommand, docs/reception-check-design.md)

LAB = Path(__file__).resolve().parents[2]
RENDER = LAB / "tools" / "filmkit" / "render.py"
WS_DIR = Path.home() / ".claude" / "tools" / "work-structure"      # shared format work-structure/1, never copied

GATES = ("G0", "G1", "G2", "G3")
MAX_ROUNDS = 3                                                  # INV-R6
SEVERITIES = ("BLOCKER", "POLISH")
BASIS_KINDS = ("fail_list", "filmkit_row", "fidelity", "seen_once", "principle", "feel")
BLOCKER_BASIS = ("fail_list", "filmkit_row", "fidelity", "seen_once")   # INV-R4
STATUSES = ("fixed", "declined", "rebutted")
WHOLE_FILM = re.compile(r"(整片|全片|整支|所有|每一|everywhere|whole film|entire film|all elements|throughout)", re.I)
DEFAULTS = {"pre_k": 1.5, "post_k": 1.5, "pre_t": 1.0, "post_t": 1.5}   # provisional (design §8 Q3)
STRIP_FPS, STRIP_COLS, THUMB_W = 8, 6, 320
# What a page draws from. Data .json is left out: a page opened from disk cannot fetch it, and render outputs are .json.
PAGE_SOURCES = {".html", ".js", ".mjs", ".css", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".woff", ".woff2",
                ".ttf", ".otf", ".glb"}
STAGE_SKIP = {".filmkit", "render.json", "check.json", "check.md", "sheet_1fps.png"}
# R windows (inter-shot relations, experiments/probe-inter-shot-relation-2026-11-03/REPORT.md): both ends of one
# relation side by side, -0.5 / 0 / +0.5 s, A row above B row. Declared in review/relations.json; kinds, sources and
# the shape check come from the shared library (wslib.REL_KINDS / REL_SOURCES / check_relations).
REL_OFFSETS = (-0.5, 0.0, 0.5)
PAIR_W, PAIR_PAD, PAIR_HEAD, PAIR_LABEL = 480, 8, 28, 20
FINDINGS_RE = re.compile(r"^(G[0-3])-([0-9]+)\.findings\.json$")
NO_LINE = "no line at all for its artefact(s)"      # unanswered(): a round without windows that nobody filled
FILL_IN = ("write a finding or a none entry with looked_at into review/{}.findings.json; a later round does not clear "
           "it, and a picture replaced before anyone looked says so in looked_at")
CONCEPT = "G0-concept.md"      # the maker's G0 picture concept (M5), beside the G0 findings
# CB-10 (borrow note docs/借鏡筆記_Editkin_20261126.md): the concept marks every treatment class use or omit with a
# reason; a used class names what it serves (no purpose -> hold); promise and payoff are named.
TREATMENTS = ("camera", "transition", "text-motion", "object-motion", "sound", "colour")
TREAT_HEAD = re.compile(r"^#{2,6}\s*(treatments|動態處理)\b", re.I)
TREAT_SKIP = {"treatment", "class", "category", "類別", "處理"}
NO_VALUE = {"", "-", "—", "none", "n/a", "無"}
PROMISE_RE = {k: re.compile(rf"^\s*[-*]?\s*(?:{k}|{zh})\s*[:：]\s*(.*)$", re.I)
              for k, zh in (("promise", "承諾"), ("payoff", "兌現"))}


class Refused(Exception):
    pass


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rel(film: Path, p: Path) -> str:
    return p.resolve().relative_to(film.resolve()).as_posix()


def load_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Refused(f"{p.as_posix()}: unreadable ({e})")


def load_round(p: Path) -> dict:
    """A findings or response file: an object whose entries carry a string `id` (or none, which `check` reports), or a
    refusal that names the file. Every reader looks entries up by id."""
    doc = load_json(p)
    if not isinstance(doc, dict):
        raise Refused(f"{p.as_posix()}: not a JSON object")
    for k in ("findings", "responses"):
        for x in entries(doc, k):
            if x.get("id") is not None and not isinstance(x["id"], str):
                raise Refused(f"{p.as_posix()}: {k} id {x['id']!r} must be one string (one entry per finding)")
    return doc


def entries(doc: dict, key: str) -> list[dict]:
    """The objects of one list of a findings or response file; a hand-written value of another shape is no entry."""
    v = doc.get(key)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def shape_errors(doc: dict, name: str, *keys: str) -> list[str]:
    """What `entries` leaves out, named, so `check` says why a line does not count."""
    return [f"{name}: {k} must be a list of objects" for k in keys
            if doc.get(k) is not None and (not isinstance(doc[k], list) or len(entries(doc, k)) != len(doc[k]))]


def write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def load_wslib():
    """The shared work-structure module, or None when its folder is missing or does not import."""
    if not WS_DIR.is_dir():
        return None
    if str(WS_DIR) not in sys.path:
        sys.path.append(str(WS_DIR))
    try:
        import wslib
    except Exception:  # noqa: BLE001 - any import failure means "not available"
        return None
    return wslib


def ws_missing_notice(what: str) -> str:
    return f"notice: work-structure library not found at {WS_DIR.as_posix()}; {what} not run"


def load_resolved(film: Path):
    """build/timeline.resolved.json, or None when the film has none yet (G0 runs before any build) or it is unreadable."""
    p = film / "build" / "timeline.resolved.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


CHECKLISTS = Path(__file__).resolve().parent / "checklists.json"


def film_type_of(film: Path):
    """decisions.film_type.value from film.timeline.json, or None (no timeline yet, unreadable, or not decided)."""
    p = film / "film.timeline.json"
    try:
        v = json.loads(p.read_text(encoding="utf-8"))["decisions"]["film_type"]["value"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return v if isinstance(v, str) and v else None


def checklists_for(gate: str, film_type, path: Path = CHECKLISTS) -> list[dict]:
    """Reading aids for one gate (tools/review/checklists.json); a list restricted to story films is kept with
    applies = unknown-film-type when the film_type is not known, so the reviewer decides. Never refuses."""
    if not path.is_file():
        return []
    doc = json.loads(path.read_text(encoding="utf-8"))
    story = set(doc.get("story_film_types") or [])
    out = []
    for lst in doc.get("lists") or []:
        if gate not in (lst.get("gate") or []):
            continue
        ft = lst.get("film_types")
        if ft == "*":
            applies = "all"
        else:
            allowed = story if ft == "story" else set(ft or [])
            if film_type is None:
                applies = "unknown-film-type"
            elif film_type in allowed:
                applies = f"film_type {film_type}"
            else:
                continue
        out.append({"id": lst["id"], "title": lst.get("title", ""), "applies": applies,
                    "items": [dict(i) for i in lst.get("items") or []]})
    return out


def anchor_set(resolved: dict) -> set:
    """Every anchor the telling can answer: key:<id> and clip:<id> (picture and overlay)."""
    out = {f"key:{k['id']}" for k in resolved.get("keys") or [] if isinstance(k, dict) and "id" in k}
    out |= {f"clip:{c['id']}" for c in (resolved.get("picture") or []) + (resolved.get("overlay") or [])
            if isinstance(c, dict) and "id" in c}
    return out


def anchor_seconds(resolved: dict, anchor: str):
    """key:<id> -> the key frame's film time; clip:<id> -> the clip's start; None when nothing answers."""
    kind, _, ident = anchor.partition(":")
    if kind == "key":
        for k in resolved.get("keys") or []:
            if k.get("id") == ident:
                return float(k["t"])
    elif kind == "clip":
        for c in (resolved.get("picture") or []) + (resolved.get("overlay") or []):
            if c.get("id") == ident:
                return float(c["t0"])
    return None


def relation_errors(film: Path, resolved: dict | None) -> list[str]:
    """Format errors of review/relations.json by the shared library; [] when the file is absent. With a resolved
    timeline the anchors and the film end are checked too, without one only the shape."""
    p = film / "review" / "relations.json"
    if not p.is_file():
        return []
    ws = load_wslib()
    if ws is None:
        print(ws_missing_notice("relations.json check"))
        return []
    try:
        doc = load_json(p)
    except Refused as e:
        return [str(e)]
    if not isinstance(doc, dict):
        return ["review/relations.json: top level must be an object"]
    end = float(resolved["film_end_s"]) if resolved else None
    anchors = anchor_set(resolved) if resolved else None
    rows = ws.check_relations(doc.get("relations"), "relations.json", doc.get("none_reason"), end, anchors)
    return [f"{r['where']}: {r['msg']}" for r in rows if r["level"] == "error"]


# ---------------------------------------------------------------- windows

def plan_windows(resolved: dict, d: dict) -> list[dict]:
    """K windows around every key-role frame, T windows around every picture boundary; clipped to the film."""
    end = float(resolved["film_end_s"])
    out = []
    for k in resolved.get("keys", []):
        if k["role"] != "key":
            continue
        t = float(k["t"])
        out.append({"id": k["id"], "kind": "K", "t": t, "clip": k["clip"], "what": k["what"],
                    "t0": max(0.0, t - d["pre_k"]), "t1": min(end, t + d["post_k"] + float(k.get("hold") or 0.0))})
    pic = resolved["picture"]
    for a, b in zip(pic, pic[1:]):
        t = float(b["t0"])
        out.append({"id": f"T-{a['id']}-{b['id']}", "kind": "T", "t": t, "clip": b["id"],
                    "what": f"{a['id']} -> {b['id']} ({b['transition']['kind']})",
                    "t0": max(0.0, t - d["pre_t"]), "t1": min(end, t + d["post_t"])})
    return sorted(out, key=lambda w: (w["t"], w["id"]))


def stage_page(page: Path) -> Path:
    """Copy the page folder to a sibling so relative asset paths still resolve; filmkit allows one output per folder."""
    src = page.parent
    stage = src.parent / f".review_stage_{src.name}"
    if stage.exists():
        shutil.rmtree(stage)
    shutil.copytree(src, stage, ignore=lambda d, names: [n for n in names if n in STAGE_SKIP or n.endswith(".mp4")])
    return stage


def page_state(page: Path) -> str:
    """One hash over the files the page draws from, so a picture can be told from one drawn before an edit."""
    h, root = hashlib.sha256(), page.parent
    for p in sorted(root.rglob("*")):
        r = p.relative_to(root)
        if (p.suffix.lower() in PAGE_SOURCES and p.is_file() and not set(r.parts) & STAGE_SKIP
                and p.name != "preview.html"):          # tools/preview.py writes it beside the page
            h.update(f"{r.as_posix()}\0{sha256(p)}\n".encode("utf-8"))
    return h.hexdigest()


def stale_pictures(film: Path, gate: str, arts: list[dict]) -> list[str]:
    """One line per still (G1) or window (G2) that does not show the film as it is now, or that cannot be told."""
    if gate not in ("G1", "G2"):
        return []
    kind = "stills" if gate == "G1" else "windows"
    items = load_json(film / "review" / kind / "index.json")[kind]
    resolved = load_resolved(film)
    want = None
    if resolved is not None:
        want = {w["id"]: float(w["t"]) for w in plan_windows(resolved, DEFAULTS)
                + (plan_relations(film, resolved) if gate == "G2" else [])}
    now, out = {}, []
    for name in (x["window"] for x in arts):
        it = items[name]
        page = it.get("page")
        if want is not None and name not in want:
            out.append(f"{name}: stale, the timeline no longer has it")
        elif want is not None and abs(want[name] - float(it["t"])) > 1e-6:
            out.append(f"{name}: stale, drawn at {float(it['t']):.2f} s, the timeline now has it at {want[name]:.2f} s")
        elif not page or not it.get("page_state"):
            out.append(f"{name}: cannot tell, drawn before the page was recorded (2026-12-27)")
        elif not Path(page).is_file():
            out.append(f"{name}: cannot tell, its page is gone: {page}")
        else:
            if page not in now:
                now[page] = page_state(Path(page))
            if now[page] != it["page_state"]:
                out.append(f"{name}: stale, {page} changed after it was drawn")
    return out


def render_span(stage: Path, page_name: str, t0: float, dur: float, size: str, fps: int) -> tuple[Path, list[Path]]:
    for n in ("window.mp4", "render.json", "check.json", "check.md", "sheet_1fps.png"):
        (stage / n).unlink(missing_ok=True)
    shutil.rmtree(stage / ".filmkit", ignore_errors=True)
    frames = max(1, round(dur * fps))
    cmd = [sys.executable, "-X", "utf8", str(RENDER), str(stage / page_name), "-o", str(stage / "window.mp4"),
           "--size", size, "--fps", str(fps), "--duration", repr(frames / fps), "--start", repr(t0), "--keep-frames", "--no-pagescan"]
    # full float precision: filmkit refuses a duration off a whole frame by more than 1e-6 (1/30 at 6 places is)
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    frames_ = sorted((stage / ".filmkit" / "frames").glob("*.png"))
    # 0 ok, 2 blocking rows, 3 check incomplete (a short window's sheet): the frames are what review reads;
    # 1 = nothing published
    if p.returncode not in (0, 2, 3) or not frames_:
        first = (p.stdout.splitlines() or [p.stderr.strip()[-200:]])[0]
        raise Refused(f"render failed at {t0:.3f} s: {first}")
    return stage / "window.mp4", frames_


def make_strip(frames: list[Path], fps: int, t0: float, mark: float | None, out: Path) -> None:
    from PIL import Image, ImageDraw
    step = max(1, round(fps / STRIP_FPS))
    pick = list(range(0, len(frames), step)) or [0]
    ims = [Image.open(frames[i]).convert("RGB") for i in pick]
    w, h = ims[0].size
    th = round(THUMB_W * h / w)
    rows = (len(ims) + STRIP_COLS - 1) // STRIP_COLS
    sheet = Image.new("RGB", (STRIP_COLS * THUMB_W, rows * (th + 18)), "white")
    dr = ImageDraw.Draw(sheet)
    for n, (i, im) in enumerate(zip(pick, ims)):
        x, y = (n % STRIP_COLS) * THUMB_W, (n // STRIP_COLS) * (th + 18)
        sheet.paste(im.resize((THUMB_W, th)), (x, y))
        t = t0 + i / fps
        hit = mark is not None and abs(t - mark) < step / fps / 2
        dr.text((x + 4, y + th + 3), f"{t:.2f} s" + ("  <- K/T" if hit else ""), fill="red" if hit else "black")
        if hit:
            dr.rectangle([x, y, x + THUMB_W - 1, y + th - 1], outline="red", width=3)
    sheet.save(out)


def relation_seconds(resolved: dict, v):
    """A relation end as film seconds: a number as it is, key:<id> / clip:<id> through the resolved timeline."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    return anchor_seconds(resolved, v) if isinstance(v, str) else None


def plan_relations(film: Path, resolved: dict) -> list[dict]:
    """R windows from review/relations.json: {"relations": [{id, a, b, kind, source, what}]}, a and b in seconds or
    an anchor key:<id> / clip:<id> resolved against the resolved timeline. The file is the maker's declared intent
    (G0) or detector candidates; this tool only renders and checks it, never finds them."""
    p = film / "review" / "relations.json"
    if not p.is_file():
        return []
    errs = relation_errors(film, resolved)
    if errs:
        raise Refused("; ".join(errs))
    end = float(resolved["film_end_s"])
    doc = load_json(p)
    rels = doc.get("relations") if isinstance(doc, dict) else None
    if not isinstance(rels, list):
        raise Refused("review/relations.json: 'relations' must be a list")
    out = []
    for r in rels:
        if not isinstance(r, dict):
            raise Refused("review/relations.json: a relation must be an object")
        w = f"relations.json {r.get('id')}"
        ta, tb = relation_seconds(resolved, r.get("a")), relation_seconds(resolved, r.get("b"))
        if ta is None or tb is None:
            raise Refused(f"{w}: a and b must be seconds or an anchor key:<id> / clip:<id> of the resolved timeline")
        if not (0.0 <= ta < tb <= end):
            raise Refused(f"{w}: a = {ta:g} s, b = {tb:g} s; needs 0 <= a < b <= film end ({end} s)")
        win = {"id": f"R-{r.get('id')}", "kind": "R", "t": tb, "a": ta, "b": tb, "relation": r.get("kind"),
               "source": r.get("source"), "what": r.get("what"), "clip": None}
        for side in ("a", "b"):
            if isinstance(r.get(side), str):
                win[f"{side}_anchor"] = r[side]
        out.append(win)
    return out


def make_pair_sheet(rows: list[list[Path]], w: dict, out: Path) -> None:
    """A row = frames around a, B row = frames around b (REL_OFFSETS); header names the relation."""
    from PIL import Image, ImageDraw
    ims = [[Image.open(f).convert("RGB") for f in r] for r in rows]
    fh = round(PAIR_W * ims[0][0].height / ims[0][0].width)
    n = len(REL_OFFSETS)
    sheet = Image.new("RGB", (n * PAIR_W + (n + 1) * PAIR_PAD, PAIR_HEAD + 2 * (PAIR_LABEL + fh + PAIR_PAD)),
                      (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    d.text((PAIR_PAD, 8), f"{w['id']}  {w['relation']} ({w['source']}): {w['what']}", fill=(255, 230, 120))
    y = PAIR_HEAD
    for name, t, row in (("A", w["a"], ims[0]), ("B", w["b"], ims[1])):
        d.text((PAIR_PAD, y + 4), f"{name}  {t:.2f} s  (" + " / ".join(f"{o:+.1f}" for o in REL_OFFSETS) + " s)",
               fill=(220, 220, 220))
        y += PAIR_LABEL
        for k, im in enumerate(row):
            sheet.paste(im.resize((PAIR_W, fh)), (PAIR_PAD + k * (PAIR_W + PAIR_PAD), y))
        y += fh + PAIR_PAD
    sheet.save(out)


def render_pair(stage: Path, page_name: str, w: dict, end: float, size: str, fps: int) -> list[list[Path]]:
    rows = []
    keep = stage.parent / f".review_pair_{stage.name}"
    shutil.rmtree(keep, ignore_errors=True)
    keep.mkdir()
    for side, t in (("a", w["a"]), ("b", w["b"])):
        row = []
        for k, o in enumerate(REL_OFFSETS):
            ts = min(max(0.0, t + o), max(0.0, end - 1 / fps))
            _, frames = render_span(stage, page_name, ts, 1 / fps, size, fps)
            dst = keep / f"{side}{k}.png"
            shutil.copyfile(frames[0], dst)
            row.append(dst)
        rows.append(row)
    return rows


def cmd_windows(film: Path, a) -> int:
    resolved = load_json(film / "build" / "timeline.resolved.json")
    d = {k: getattr(a, k) for k in DEFAULTS}
    end = float(resolved["film_end_s"])
    wins = plan_windows(resolved, d) + plan_relations(film, resolved)
    if a.only:
        want = set(a.only.split(","))
        wins = [w for w in wins if w["id"] in want]
    if not wins:
        raise Refused("no windows: the resolved timeline has no key frames and no boundaries (or --only matched none)")
    page = Path(a.page) if a.page else film / "build" / "index.html"
    if not page.is_file():
        raise Refused(f"page not found: {page.as_posix()}")
    size, fps = resolved["format"]["size"], int(resolved["format"]["fps"])
    drawn = {"page": page.resolve().as_posix(), "page_state": page_state(page)}
    stage = stage_page(page)
    out_dir = film / "review" / "windows"
    out_dir.mkdir(parents=True, exist_ok=True)
    index = load_json(out_dir / "index.json") if (out_dir / "index.json").is_file() else {"windows": {}}
    try:
        for w in wins:
            dst = out_dir / w["id"]
            dst.mkdir(exist_ok=True)
            if w["kind"] == "R":
                tmp = dst / "pair.tmp.png"
                make_pair_sheet(render_pair(stage, page.name, w, end, size, fps), w, tmp)
                h = sha256(tmp)
                strip = dst / f"pair-{h[:8]}.png"        # immutable, named by content (P-4)
                tmp.replace(strip)
                index["windows"][w["id"]] = dict(w, strip=rel(film, strip), mp4=None, strip_sha256=h, **drawn)
                print(f"window {w['id']}: {w['a']:.2f} s <-> {w['b']:.2f} s -> {rel(film, strip)}")
                continue
            mp4, frames = render_span(stage, page.name, w["t0"], w["t1"] - w["t0"], size, fps)
            (dst / "window.mp4").unlink(missing_ok=True)
            shutil.move(str(mp4), dst / "window.mp4")
            tmp = dst / "strip.tmp.png"
            make_strip(frames, fps, w["t0"], w["t"], tmp)
            # strips are immutable and named by content, so a round keeps the exact picture it judged (P-4)
            h = sha256(tmp)
            strip = dst / f"strip-{h[:8]}.png"
            tmp.replace(strip)
            index["windows"][w["id"]] = dict(w, strip=rel(film, strip), mp4=rel(film, dst / "window.mp4"),
                                             strip_sha256=h, **drawn)
            print(f"window {w['id']}: {w['t0']:.2f}-{w['t1']:.2f} s -> {rel(film, strip)}")
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        shutil.rmtree(stage.parent / f".review_pair_{stage.name}", ignore_errors=True)
    index["defaults"] = d
    write_json(out_dir / "index.json", index)
    return 0


def cmd_stills(film: Path, a) -> int:
    resolved = load_json(film / "build" / "timeline.resolved.json")
    keys = [k for k in resolved.get("keys", []) if k["role"] == "key"]
    if a.only:
        keys = [k for k in keys if k["id"] in set(a.only.split(","))]
    if not keys:
        raise Refused("no key frames in the resolved timeline (add keys[] to clips, then tl.py resolve)")
    page = Path(a.page) if a.page else film / "build" / "index.html"
    if not page.is_file():
        raise Refused(f"page not found: {page.as_posix()}")
    size, fps = resolved["format"]["size"], int(resolved["format"]["fps"])
    drawn = {"page": page.resolve().as_posix(), "page_state": page_state(page)}
    stage = stage_page(page)
    out_dir = film / "review" / "stills"
    out_dir.mkdir(parents=True, exist_ok=True)
    index = load_json(out_dir / "index.json") if (out_dir / "index.json").is_file() else {"stills": {}}
    try:
        for k in keys:
            _, frames = render_span(stage, page.name, float(k["t"]), 1 / fps, size, fps)
            h = sha256(frames[0])
            dst = out_dir / f"{k['id']}-{h[:8]}.png"        # immutable, named by content (P-4)
            shutil.copyfile(frames[0], dst)
            index["stills"][k["id"]] = {"t": k["t"], "clip": k["clip"], "what": k["what"], "png": rel(film, dst),
                                        "sha256": sha256(dst), **drawn}
            print(f"still {k['id']}: {float(k['t']):.2f} s -> {rel(film, dst)}")
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    write_json(out_dir / "index.json", index)
    return 0


# ---------------------------------------------------------------- a revision: only what the last render changed
def grab(mp4: Path, t0: float, t1: float, n: int, width: int, out: Path) -> list[Path]:
    """n frames of mp4 spread over [t0, t1), scaled to width (fewer when the film ends first)."""
    out.mkdir(parents=True, exist_ok=True)
    got = []
    for i in range(n):
        p = out / f"{i:02d}.png"
        t = t0 + (t1 - t0) * (i + 0.5) / n
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(mp4), "-frames:v", "1", "-vf",
                        f"scale={width}:-2", str(p)], capture_output=True)
        if p.is_file():
            got.append(p)
    return got


SHEET_S = 9.6          # seconds on one before/after sheet (24 pairs)


def revise_sheet(old: Path, new: Path, t0: float, t1: float, out: Path) -> None:
    """Before over after, at the same seconds: pairs of rows, six columns, one frame per 0.4 s."""
    from PIL import Image, ImageDraw
    n = max(3, round((t1 - t0) / 0.4))
    with tempfile.TemporaryDirectory() as tmp:
        a, b = (grab(f, t0, t1, n, THUMB_W, Path(tmp) / k) for f, k in ((old, "a"), (new, "b")))
        ims = [[Image.open(p).convert("RGB") for p in row] for row in (a, b)]
    w, h = ims[1][0].size
    cols, bands = 6, (n + 5) // 6
    sheet = Image.new("RGB", (cols * (w + 6), bands * (2 * h + 44)), "white")
    dr = ImageDraw.Draw(sheet)
    for r, row in enumerate(ims):
        for i, im in enumerate(row):
            x, y = (i % cols) * (w + 6), (i // cols) * (2 * h + 44) + r * (h + 18)
            dr.text((x + 3, y + 3), f"{'after' if r else 'before'} {t0 + (t1 - t0) * (i + 0.5) / n:.2f} s", fill="red" if r else "black")
            sheet.paste(im, (x, y + 18))
    sheet.save(out)


def cmd_revise(film: Path, a) -> int:
    """The pictures a revision has to be judged by: before/after sheets of the seconds `render.py --revise` found
    changed, and the key frames inside them at full size. Seconds it does not list have the same frames as before."""
    rd = render_dir(film)
    rec = load_json(rd / "render.json")
    rv = rec.get("revise")
    if not rv:
        raise Refused(f"{rel(film, rd)}/render.json is not a --revise render: nothing says what changed")
    if rv["changed"] is None:
        raise Refused("the last --revise render had nothing to compare with (first one, or other settings): review the whole film")
    if rec.get("status") != "done" or ((rec.get("last_success") or {}).get("run_id")) != rec.get("run_id"):
        raise Refused(f"the last render did not publish ({rec.get('status')}): its list of changes is not about the file on disk")
    mp4 = rd / rec["output"]
    if sha256(mp4) != ((rec.get("last_success") or {}).get("output") or {}).get("sha256"):
        raise Refused(f"{rel(film, mp4)} is not the file render.json describes: render again")
    old = rd / ".filmkit" / f"previous-{rec['output']}"
    n = 1 + max([int(d.name.split("-")[1]) for d in (film / "review").glob("revise-*") if d.name.split("-")[1].isdigit()] or [0])
    new = rv["new"]
    print(f"changed {sum(b - a_ for a_, b in rv['changed']):.1f} s, of which {sum(b - a_ for a_, b in new):.1f} s are pictures "
          f"the last version did not hold; {rv['drawn_chunks']} of {rv['chunks']} chunks redrawn"
          + (f", the rest checked at every {rv['probe_stride']}th frame" if rv["probe_stride"] else ""))
    if not new:
        print("no new picture to judge: only the sound or the timing changed" if rv["changed"] else "no picture changed")
        return 0
    if not old.is_file():
        raise Refused(f"the last version is not kept at {rel(film, old)}: nothing to set the new one beside")
    out = film / "review" / f"revise-{n}"
    out.mkdir(parents=True)
    resolved = load_resolved(film)
    keys = [k for k in (resolved or {}).get("keys", []) if k["role"] == "key" and any(x <= float(k["t"]) < y for x, y in new)]
    doc = {"schema_version": 1, "film_sha256": sha256(mp4), "against_run": rv["against_run"], "changed": rv["changed"],
           "new": new, "sheets": [], "keys": []}
    cut = [(t0 + SHEET_S * i, min(t1, t0 + SHEET_S * (i + 1))) for t0, t1 in new for i in range(math.ceil((t1 - t0) / SHEET_S - 1e-6))]
    for t0, t1 in cut:
        p = out / f"{t0:.1f}-{t1:.1f}.png"
        revise_sheet(old, mp4, t0, t1, p)
        doc["sheets"].append({"t0": t0, "t1": t1, "png": rel(film, p)})
        print(f"{t0:.2f}-{t1:.2f} s -> {rel(film, p)}")
    for k in keys:
        with tempfile.TemporaryDirectory() as tmp:
            t = float(k["t"])
            got = grab(mp4, t, t + 1e-3, 1, int(resolved["format"]["size"].split("x")[0]), Path(tmp))
            if got:
                shutil.copyfile(got[0], out / f"{k['id']}.png")
                doc["keys"].append({"id": k["id"], "t": t, "what": k["what"], "png": rel(film, out / f"{k['id']}.png")})
                print(f"key {k['id']} {t:.2f} s: {k['what']}")
    write_json(out / "index.json", doc)
    return 0


# ---------------------------------------------------------------- findings files

def rounds(film: Path) -> dict[str, list[int]]:
    out = {g: [] for g in GATES}
    for p in (film / "review").glob("G*-*.findings.json"):
        m = FINDINGS_RE.match(p.name)
        if m:
            out[m.group(1)].append(int(m.group(2)))
    return {g: sorted(v) for g, v in out.items()}


def rounds_by(film: Path, gate: str, author) -> list[int]:
    """The rounds of a gate one author wrote. INV-R6 counts these, so a maker's own rounds never use up the director's."""
    return [n for n in rounds(film)[gate]
            if load_round(film / "review" / f"{gate}-{n}.findings.json").get("author") == author]


def snapshot(film: Path, src: Path, folder: str) -> dict:
    """An immutable copy of a live file named by its content, as strips are (P-4): the live file is
    rewritten in answer to findings (storyboard edits, re-renders), so it is never an artefact itself."""
    h = sha256(src)
    snap = film / "review" / folder / f"{src.stem}-{h[:8]}{src.suffix}"
    if not snap.is_file():
        snap.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, snap)
    return {"window": None, "path": rel(film, snap), "sha256": h}


def pick_storyboard(film: Path, given: str | None) -> Path:
    """The file G0 judges. --storyboard F wins (as given, else inside the film folder). Without it: film.timeline.json
    when the film has one, else the one markdown storyboard 分鏡*.md in the film folder; several or none is refused."""
    if given:
        p = Path(given)
        if not p.is_file() and (film / given).is_file():
            p = film / given
        if not p.is_file():
            raise Refused(f"--storyboard {given}: file not found (as given, or inside the film folder)")
        return p
    tl = film / "film.timeline.json"
    if tl.is_file():
        return tl
    found = sorted(film.glob("分鏡*.md"))
    if len(found) == 1:
        return found[0]
    if not found:
        raise Refused("G0 needs film.timeline.json or a markdown storyboard (分鏡*.md in the film folder, or --storyboard F)")
    raise Refused("G0 found several storyboards and will not choose: " + ", ".join(p.name for p in found)
                  + "; name one with --storyboard F")


def render_dir(film: Path) -> Path:
    """The folder of the film's newest filmkit render: build/ in a lab round, page/ in a works item, page_v<n>/ for a
    later version of it (filmkit writes check.md and the sheet beside the page it rendered). The newest render.json
    wins; with none, build/."""
    best: tuple[int, Path] | None = None
    versions = sorted(d for d in film.glob("page_v*") if re.fullmatch(r"page_v\d+", d.name))
    for d in (film / "build", film / "page", *versions):
        rj = d / "render.json"
        if rj.is_file() and (best is None or rj.stat().st_mtime_ns > best[0]):
            best = (rj.stat().st_mtime_ns, d)
    return best[1] if best else film / "build"


def current_artefacts(film: Path, gate: str, storyboard: Path | None = None) -> list[dict]:
    if gate == "G0":
        return [snapshot(film, storyboard or film / "film.timeline.json", "storyboard")]
    if gate == "G1":
        idx = film / "review" / "stills" / "index.json"
        items = load_json(idx)["stills"] if idx.is_file() else {}
        return [{"window": k, "path": v["png"], "sha256": sha256(film / v["png"])} for k, v in sorted(items.items())]
    if gate == "G2":
        idx = film / "review" / "windows" / "index.json"
        items = load_json(idx)["windows"] if idx.is_file() else {}
        return [{"window": k, "path": v["strip"], "sha256": sha256(film / v["strip"])} for k, v in sorted(items.items())]
    # G3: a re-render rewrites check.md, the sheet and the page scan, so the round judges snapshots (P-4)
    rd = render_dir(film)
    srcs = [rd / n for n in ("check.md", "sheet_1fps.png")] + [film / "deliver" / "_review" / "side-by-side.png"]
    scan = pagescan_of(rd)[0]
    if scan is not None:
        srcs.append(scan)
    return [snapshot(film, p, "film") for p in srcs if p.is_file()]


def pagescan_of(rd: Path) -> tuple[Path | None, str]:
    """The page scan report of the render in rd and a one-line reading note (user ruling R-G3 2026-12-12: the G3 round
    lists it and never blocks on it). filmkit render.py runs pagescan.py by default since 2026-12-08, writes
    <output stem>.pagescan.md beside the output and names it (base name only) in render.json `pagescan` (status read
    / skipped / failed). Only a report beside render.json is taken: every render on disk writes its output into the
    page folder that holds render.json; an output written elsewhere is said in the note, not searched for. The note
    counts the listed rows by kind; a render without a read scan says why. No shape of render.json refuses or
    crashes the round."""
    rj = rd / "render.json"
    if not rj.is_file():
        return None, "pagescan: not in this render (no render.json)"
    try:
        doc = load_json(rj)
    except Refused as e:
        return None, f"pagescan: not read ({e})"
    ps = doc.get("pagescan") if isinstance(doc, dict) else None
    if not isinstance(ps, dict):
        return None, "pagescan: not in this render (render.json names none: rendered before 2026-12-08 or by hand)"
    if ps.get("status") != "read":
        why = ps.get("why") or ps.get("error") or "no reason recorded"
        return None, f"pagescan: {ps.get('status') or 'unknown'} in this render ({why})"
    name = ps.get("md")
    if not (isinstance(name, str) and name and Path(name).name == name):     # a base name, never a path out of rd
        return None, f"pagescan: render.json names {name!r}, not a file name beside render.json"
    p = rd / name
    if not p.is_file():
        return None, f"pagescan: render.json names {name!r} but it is not beside render.json"
    listed = ps.get("listed")
    listed = {str(k): n for k, n in listed.items() if isinstance(n, int)} if isinstance(listed, dict) else {}
    undet = ps.get("undetermined")
    undet = [str(u) for u in undet] if isinstance(undet, list) else []
    kinds = ", ".join(f"{k} {n}" for k, n in sorted(listed.items()))
    note = (f"pagescan: {sum(listed.values())} item(s) listed in {name}" + (f" ({kinds})" if kinds else "")
            + (f"; undetermined {', '.join(undet)}" if undet else "")
            + "; a reading aid for this round, never a verdict")
    return p, note


def scan_storyboard_md(story: Path) -> None:
    """CB-2 warn rows of a markdown storyboard, printed and never a refusal (a blind stage names what appears)."""
    ws = load_wslib()
    if ws is None:
        print(ws_missing_notice("storyboard direction-word scan (CB-2)"))
        return
    rows = ws.scan_markdown(story.read_text(encoding="utf-8"), story.name)
    for r in rows:
        print(f"{r['level']} {r['where']}: {r['msg']}")
    print(f"storyboard scan {story.name}: {len(rows)} warn(s) (CB-2; reading rows, not a refusal)")


def cmd_new(film: Path, a) -> int:
    gate = a.gate
    if a.storyboard and gate != "G0":
        raise Refused("--storyboard applies to G0 only")
    if gate == "G2" and not (film / "review" / "relations.json").is_file():
        # default-on: relations are declared (or declared absent) before the window round, so R windows are
        # never an opt-in someone forgets (experiments/probe-inter-shot-relation-2026-11-03/REPORT.md)
        raise Refused("G2 needs review/relations.json: the relations the film intends (callback, bookend, replay, "
                      "motif, setup-payoff; a = earlier s, b = later s, what B answers in A), or "
                      '{"relations": [], "none_reason": "..."}; then run windows')
    if gate == "G2":
        plan_relations(film, load_json(film / "build" / "timeline.resolved.json"))
    elif gate == "G0":      # the maker declares relations at G0: a malformed file is refused before the round opens
        errs = relation_errors(film, load_resolved(film))
        if errs:
            raise Refused("; ".join(errs))
    story = pick_storyboard(film, a.storyboard) if gate == "G0" else None
    n = (rounds(film)[gate] or [0])[-1] + 1
    author = a.author or ("maker" if gate == "G0" else "director")
    if len(rounds_by(film, gate, author)) >= MAX_ROUNDS:
        raise Refused("; ".join([f"{gate} already has {MAX_ROUNDS} rounds by the {author} (INV-R6) and is {gate_state(film, gate)[0]}", *left_to_do(film, gate)]))
    arts = current_artefacts(film, gate, story)
    if story is not None and story.suffix.lower() == ".md":
        scan_storyboard_md(story)
    if n > 1:      # later rounds list only what changed since any earlier round of this gate (INV-R7)
        docs = [load_round(film / "review" / f"{gate}-{r}.findings.json") for r in rounds(film)[gate]]
        if gate != "G0" and author == "director":     # what only the maker has looked at is still new to the director
            docs = [d for d in docs if d.get("author") != "maker"]
        seen = {x.get("sha256") for d in docs for x in entries(d, "artefacts")}
        arts = [x for x in arts if x["sha256"] not in seen]
    if not arts:
        raise Refused(f"nothing new to review for {gate}: render first (windows / stills / film)")
    for u in unfilled_rounds(film, gate):       # said, not refused: a redraw may come before anyone looked
        print(f"warn: an earlier round is not filled in: {u}; {gate} stays UNFILLED: {FILL_IN.format(u.split(':')[0])}")
    doc = {"schema_version": 1, "gate": gate, "round": n, "author": author, "artefacts": arts,
           "findings": [], "none": []}
    lists = checklists_for(gate, film_type_of(film))
    if lists:      # reading aids (tools/review/checklists.json): answered as ordinary findings, never checked
        doc["checklists"] = lists
    stale = stale_pictures(film, gate, arts)
    if stale:      # said, not refused: a page edit may not touch the picture
        doc["stale"] = stale
    for s in stale:
        print(f"warn: {s}; draw it again (review.py {'stills' if gate == 'G1' else 'windows'}) before judging it")
    p = film / "review" / f"{gate}-{n}.findings.json"
    write_json(p, doc)
    print(f"wrote {rel(film, p)}: {len(arts)} artefact(s); add findings, or a none entry with looked_at "
          f"{'per window' if any(x.get('window') for x in arts) else 'for the round'}; until then {gate} is UNFILLED")
    if gate == "G3":
        scan, note = pagescan_of(render_dir(film))
        if scan is not None and not any(Path(x["path"]).name.startswith(f"{scan.stem}-") for x in arts):
            note = f"pagescan: {scan.name} unchanged since an earlier G3 round, not in this one (INV-R7)"
        print(note)
    for lst in lists:
        print(f"checklist {lst['id']} ({lst['applies']}): {len(lst['items'])} question(s), answer as findings")
    return 0


def check_findings(film: Path, p: Path) -> list[str]:
    doc = load_round(p)
    m = FINDINGS_RE.match(p.name)
    where = p.name
    errs = shape_errors(doc, where, "artefacts", "findings", "none")
    if doc.get("gate") != m.group(1) or doc.get("round") != int(m.group(2)):
        errs.append(f"{where}: gate/round fields differ from the file name")
    if sum(n <= int(m.group(2)) for n in rounds_by(film, m.group(1), doc.get("author"))) > MAX_ROUNDS:
        errs.append(f"{where}: more than {MAX_ROUNDS} rounds by the {doc.get('author')} (INV-R6)")
    if doc.get("author") not in ("director", "maker"):
        errs.append(f"{where}: author must be director or maker")
    for x in entries(doc, "artefacts"):
        f = film / x.get("path", "")
        if not f.is_file():
            errs.append(f"{where}: artefact missing {x.get('path')}")
        elif sha256(f) != x.get("sha256"):
            errs.append(f"{where}: artefact {x.get('path')} changed since the findings were written (P-4)")
    ids = set()
    for fd in entries(doc, "findings"):
        fid = fd.get("id")
        w = f"{where} {fid}"
        if not isinstance(fid, str) or fid in ids:
            errs.append(f"{w}: id missing or repeated")
        ids.add(fid)
        if fd.get("severity") not in SEVERITIES:
            errs.append(f"{w}: severity must be BLOCKER or POLISH")
        basis = fd.get("basis") or {}
        if basis.get("kind") not in BASIS_KINDS:
            errs.append(f"{w}: basis.kind must be one of {', '.join(BASIS_KINDS)}")
        elif fd.get("severity") == "BLOCKER" and basis["kind"] not in BLOCKER_BASIS:
            errs.append(f"{w}: a BLOCKER rests on {basis['kind']}; only {', '.join(BLOCKER_BASIS)} may block (INV-R4)")
        if fd.get("severity") == "BLOCKER" and not str(basis.get("ref") or "").strip():
            errs.append(f"{w}: a BLOCKER names its basis.ref (fail item, FK row, claim or defect)")
        wh, ch = str(fd.get("where") or "").strip(), str(fd.get("change") or "").strip()
        if not wh or WHOLE_FILM.search(wh):
            errs.append(f"{w}: where names one element, never the whole film (INV-R10)")
        if not ch:
            errs.append(f"{w}: change is empty (second / where / change)")
    missing = unanswered(doc)
    if missing == [NO_LINE]:
        errs.append(f"{where}: {NO_LINE} — a finding or a none entry with looked_at (INV-R9)")
    elif missing:
        errs.append(f"{where}: no line for window(s) {', '.join(missing)} — a finding or a none entry with looked_at (INV-R9)")
    return errs


def unanswered(doc: dict) -> list[str]:
    """What one round leaves without a line (INV-R9): the windows with neither a finding nor a `none` entry that says
    what was looked at, or [NO_LINE] when a round that names no window (G0, G3) has no line at all. An entry that is
    no object is no line, and one whose `window` is not one name answers no window."""
    arts = entries(doc, "artefacts")
    lines = entries(doc, "findings") + [nn for nn in entries(doc, "none") if str(nn.get("looked_at") or "").strip()]
    answered = [x.get("window") for x in lines]
    missing = sorted({str(x["window"]) for x in arts if x.get("window")} - {w for w in answered if isinstance(w, str)})
    return missing or ([] if lines else [NO_LINE])


def check_response(film: Path, p: Path) -> list[str]:
    errs = []
    fp = p.with_name(p.name.replace(".response.json", ".findings.json"))
    if not fp.is_file():
        return [f"{p.name}: no matching findings file"]
    fdoc, rdoc = load_round(fp), load_round(p)
    errs += shape_errors(rdoc, p.name, "responses")
    sev = {f.get("id"): f.get("severity") for f in entries(fdoc, "findings")}
    got = {}
    for r in entries(rdoc, "responses"):
        got[r.get("id")] = r
        if r.get("id") not in sev:
            errs.append(f"{p.name}: response to unknown finding {r.get('id')}")
            continue
        if r.get("status") not in STATUSES:
            errs.append(f"{p.name} {r.get('id')}: status must be fixed, declined or rebutted")
        if r.get("status") == "declined" and sev[r["id"]] == "BLOCKER":
            errs.append(f"{p.name} {r['id']}: a BLOCKER cannot be declined; fix it or rebut its basis (INV-R5)")
        if r.get("status") in ("declined", "rebutted") and not str(r.get("note") or "").strip():
            errs.append(f"{p.name} {r['id']}: {r['status']} needs a one-line reason (INV-R5)")
    for fid in sev:
        if fid not in got:
            errs.append(f"{p.name}: no response to {fid}")
    return errs


def all_errors(film: Path) -> list[str]:
    errs = []
    rv = film / "review"
    for p in sorted(rv.glob("G*-*.findings.json")):
        errs += check_findings(film, p) if FINDINGS_RE.match(p.name) else [f"{p.name}: bad name"]
    for p in sorted(rv.glob("G*-*.response.json")):
        errs += check_response(film, p)
    errs += relation_errors(film, load_resolved(film))
    if rounds(film)["G0"]:
        concept = rv / CONCEPT
        if not concept.is_file() or not concept.read_text(encoding="utf-8").strip():
            errs.append(f"review/{CONCEPT}: a G0 round exists but the maker's picture concept is missing or empty "
                        f"(G0 output = storyboard findings + {CONCEPT} + relations.json)")
        else:
            errs += [f"review/{CONCEPT}: {e}" for e in concept_errors(concept.read_text(encoding="utf-8"))]
    return errs


def concept_errors(text: str) -> list[str]:
    """CB-10 shape of the maker's concept: a treatments table and the promise / payoff lines."""
    errs, rows, inside = [], {}, False
    lines = text.splitlines()
    for ln in lines:
        s = ln.strip()
        if s.startswith("#"):
            inside = bool(TREAT_HEAD.match(s))
            continue
        if not inside or not s.startswith("|") or re.fullmatch(r"[\s|:\-]+", s):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        cls = cells[0].strip("`*").lower()
        if cls in TREAT_SKIP:
            continue
        rows[cls] = (cells + ["", "", ""])[1:4]
    if not rows:
        errs.append("no `## Treatments` table: one row per class (" + ", ".join(TREATMENTS) +
                    ") as | class | use or omit | what it serves | reason | (CB-10)")
    else:
        miss = [c for c in TREATMENTS if c not in rows]
        if miss:
            errs.append("treatments table lacks " + ", ".join(miss) + " (every class is marked use or omit, CB-10)")
        for cls, (dec, serves, reason) in rows.items():
            d = dec.strip("`*").lower()
            if d not in ("use", "omit"):
                errs.append(f"treatment {cls}: decision {dec!r} is not use or omit")
                continue
            if reason.strip().lower() in NO_VALUE:
                errs.append(f"treatment {cls}: {d} has no reason")
            if d == "use" and serves.strip().lower() in NO_VALUE:
                errs.append(f"treatment {cls}: use names no line, point or key it serves (no purpose -> hold, CB-10)")
    for k, rx in PROMISE_RE.items():
        vals = [m.group(1).strip() for m in map(rx.match, lines) if m]
        if not any(v and v.lower() not in NO_VALUE for v in vals):
            errs.append(f"no `{k}:` line naming the point that carries the {k} (CB-10)")
    return errs


def cmd_check(film: Path, a) -> int:
    errs = all_errors(film)
    for e in errs:
        print(f"refused: {e}")
    print(f"review check: {len(errs)} problem(s)")
    return 1 if errs else 0


def unfilled_rounds(film: Path, gate: str) -> list[str]:
    """`<gate>-<n>: what has no line` for every round of a gate that is not fully answered. Every round, not the last:
    a later round lists only what changed (INV-R7), so a skipped picture that stays as it is never comes back."""
    out = []
    for n in rounds(film)[gate]:
        missing = unanswered(load_round(film / "review" / f"{gate}-{n}.findings.json"))
        if missing:
            out.append(f"{gate}-{n}: {', '.join(missing)}")
    return out


def unanswered_blockers(film: Path, gate: str, n: int) -> list[dict]:
    """The BLOCKERs of round n that its response file does not answer. An answer is `fixed`, or `rebutted` with a reason
    (INV-R5); no response file answers none."""
    rv = film / "review"
    resp = rv / f"{gate}-{n}.response.json"
    said = entries(load_round(resp), "responses") if resp.is_file() else []
    done = [r.get("id") for r in said if r.get("status") == "fixed"
            or (r.get("status") == "rebutted" and str(r.get("note") or "").strip())]
    return [f for f in entries(load_round(rv / f"{gate}-{n}.findings.json"), "findings")
            if f.get("severity") == "BLOCKER" and f.get("id") not in done]


def left_to_do(film: Path, gate: str) -> list[str]:
    """The files that keep this gate from closing: what to write, and where. A later round clears none of them."""
    out = []
    for u in unfilled_rounds(film, gate):
        out += [f"not filled in: {u}", f"  -> {FILL_IN.format(u.split(':')[0])}"]
    for n in rounds(film)[gate]:
        ids = [str(f.get("id")) for f in unanswered_blockers(film, gate, n)]
        if ids:
            out.append(f"no answer to BLOCKER {', '.join(ids)}: write fixed, or rebutted with a reason, into "
                       f"review/{gate}-{n}.response.json")
    return out


def gate_state(film: Path, gate: str) -> tuple[str, list[dict]]:
    """NOT_STARTED / UNFILLED / OPEN / ANSWERED / SELF_REVIEWED / PASSED / PASSED_WITH_OPEN. ANSWERED = every BLOCKER
    has an answer and nobody has looked again (it read as OPEN until 2026-12-27). SELF_REVIEWED = G1-G3 would pass, but
    the maker wrote the last round, so nobody else has seen those pictures (it read as PASSED). UNFILLED comes before the BLOCKER count: a round
    nobody filled in holds no BLOCKER either, and it read as PASSED until 2026-12-22 (Q012 G1-2, 15 windows). A
    BLOCKER of any round that no response answers is OPEN: an old round filled in late may hold one, and at the round
    cap a response file that skips a BLOCKER does not carry it."""
    rs = rounds(film)[gate]
    if not rs:
        return "NOT_STARTED", []
    rv = film / "review"
    open_b = [f for f in entries(load_round(rv / f"{gate}-{rs[-1]}.findings.json"), "findings")
              if f.get("severity") == "BLOCKER"]
    late_b = [f for n in rs[:-1] for f in unanswered_blockers(film, gate, n)]
    if unfilled_rounds(film, gate):
        return "UNFILLED", late_b + open_b
    last = load_round(rv / f"{gate}-{rs[-1]}.findings.json")
    self_only = gate != "G0" and last.get("author") == "maker"      # at G0 the maker is the reviewer by design
    if not late_b and not open_b:
        return ("SELF_REVIEWED" if self_only else "PASSED"), []
    if late_b or unanswered_blockers(film, gate, rs[-1]):
        return "OPEN", late_b + open_b
    if len(rounds_by(film, gate, last.get("author"))) < MAX_ROUNDS:
        return "ANSWERED", open_b
    said = {r.get("id"): r.get("status")
            for r in entries(load_round(rv / f"{gate}-{rs[-1]}.response.json"), "responses")}
    return ("SELF_REVIEWED" if self_only else "PASSED_WITH_OPEN"), [dict(f, response=said.get(f.get("id"))) for f in open_b]


NEXT_STEP = {"ANSWERED": "every BLOCKER is answered, nobody has looked again: draw the picture again, then new {}",
             "SELF_REVIEWED": "only the maker has looked at the last round: the director opens new {} --author director"}


def cmd_status(film: Path, a) -> int:
    for g in GATES:
        st, items = gate_state(film, g)
        print(f"{g}: {st} (rounds {rounds(film)[g] or '-'}; open BLOCKERs {len(items)})")
        for ln in left_to_do(film, g) + ([NEXT_STEP[st].format(g)] if st in NEXT_STEP else []):
            print(f"  {ln}")
    return 0


def cmd_log(film: Path, a) -> int:
    rv = film / "review"
    L = ["# 審查紀錄（GENERATED by tools/review/review.py log; never hand-edited）", ""]
    for g in GATES:
        st, items = gate_state(film, g)
        L.append(f"## {g} — {st}")
        for n in rounds(film)[g]:
            fd = load_round(rv / f"{g}-{n}.findings.json")
            rp = rv / f"{g}-{n}.response.json"
            rmap = {r.get("id"): r for r in entries(load_round(rp), "responses")} if rp.is_file() else {}
            nb = sum(1 for f in entries(fd, "findings") if f.get("severity") == "BLOCKER")
            L.append(f"- 第 {n} 輪（{fd.get('author')}）：{len(entries(fd, 'artefacts'))} 件產物，"
                     f"{len(entries(fd, 'findings'))} 條意見（BLOCKER {nb}），無意見 {len(entries(fd, 'none'))} 窗")
            for f in entries(fd, "findings"):
                r = rmap.get(f.get("id"), {})
                L.append(f"  - {f.get('id')} {f.get('severity')} @{f.get('at_s', '-')} s {f.get('where')}：{f.get('change')}"
                         f"（依據 {f.get('basis', {}).get('kind')} {f.get('basis', {}).get('ref') or ''}）"
                         f" → {r.get('status', '未回覆')}{('：' + r['note']) if r.get('note') else ''}")
        L.append("")
    (rv / "LOG.md").write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {rel(film, rv / 'LOG.md')}")
    return 0


OWN_REVIEWER = "reviewer: dispatcher-main-loop"
# The second name is where this tool writes when the first holds someone else's report; works_contract.py reads both.
VERDICTS = ("verdict.md", "verdict-dispatcher.md")


def verdict_holder(p: Path) -> str | None:
    """The first line of a verdict file, or None when the file is absent or blank (nothing there to lose)."""
    text = p.read_bytes().decode("utf-8-sig", errors="replace").strip() if p.is_file() else ""
    return text.splitlines()[0].strip() if text else None


def verdict_path(film: Path) -> Path:
    """The file this tool may write: its own, or a free one. A report that does not open with OWN_REVIEWER is someone
    else's and is never replaced (proposal 2026-12-01: a clean-context reviewer's report was overwritten)."""
    main, second = (film / "deliver" / "_review" / n for n in VERDICTS)
    held_main, held_second = verdict_holder(main), verdict_holder(second)
    if held_main == OWN_REVIEWER or (held_main is None and held_second is None):
        return main
    if held_second in (None, OWN_REVIEWER):
        return second
    raise Refused(f"deliver/_review/{second.name} holds another reviewer's report ({held_second!r}); this verdict "
                  f"replaces only its own file, so move that one aside under another name and run again")


def cmd_verdict(film: Path, a) -> int:
    note = Path(a.note).read_text(encoding="utf-8").strip() if a.note else ""
    if not note:
        raise Refused("--note <file> with the director's words (what was compared, seen, decided) is required")
    errs = all_errors(film)
    if errs:
        raise Refused(f"review check has {len(errs)} problem(s); run check and fix them first")
    states, unresolved = {}, []
    for g in GATES:
        st, items = gate_state(film, g)
        states[g] = st
        if st in ("OPEN", "ANSWERED"):        # UNFILLED never reaches here: all_errors above reads the same unanswered()
            raise Refused("; ".join([f"{g} is {st} before the verdict"] + (
                left_to_do(film, g) or ["its BLOCKERs are answered: run the next round"])))
        unresolved += [f"{g} {f['id']} @{f.get('at_s', '-')} s {f.get('where')}: {f.get('change')} "
                       f"(basis {f['basis']['kind']} {f['basis'].get('ref', '')}; maker {f.get('response') or 'no response'})"
                       for f in items]
    L = ["reviewer: dispatcher-main-loop", "user_watched: no",
         "gates: " + ", ".join(f"{g} {s}" for g, s in states.items()),
         "unresolved:" + ("" if unresolved else " none")]
    L += [f"  - {u}" for u in unresolved]
    L += ["", note, ""]
    out = verdict_path(film)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    kept = out.name != VERDICTS[0] and verdict_holder(out.parent / VERDICTS[0]) is not None
    print(f"wrote {rel(film, out)} ({len(unresolved)} unresolved)"
          + (f"; {VERDICTS[0]} is another reviewer's and is kept" if kept else ""))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="agent review loop (docs/agent-review-kbt-design.md)")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("windows", "stills"):
        s = sub.add_parser(name)
        s.add_argument("film")
        s.add_argument("--only")
        s.add_argument("--page")
        if name == "windows":
            for k, v in DEFAULTS.items():
                s.add_argument(f"--{k.replace('_', '-')}", dest=k, type=float, default=v)
    s = sub.add_parser("new")
    s.add_argument("film")
    s.add_argument("gate", choices=GATES)
    s.add_argument("--author", choices=("director", "maker"))
    s.add_argument("--storyboard", metavar="F", help="G0 only: the markdown storyboard to judge (default: "
                   "film.timeline.json, else the one 分鏡*.md in the film folder)")
    for name in ("check", "status", "log", "revise"):
        sub.add_parser(name).add_argument("film")
    s = sub.add_parser("verdict")
    s.add_argument("film")
    s.add_argument("--note")
    reception.add_parser(sub)
    a = p.parse_args(argv)
    film = Path(a.film)
    if not film.is_dir():
        print(f"refused: film folder not found: {film.as_posix()}")
        return 1
    if a.cmd == "reception":
        return reception.run(film, a)
    try:
        return {"windows": cmd_windows, "stills": cmd_stills, "revise": cmd_revise, "new": cmd_new, "check": cmd_check,
                "status": cmd_status, "log": cmd_log, "verdict": cmd_verdict}[a.cmd](film, a)
    except Refused as e:
        print(f"refused: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
