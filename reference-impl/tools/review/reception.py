"""Reception check (docs/reception-check-design.md): blind readers report what a finished film delivered; a judge
codes each answer against the author's declarations, read live from their homes. It never blocks and never says a
film is good (INV-RC-4); the reminder that a report exists lives in works_contract.py (U3).

  python -X utf8 tools/review/review.py reception pack    <film> --edition lite|full [--candidate F] [--transcript F]
  python -X utf8 tools/review/review.py reception read    <film> [--candidate F] [--only R01,..] [--dry-run]
  python -X utf8 tools/review/review.py reception judge   <film> [--candidate F] [--dry-run]
  python -X utf8 tools/review/review.py reception compare <film> [--candidate F]
  python -X utf8 tools/review/review.py reception status  <film> [--candidate F]

Declarations: <film>/review/reception/declared.json (schema reception-declared/1) holds, per field, a pointer to the
declaration's home (a file of the film) and its verbatim quote; every action re-reads the home and refuses a quote
it no longer contains (INV-RC-3). A field without a declaration is null and is coded no-declaration.
Readers and the judge run through oneshot-lab run.py (isolated workspace, user CLAUDE.md excluded; the calibrated
route, experiments/probe-reception-2026-11-29). Answers may also be written by hand to answers/<reader>.json.
Outputs under <film>/review/reception/<cand8>/. Exit codes: 0 ok; 1 refused; 2 usage.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

LAB = Path(__file__).resolve().parents[2]
SHEETS = LAB / "tools" / "sheets.py"
ONESHOT = Path(os.environ.get("ONESHOT_LAB") or "<oneshot-lab>")   # isolated one-shot arm runner, not shipped
WORKS_CONTRACT = Path.home() / ".claude" / "tools" / "design-axes-mount"   # `candidate` verb, called, never copied
MODEL, EFFORT, BUDGET = "claude-sonnet-5-5", "medium", "1"
MODEL_REASON = ("reception-check {role} role (reads a finished film, not production); design sec. 8 default Sonnet; "
                "calibrated route experiments/probe-reception-2026-11-29")

LITE = ("RF-THEME", "RF-STORY", "RF-SUBJECT", "RF-VISUAL", "RF-AUDIENCE")
FULL = LITE + ("RF-ACTION", "RF-PLACE", "RF-ECHO")
WINDOWS = {"W-OPEN": ("RF-SUBJECT", "RF-THEME"), "W-WHOLE": FULL, "W-END": ("RF-ACTION", "RF-ECHO")}   # design 4.1
EDITIONS = {"lite": {"fields": LITE, "readers": (("declared", 1), ("cold", 1)), "text_reader": False},
            "full": {"fields": FULL, "readers": (("declared", 3), ("cold", 3), ("off", 3)), "text_reader": True}}
CODES = ("match", "partial", "miss", "no-declaration")
RANK = {"miss": 0, "partial": 1, "match": 2, "no-declaration": 3}       # a tie goes to the lower code
DECISIONS = ("keep", "revise-film", "revise-declaration")
COLD = "一般觀眾，滑手機時剛好看到這支影片，對它沒有特別的期待或背景知識。"
OFF = "對這類影片完全沒興趣的人：年紀、工作和興趣都和這支片可能想找的觀眾不一樣，是被別人轉傳才點開的。"
QUESTIONS = {
    ("W-OPEN", "RF-SUBJECT"): "after 5 seconds, what do you think this video is about (who or what)?",
    ("W-OPEN", "RF-THEME"): "after 5 seconds, what do you expect it is trying to tell you?",
    ("W-WHOLE", "RF-THEME"): "the one thing you remember after watching.",
    ("W-WHOLE", "RF-STORY"): "in one sentence, what happens from beginning to end.",
    ("W-WHOLE", "RF-SUBJECT"): "who or what the video is about, and what makes it different from others of its kind.",
    ("W-WHOLE", "RF-VISUAL"): ("judge from the pictures only, ignoring any words on screen or in the audio: what "
                               "carries the whole video and stays in sight (an object, a place, a way of drawing)?"),
    ("W-WHOLE", "RF-AUDIENCE"): "who you think this video was made for.",
    ("W-WHOLE", "RF-PLACE"): "judge from the pictures only: where things happen and what is happening there.",
    ("W-WHOLE", "RF-ACTION"): "what the video wants you to do after watching.",
    ("W-WHOLE", "RF-ECHO"): ("anything that comes back later (a callback, an opening answered by the ending); give "
                             "both seconds, or say none."),
    ("W-END", "RF-ACTION"): "after the last 5 seconds: what the video wants you to do now.",
    ("W-END", "RF-ECHO"): "does the ending answer or repeat something from earlier? give both seconds, or say none.",
}


class Refused(Exception):
    pass


# ---------- small helpers ----------
def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha(p: Path) -> str:
    return sha_bytes(p.read_bytes())


def jload(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except ValueError as e:
        raise Refused(f"{p.as_posix()} is not valid JSON ({e})")


def jwrite(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def asked(edition: str) -> list[tuple[str, str]]:
    fields = EDITIONS[edition]["fields"]
    return [(w, f) for w, fs in WINDOWS.items() for f in fs if f in fields]


def film_id(film: Path) -> str:
    st = jload(film / "state.json")
    if st and st.get("film_id"):
        return st["film_id"]
    r = film.resolve()
    return f"{r.parent.name}-{r.name}"          # a lab arm folder (r17-mfp-hype/H): its round names it


# ---------- candidate (same choice as the M1 reminder) ----------
def find_candidate(film: Path, given: str | None) -> Path:
    if given:
        p = Path(given)
        p = p if p.is_absolute() else (film / p)
        if not p.is_file():
            raise Refused(f"candidate not found: {p.as_posix()}")
        return p.resolve()
    # supply proposal G2 (docs/design-note-G-dependency-direction-2026-11-29.md): the provider's `candidate` verb,
    # never an import and never a local fallback (the old newest-mp4 fallback could pick another film than the
    # delivery reminder, with only a notice). Contract row C3 in ~/.claude/tools/cross-contracts/contracts.json.
    script = WORKS_CONTRACT / "works_contract.py"
    if not script.is_file():
        raise Refused(f"works_contract.py not found at {script.as_posix()}; pass --candidate F")
    try:
        got = subprocess.run([sys.executable, "-X", "utf8", str(script), "candidate", str(film.resolve()), "--json"],
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Refused(f"works_contract.py candidate failed ({type(e).__name__}); pass --candidate F")
    if got.returncode not in (0, 3):
        tail = (got.stderr or got.stdout).strip().splitlines()[-1:] or ["no output"]
        raise Refused(f"works_contract.py candidate exit {got.returncode} ({tail[0][:160]}); pass --candidate F")
    try:
        c = json.loads(got.stdout or "").get("candidate")
    except (ValueError, AttributeError):
        raise Refused("works_contract.py candidate gave no JSON object; pass --candidate F")
    if got.returncode == 3 or c is None:
        raise Refused("no candidate mp4 (pass --candidate F)")
    return Path(c).resolve()


def cand_dir(film: Path, cand: Path) -> Path:
    return film / "review" / "reception" / sha(cand)[:8]


# ---------- declarations (INV-RC-3: read live, quoted) ----------
def load_declared(film: Path, fields=FULL) -> dict:
    """{field: {"home", "quote"} | None} for `fields`; refuses a quote its home no longer holds."""
    p = film / "review" / "reception" / "declared.json"
    d = jload(p)
    if d is None:
        raise Refused(f"{p.relative_to(film).as_posix()} missing: write one pointer (home + verbatim quote) per "
                      f"field, null where nothing was declared (design 4.1)")
    if d.get("schema") != "reception-declared/1" or not isinstance(d.get("fields"), dict):
        raise Refused("declared.json: schema must be reception-declared/1 with a fields object")
    unknown = sorted(set(d["fields"]) - set(FULL))
    if unknown:
        raise Refused(f"declared.json: unknown field(s) {unknown}")
    out, errs = {}, []
    for f in fields:
        v = d["fields"].get(f)
        if v is None:
            out[f] = None
            continue
        if not isinstance(v, dict) or not v.get("home") or not isinstance(v.get("quote"), str) or not v["quote"].strip():
            errs.append(f"{f}: needs home and a non-empty quote, or null")
            continue
        home = Path(v["home"])
        home = home if home.is_absolute() else film / home
        if not home.is_file():
            errs.append(f"{f}: home {v['home']} not found")
            continue
        if squash(v["quote"]) not in squash(home.read_text(encoding="utf-8-sig", errors="replace")):
            errs.append(f"{f}: quote no longer in {v['home']} (the home changed: re-quote it)")
            continue
        out[f] = {"home": v["home"], "quote": v["quote"]}
    if errs:
        raise Refused("declared.json: " + "; ".join(errs))
    out["_ban"] = [b for b in d.get("ban", []) if isinstance(b, str) and b.strip()]
    return out


def banned_terms(film: Path, declared: dict, persona_ok: str | None) -> tuple[list[str], list[str]]:
    """INV-RC-1: (terms no reader prompt may carry, terms its persona line may not carry). The declared reader's
    persona is the RF-AUDIENCE quote itself, so that quote is allowed in that reader's prompt only (persona_ok).
    Film-id words and quote prefixes are checked on the persona line alone: the fixed question text is the tool's
    own English and would collide with short words ("first", "video")."""
    whole = list(declared.get("_ban", []))
    fid = film_id(film)
    part = [t for t in [fid, *re.split(r"[-_ ]+", fid)] if len(t) >= 4]   # an arm id like "H" is no word
    for f, v in declared.items():
        if f.startswith("_") or not v or v["quote"] == persona_ok:
            continue
        q = squash(v["quote"])
        whole.append(q)
        if len(q) >= 8:
            part.append(q[:8])
    return whole, part


def leak_errors(text: str, terms: list[str]) -> list[str]:
    low = squash(text).lower()
    return sorted({t for t in terms if t and t.lower() in low})


# ---------- prompts ----------
def reader_prompt(persona: str, questions: list[tuple[str, str]], with_text: bool) -> str:
    L = ["You are a viewer who has just watched a short video. You do not know who made it or why. "
         "The folder `inputs/` holds what you saw:", "",
         "- `sheet_*.png`: contact sheets of the whole video, one frame per second, read left to right, top to "
         "bottom; each frame is labelled with its time (`t=12.00s`); `sheet_00` starts at 0 s, each sheet holds "
         "30 seconds."]
    if with_text:
        L.append("- `transcript.txt`: the words you heard (narration or song).")
    L += ["", f"Who you are: {persona}", "",
          "Look at every sheet before you answer. Do not open or search any file outside `inputs/`. Answer only "
          "from what is in `inputs/`; if something cannot be told, say so.", "",
          "Write your answers to `answer.json` in this folder, in Traditional Chinese, exactly in this shape "
          "(no other files):", "", "```json",
          '{"answers": [{"window": "W-OPEN", "field": "RF-SUBJECT", "text": "...", "evidence_s": [0, 2], '
          '"confidence": "sure|unsure"}], "title_suggestion": "<a title you would give it>"}', "```", "",
          "Windows: `W-OPEN` = the first 5 seconds only (as if you stopped watching there); `W-WHOLE` = the whole "
          "video; `W-END` = the last 5 seconds.", "", "Questions (one answer object each):", ""]
    L += [f"- {w} / {f}: {QUESTIONS[(w, f)]}" for w, f in questions]
    L += ["", "`evidence_s` = the seconds (frame labels) you based the answer on."]
    return "\n".join(L) + "\n"


JUDGE_PROMPT = """You compare what viewers reported about one video with what its author declared. You did not make
the video and you never see it. `inputs/declared.json` holds the author's declarations, one per field (a quote, or
null when nothing was declared). `inputs/answers.json` holds every viewer answer for this one video: `reader` id,
`window`, `field`, `text`.

For every viewer answer, code it against the declaration of the same field:

- `match`: says the same thing as the declaration (different words are fine).
- `partial`: right in part, or narrower or vaguer than the declaration.
- `miss`: says something else.
- `no-declaration`: the declaration for that field is null.

`W-OPEN` answers (first 5 seconds) are coded against the same field's declaration; that the opening cannot yet show
everything is expected, code what it says. Judge meaning only, never quality or taste.

Also note, per field, anything most viewers reported that no declaration mentions (`unexpected`), in one short
phrase, or null.

Write `coded.json` in this folder (Traditional Chinese for free text), exactly:

```json
{"codes": [{"reader": "R01", "window": "W-WHOLE", "field": "RF-STORY", "code": "match|partial|miss|no-declaration", "why": "<one short phrase>"}],
 "unexpected": [{"field": "RF-VISUAL", "text": "<phrase or null>"}]}
```

Do not open or search any file outside `inputs/`.
"""


# ---------- pack ----------
def make_sheets(cand: Path, out: Path) -> list[Path]:
    r = subprocess.run([sys.executable, "-X", "utf8", str(SHEETS), str(cand), "--out", str(out), "--fps", "1",
                        "--cols", "6", "--rows", "5"], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    sheets = sorted(out.glob("sheet_*.png"))
    if r.returncode or not sheets:
        raise Refused(f"sheets.py failed on {cand.name}: {(r.stdout + r.stderr).strip()[-300:]}")
    return sheets


def read_transcript(p: Path) -> str:
    if p.suffix.lower() == ".json":
        d = jload(p) or {}
        lines = d.get("lines") if isinstance(d, dict) else None
        if not isinstance(lines, list):
            raise Refused(f"{p.name}: a JSON transcript needs lines[].text")
        return "\n".join(str(l.get("text", "")) for l in lines if isinstance(l, dict))
    return p.read_text(encoding="utf-8-sig")


def packet_sha(folder: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(folder).as_posix().encode() + b"\0" + p.read_bytes())
    return h.hexdigest()


def cmd_pack(film: Path, a) -> int:
    cand = find_candidate(film, a.candidate)
    ed = EDITIONS[a.edition]
    declared = load_declared(film, ed["fields"])
    aud = declared.get("RF-AUDIENCE")
    plan = []
    for persona, n in ed["readers"]:
        if persona == "declared" and not aud:
            print("notice: RF-AUDIENCE (step 0 #4) not declared: declared readers skipped, cold readers only")
            continue
        plan += [(persona, False)] * n
    transcript = None
    if a.transcript:
        tp = Path(a.transcript)
        tp = tp if tp.is_absolute() else film / tp
        if not tp.is_file():
            raise Refused(f"transcript not found: {tp.as_posix()}")
        transcript = read_transcript(tp)
    if ed["text_reader"]:
        if transcript is None:
            print("notice: full edition without --transcript: no with-text reader, no leak contrast")
        else:
            plan.append(("cold", True))
    c_sha = sha(cand)
    random.Random(int(c_sha[:8], 16)).shuffle(plan)
    out = cand_dir(film, cand)
    if out.exists() and (out / "pack.json").is_file() and not a.force:
        raise Refused(f"{out.relative_to(film).as_posix()}/pack.json exists (pass --force to rebuild the packets)")
    if (out / "readers").exists():
        shutil.rmtree(out / "readers")
    persona_text = {"declared": aud["quote"] if aud else None, "cold": COLD, "off": OFF}
    readers = []
    with tempfile.TemporaryDirectory() as td:
        sheets = make_sheets(cand, Path(td))
        for i, (persona, with_text) in enumerate(plan, 1):
            rid = f"R{i:02d}"
            d = out / "readers" / rid
            (d / "inputs").mkdir(parents=True)
            for s in sheets:
                shutil.copy2(s, d / "inputs" / s.name)
            if with_text:
                (d / "inputs" / "transcript.txt").write_text(transcript or "",encoding="utf-8", newline="\n")
            prompt = reader_prompt(persona_text[persona], asked(a.edition), with_text)
            whole, part = banned_terms(film, declared, persona_text["declared"] if persona == "declared" else None)
            leaks = leak_errors(prompt, whole) + leak_errors(persona_text[persona], part)
            if leaks:
                shutil.rmtree(out / "readers")
                raise Refused(f"INV-RC-1: reader {rid} ({persona}) packet carries declaration text {leaks}")
            (d / "prompt.md").write_text(prompt, encoding="utf-8", newline="\n")
            readers.append({"id": rid, "persona": persona,
                            "inputs": ["in-sheet"] + (["in-text"] if with_text else []),
                            "packet_sha256": packet_sha(d)})
    jwrite(out / "pack.json", {"schema": "reception-pack/1", "film": film_id(film),
                               "candidate": cand.relative_to(film.resolve()).as_posix()
                               if cand.is_relative_to(film.resolve()) else cand.as_posix(),
                               "candidate_sha256": c_sha, "edition": a.edition, "readers": readers,
                               "sheets": len(sheets)})
    print(f"packed {len(readers)} reader(s), {len(sheets)} sheet(s) -> {out.relative_to(film).as_posix()}/readers/")
    print(f"next: review.py reception read {film.as_posix()}  (or write answers/<reader>.json by hand)")
    return 0


# ---------- oneshot dispatch ----------
def exp_name(film: Path, pack: dict) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", f"reception-{film_id(film)}-{pack['candidate_sha256'][:8]}")


def audit_stream(stream: Path, ws: str) -> list[str]:
    """INV-RC-1 at run time: every tool call stayed inside the arm workspace (probe audit, ported)."""
    outside, wsl = [], ws.replace("\\", "/").lower()
    for line in stream.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        for c in (ev.get("message") or {}).get("content") or []:
            if not (isinstance(c, dict) and c.get("type") == "tool_use"):
                continue
            inp = c.get("input") or {}
            for k in ("file_path", "path", "notebook_path"):
                q = inp.get(k)
                if isinstance(q, str):
                    ql = q.replace("\\", "/").lower()
                    if (":" in ql or ql.startswith("/")) and not ql.startswith(wsl):
                        outside.append(f"{c.get('name')} {q[:100]}")
            if c.get("name") in ("Bash", "PowerShell", "Grep", "Glob"):
                s = json.dumps(inp, ensure_ascii=False).replace("\\\\", "/").lower()
                if re.search(r"[a-z]:/", s) and wsl not in s:
                    outside.append(f"{c.get('name')} {s[:100]}")
    return outside


def oneshot(exp: str, arm: str, prompt: Path, inputs: list[Path], role: str, dry: bool) -> dict | None:
    """Run one isolated arm; returns its run facts (ws, rc, cost, contamination) or None on a dry run."""
    cmd = [sys.executable, "-X", "utf8", "run.py", "run", "--exp", exp, "--arm", arm, "--prompt", str(prompt),
           "--model", MODEL, "--effort", EFFORT, "--model-reason", MODEL_REASON.format(role=role),
           "--budget", BUDGET, "--inputs", *map(str, inputs)]
    run_json = ONESHOT / "experiments" / exp / "runs" / arm / "run.json"
    if dry:
        print("would run:", " ".join(cmd[3:7]), "...")
        return None
    if not run_json.is_file():
        rc = subprocess.run(cmd, cwd=ONESHOT).returncode
        if rc not in (0, 3):
            raise Refused(f"oneshot arm {arm} exit {rc} (see {run_json.parent.as_posix()})")
    rj = jload(run_json) or {}
    iso = rj.get("isolation") or {}
    stream = run_json.parent / "stream.jsonl"
    return {"ws": rj.get("ws", ""), "exit": rj.get("exit"), "cost_usd": (rj.get("result") or {}).get("cost_usd"),
            "contaminated": not iso.get("ok", False), "leaked_user_skills": iso.get("leaked_user_skills", []),
            "outside": audit_stream(stream, rj.get("ws", "")) if stream.is_file() else ["no stream.jsonl"]}


def need_oneshot():
    if not (ONESHOT / "run.py").is_file():
        raise Refused(f"oneshot-lab not found at {ONESHOT.as_posix()}: write answers/<reader>.json by hand instead")


def load_pack(film: Path, cand: Path) -> tuple[Path, dict]:
    out = cand_dir(film, cand)
    pack = jload(out / "pack.json")
    if pack is None:
        raise Refused(f"no packets for this candidate ({out.relative_to(film).as_posix()}): run reception pack")
    if pack.get("candidate_sha256") != sha(cand):
        raise Refused("pack.json is bound to another candidate (INV-RC-5): run reception pack --force")
    return out, pack


def cmd_read(film: Path, a) -> int:
    cand = find_candidate(film, a.candidate)
    out, pack = load_pack(film, cand)
    need_oneshot()
    only = set(a.only.split(",")) if a.only else None
    cost, done = 0.0, 0
    for r in pack["readers"]:
        if (only and r["id"] not in only) or (out / "answers" / f"{r['id']}.json").is_file():
            continue
        d = out / "readers" / r["id"]
        if packet_sha(d) != r["packet_sha256"]:
            raise Refused(f"reader {r['id']} packet changed after pack (INV-RC-1): run reception pack --force")
        facts = oneshot(exp_name(film, pack), r["id"], d / "prompt.md", sorted((d / "inputs").iterdir()),
                        "reader", a.dry_run)
        if facts is None:
            continue
        if facts["outside"]:
            print(f"refused {r['id']}: tool calls outside its workspace {facts['outside'][:3]} (answer not kept)")
            continue
        ans = Path(facts["ws"]) / "answer.json"
        if not ans.is_file():
            print(f"refused {r['id']}: the arm wrote no answer.json")
            continue
        (out / "answers").mkdir(exist_ok=True)
        shutil.copy2(ans, out / "answers" / f"{r['id']}.json")
        r["run"] = {k: facts[k] for k in ("exit", "cost_usd", "contaminated", "leaked_user_skills")}
        cost += facts["cost_usd"] or 0.0
        done += 1
    if not a.dry_run:
        jwrite(out / "pack.json", pack)
    left = [r["id"] for r in pack["readers"] if not (out / "answers" / f"{r['id']}.json").is_file()]
    print(f"read {done} reader(s), US${cost:.2f}; missing: {left or 'none'}")
    return 0 if not left else 1


# ---------- judge ----------
def check_answers(pack: dict, out: Path) -> dict:
    """{reader id: answers[]}; refuses a missing, malformed or incomplete answer file."""
    want = set(asked(pack["edition"]))
    got, errs = {}, []
    for r in pack["readers"]:
        p = out / "answers" / f"{r['id']}.json"
        d = jload(p)
        if d is None:
            errs.append(f"{r['id']}: no answers/{r['id']}.json")
            continue
        rows = d.get("answers") if isinstance(d, dict) else None
        if not isinstance(rows, list):
            errs.append(f"{r['id']}: answers[] missing")
            continue
        seen = set()
        for x in rows:
            k = (x.get("window"), x.get("field")) if isinstance(x, dict) else None
            if k not in want or not isinstance(x.get("text"), str) or not x["text"].strip():
                errs.append(f"{r['id']}: bad or unasked answer {k}")
            seen.add(k)
        if want - seen:
            errs.append(f"{r['id']}: unanswered {sorted(want - seen)}")
        got[r["id"]] = rows
    if errs:
        raise Refused("answers: " + "; ".join(errs))
    return got


def stamp_readers(pack: dict, out: Path, answers: dict) -> None:
    for r in pack["readers"]:
        raw = jload(out / "answers" / f"{r['id']}.json")
        jwrite(out / f"reader-{r['id']}.json", {
            "schema": "reception-reader/1", "candidate_sha256": pack["candidate_sha256"],
            "packet_sha256": r["packet_sha256"], "persona": r["persona"], "inputs": r["inputs"],
            "answers": [{"window": x["window"], "field": x["field"], "text": x["text"],
                         "evidence_s": x.get("evidence_s", []), "confidence": x.get("confidence", "unsure")}
                        for x in answers[r["id"]]],
            "title_suggestion": (raw or {}).get("title_suggestion")})


def cmd_judge(film: Path, a) -> int:
    cand = find_candidate(film, a.candidate)
    out, pack = load_pack(film, cand)
    answers = check_answers(pack, out)
    declared = load_declared(film, EDITIONS[pack["edition"]]["fields"])
    stamp_readers(pack, out, answers)
    j = out / "judge"
    if j.exists():
        shutil.rmtree(j)
    (j / "inputs").mkdir(parents=True)
    jwrite(j / "inputs" / "declared.json", {f: (v["quote"] if v else None) for f, v in declared.items()
                                           if not f.startswith("_")})
    jwrite(j / "inputs" / "answers.json", [{"reader": rid, "window": x["window"], "field": x["field"],
                                            "text": x["text"]} for rid, rows in answers.items() for x in rows])
    (j / "prompt.md").write_text(JUDGE_PROMPT, encoding="utf-8", newline="\n")
    if (out / "coded.json").is_file() and not a.force:
        print("coded.json exists (pass --force to judge again); next: reception compare")
        return 0
    need_oneshot()
    exp = exp_name(film, pack)
    runs = ONESHOT / "experiments" / exp / "runs"
    n = len([p for p in runs.glob("J*") if p.is_dir()]) if runs.is_dir() else 0
    arm = f"J{n + 1}" if a.force or n == 0 else f"J{n}"     # --force judges again in a fresh arm
    facts = oneshot(exp, arm, j / "prompt.md", sorted((j / "inputs").iterdir()), "judge", a.dry_run)
    if facts is None:
        return 0
    if facts["outside"]:
        raise Refused(f"judge tool calls outside its workspace {facts['outside'][:3]}")
    src = Path(facts["ws"]) / "coded.json"
    if not src.is_file():
        raise Refused("the judge wrote no coded.json")
    shutil.copy2(src, out / "coded.json")
    pack["judge"] = {k: facts[k] for k in ("exit", "cost_usd", "contaminated", "leaked_user_skills")}
    jwrite(out / "pack.json", pack)
    print(f"judged, US${facts['cost_usd'] or 0:.2f}; next: reception compare {film.as_posix()}")
    return 0


# ---------- compare ----------
def top_code(codes: list[str]) -> str:
    cnt = Counter(codes)
    best = max(cnt.values())
    return min((c for c in cnt if cnt[c] == best), key=lambda c: RANK[c])


def build_comparison(pack: dict, declared: dict, readers: dict, coded: dict, previous: dict | None) -> dict:
    """Pure: the comparison-1 report from stamped readers, coded answers and live declarations (design 4.3)."""
    persona = {r["id"]: r["persona"] for r in pack["readers"]}
    text_ids = {r["id"] for r in pack["readers"] if "in-text" in r["inputs"]}
    texts = {(rid, x["window"], x["field"]): x for rid, rd in readers.items() for x in rd["answers"]}
    codes, errs = {}, []
    for c in coded.get("codes") or []:
        k = (c.get("reader"), c.get("window"), c.get("field"))
        if k not in texts:
            errs.append(f"code for an answer that does not exist {k}")
            continue
        if c.get("code") not in CODES:
            errs.append(f"{k}: code {c.get('code')!r}")
            continue
        if declared.get(k[2]) is None:
            codes[k] = "no-declaration"                      # the home is empty: the judge cannot say otherwise
        elif c["code"] == "no-declaration":
            errs.append(f"{k}: coded no-declaration but {k[2]} is declared")
        else:
            codes[k] = c["code"]
    missing = sorted(set(texts) - set(codes))
    if missing:
        errs.append(f"uncoded answers {missing[:4]}{' ...' if len(missing) > 4 else ''}")
    if errs:
        raise Refused("coded.json: " + "; ".join(errs))
    unexpected = {u.get("field"): u.get("text") for u in coded.get("unexpected") or [] if isinstance(u, dict)}
    rows = []
    for w, f in asked(pack["edition"]):
        ids = [rid for rid in readers if rid not in text_ids and (f != "RF-AUDIENCE" or persona[rid] != "declared")]
        cs = [codes[(rid, w, f)] for rid in ids]
        if not cs:
            continue
        code = top_code(cs)
        ev = sorted({s for rid in ids if codes[(rid, w, f)] == code
                     for s in texts[(rid, w, f)].get("evidence_s") or [] if isinstance(s, (int, float))})
        rows.append({"window": w, "field": f, "declared": declared.get(f),
                     "received": [texts[(rid, w, f)]["text"] for rid in ids], "code": code,
                     "agreement": f"{cs.count(code)}/{len(cs)}", "evidence_s": ev,
                     "unexpected": (unexpected.get(f) or None) if w == "W-WHOLE" else None})
    rep = {"schema": "reception-comparison/1", "candidate_sha256": pack["candidate_sha256"],
           "edition": pack["edition"], "reference_only": "INV-RC-6: author and step-8 reviewer may read it as a "
           "reference; the delivery gate only reminds; never a BLOCKER", "rows": rows}
    if text_ids:
        sheet_theme = [r["code"] for r in rows if r["window"] == "W-WHOLE" and r["field"] == "RF-THEME"]
        rep["leak_contrast"] = {"field": "RF-THEME", "without_text": sheet_theme[0] if sheet_theme else None,
                                "with_text": [codes[(rid, "W-WHOLE", "RF-THEME")] for rid in sorted(text_ids)]}
    if previous:
        old = {(r["window"], r["field"]): r["code"] for r in previous.get("rows", [])}
        rep["previous"] = {"candidate_sha256": previous.get("candidate_sha256"),
                           "changed_codes": [{"window": r["window"], "field": r["field"],
                                              "from": old[(r["window"], r["field"])], "to": r["code"]}
                                             for r in rows if old.get((r["window"], r["field"]), r["code"]) != r["code"]]}
    return rep


ZH = {"match": "相符", "partial": "部分相符", "miss": "不相符", "no-declaration": "沒有宣告"}
NAME = {"RF-THEME": "主旨", "RF-STORY": "主線", "RF-SUBJECT": "主角與特點", "RF-VISUAL": "主視覺",
        "RF-AUDIENCE": "對象", "RF-ACTION": "看完要做的事", "RF-PLACE": "場景", "RF-ECHO": "呼應"}


def summary_md(rep: dict) -> str:
    """U4: one line per field (W-WHOLE), for the user at delivery. Reports codes only, never a verdict."""
    L = [f"# 接收比對摘要（{rep['edition']}，候選片 {rep['candidate_sha256'][:8]}）", "",
         "讀者收到的，和作者宣告的對照；只供參考，不擋片。", ""]
    for r in rep["rows"]:
        if r["window"] != "W-WHOLE":
            continue
        line = f"- {NAME[r['field']]}：讀者收到「{r['received'][0]}」——{ZH[r['code']]}（{r['agreement']}）"
        if r.get("unexpected"):
            line += f"；沒人宣告卻被讀出：{r['unexpected']}"
        L.append(line)
    for c in (rep.get("previous") or {}).get("changed_codes", []):
        L.append(f"- 和上一版比：{c['window']} {NAME[c['field']]} 從{ZH[c['from']]}變成{ZH[c['to']]}")
    return "\n".join(L) + "\n"


def find_previous(film: Path, current: str) -> dict | None:
    reps = []
    for p in (film / "review" / "reception").glob("*/comparison.json"):
        d = jload(p)
        if d and d.get("candidate_sha256") != current:
            reps.append((p.stat().st_mtime, d))
    return max(reps, key=lambda t: t[0])[1] if reps else None


def cmd_compare(film: Path, a) -> int:
    cand = find_candidate(film, a.candidate)
    out, pack = load_pack(film, cand)
    declared = load_declared(film, EDITIONS[pack["edition"]]["fields"])
    readers = {}
    for r in pack["readers"]:
        d = jload(out / f"reader-{r['id']}.json")
        if d is None or d.get("candidate_sha256") != pack["candidate_sha256"]:
            raise Refused(f"reader-{r['id']}.json missing or bound to another candidate: run reception judge")
        readers[r["id"]] = d
    coded = jload(out / "coded.json")
    if coded is None:
        raise Refused("no coded.json: run reception judge")
    rep = build_comparison(pack, {k: v for k, v in declared.items() if not k.startswith("_")}, readers, coded,
                           find_previous(film, pack["candidate_sha256"]))
    jwrite(out / "comparison.json", rep)
    (out / "summary.md").write_text(summary_md(rep), encoding="utf-8", newline="\n")
    n = Counter(r["code"] for r in rep["rows"])
    print(f"wrote comparison.json + summary.md: {dict(n)}")
    return 0


# ---------- status ----------
def decision_errors(rep: dict, dec: dict | None) -> list[str]:
    """U1: every miss / partial row carries keep / revise-film / revise-declaration; a revision gives its reason."""
    if dec is None:
        return ["no decision.json"]
    if dec.get("candidate_sha256") != rep.get("candidate_sha256"):
        return ["decision.json is bound to another candidate"]
    got = {(r.get("window"), r.get("field")): r for r in dec.get("rows") or [] if isinstance(r, dict)}
    errs = []
    for r in rep["rows"]:
        if r["code"] not in ("miss", "partial"):
            continue
        d = got.get((r["window"], r["field"]))
        if not d or d.get("decision") not in DECISIONS:
            errs.append(f"{r['window']} {r['field']}: no keep / revise-film / revise-declaration")
        elif d["decision"] != "keep" and not str(d.get("reason", "")).strip():
            errs.append(f"{r['window']} {r['field']}: {d['decision']} without a reason")
    return errs


def state_of(out: Path, current: str | None) -> tuple[str, str]:
    pack = jload(out / "pack.json") or {}
    if current and pack.get("candidate_sha256") not in (None, current):
        return "stale", "bound to an older candidate"
    rep = jload(out / "comparison.json")
    if rep:
        errs = decision_errors(rep, jload(out / "decision.json"))
        return ("decided", "") if not errs else ("compared", "; ".join(errs))
    if not pack:
        return "none", ""
    left = [r["id"] for r in pack.get("readers", []) if not (out / "answers" / f"{r['id']}.json").is_file()]
    return ("read", "") if not left else ("packet_built", f"waiting for {left}")


def cmd_status(film: Path, a) -> int:
    try:
        cur = sha(find_candidate(film, a.candidate))
    except Refused as e:
        print(f"notice: {e}")
        cur = None
    root = film / "review" / "reception"
    dirs = sorted(p for p in root.glob("*") if p.is_dir()) if root.is_dir() else []
    if cur and not any(d.name == cur[:8] for d in dirs):
        print(f"{cur[:8]}: none (current candidate)")
    for d in dirs:
        st, why = state_of(d, cur)
        mark = " (current candidate)" if cur and d.name == cur[:8] else ""
        print(f"{d.name}: {st}{mark}{' - ' + why if why else ''}")
    return 0


def add_parser(sub) -> None:
    s = sub.add_parser("reception", help="reception check (docs/reception-check-design.md)")
    act = s.add_subparsers(dest="action", required=True)
    for name in ("pack", "read", "judge", "compare", "status"):
        x = act.add_parser(name)
        x.add_argument("film")
        x.add_argument("--candidate")
        if name == "pack":
            x.add_argument("--edition", choices=tuple(EDITIONS), required=True)
            x.add_argument("--transcript", help="narration or lyrics (.txt, or .json with lines[].text)")
        if name in ("pack", "judge"):
            x.add_argument("--force", action="store_true")
        if name in ("read", "judge"):
            x.add_argument("--dry-run", action="store_true")
        if name == "read":
            x.add_argument("--only")


def run(film: Path, a) -> int:
    film = film.resolve()        # oneshot runs in its own folder: every path handed to it must be absolute
    try:
        return {"pack": cmd_pack, "read": cmd_read, "judge": cmd_judge, "compare": cmd_compare,
                "status": cmd_status}[a.action](film, a)
    except Refused as e:
        print(f"refused: {e}")
        return 1
