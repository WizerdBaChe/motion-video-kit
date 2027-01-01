"""Reader side of the relation-and-why record: find recorded relations, audit whether anyone used them.

Scope is derived, never listed: every git repository directly under the works root is asked for its relations.json and
structure.json files (tracked or not yet tracked, ignored ones left out). `_previous` and `versions` copies are skipped.
Counts are computed on every run and never stored. A relation's address is `<work>#<relation id>`; <work> is the case id
(C57) for a case folder, else the work's folder name.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

WORKS_ROOT = Path.cwd()  # pass --root to look elsewhere
NAMES = ("relations.json", "structure.json")
SKIP_PARTS = {"_previous", "versions", "node_modules", "_dry"}
CASE_RE = re.compile(r"^(C\d{2,3})-")


def work_of(path: Path) -> str:
    folder = path.parent.parent if path.parent.name in ("review", "inputs") else path.parent
    m = CASE_RE.match(folder.name)
    return m.group(1) if m else folder.name


def files(root: Path = WORKS_ROOT) -> tuple[list[Path], list[str]]:
    """(files, problems). A repository git cannot read is a problem, never a silent zero."""
    out, bad = [], []
    if not root.is_dir():
        return [], [f"{root} is not a folder"]
    for repo in sorted(p for p in root.iterdir() if (p / ".git").exists()):
        r = subprocess.run(["git", "-C", str(repo), "ls-files", "-z", "-co", "--exclude-standard", "--",
                            *(f"*{n}" for n in NAMES)], capture_output=True)
        if r.returncode:
            bad.append(f"{repo.name}: git ls-files failed")
            continue
        for rel in filter(None, r.stdout.decode("utf-8", "replace").split("\0")):
            p = repo / rel
            if p.name in NAMES and not SKIP_PARTS & set(Path(rel).parts) and p.is_file():
                out.append(p)
    return out, bad


def load(root: Path = WORKS_ROOT) -> tuple[list[dict], list[str]]:
    """Works that hold a relations list: [{work, path, relations, consulted}] (consulted None = no record kept)."""
    works, (paths, bad) = [], files(root)
    for p in paths:
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            bad.append(f"{p}: unreadable ({type(e).__name__})")
            continue
        if isinstance(doc, dict) and isinstance(doc.get("relations"), list):
            works.append({"work": work_of(p), "path": p, "consulted": doc.get("consulted"),
                          "relations": [r for r in doc["relations"] if isinstance(r, dict)]})
    return works, bad


def part(r: dict, key: str) -> dict:
    """One reason field as a mapping. Older records hold `why` as a bare sentence: it is kept as the text, never dropped."""
    v = r.get(key)
    return v if isinstance(v, dict) else {"text": str(v)} if v else {}


def off_shape(r: dict) -> list[str]:
    """Reason fields that are not in the shared shape (`wslib.check_reason` is the full check)."""
    return [k for k in ("why", "owner", "outcome") if r.get(k) and not isinstance(r[k], dict)]


def standing(r: dict) -> str:
    """What a reader may rely on: the user's word first, then whether it was ever seen to hold."""
    v = part(r, "owner").get("verdict")
    o = r.get("outcome") if isinstance(r.get("outcome"), dict) else {}
    return f"{'user ' + v if v else 'model draft, not read by the user'}; " + \
           (f"{o.get('level')}: {o.get('result')}" if o else "effect unproven")


def find(works: list[dict], kind: str | None = None, text: str | None = None, with_why: bool = True) -> list[dict]:
    out = []
    for w in works:
        for r in w["relations"]:
            blob = json.dumps(r, ensure_ascii=False).lower()
            if (kind and r.get("kind") != kind) or (text and text.lower() not in blob) or (with_why and not r.get("why")):
                continue
            out.append({"ref": f"{w['work']}#{r.get('id')}", "relation": r, "path": w["path"]})
    return out


def usage(works: list[dict]) -> dict:
    """Per recorded reason: who used it, who set it aside. Also refs that point at nothing and works with no record."""
    have = {f["ref"]: {"used": [], "set-aside": []} for f in find(works)}
    dangling, silent = [], []
    for w in works:
        if w["consulted"] is None:
            if not CASE_RE.match(w["work"] + "-"):      # a studied case supplies reasons, it uses none
                silent.append(w["work"])
            continue
        for c in w["consulted"] if isinstance(w["consulted"], list) else []:
            if not isinstance(c, dict):
                continue
            slot = have.get(c.get("ref"))
            if slot is None:
                dangling.append(f"{w['work']} -> {c.get('ref')}")
            elif c.get("decision") in slot:
                slot[c["decision"]].append(f"{w['work']} ({c.get('for')})")
    return {"reasons": have, "dangling": dangling, "silent": sorted(silent)}
