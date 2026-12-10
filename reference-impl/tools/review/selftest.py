"""Selftest for tools/review/review.py: real window/still renders on a tiny page plus a known-good and a known-bad
findings file for every invariant the tool enforces (INV-R4, R5, R6, R9, R10, P-4). Exit 0 only if every control holds.

  python -X utf8 tools/review/selftest.py
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import review as R  # noqa: E402

RESULTS: list[tuple[str, str, bool, str]] = []
PAGE = ('<!doctype html><html><body><script>window.__setTime=function(t){'
        'document.documentElement.style.background=t>=3?"#0000ff":"#ff0000";};</script></body></html>')
RESOLVED = {"format": {"size": "160x90", "fps": 30}, "film_end_s": 6.0,
            "picture": [{"id": "A", "t0": 0.0, "transition": {"kind": "cut"}},
                        {"id": "B", "t0": 3.0, "transition": {"kind": "cut"}}],
            "keys": [{"id": "K-A", "clip": "A", "role": "key", "what": "A reads", "t_f": 10, "t": 1.0, "hold": 0.0},
                     {"id": "K-Ab", "clip": "A", "role": "breakdown", "what": "moving", "t_f": 20, "t": 2.0, "hold": 0.0},
                     {"id": "K-B", "clip": "B", "role": "key", "what": "B reads", "t_f": 45, "t": 4.5, "hold": 0.0}]}


def check(name: str, arm: str, ok: bool, detail: str = ""):
    RESULTS.append((name, arm, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'} {name} [{arm}] {detail}")


def run(*args, env=None) -> tuple[int, str]:
    p = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "review.py"), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return p.returncode, p.stdout + p.stderr


# The Q012 round-2 relations file as it was committed (works repo e96f058): a_s / b_s / intent, refused only at G2
Q012_RELATIONS = {"schema_version": 1, "relations": [
    {"id": "R1", "kind": "bookend", "a_s": [1.0, 3.0], "b_s": [55.0, 59.0],
     "intent": "the opening header framing returns at S5, now with both finished branches below it"},
    {"id": "R2", "kind": "callback", "a_s": [15.5, 17.5], "b_s": [55.5, 58.5],
     "intent": "the accent underline on the header returns as the two rule chips"}]}
MD_CLEAN = "# 分鏡\n\n| 鏡 | 內容 |\n|---|---|\n| S1 | 產品名一個字一個字出現 |\n| S2 | 游標點下時間軸，那一格亮起 |\n"
MD_DIRECTIVE = "# 分鏡\n\n| 鏡 | 內容 |\n|---|---|\n| S1 | 產品名放在右下角，字高 48px |\n| S2 | 游標點下時間軸 |\n"
# CB-10 concept: every treatment class use/omit + reason, a used class names what it serves, promise and payoff
CONCEPT_OK = ("# picture concept\nthe field turns from red to blue\n\npromise: S1 the product name\npayoff: S2 the lit frame\n\n"
              "## Treatments\n\n| class | decision | serves | reason |\n|---|---|---|---|\n"
              "| camera | omit | - | one flat stage |\n| transition | use | S1->S2 | the cut is the click |\n"
              "| text-motion | use | S1 | the name draws itself |\n| object-motion | omit | - | nothing moves on its own |\n"
              "| sound | omit | - | silent cut |\n| colour | use | S2 | red to blue marks the change |\n")


def md_film(root: Path, name: str, files: dict) -> Path:
    film = root / name
    film.mkdir(parents=True)
    for fn, text in files.items():
        (film / fn).write_text(text, encoding="utf-8")
    return film


def rgb(png: Path) -> tuple:
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(png), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True)
    return tuple(p.stdout[:3])


def make_film(root: Path) -> Path:
    film = root / "fx-film"
    (film / "build").mkdir(parents=True)
    (film / "build" / "index.html").write_text(PAGE, encoding="utf-8")
    (film / "build" / "timeline.resolved.json").write_text(json.dumps(RESOLVED), encoding="utf-8")
    (film / "film.timeline.json").write_text("{}\n", encoding="utf-8")
    return film


def put(film: Path, name: str, doc: dict) -> Path:
    p = film / "review" / name
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return p


def finding(fid, window, severity="POLISH", kind="feel", ref="", where="headline", change="hold 0.3 s longer"):
    return {"id": fid, "window": window, "at_s": 1.0, "where": where, "change": change, "severity": severity,
            "basis": {"kind": kind, "ref": ref}}


def provider_contracts() -> None:
    """Supply proposal G2 (~/.claude/tools/cross-contracts): what other repos use from this lab still exists under the
    same names, checked on THIS checkout (--root), so a rename on a feature branch fails here before the merge."""
    cc = Path.home() / ".claude" / "tools" / "cross-contracts" / "contracts.py"
    if not cc.is_file():
        print(f"skip cross-contracts (not at {cc.as_posix()})")
        return
    r = subprocess.run([sys.executable, "-X", "utf8", str(cc), "check", "--provider", "motion-video-lab",
                        "--root", str(HERE.parents[1])], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    check("cross-contracts: rows this lab provides still hold", "negative", r.returncode == 0,
          (r.stdout.strip().splitlines()[-1:] or [r.stderr[-200:]])[0] if r.returncode == 0 else r.stdout.strip())


def main() -> int:
    provider_contracts()
    root = Path(tempfile.mkdtemp(prefix="review_selftest_"))
    try:
        film = make_film(root)
        # ---- windows and stills (INV-R2: rendered from the film's own page)
        code, out = run("windows", film)
        idx = json.loads((film / "review" / "windows" / "index.json").read_text(encoding="utf-8"))["windows"]
        check("windows: K windows for key frames only, a T window per boundary", "positive",
              code == 0 and set(idx) == {"K-A", "T-A-B", "K-B"}, f"exit {code}; {sorted(idx)}")
        w = idx.get("T-A-B", {})
        check("T window spans boundary -1.0 .. +1.5 s", "positive", (w.get("t0"), w.get("t1")) == (2.0, 4.5), str(w))
        check("strip written for every window", "positive",
              all((film / v["strip"]).is_file() for v in idx.values()), "")
        code, out = run("stills", film)
        sidx = json.loads((film / "review" / "stills" / "index.json").read_text(encoding="utf-8"))["stills"] if code == 0 else {}
        a, b = (film / sidx[k]["png"] if k in sidx else film / "missing" for k in ("K-A", "K-B"))
        ca, cb = (rgb(a) if a.is_file() else ()), (rgb(b) if b.is_file() else ())
        check("still K-B rendered at its own time (blue after 3 s)", "positive",
              code == 0 and len(cb) == 3 and cb[2] > 200 and cb[0] < 60, f"exit {code}; {cb}")
        check("still K-A at 1.0 s stays red (no offset leak)", "negative",
              len(ca) == 3 and ca[0] > 200 and ca[2] < 60, f"{ca}")
        check("no still for a breakdown", "negative", "K-Ab" not in sidx and not list((film / "review" / "stills").glob("K-Ab*")), "")

        # ---- findings files
        code, out = run("new", film, "G2")
        check("G2 without review/relations.json is refused (default-on)", "positive",
              code == 1 and "relations.json" in out, out.strip()[:120])
        put(film, "relations.json", {"relations": []})
        code, out = run("new", film, "G2")
        check("empty relations without none_reason is refused", "positive", code == 1 and "none_reason" in out, "")
        put(film, "relations.json", {"relations": [], "none_reason": "two colour fields, no shot answers another"})
        code, out = run("new", film, "G2")
        base = json.loads((film / "review" / "G2-1.findings.json").read_text(encoding="utf-8"))
        check("new G2 lists every window strip with its hash", "positive",
              code == 0 and {x["window"] for x in base["artefacts"]} == {"K-A", "T-A-B", "K-B"}, f"exit {code}")
        good = copy.deepcopy(base)
        good["findings"] = [finding("G2-1-01", "K-A")]
        good["none"] = [{"window": "T-A-B", "looked_at": "cut lands on red->blue"},
                        {"window": "K-B", "looked_at": "B readable"}]
        put(film, "G2-1.findings.json", good)
        code, out = run("check", film)
        check("clean round passes", "negative", code == 0, out.strip().splitlines()[-1])

        def bad(name, mut, expect):
            doc = copy.deepcopy(good)
            mut(doc)
            put(film, "G2-1.findings.json", doc)
            code, out = run("check", film)
            check(name, "positive", code == 1 and expect in out, out.strip().splitlines()[0][:160])
            put(film, "G2-1.findings.json", good)

        bad("BLOCKER resting on feel (INV-R4)",
            lambda d: d["findings"].append(finding("G2-1-02", "K-A", "BLOCKER", "feel", "-")), "INV-R4")
        bad("BLOCKER resting on a principle (INV-R4)",
            lambda d: d["findings"].append(finding("G2-1-02", "K-A", "BLOCKER", "principle", "MG-2")), "INV-R4")
        bad("window without a line (INV-R9)", lambda d: d["none"].pop(), "INV-R9")
        bad("none entry without looked_at (INV-R9)", lambda d: d["none"][0].__setitem__("looked_at", " "), "INV-R9")
        bad("whole-film where (INV-R10)",
            lambda d: d["findings"].append(finding("G2-1-03", "K-A", where="整片的所有元素")), "INV-R10")
        bad("empty change", lambda d: d["findings"].append(finding("G2-1-04", "K-A", change="")), "change is empty")
        # a BLOCKER on the fail list is allowed (negative control for the INV-R4 arm)
        ok_b = copy.deepcopy(good)
        ok_b["findings"].append(finding("G2-1-05", "K-B", "BLOCKER", "fail_list", "F-03"))
        put(film, "G2-1.findings.json", ok_b)
        code, out = run("check", film)
        check("BLOCKER on a fail-list item passes", "negative", code == 0, out.strip().splitlines()[-1])
        # stale artefact (P-4)
        strip = film / idx["K-A"]["strip"]
        keep = strip.read_bytes()
        strip.write_bytes(keep + b"x")
        code, out = run("check", film)
        check("artefact changed after the findings (P-4)", "positive", code == 1 and "P-4" in out, "")
        strip.write_bytes(keep)
        # responses (INV-R5)
        put(film, "G2-1.response.json", {"responses": [{"id": "G2-1-01", "status": "declined", "note": "keep the pace"},
                                                       {"id": "G2-1-05", "status": "declined", "note": "no"}]})
        code, out = run("check", film)
        check("declined BLOCKER (INV-R5)", "positive", code == 1 and "INV-R5" in out, "")
        put(film, "G2-1.response.json", {"responses": [{"id": "G2-1-01", "status": "declined", "note": ""},
                                                       {"id": "G2-1-05", "status": "fixed"}]})
        code, out = run("check", film)
        check("declined POLISH without a reason (INV-R5)", "positive", code == 1 and "INV-R5" in out, "")
        put(film, "G2-1.response.json", {"responses": [{"id": "G2-1-01", "status": "declined", "note": "keep the pace"},
                                                       {"id": "G2-1-05", "status": "fixed"}]})
        code, out = run("check", film)
        check("declined POLISH with a reason, fixed BLOCKER", "negative", code == 0, out.strip().splitlines()[-1])
        code, out = run("status", film)
        check("gate with a BLOCKER in its last round is OPEN", "positive", "G2: OPEN" in out, out.strip().splitlines()[2])

        # ---- G0: the director edits the storyboard it was judged on; the round keeps its snapshot (P-4)
        run("new", film, "G0")
        g0 = json.loads((film / "review" / "G0-1.findings.json").read_text(encoding="utf-8"))
        g0["findings"] = [finding("G0-1-01", None, where="A", change="key 0.5 s later")]
        put(film, "G0-1.findings.json", g0)
        # M5: G0 output = storyboard findings + G0-concept.md + relations.json; a G0 round without the concept fails check
        code, out = run("check", film)
        check("G0 round without G0-concept.md is an error", "positive",
              code == 1 and "G0-concept.md" in out, out.strip().splitlines()[0][:140])
        (film / "review" / "G0-concept.md").write_text(" \n\n", encoding="utf-8")
        code, out = run("check", film)
        check("G0-concept.md with only whitespace is an error", "positive", code == 1 and "G0-concept.md" in out, "")
        # CB-10: a concept with prose only (the pre-CB-10 shape) is refused, the value the defect changes is named
        cpath = film / "review" / "G0-concept.md"
        cpath.write_text("# picture concept\nthe field turns from red to blue\n", encoding="utf-8")
        code, out = run("check", film)
        check("CB-10 concept without a treatments table or promise/payoff is an error", "positive",
              code == 1 and "Treatments" in out and "promise:" in out and "payoff:" in out, out.strip().splitlines()[0][:160])
        bad = (CONCEPT_OK.replace("| sound | omit | - | silent cut |\n", "")
               .replace("| transition | use | S1->S2 |", "| transition | use | - |")
               .replace("| camera | omit | - | one flat stage |", "| camera | maybe | - | one flat stage |")
               .replace("| object-motion | omit | - | nothing moves on its own |", "| object-motion | omit | - | |"))
        cpath.write_text(bad, encoding="utf-8")
        code, out = run("check", film)
        check("CB-10 missing class, use without purpose, bad decision, omit without reason: each named", "positive",
              code == 1 and "lacks sound" in out and "transition: use names no line" in out
              and "camera: decision 'maybe'" in out and "object-motion: omit has no reason" in out, out.strip()[:200])
        cpath.write_text(CONCEPT_OK.replace("payoff: S2 the lit frame", "payoff: none"), encoding="utf-8")
        code, out = run("check", film)
        check("CB-10 payoff: none is an error", "positive", code == 1 and "payoff:" in out and "promise:" not in out, "")
        cpath.write_text(CONCEPT_OK, encoding="utf-8")
        code, out = run("check", film)
        check("CB-10 complete concept checks clean", "negative", code == 0, out.strip().splitlines()[-1])
        (film / "film.timeline.json").write_text('{"edited": true}\n', encoding="utf-8")
        code, out = run("check", film)
        check("G0: storyboard edited after the findings still checks clean", "negative", code == 0,
              out.strip().splitlines()[0][:160])
        snap = film / g0["artefacts"][0]["path"]
        keep = snap.read_bytes()
        snap.write_bytes(keep + b" ")
        code, out = run("check", film)
        check("G0: snapshot changed after the findings (P-4)", "positive", code == 1 and "P-4" in out, "")
        snap.write_bytes(keep)

        # ---- G3: a re-render rewrites build/check.md; the round keeps its snapshot (P-4)
        (film / "build" / "check.md").write_text("blocking: FK-R-19\n", encoding="utf-8")
        run("new", film, "G3")
        g3 = json.loads((film / "review" / "G3-1.findings.json").read_text(encoding="utf-8"))
        g3["none"] = [{"window": None, "looked_at": "check.md"}]
        put(film, "G3-1.findings.json", g3)
        (film / "build" / "check.md").write_text("blocking: none\n", encoding="utf-8")
        code, out = run("check", film)
        check("G3: check.md re-rendered after the findings still checks clean", "negative", code == 0,
              out.strip().splitlines()[0][:160])
        snap = film / g3["artefacts"][0]["path"]
        keep = snap.read_bytes()
        snap.write_bytes(keep + b" ")
        code, out = run("check", film)
        check("G3: snapshot changed after the findings (P-4)", "positive", code == 1 and "P-4" in out, "")
        snap.write_bytes(keep)

        # ---- G3 in a works item: filmkit wrote check.md and the sheet beside page/, not build/
        wk = root / "works-item"
        (wk / "build").mkdir(parents=True)
        (wk / "build" / "check.md").write_text("stale lab check\n", encoding="utf-8")
        (wk / "page").mkdir()
        for n, body in (("render.json", "{}"), ("check.md", "blocking: none\n"), ("sheet_1fps.png", "png")):
            (wk / "page" / n).write_text(body, encoding="utf-8")
        arts = R.current_artefacts(wk, "G3")
        check("G3: a works item's page/ render is snapshotted (newest render.json)", "positive",
              len(arts) == 2 and {Path(a["path"]).stem.split("-")[0] for a in arts} == {"check", "sheet_1fps"}
              and all((wk / a["path"]).read_bytes() != b"stale lab check\n" for a in arts), str(arts))
        check("G3: with no render.json the lab build/ folder is used", "negative",
              R.render_dir(film) == film / "build", str(R.render_dir(film)))

        # ---- rounds 2 and 3, then the cap (INV-R6, INV-R7)
        code, out = run("new", film, "G2")
        check("round 2 with nothing re-rendered is refused (INV-R7)", "positive", code == 1 and "nothing new" in out, "")
        run("windows", film, "--only", "K-B", "--post-k", "1.0")
        code, out = run("new", film, "G2")
        r2 = json.loads((film / "review" / "G2-2.findings.json").read_text(encoding="utf-8"))
        check("round 2 lists only the re-rendered window", "positive",
              code == 0 and [x["window"] for x in r2["artefacts"]] == ["K-B"], str([x["window"] for x in r2["artefacts"]]))
        r2["findings"] = [finding("G2-2-01", "K-B", "BLOCKER", "seen_once", "clipped text")]
        put(film, "G2-2.findings.json", r2)
        put(film, "G2-2.response.json", {"responses": [{"id": "G2-2-01", "status": "rebutted", "note": "text is inside"}]})
        run("windows", film, "--only", "K-B", "--post-k", "1.2")
        run("new", film, "G2")
        r3 = json.loads((film / "review" / "G2-3.findings.json").read_text(encoding="utf-8"))
        r3["findings"] = [finding("G2-3-01", "K-B", "BLOCKER", "seen_once", "clipped text")]
        put(film, "G2-3.findings.json", r3)
        put(film, "G2-3.response.json", {"responses": [{"id": "G2-3-01", "status": "rebutted", "note": "still inside"}]})
        run("windows", film, "--only", "K-B", "--post-k", "1.4")
        code, out = run("new", film, "G2")
        check("a 4th round is refused (INV-R6)", "positive", code == 1 and "INV-R6" in out, out.strip()[:120])
        code, out = run("status", film)
        check("round 3 with an open BLOCKER -> PASSED_WITH_OPEN (U-4)", "positive", "G2: PASSED_WITH_OPEN" in out, "")

        # ---- verdict (INV-R8)
        note = root / "note.md"
        note.write_text("比了 K-B 的三輪畫格條；交付，K-B 的字邊緣未解。", encoding="utf-8")
        code, out = run("verdict", film)
        check("verdict without the director's note is refused", "positive", code == 1 and "--note" in out, out.strip()[:100])
        code, out = run("check", film)
        check("earlier rounds stay valid after re-renders (immutable strips)", "negative", code == 0,
              out.strip().splitlines()[0][:160])
        code, out = run("verdict", film, "--note", note)
        v = (film / "deliver" / "_review" / "verdict.md").read_text(encoding="utf-8") if code == 0 else ""
        lines = v.splitlines()
        check("verdict: reviewer, user_watched, the open BLOCKER listed", "positive",
              code == 0 and lines[:2] == ["reviewer: dispatcher-main-loop", "user_watched: no"] and "G2-3-01" in v,
              " | ".join(lines[:4]))
        code, out = run("log", film)
        log = (film / "review" / "LOG.md").read_text(encoding="utf-8") if code == 0 else ""
        check("log generated with every round", "positive", code == 0 and log.count("- 第 ") == 5, "")   # G0-1 + G2-1..3 + G3-1

        # ---- R windows: inter-shot relations from review/relations.json (pair sheet, A row above B row)
        film2 = make_film(root / "rel")
        code, out = run("windows", film2)
        idx2 = json.loads((film2 / "review" / "windows" / "index.json").read_text(encoding="utf-8"))["windows"]
        check("no relations.json -> no R window", "negative", code == 0 and not any(k.startswith("R-") for k in idx2), "")
        rel_good = {"relations": [{"id": "r1", "a": 1.0, "b": 4.5, "kind": "callback", "source": "declared",
                                   "what": "the red field returns as blue"}]}
        put(film2, "relations.json", rel_good)
        code, out = run("windows", film2, "--only", "R-r1")
        idx2 = json.loads((film2 / "review" / "windows" / "index.json").read_text(encoding="utf-8"))["windows"]
        rw = idx2.get("R-r1", {})
        sheet = film2 / rw["strip"] if rw.get("strip") else film2 / "missing"
        px_a = px_b = ()
        if sheet.is_file():
            from PIL import Image
            im = Image.open(sheet).convert("RGB")
            fh = round(R.PAIR_W * 90 / 160)
            x = R.PAIR_PAD + R.PAIR_W // 2
            px_a = im.getpixel((x, R.PAIR_HEAD + R.PAIR_LABEL + fh // 2))
            px_b = im.getpixel((x, R.PAIR_HEAD + 2 * R.PAIR_LABEL + fh + R.PAIR_PAD + fh // 2))
        check("R window: pair sheet, A row at a (red), B row at b (blue)", "positive",
              code == 0 and rw.get("kind") == "R" and len(px_a) == 3 and px_a[0] > 200 and px_a[2] < 60
              and px_b[2] > 200 and px_b[0] < 60, f"exit {code}; A {px_a}; B {px_b}")

        def bad_rel(name, mut, expect):
            doc = copy.deepcopy(rel_good)
            mut(doc["relations"][0])
            put(film2, "relations.json", doc)
            code, out = run("windows", film2, "--only", "R-r1")
            check(name, "positive", code == 1 and expect in out, out.strip()[:140])
            put(film2, "relations.json", rel_good)

        bad_rel("relation with b before a is refused", lambda r: r.update(a=4.5, b=1.0), "a < b")
        bad_rel("relation past the film end is refused", lambda r: r.update(b=9.0), "film end")
        bad_rel("unknown relation kind is refused", lambda r: r.update(kind="vibe"), "kind must be")
        bad_rel("relation without what is refused", lambda r: r.update(what=" "), "what is empty")
        code, out = run("new", film2, "G2")
        g2r = json.loads((film2 / "review" / "G2-1.findings.json").read_text(encoding="utf-8"))
        check("new G2 lists the R window with K/T windows", "positive",
              code == 0 and "R-r1" in {x["window"] for x in g2r["artefacts"]}, f"exit {code}")
        g2r["none"] = [{"window": x["window"], "looked_at": "ok"} for x in g2r["artefacts"] if x["window"] != "R-r1"]
        put(film2, "G2-1.findings.json", g2r)
        code, out = run("check", film2)
        check("R window without a line (INV-R9)", "positive", code == 1 and "R-r1" in out and "INV-R9" in out, "")
        g2r["none"].append({"window": "R-r1", "looked_at": "B answers A: same field, new colour"})
        put(film2, "G2-1.findings.json", g2r)
        code, out = run("check", film2)
        check("R window answered -> clean", "negative", code == 0, out.strip().splitlines()[-1])

        # ---- M9 (a): relations.json is format-checked by `check` and `new G0`, not only at G2
        film3 = make_film(root / "relcheck")
        put_dir = film3 / "review"
        put_dir.mkdir()
        code, out = run("check", film3)
        check("no relations.json -> check clean", "negative", code == 0, out.strip().splitlines()[-1])
        put(film3, "relations.json", Q012_RELATIONS)           # a copy of the Q012 file
        code, out = run("check", film3)
        check("check refuses the Q012 relations shape (a_s / b_s / intent)", "positive",
              code == 1 and "not fields" in out, out.strip().splitlines()[0][:160])
        code, out = run("new", film3, "G0")
        check("new G0 refuses the Q012 relations shape", "positive",
              code == 1 and "not fields" in out and not list((film3 / "review").glob("G0-*.findings.json")), out.strip()[:160])
        put(film3, "relations.json", {"relations": [{"id": "r1", "a": 1.0, "b": 4.5, "kind": "callback",
                                                     "source": "declared", "what": "red comes back as blue"}]})
        code, out = run("check", film3)
        check("check passes a valid relations file", "negative", code == 0, out.strip().splitlines()[-1])
        put(film3, "relations.json", {"relations": [{"id": "r1", "a": "clip:A", "b": "clip:NOPE", "kind": "callback",
                                                     "source": "declared", "what": "x"}]})
        code, out = run("check", film3)
        check("check refuses an anchor that names nothing in the resolved timeline", "positive",
              code == 1 and "names nothing" in out, out.strip().splitlines()[0][:160])
        put(film3, "relations.json", {"relations": [{"id": "r1", "a": 1.0, "b": 9.0, "kind": "callback",
                                                     "source": "declared", "what": "x"}]})
        code, out = run("check", film3)
        check("check refuses a relation past the film end", "positive", code == 1 and "film end" in out, "")

        # ---- M9 (b): G2 windows resolve key:<id> / clip:<id> anchors to seconds; seconds keep working
        put(film3, "relations.json", {"relations": [
            {"id": "ra", "a": "key:K-A", "b": "clip:B", "kind": "callback", "source": "declared", "what": "red returns as blue"},
            {"id": "rs", "a": 1.0, "b": 4.5, "kind": "callback", "source": "declared", "what": "same, in seconds"}]})
        code, out = run("windows", film3, "--only", "R-ra,R-rs")
        wi = json.loads((film3 / "review" / "windows" / "index.json").read_text(encoding="utf-8"))["windows"] if code == 0 else {}
        ra, rs_ = wi.get("R-ra", {}), wi.get("R-rs", {})
        check("anchors key:K-A / clip:B resolve to 1.0 s and 3.0 s", "positive",
              code == 0 and (ra.get("a"), ra.get("b")) == (1.0, 3.0) and ra.get("a_anchor") == "key:K-A",
              f"exit {code}; {ra.get('a')} {ra.get('b')}")
        check("seconds relation still resolves unchanged", "negative", (rs_.get("a"), rs_.get("b")) == (1.0, 4.5), str(rs_.get("a")))
        put(film3, "relations.json", {"relations": [
            {"id": "rb", "a": "clip:B", "b": "key:K-A", "kind": "callback", "source": "declared", "what": "wrong way round"}]})
        code, out = run("windows", film3, "--only", "R-rb")
        check("anchors resolving to a >= b are refused", "positive", code == 1 and "a < b" in out, out.strip()[:140])
        put(film3, "relations.json", {"relations": [
            {"id": "rc", "a": "clip:A", "b": "clip:ZZ", "kind": "callback", "source": "declared", "what": "x"}]})
        code, out = run("windows", film3, "--only", "R-rc")
        check("an unknown anchor is refused at windows", "positive", code == 1 and "names nothing" in out, out.strip()[:140])
        code, out = run("new", film3, "G2")
        check("new G2 refuses an unknown anchor too", "positive", code == 1 and "names nothing" in out, out.strip()[:140])

        # ---- M4: G0 from a markdown storyboard
        f1 = md_film(root / "md", "one", {"分鏡.md": MD_CLEAN})
        code, out = run("new", f1, "G0")
        arts = json.loads((f1 / "review" / "G0-1.findings.json").read_text(encoding="utf-8"))["artefacts"] if code == 0 else []
        snap = f1 / arts[0]["path"] if arts else f1 / "missing"
        check("G0 from the one 分鏡*.md: round opened, snapshot in review/storyboard/ with its sha256", "positive",
              code == 0 and snap.is_file() and snap.parent.name == "storyboard"
              and arts[0]["sha256"] == R.sha256(f1 / "分鏡.md") and snap.suffix == ".md", f"exit {code}; {out.strip()[:120]}")
        check("a clean markdown storyboard prints 0 warn rows", "negative",
              "0 warn(s)" in out and "warn 分鏡" not in out, out.strip()[:200])
        f2 = md_film(root / "md", "dir", {"分鏡.md": MD_DIRECTIVE})
        code, out = run("new", f2, "G0")
        check("a storyboard with a position and a px value prints warns and is NOT refused", "positive",
              code == 0 and "warn 分鏡.md:5" in out and (f2 / "review" / "G0-1.findings.json").is_file(), out.strip()[:200])
        f3 = md_film(root / "md", "two", {"分鏡.md": MD_CLEAN, "分鏡_v2.md": MD_CLEAN + "\n| S3 | 收尾 |\n"})
        code, out = run("new", f3, "G0")
        check("two 分鏡*.md and no --storyboard: refused, both named", "positive",
              code == 1 and "分鏡.md" in out and "分鏡_v2.md" in out and not (f3 / "review").exists(), out.strip()[:160])
        code, out = run("new", f3, "G0", "--storyboard", f3 / "分鏡_v2.md")
        check("--storyboard picks one of several", "negative", code == 0 and (f3 / "review" / "G0-1.findings.json").is_file(), out.strip()[:120])
        f4 = md_film(root / "md", "none", {})
        code, out = run("new", f4, "G0")
        check("no timeline and no markdown storyboard: refused", "positive", code == 1 and "storyboard" in out, out.strip()[:120])
        code, out = run("new", f1, "G2", "--storyboard", f1 / "分鏡.md")
        check("--storyboard on a gate other than G0 is refused", "positive", code == 1 and "G0 only" in out, out.strip()[:120])
        code, out = run("check", f1)
        check("G0 on markdown without G0-concept.md: check errors", "positive", code == 1 and "G0-concept.md" in out, "")
        (f1 / "review" / "G0-concept.md").write_text(CONCEPT_OK, encoding="utf-8")
        (f1 / "分鏡.md").write_text(MD_DIRECTIVE, encoding="utf-8")        # the live storyboard changes; the snapshot judged stays
        code, out = run("check", f1)
        check("G0 on markdown with the concept, live storyboard edited since: check clean", "negative", code == 0, out.strip().splitlines()[-1])

        # ---- review checklists (tools/review/checklists.json): reading aids copied into the skeleton, never refused
        g0md = json.loads((f1 / "review" / "G0-1.findings.json").read_text(encoding="utf-8"))
        ids = {c["id"]: c["applies"] for c in g0md.get("checklists") or []}
        check("G0 on a markdown storyboard (no film_type): story lists copied as unknown-film-type", "positive",
              ids == {"G0-EMO": "unknown-film-type", "G0-CONT": "unknown-film-type"}, str(ids))
        check("a skeleton carrying checklists still checks clean (see the check above)", "negative",
              code == 0 and bool(ids), "")
        ftf = root / "ft"
        ftf.mkdir()
        (ftf / "film.timeline.json").write_text(json.dumps({"decisions": {"film_type": {"value": "music-video"}}}),
                                                encoding="utf-8")
        got = [c["id"] for c in R.checklists_for("G0", R.film_type_of(ftf))]
        check("music-video at G0: emotion gap and continuity lists apply", "positive",
              got == ["G0-EMO", "G0-CONT"] and all(c["items"] for c in R.checklists_for("G0", "music-video")), str(got))
        (ftf / "film.timeline.json").write_text(json.dumps({"decisions": {"film_type": {"value": "product-tour"}}}),
                                                encoding="utf-8")
        got = [c["id"] for c in R.checklists_for("G0", R.film_type_of(ftf))]
        check("product-tour at G0: no story list", "negative", got == [], str(got))
        got = [c["id"] for c in R.checklists_for("G2", "product-tour")]
        check("any film at G2: the feedback-layer list applies", "positive", got == ["FX-LAYERS"], str(got))
        check("G1 carries no list (stills: no motion to judge)", "negative", R.checklists_for("G1", "music-video") == [], "")
        check("a missing checklists file gives no lists, no crash", "negative",
              R.checklists_for("G0", "music-video", root / "absent.json") == [], "")

        # ---- library missing: a notice, not a crash
        home = root / "no-home"
        home.mkdir()
        env_nolib = {**os.environ, "USERPROFILE": str(home), "HOME": str(home)}
        put(film3, "relations.json", Q012_RELATIONS)
        code, out = run("check", film3, env=env_nolib)
        check("work-structure library missing: check prints a notice, no crash, relations check skipped", "positive",
              code == 0 and "notice: work-structure library not found" in out and "Traceback" not in out, out.strip()[:200])
        f5 = md_film(root / "md", "nolib", {"分鏡.md": MD_DIRECTIVE})
        code, out = run("new", f5, "G0", env=env_nolib)
        check("work-structure library missing: G0 from markdown still opens, scan skipped with a notice", "negative",
              code == 0 and "notice: work-structure library not found" in out, out.strip()[:200])

        import selftest_reception  # reception check controls (docs/reception-check-design.md)
        selftest_reception.controls(check, run, root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    fails = [r for r in RESULTS if not r[2]]
    pos_fired = sum(1 for r in RESULTS if r[1] == "positive" and r[2])
    print(f"review selftest: {len(RESULTS) - len(fails)} pass, {len(fails)} fail; positive arms fired: {pos_fired}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
