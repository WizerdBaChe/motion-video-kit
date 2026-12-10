"""Reception-check controls (docs/reception-check-design.md), run from selftest.py (INV-9). No model is called:
answers and codes are written by hand, oneshot is only dry-run. Each control is a known-good or a known-bad input.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import reception as RC

HOME_MD = ("# questions\n\n- #5 one thing: 這個小工具會一直記得你，就算重新開機也找得回來\n"
           "- #4 reader: 喜歡小工具影片、第一次看到這個角色的觀眾\n"
           "- story: 早上開機，陪你一整天，晚上沒電，隔天又醒來\n"
           "- #7 subject: 一個戴眼鏡的方塊小助手\n")
THEME = "這個小工具會一直記得你，就算重新開機也找得回來"
AUD = "喜歡小工具影片、第一次看到這個角色的觀眾"
STORY = "早上開機，陪你一整天，晚上沒電，隔天又醒來"
SUBJ = "一個戴眼鏡的方塊小助手"


def mp4(path: Path, colour: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s=160x90:d=6", "-r", "30",
                    "-pix_fmt", "yuv420p", str(path)], check=True)


def declared(film: Path, fields: dict) -> None:
    RC.jwrite(film / "review" / "reception" / "declared.json", {"schema": "reception-declared/1", "fields": fields})


def good_fields() -> dict:
    return {"RF-THEME": {"home": "build/questions.md", "quote": THEME},
            "RF-STORY": {"home": "build/questions.md", "quote": STORY},
            "RF-SUBJECT": {"home": "build/questions.md", "quote": SUBJ},
            "RF-VISUAL": None,
            "RF-AUDIENCE": {"home": "build/questions.md", "quote": AUD}}


def answers(edition: str, text="一個方塊小助手陪人過一天") -> dict:
    return {"answers": [{"window": w, "field": f, "text": text, "evidence_s": [1, 3], "confidence": "sure"}
                        for w, f in RC.asked(edition)], "title_suggestion": "小助手的一天"}


def coded_for(pack: dict, code_of) -> dict:
    return {"codes": [{"reader": r["id"], "window": w, "field": f, "code": code_of(r, w, f), "why": "-"}
                      for r in pack["readers"] for w, f in RC.asked(pack["edition"])],
            "unexpected": [{"field": "RF-VISUAL", "text": "卡片"}]}


def controls(check, run, root: Path) -> None:
    stub = root / "oneshot-stub"        # the dry-run controls only need run.py to exist; nothing is executed
    stub.mkdir(parents=True)
    (stub / "run.py").write_text("", encoding="utf-8")
    os.environ["ONESHOT_LAB"] = str(stub)
    film = root / "reception-film"
    (film / "build").mkdir(parents=True)
    (film / "build" / "questions.md").write_text(HOME_MD, encoding="utf-8")
    RC.jwrite(film / "state.json", {"film_id": "selftest-gadget-film"})
    c1, c2 = film / "page" / "final.mp4", film / "page_v2" / "final.mp4"
    mp4(c1, "red")
    mp4(c2, "blue")
    C1 = ["--candidate", "page/final.mp4"]

    code, out = run("reception", "pack", film, "--edition", "lite", *C1)
    check("reception pack without declared.json is refused", "negative",
          code == 1 and "declared.json missing" in out, out.strip()[:160])

    bad = good_fields()
    bad["RF-THEME"] = {"home": "build/questions.md", "quote": "這句不在家裡"}
    declared(film, bad)
    code, out = run("reception", "pack", film, "--edition", "lite", *C1)
    check("INV-RC-3: a quote its home no longer holds is refused", "negative",
          code == 1 and "quote no longer in build/questions.md" in out, out.strip()[:160])

    leak = good_fields()
    leak["RF-AUDIENCE"] = {"home": "build/questions.md", "quote": AUD}
    (film / "build" / "questions.md").write_text(HOME_MD + f"- leak: {AUD}，{THEME}\n", encoding="utf-8")
    leak["RF-AUDIENCE"]["quote"] = f"{AUD}，{THEME}"
    declared(film, leak)
    code, out = run("reception", "pack", film, "--edition", "lite", *C1)
    check("INV-RC-1 negative control: a persona carrying the theme quote is refused", "negative",
          code == 1 and "INV-RC-1" in out, out.strip()[:160])
    left = list((film / "review" / "reception").glob("*/readers"))
    check("INV-RC-1 refusal removes the half-built packets", "negative", not left, str(left))

    declared(film, good_fields())
    code, out = run("reception", "pack", film, "--edition", "lite", *C1)
    out_dir = RC.cand_dir(film, c1.resolve())
    pack = RC.jload(out_dir / "pack.json") or {}
    personas = sorted(r["persona"] for r in pack.get("readers", []))
    check("reception pack lite: declared + cold readers, sheets copied", "positive",
          code == 0 and personas == ["cold", "declared"] and
          all(list((out_dir / "readers" / r["id"] / "inputs").glob("sheet_*.png")) for r in pack["readers"]),
          out.strip()[:160])
    prompts = {r["persona"]: (out_dir / "readers" / r["id"] / "prompt.md").read_text(encoding="utf-8")
               for r in pack.get("readers", [])}
    check("reader prompts carry no declaration but the declared persona", "positive",
          THEME not in "".join(prompts.values()) and STORY not in "".join(prompts.values())
          and AUD in prompts.get("declared", "") and AUD not in prompts.get("cold", "x" + AUD)
          and "RF-ECHO" not in prompts.get("cold", ""), "")

    code, out = run("reception", "pack", film, "--edition", "lite", *C1)
    check("reception pack refuses to overwrite packets without --force", "negative",
          code == 1 and "--force" in out, out.strip()[:120])

    code, out = run("reception", "judge", film, *C1)
    check("reception judge refuses when answers are missing", "negative",
          code == 1 and "no answers/" in out, out.strip()[:160])

    rid = pack["readers"][0]["id"]
    p = out_dir / "readers" / rid / "prompt.md"
    keep = p.read_bytes()
    p.write_text(p.read_text(encoding="utf-8") + THEME, encoding="utf-8")
    code, out = run("reception", "read", film, *C1, "--dry-run")
    check("reception read refuses a packet edited after pack (INV-RC-1 at dispatch)", "negative",
          code == 1 and "packet changed after pack" in out, out.strip()[:160])
    p.write_bytes(keep)
    code, out = run("reception", "read", film, *C1, "--dry-run")
    check("reception read --dry-run names the oneshot arms and runs none", "positive",
          "would run" in out and not (out_dir / "answers").exists(), out.strip()[:160])

    (out_dir / "answers").mkdir()
    short = answers("lite")
    short["answers"] = short["answers"][:-1]
    RC.jwrite(out_dir / "answers" / f"{pack['readers'][0]['id']}.json", short)
    RC.jwrite(out_dir / "answers" / f"{pack['readers'][1]['id']}.json", answers("lite"))
    code, out = run("reception", "judge", film, *C1)
    check("reception judge refuses an answer file that skips a question", "negative",
          code == 1 and "unanswered" in out, out.strip()[:160])
    RC.jwrite(out_dir / "answers" / f"{pack['readers'][0]['id']}.json", answers("lite"))

    by_id = {r["id"]: r["persona"] for r in pack["readers"]}

    def codes1(r, w, f):
        if f == "RF-VISUAL":
            return "partial"            # the judge says partial; the empty home must win (no-declaration)
        if f == "RF-STORY":
            return "match" if r["persona"] == "declared" else "miss"   # a tie: the lower code wins
        if f == "RF-AUDIENCE":
            return "match" if r["persona"] == "declared" else "partial"  # only the cold reader counts
        return "match"
    RC.jwrite(out_dir / "coded.json", coded_for(pack, codes1))
    code, out = run("reception", "judge", film, *C1)
    jin = (out_dir / "judge" / "inputs" / "answers.json").read_text(encoding="utf-8")
    rd = RC.jload(out_dir / f"reader-{rid}.json") or {}
    check("reception judge stamps reader files and writes blind judge inputs (no persona text)", "positive",
          code == 0 and rd.get("schema") == "reception-reader/1" and rd.get("persona") == by_id[rid]
          and AUD not in jin and "declared" not in jin and THEME in
          (out_dir / "judge" / "inputs" / "declared.json").read_text(encoding="utf-8"), out.strip()[:160])

    code, out = run("reception", "compare", film, *C1)
    rep = RC.jload(out_dir / "comparison.json") or {}
    rows = {(r["window"], r["field"]): r for r in rep.get("rows", [])}
    w = ("W-WHOLE",)
    check("compare: an empty home is no-declaration whatever the judge said", "positive",
          rows.get(w + ("RF-VISUAL",), {}).get("code") == "no-declaration", str(rows.get(w + ("RF-VISUAL",)))[:160])
    check("compare: a tie goes to the lower code", "positive",
          rows.get(w + ("RF-STORY",), {}).get("code") == "miss"
          and rows[w + ("RF-STORY",)]["agreement"] == "1/2", str(rows.get(w + ("RF-STORY",)))[:160])
    check("compare: RF-AUDIENCE counts cold readers only", "positive",
          rows.get(w + ("RF-AUDIENCE",), {}).get("code") == "partial"
          and rows[w + ("RF-AUDIENCE",)]["agreement"] == "1/1", str(rows.get(w + ("RF-AUDIENCE",)))[:160])
    check("compare: declared rows quote their home, unexpected kept on W-WHOLE only", "positive",
          rows.get(w + ("RF-THEME",), {}).get("declared", {}).get("quote") == THEME
          and rows[w + ("RF-VISUAL",)]["unexpected"] == "卡片"
          and rows.get(("W-OPEN", "RF-THEME"), {}).get("unexpected") is None, "")
    summ = (out_dir / "summary.md").read_text(encoding="utf-8") if (out_dir / "summary.md").is_file() else ""
    check("summary.md: one line per W-WHOLE field, reference only, no verdict words (INV-RC-4)", "positive",
          code == 0 and summ.count("\n- ") == 5 and "只供參考" in summ
          and not any(x in summ for x in ("好看", "很好", "合格", "looks good")), summ[:160])

    bad_coded = coded_for(pack, lambda r, w, f: "no-declaration" if f == "RF-THEME" else "match")
    RC.jwrite(out_dir / "coded.json", bad_coded)
    code, out = run("reception", "compare", film, *C1)
    check("compare refuses no-declaration on a declared field", "negative",
          code == 1 and "coded no-declaration but RF-THEME is declared" in out, out.strip()[:160])
    part = coded_for(pack, codes1)
    part["codes"] = part["codes"][:-1]
    RC.jwrite(out_dir / "coded.json", part)
    code, out = run("reception", "compare", film, *C1)
    check("compare refuses an uncoded answer", "negative", code == 1 and "uncoded answers" in out, out.strip()[:160])
    RC.jwrite(out_dir / "coded.json", coded_for(pack, codes1))
    run("reception", "compare", film, *C1)

    code, out = run("reception", "status", film, *C1)
    check("status: compared until the author decides", "positive",
          f"{out_dir.name}: compared (current candidate) - no decision.json" in out, out.strip()[:200])
    misses = [r for r in (RC.jload(out_dir / "comparison.json") or {}).get("rows", [])
              if r["code"] in ("miss", "partial")]
    dec = {"schema": "reception-decision/1", "candidate_sha256": pack["candidate_sha256"],
           "rows": [{"window": r["window"], "field": r["field"], "decision": "revise-film", "reason": ""}
                    for r in misses]}
    RC.jwrite(out_dir / "decision.json", dec)
    code, out = run("reception", "status", film, *C1)
    check("status: a revision without a reason is not a decision", "negative",
          "compared" in out and "without a reason" in out, out.strip()[:200])
    for r in dec["rows"]:
        r["reason"] = "the story axis did not reach the cold reader"
    RC.jwrite(out_dir / "decision.json", dec)
    code, out = run("reception", "status", film, *C1)
    check("status: every miss / partial row decided -> decided", "positive",
          f"{out_dir.name}: decided (current candidate)" in out, out.strip()[:200])

    C2 = ["--candidate", "page_v2/final.mp4"]
    code, out = run("reception", "status", film, *C2)
    check("status: a new candidate makes the old report stale (INV-RC-5)", "positive",
          f"{out_dir.name}: stale" in out, out.strip()[:200])
    run("reception", "pack", film, "--edition", "lite", *C2)
    o2 = RC.cand_dir(film, c2.resolve())
    p2 = RC.jload(o2 / "pack.json") or {"readers": []}
    (o2 / "answers").mkdir(parents=True, exist_ok=True)
    for r in p2["readers"]:
        RC.jwrite(o2 / "answers" / f"{r['id']}.json", answers("lite"))
    RC.jwrite(o2 / "coded.json", coded_for(p2, lambda r, w, f: "no-declaration" if f == "RF-VISUAL" else "match"))
    run("reception", "judge", film, *C2)
    code, out = run("reception", "compare", film, *C2)
    rep2 = RC.jload(o2 / "comparison.json") or {}
    ch = {(c["field"], c["window"]): (c["from"], c["to"]) for c in (rep2.get("previous") or {}).get("changed_codes", [])}
    check("compare: previous names the codes that changed since the last candidate", "positive",
          ch.get(("RF-STORY", "W-WHOLE")) == ("miss", "match") and ("RF-THEME", "W-WHOLE") not in ch, str(ch)[:200])

    nodecl = good_fields()
    nodecl["RF-AUDIENCE"] = None
    declared(film, nodecl)
    code, out = run("reception", "pack", film, "--edition", "full", *C2, "--force")
    p3 = RC.jload(o2 / "pack.json") or {}
    check("full edition without RF-AUDIENCE: cold + off readers only, no text reader without a transcript",
          "positive", code == 0 and sorted({r["persona"] for r in p3.get("readers", [])}) == ["cold", "off"]
          and len(p3["readers"]) == 6 and "no with-text reader" in out, out.strip()[:200])
    (film / "build" / "lyrics.json").write_text(json.dumps({"lines": [{"text": "早安"}, {"text": "晚安"}]},
                                                           ensure_ascii=False), encoding="utf-8")
    declared(film, good_fields())
    code, out = run("reception", "pack", film, "--edition", "full", *C2, "--force",
                    "--transcript", "build/lyrics.json")
    p4 = RC.jload(o2 / "pack.json") or {}
    texts = [r for r in p4.get("readers", []) if "in-text" in r["inputs"]]
    check("full edition: 9 sheet readers + 1 with-text reader carrying the transcript", "positive",
          code == 0 and len(p4["readers"]) == 10 and len(texts) == 1 and
          (o2 / "readers" / texts[0]["id"] / "inputs" / "transcript.txt").read_text(encoding="utf-8") == "早安\n晚安",
          out.strip()[:200])

    ws = "<arms>/x/R01"
    good = json.dumps({"message": {"content": [{"type": "tool_use", "name": "Read",
                                                "input": {"file_path": ws + "/inputs/sheet_00.png"}}]}})
    out_ = json.dumps({"message": {"content": [{"type": "tool_use", "name": "Read",
                                                "input": {"file_path": "/elsewhere/films/x/notes.md"}}]}})
    s = root / "stream.jsonl"
    s.write_text(good + "\n", encoding="utf-8")
    check("audit: a read inside the arm workspace passes", "negative", RC.audit_stream(s, ws) == [], "")
    s.write_text(good + "\n" + out_ + "\n", encoding="utf-8")
    check("audit: a read outside the arm workspace is caught (INV-RC-1 at run time)", "positive",
          len(RC.audit_stream(s, ws)) == 1, str(RC.audit_stream(s, ws)))

    candidate_controls(check, root)


def refusal(film: Path) -> str:
    try:
        return "returned " + RC.find_candidate(film, None).as_posix()
    except RC.Refused as e:
        return f"Refused: {e}"


def candidate_controls(check, root: Path) -> None:
    """Supply proposal G2: find_candidate calls works_contract.py `candidate` and refuses when it cannot (no fallback).
    Fake providers are scripts in a temp folder; one control uses the real provider."""
    film = root / "cand-film"
    mp4(film / "page" / "final.mp4", "green")
    saved = RC.WORKS_CONTRACT
    fakes = root / "fake-providers"

    def fake(name: str, body: str) -> None:
        d = fakes / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "works_contract.py").write_text("import json, sys\n" + body + "\n", encoding="utf-8")
        RC.WORKS_CONTRACT = d

    try:
        want = (film / "page" / "final.mp4").resolve()
        fake("ok", f"print(json.dumps({{'candidate': {want.as_posix()!r}}}))")
        out = refusal(film)
        check("G2: the provider's candidate verb is used (exit 0, JSON path)", "positive",
              out == "returned " + want.as_posix(), out)
        fake("none", "print(json.dumps({'candidate': None})); sys.exit(3)")
        out = refusal(film)
        check("G2: provider exit 3 (no candidate) is refused, asking --candidate", "negative",
              out.startswith("Refused: no candidate mp4 (pass --candidate F)"), out)
        fake("renamed", "print('usage: invalid choice: candidate', file=sys.stderr); sys.exit(2)")
        out = refusal(film)
        check("G2: a provider without the verb (exit 2) is refused, never a newest-mp4 fallback", "negative",
              out.startswith("Refused: works_contract.py candidate exit 2") and "--candidate" in out, out)
        fake("garbled", "print('not json')")
        out = refusal(film)
        check("G2: a provider answering without JSON is refused", "negative",
              out.startswith("Refused: works_contract.py candidate gave no JSON"), out)
        RC.WORKS_CONTRACT = fakes / "absent"
        out = refusal(film)
        check("G2: a missing provider script is refused", "negative",
              out.startswith("Refused: works_contract.py not found"), out)
        RC.WORKS_CONTRACT = saved
        if (saved / "works_contract.py").is_file():
            out = refusal(film)   # a bare mp4 with no render.json is no filmkit output: the old fallback took it
            check("G2: real provider - an mp4 filmkit did not write is no candidate (the old fallback picked it)",
                  "negative", out.startswith("Refused: no candidate mp4"), out)
        else:
            print(f"skip: real works_contract.py absent at {saved.as_posix()}")
    finally:
        RC.WORKS_CONTRACT = saved
