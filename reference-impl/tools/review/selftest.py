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


def gate_line(film: Path, gate: str) -> str:
    """What `status` says of one gate: its line and the `not filled in` lines under it, on one line."""
    out, keep = [], False
    for ln in run("status", film)[1].splitlines():
        keep = ln.startswith(f"{gate}:") or (keep and ln.startswith("  "))
        if keep:
            out.append(ln.strip())
    return " ".join(out)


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
        # an unfilled round holds no BLOCKER and read as PASSED until 2026-12-22 (Q012 G1-2, 15 windows, none answered)
        out = gate_line(film, "G2")
        check("a round nobody filled in is UNFILLED, its windows named (build before: PASSED)", "positive",
              out.startswith("G2: UNFILLED") and all(k in out for k in ("G2-1", "K-A", "K-B", "T-A-B")), out)
        good = copy.deepcopy(base)
        good["findings"] = [finding("G2-1-01", "K-A")]
        good["none"] = [{"window": "T-A-B", "looked_at": "cut lands on red->blue"},
                        {"window": "K-B", "looked_at": "B readable"}]
        put(film, "G2-1.findings.json", good)
        code, out = run("check", film)
        check("clean round passes", "negative", code == 0, out.strip().splitlines()[-1])
        out = gate_line(film, "G2")
        check("every window answered and no BLOCKER -> PASSED", "negative", out.startswith("G2: PASSED "), out)
        half = copy.deepcopy(good)
        half["none"].pop()
        put(film, "G2-1.findings.json", half)
        out = gate_line(film, "G2")
        check("one window left without a line -> UNFILLED, only that window named (build before: PASSED)", "positive",
              out.startswith("G2: UNFILLED") and "K-B" in out and "K-A" not in out, out)
        put(film, "G2-1.findings.json", good)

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
        check("a BLOCKER answered as fixed with no later round is ANSWERED and says what is next (build before: OPEN)",
              "positive", "G2: ANSWERED" in out and "then new G2" in out, gate_line(film, "G2"))
        answered = (film / "review" / "G2-1.response.json").read_text(encoding="utf-8")
        put(film, "G2-1.response.json", {"responses": [{"id": "G2-1-01", "status": "declined", "note": "keep the pace"}]})
        check("gate with an unanswered BLOCKER in its last round is OPEN", "negative",
              gate_line(film, "G2").startswith("G2: OPEN"), gate_line(film, "G2"))
        (film / "review" / "G2-1.response.json").write_text(answered, encoding="utf-8")

        # ---- G0: the director edits the storyboard it was judged on; the round keeps its snapshot (P-4)
        run("new", film, "G0")
        g0 = json.loads((film / "review" / "G0-1.findings.json").read_text(encoding="utf-8"))
        out = gate_line(film, "G0")
        check("G0 has no windows: a round with no line at all is UNFILLED (build before: PASSED)", "positive",
              out.startswith("G0: UNFILLED") and R.NO_LINE in out, out)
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
        code, out = run("new", film, "G3")
        check("G3: `new` prints the page scan note and still opens the round without a render.json", "positive",
              code == 0 and "pagescan: not in this render (no render.json)" in out, out[-300:])
        g3 = json.loads((film / "review" / "G3-1.findings.json").read_text(encoding="utf-8"))
        code, out = run("check", film)
        check("G3 has no windows: `check` refuses the unfilled round (build before: 0 problems)", "positive",
              code == 1 and "G3-1.findings.json: " + R.NO_LINE in out and "INV-R9" in out, out.strip().splitlines()[0][:160])
        g3["none"] = [{"window": None, "looked_at": " "}]
        put(film, "G3-1.findings.json", g3)
        out = gate_line(film, "G3")
        check("G3 with a none entry that says nothing is still UNFILLED (build before: PASSED)", "positive",
              out.startswith("G3: UNFILLED"), out)
        g3["none"] = [{"window": None, "looked_at": "check.md"}]
        put(film, "G3-1.findings.json", g3)
        out = gate_line(film, "G3")
        check("G3 looked at and nothing found -> PASSED", "negative", out.startswith("G3: PASSED "), out)
        put(film, "G3-1.findings.json", dict(g3, author="maker"))
        out = gate_line(film, "G3")
        check("the same G3 round written by the maker is SELF_REVIEWED (build before: PASSED)", "positive",
              out.startswith("G3: SELF_REVIEWED") and "--author director" in out, out)
        code, out = run("new", film, "G3")
        g3b = film / "review" / "G3-2.findings.json"
        listed = json.loads(g3b.read_text(encoding="utf-8"))["artefacts"] if g3b.is_file() else []
        check("the director's round lists what only the maker has seen (build before: refused, nothing new)", "positive",
              code == 0 and [x["sha256"] for x in listed] == [x["sha256"] for x in g3["artefacts"]], out[:200])
        g3b.unlink(missing_ok=True)
        put(film, "G3-1.findings.json", g3)
        code, out = run("new", film, "G3")
        check("a director's own earlier round still leaves nothing new (INV-R7)", "negative",
              code == 1 and "nothing new" in out, out[:200])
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
        # a later version renders in page_v<n>/ beside the old page/ (S9 v3, 2026-12-24: G3 would have read v1's check.md)
        vk = root / "works-item-versions"
        t0 = 1_700_000_000
        for i, d in enumerate(("page_v2", "page", "page_v3")):      # page_v2 is the oldest render, page_v3 the newest
            (vk / d).mkdir(parents=True)
            for n, body in (("render.json", "{}"), ("check.md", f"check of {d}\n"), ("sheet_1fps.png", d)):
                (vk / d / n).write_text(body, encoding="utf-8")
            os.utime(vk / d / "render.json", (t0 + i, t0 + i))
        arts = R.current_artefacts(vk, "G3")
        check("G3: a later version's page_v3/ render wins over page/ when its render.json is newest", "positive",
              R.render_dir(vk) == vk / "page_v3"
              and any((vk / a["path"]).read_text(encoding="utf-8") == "check of page_v3\n" for a in arts
                      if Path(a["path"]).stem.startswith("check")), str(R.render_dir(vk)))
        (vk / "page_v3_backup").mkdir()
        (vk / "page_v3_backup" / "render.json").write_text("{}", encoding="utf-8")      # newest of all, not a version
        check("G3: a folder that only starts with page_v is no version, even with the newest render.json", "negative",
              R.render_dir(vk) == vk / "page_v3", str(R.render_dir(vk)))
        shutil.rmtree(vk / "page_v3_backup")
        os.utime(vk / "page" / "render.json", (t0 + 9, t0 + 9))
        check("G3: a re-rendered page/ still wins over older page_v2/ and page_v3/", "negative",
              R.render_dir(vk) == vk / "page", str(R.render_dir(vk)))

        # ---- G3 takes the page scan the render recorded as read (user ruling R-G3 2026-12-12: listed, never blocks)
        (wk / "page" / "final.pagescan.md").write_text("QF-6 float-y 2 rows\n", encoding="utf-8")
        scan_rec = {"status": "read", "md": "final.pagescan.md", "json": "final.pagescan.json",
                    "listed": {"QF-6": 2, "QF-2": 1}, "undetermined": []}
        (wk / "page" / "render.json").write_text(json.dumps({"pagescan": scan_rec}), encoding="utf-8")
        arts = R.current_artefacts(wk, "G3")
        stems = sorted(Path(a["path"]).name.rsplit("-", 1)[0] for a in arts)
        check("G3: the render's page scan is snapshotted with check.md and the sheet", "positive",
              stems == ["check", "final.pagescan", "sheet_1fps"], str(stems))
        note = R.pagescan_of(wk / "page")[1]
        check("G3: the reading note counts the listed rows by kind", "positive",
              "3 item(s)" in note and "QF-6 2" in note and "never a verdict" in note, note)
        (wk / "page" / "render.json").write_text(json.dumps({"pagescan": {"status": "skipped", "why": "--no-pagescan"}}),
                                                 encoding="utf-8")
        arts = R.current_artefacts(wk, "G3")
        check("G3: a skipped scan is not taken, even with a report file left beside it", "negative",
              len(arts) == 2 and "skipped in this render (--no-pagescan)" in R.pagescan_of(wk / "page")[1],
              f"{len(arts)} artefact(s); {R.pagescan_of(wk / 'page')[1]}")
        (wk / "page" / "render.json").write_text(json.dumps({"pagescan": dict(scan_rec, md="gone.pagescan.md")}),
                                                 encoding="utf-8")
        check("G3: a report render.json names but that is missing is not taken and is said", "negative",
              len(R.current_artefacts(wk, "G3")) == 2 and "not beside render.json" in R.pagescan_of(wk / "page")[1],
              R.pagescan_of(wk / "page")[1])
        # no shape of render.json may refuse or crash the round (review 2026-12-12: a list `listed` raised)
        shapes = {"listed as a list": {"pagescan": dict(scan_rec, listed=[["QF-6", 2]], undetermined="QF-3")},
                  "render.json a list": [], "render.json null": None,
                  "md a path out of the folder": {"pagescan": dict(scan_rec, md="../final.pagescan.md")}}
        got = {}
        for label, body in shapes.items():
            (wk / "page" / "render.json").write_text(json.dumps(body), encoding="utf-8")
            try:
                got[label] = (len(R.current_artefacts(wk, "G3")), R.pagescan_of(wk / "page")[1])
            except Exception as e:      # the defect this guards: any escape here kills `new G3`
                got[label] = ("raised", repr(e))
        check("G3: malformed render.json shapes never raise; the older artefacts stay", "negative",
              got["listed as a list"][0] == 3 and "0 item(s)" in got["listed as a list"][1]
              and got["render.json a list"][0] == 2 and got["render.json null"][0] == 2
              and got["md a path out of the folder"][0] == 2, str(got))
        (wk / "page" / "render.json").write_text("{trunc", encoding="utf-8")
        check("G3: an unreadable render.json is said as unreadable, not as an old render", "negative",
              "not read (" in R.pagescan_of(wk / "page")[1] and "unreadable" in R.pagescan_of(wk / "page")[1],
              R.pagescan_of(wk / "page")[1])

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
        own = {k: json.loads((film / "review" / f"G2-{k}.findings.json").read_text(encoding="utf-8")) for k in (1, 2, 3)}
        for k, d in own.items():
            put(film, f"G2-{k}.findings.json", dict(d, author="maker"))
        out = gate_line(film, "G2")
        check("three rounds by the maker alone never close the gate (build before: PASSED_WITH_OPEN)", "positive",
              out.startswith("G2: SELF_REVIEWED"), out)
        code, out = run("new", film, "G2")
        g24 = film / "review" / "G2-4.findings.json"
        check("after the maker's three rounds the director still opens a round (build before: refused)", "positive",
              code == 0 and g24.is_file() and "INV-R6" not in run("check", film)[1], out[:160])
        g24.unlink(missing_ok=True)
        code, out = run("new", film, "G2", "--author", "maker")
        check("a 4th round by the maker is refused (INV-R6)", "negative", code == 1 and "INV-R6" in out, out[:120])
        for k, d in own.items():
            put(film, f"G2-{k}.findings.json", d)
        code, out = run("status", film)
        check("round 3 with an open BLOCKER -> PASSED_WITH_OPEN (U-4)", "positive", "G2: PASSED_WITH_OPEN" in out, "")

        # ---- pictures drawn before the page or the timeline changed
        st = make_film(root / "stale_case")
        run("stills", st)
        arts = R.current_artefacts(st, "G1")
        check("stills drawn from the page as it is now: nothing stale", "negative", R.stale_pictures(st, "G1", arts) == [],
              str(R.stale_pictures(st, "G1", arts)))
        idx = st / "review" / "stills" / "index.json"
        keep_idx, page = idx.read_text(encoding="utf-8"), st / "build" / "index.html"
        old = json.loads(keep_idx)
        for v in old["stills"].values():
            v.pop("page_state")
        write = lambda d: idx.write_text(json.dumps(d), encoding="utf-8")  # noqa: E731
        write(old)
        check("a still with no recorded page reads `cannot tell`, never as current", "positive",
              all("cannot tell" in x for x in R.stale_pictures(st, "G1", arts)) and len(arts) == 2, "")
        moved = json.loads(keep_idx)
        moved["stills"]["K-B"]["t"] = 4.0
        write(moved)
        got = R.stale_pictures(st, "G1", arts)
        check("a key the timeline moved is stale, the other is not", "positive",
              len(got) == 1 and got[0].startswith("K-B: stale"), str(got))
        idx.write_text(keep_idx, encoding="utf-8")
        page.write_text(PAGE.replace("#0000ff", "#00ff00"), encoding="utf-8")
        code, out = run("new", st, "G1")
        doc = json.loads((st / "review" / "G1-1.findings.json").read_text(encoding="utf-8"))
        check("`new` on stills drawn before a page edit warns and writes it into the round (build before: silent)",
              "positive", code == 0 and out.count("changed after it was drawn") == 2 and len(doc.get("stale", [])) == 2,
              out[:200])

        # ---- verdict (INV-R8)
        note = root / "note.md"
        note.write_text("比了 K-B 的三輪畫格條；交付，K-B 的字邊緣未解。", encoding="utf-8")
        code, out = run("verdict", film)
        check("verdict without the director's note is refused", "positive", code == 1 and "--note" in out, out.strip()[:100])
        code, out = run("check", film)
        check("earlier rounds stay valid after re-renders (immutable strips)", "negative", code == 0,
              out.strip().splitlines()[0][:160])
        r1 = json.loads((film / "review" / "G2-1.findings.json").read_text(encoding="utf-8"))
        put(film, "G2-1.findings.json", dict(r1, none=[]))
        out = gate_line(film, "G2")
        check("round 1 unfilled under two answered rounds: the gate is UNFILLED and the file to fill is named "
              "(build before: PASSED_WITH_OPEN)", "positive",
              out.startswith("G2: UNFILLED") and "review/G2-1.findings.json" in out and "G2-3" not in out, out)
        # filling that round late may bring a BLOCKER no response has seen: it is open, whatever the last round says
        put(film, "G2-1.findings.json", dict(r1, findings=r1["findings"] + [
            finding("G2-1-09", "T-A-B", "BLOCKER", "seen_once", "white flash")]))
        out = gate_line(film, "G2")
        check("a BLOCKER written late into round 1 with no response keeps the gate OPEN (build before: PASSED_WITH_OPEN)",
              "positive", out.startswith("G2: OPEN"), out)
        put(film, "G2-1.findings.json", r1)
        out = gate_line(film, "G2")
        check("round 1's own BLOCKER, answered in its response, does not reopen the gate", "negative",
              any(f["severity"] == "BLOCKER" for f in r1["findings"]) and out.startswith("G2: PASSED_WITH_OPEN"), out)
        # hand-written shapes answer nothing and never crash `status` (deliver reads the same function)
        got = {}
        for label, mut in {"none a string": {"none": "all fine"}, "none a list of strings": {"none": ["all fine"]},
                           "a finding on two windows": {"none": [], "findings": [finding("G2-1-01", ["K-A", "K-B"])]},
                           "findings null": {"findings": None, "none": None}}.items():
            put(film, "G2-1.findings.json", dict(r1, **mut))
            got[label] = gate_line(film, "G2").split(" (")[0]
        put(film, "G2-1.findings.json", r1)
        check("malformed lines in a findings file read as UNFILLED, no crash", "positive",
              set(got.values()) == {"G2: UNFILLED"}, str(got))
        # an answer is `fixed`, or `rebutted` with a reason: a response file that only exists answers nothing
        resp = {n: json.loads((film / "review" / f"G2-{n}.response.json").read_text(encoding="utf-8")) for n in (1, 3)}
        got = {}
        for label, n, doc in (("round 1 id only", 1, {"responses": [{"id": f["id"]} for f in r1["findings"]]}),
                              ("round 3 skipped", 3, {"responses": []}),
                              ("round 3 rebutted, no reason", 3, {"responses": [{"id": "G2-3-01", "status": "rebutted"}]}),
                              ("round 3 a map", 3, {"responses": {"G2-3-01": {"status": "fixed"}}})):
            put(film, f"G2-{n}.response.json", doc)
            out = gate_line(film, "G2")
            got[label] = out.split(" (")[0] + (" names the file" if f"review/G2-{n}.response.json" in out else "")
            put(film, f"G2-{n}.response.json", resp[n])
        check("a response that answers no BLOCKER keeps the gate OPEN and is named (build before: PASSED_WITH_OPEN, or a "
              "traceback)", "positive", set(got.values()) == {"G2: OPEN names the file"}, str(got))
        got = []
        for doc, why in (([], "not a JSON object"), ({"responses": resp[3]["responses"] + [{"id": ["a", "b"], "status": "fixed"}]},
                                                     "must be one string")):
            put(film, "G2-3.response.json", doc)
            code, out = run("status", film)
            got.append(code == 1 and "G2-3.response.json: " in out and why in out and "Traceback" not in out)
        check("a response file that is no JSON object, or gives one entry two ids, is refused by name (build before: a "
              "traceback)", "positive", got == [True, True], out.strip()[-160:])
        put(film, "G2-3.response.json", resp[3])
        (film / "review" / "G2-1.response.json").unlink()
        code, out = run("verdict", film, "--note", note)
        check("verdict over an unanswered BLOCKER of round 1 names the file to write (build before: written, not listed)",
              "positive", code == 1 and "review/G2-1.response.json" in out, out.strip()[:200])
        put(film, "G2-1.response.json", resp[1])
        put(film, "G2-1.findings.json", dict(r1, none=["all fine"]))
        code, out = run("check", film)
        check("check names a line of another shape (build before: a traceback)", "positive",
              code == 1 and "G2-1.findings.json: none must be a list of objects" in out, out.strip()[:200])
        put(film, "G2-1.findings.json", r1)
        code, out = run("verdict", film, "--note", note)
        v = (film / "deliver" / "_review" / "verdict.md").read_text(encoding="utf-8") if code == 0 else ""
        lines = v.splitlines()
        check("verdict: reviewer, user_watched, the open BLOCKER listed", "positive",
              code == 0 and lines[:2] == ["reviewer: dispatcher-main-loop", "user_watched: no"] and "G2-3-01" in v,
              " | ".join(lines[:4]))

        # ---- two reviewers, two files (proposal 2026-12-01: `verdict` overwrote the clean reviewer's report)
        main_v, own_v = (film / "deliver" / "_review" / n for n in ("verdict.md", "verdict-dispatcher.md"))
        held = lambda p: p.read_bytes() if p.is_file() else None

        def verdict_again(before_main, before_own, word):
            """Set both files (None = absent), run `verdict` with a note holding `word`."""
            for p, data in ((main_v, before_main), (own_v, before_own)):
                p.unlink(missing_ok=True)
                if data is not None:
                    p.write_bytes(data)
            note2 = root / "note2.md"
            note2.write_text(word, encoding="utf-8")
            code, out = run("verdict", film, "--note", note2)
            return code, out

        def ours(p, word):
            t = (held(p) or b"").decode("utf-8", errors="replace")
            return t.startswith("reviewer: dispatcher-main-loop\nuser_watched: no\n") and word in t

        clean = "\ufeffreviewer: subagent-clean-context\r\nuser_watched: no\r\n\r\n看了並排圖：ship-with-notes。\r\n".encode("utf-8")
        code, out = verdict_again(clean, None, "第一版")
        check("another reviewer's verdict.md is kept byte for byte and ours gets its own file (build before: overwritten)",
              "positive", code == 0 and held(main_v) == clean and ours(own_v, "第一版") and "verdict-dispatcher.md" in out,
              out.strip()[:200])
        code, out = verdict_again(clean, held(own_v), "第二版")
        check("a re-run updates our own file and leaves the other reviewer's alone", "positive",
              code == 0 and held(main_v) == clean and ours(own_v, "第二版") and not ours(own_v, "第一版"), out.strip()[:200])
        for label, data in (("with no reviewer: line", b"# notes by hand\nhold the last frame\n"),
                            ("in UTF-16 (PowerShell 5.1 `>`)", "reviewer: author\r\nok\r\n".encode("utf-16"))):
            code, out = verdict_again(data, None, "甲")
            check(f"a verdict.md {label} is not ours: kept", "positive",
                  code == 0 and held(main_v) == data and ours(own_v, "甲"), out.strip()[:160])
        for label, data in (("missing", None), ("empty", b"")):
            code, out = verdict_again(data, b"reviewer: dispatcher-main-loop\nuser_watched: no\n\nold\n", "乙")
            check(f"verdict.md {label}, our own file already there: that one is updated, never a second copy", "positive",
                  code == 0 and held(main_v) == data and ours(own_v, "乙"), out.strip()[:160])
        third = b"reviewer: someone-else\nkeep me\n"
        code, out = verdict_again(clean, third, "丙")
        check("both files held by other reviewers: refused by name, neither touched", "positive",
              code == 1 and "verdict-dispatcher.md" in out and held(main_v) == clean and held(own_v) == third,
              out.strip()[:200])
        for label, data in (("missing", None), ("empty", b""), ("blank", b"\xef\xbb\xbf \r\n\n")):
            code, out = verdict_again(data, None, "丁")
            check(f"verdict.md {label}: written there, no second file", "negative",
                  code == 0 and ours(main_v, "丁") and held(own_v) is None, out.strip()[:160])
        code, out = verdict_again(held(main_v), None, "戊")
        check("our own verdict.md is updated in place, no second file", "negative",
              code == 0 and ours(main_v, "戊") and held(own_v) is None, out.strip()[:160])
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
        f1g0 = json.loads((f1 / "review" / "G0-1.findings.json").read_text(encoding="utf-8"))
        put(f1, "G0-1.findings.json", dict(f1g0, none=[{"window": None, "looked_at": "both shots"}]))     # its checklists stay unanswered
        (f1 / "分鏡.md").write_text(MD_DIRECTIVE, encoding="utf-8")        # the live storyboard changes; the snapshot judged stays
        code, out = run("check", f1)
        check("G0 on markdown with the concept, live storyboard edited since: check clean", "negative", code == 0, out.strip().splitlines()[-1])

        # ---- review checklists (tools/review/checklists.json): reading aids copied into the skeleton, never refused
        g0md = json.loads((f1 / "review" / "G0-1.findings.json").read_text(encoding="utf-8"))
        ids = {c["id"]: c["applies"] for c in g0md.get("checklists") or []}
        check("G0 on a markdown storyboard (no film_type): story lists copied as unknown-film-type", "positive",
              {k: ids.get(k) for k in ("G0-EMO", "G0-CONT")} == {"G0-EMO": "unknown-film-type", "G0-CONT": "unknown-film-type"}, str(ids))
        check("G0 on a markdown storyboard: the recurring-object question applies whatever the film type", "positive",
              set(ids) == {"G0-EMO", "G0-CONT", "G0-OBJ"} and ids["G0-OBJ"] != "unknown-film-type", str(ids))
        check("a skeleton carrying checklists still checks clean (see the check above)", "negative",
              code == 0 and bool(ids), "")
        ftf = root / "ft"
        ftf.mkdir()
        (ftf / "film.timeline.json").write_text(json.dumps({"decisions": {"film_type": {"value": "music-video"}}}),
                                                encoding="utf-8")
        got = [c["id"] for c in R.checklists_for("G0", R.film_type_of(ftf))]
        check("music-video at G0: emotion gap, continuity and recurring-object lists apply", "positive",
              got == ["G0-EMO", "G0-CONT", "G0-OBJ"] and all(c["items"] for c in R.checklists_for("G0", "music-video")), str(got))
        (ftf / "film.timeline.json").write_text(json.dumps({"decisions": {"film_type": {"value": "product-tour"}}}),
                                                encoding="utf-8")
        got = [c["id"] for c in R.checklists_for("G0", R.film_type_of(ftf))]
        check("product-tour at G0: no story list, only the recurring-object question", "negative", got == ["G0-OBJ"], str(got))
        got = [c["id"] for c in R.checklists_for("G2", "product-tour")]
        check("any film at G2: the feedback-layer list applies", "positive", got == ["FX-LAYERS"], str(got))
        check("G1 carries no list (stills: no motion to judge)", "negative", R.checklists_for("G1", "music-video") == [], "")
        check("a missing checklists file gives no lists, no crash", "negative",
              R.checklists_for("G0", "music-video", root / "absent.json") == [], "")

        # ---- revise: only the seconds the last --revise render changed
        fr = make_film(root / "rev")
        pg = fr / "build" / "index.html"
        src = pg.read_text(encoding="utf-8")
        end = json.loads((fr / "build" / "timeline.resolved.json").read_text(encoding="utf-8"))
        render_cmd = [sys.executable, "-X", "utf8", str(HERE.parent / "filmkit" / "render.py"), str(pg), "-o", str(fr / "build" / "final.mp4"),
                      "--duration", repr(float(end["film_end_s"])), "--size", end["format"]["size"], "--fps", str(end["format"]["fps"]),
                      "--no-pagescan", "--jobs", "2", "--revise"]
        subprocess.run(render_cmd, capture_output=True)
        code, out = run("revise", fr)
        check("revise after a first render refuses: nothing to compare with", "positive", code == 1 and "nothing to compare" in out, out.strip()[:200])
        subprocess.run(render_cmd, capture_output=True)
        code, out = run("revise", fr)
        check("revise with no edit says no picture changed and writes nothing", "negative", code == 0 and "no picture changed" in out
              and not list((fr / "review").glob("revise-*")), out.strip()[:200])
        pg.write_text(src.replace("window.__setTime", "var mk=document.createElement('i');mk.style.cssText="
                      "'position:absolute;left:0;top:0;width:30px;height:30px;background:#0f0';document.body.appendChild(mk);"
                      "window.__mk=t=>{mk.style.display=(t>=0.5&&t<1)?'block':'none'};window.__setTime", 1)
                      .replace("</body>", "<script>const was=window.__setTime;window.__setTime=t=>{window.__mk(t);return was(t)};</script></body>"), encoding="utf-8")
        subprocess.run(render_cmd, capture_output=True)
        code, out = run("revise", fr)
        idx = fr / "review" / "revise-1" / "index.json"
        doc = json.loads(idx.read_text(encoding="utf-8")) if idx.is_file() else {}
        rj = fr / "build" / "render.json"
        good = rj.read_text(encoding="utf-8")
        rj.write_text(json.dumps({**json.loads(good), "status": "failed", "run_id": "later"}), encoding="utf-8")
        c2, o2 = run("revise", fr)
        check("revise after a render that failed refuses", "positive", c2 == 1 and "did not publish" in o2, o2.strip()[:200])
        rj.write_text(good, encoding="utf-8")
        check("revise after an edit at 0.5-1 s writes one before/after sheet of those seconds", "positive",
              code == 0 and doc.get("new") == [[0.5, 1.0]] and len(doc["sheets"]) == 1 and (fr / doc["sheets"][0]["png"]).is_file(), out.strip()[:300])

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
