"""work-structure/1: the one shared structure format for works (film, post, deck, explainer).

What a blind director writes about a work's STRUCTURE, never about its picture (rules/creative-brief.md CB-2, CB-7):
- nodes: the points the work must say (kind "point"; layers A world / B argument / C prerequisite are parked
  until a work needs them, user ruling 2026-11-26),
- relations: two places in the telling that answer each other (callback, bookend, replay, motif, setup-payoff),
- covers (in the storyboard or timeline, not here): which nodes each unit of the telling says.

This module is the definition; README.md describes it and never restates the constants.
Rows: {"level": "error" | "warn" | "info", "where": str, "msg": str}. Errors are what this module can
DETERMINE (shape, unknown ids, uncovered required nodes); direction words are warn only (CB-2 is a reading rule).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA = "work-structure/1"
NODE_ID_RE = re.compile(r"^n-[a-z0-9][a-z0-9-]{0,39}$")
NODE_KINDS = ("point",)
PARKED_KINDS = {"entity": "A", "event": "A", "claim": "B", "evidence": "B", "concept": "C"}
REL_KINDS = ("callback", "bookend", "replay", "motif", "setup-payoff")
REL_SOURCES = ("declared", "detector")
ANCHOR_RE = re.compile(r"^(key|clip|line|card|page|section):[A-Za-z0-9_.-]{1,40}$")
TOP_KEYS = {"schema", "schema_version", "work", "nodes", "relations", "none_reason", "x-deviation"}
LONG_FORM_S = 180.0  # info only: a film at least this long without a structure file gets a reminder


def row(level: str, where: str, msg: str) -> dict:
    return {"level": level, "where": where, "msg": msg}


# ---------- CB-2 direction words ----------

def load_words(path: Path | None = None) -> re.Pattern:
    d = json.loads((path or HERE / "direction_words.json").read_text(encoding="utf-8"))
    parts = [re.escape(w) for w in d["zh"]]
    parts += [r"\b" + re.escape(w) + r"\b" for w in d["en_words"]]
    parts += list(d["patterns"])
    return re.compile("|".join(parts), re.I)


_WORDS: re.Pattern | None = None


def direction_hits(text: str) -> list[str]:
    global _WORDS
    if _WORDS is None:
        _WORDS = load_words()
    return sorted({m.group(0) for m in _WORDS.finditer(text or "")})


def _body_lines(text: str):
    lines = text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
    for i in range(start, len(lines)):
        yield i + 1, lines[i]


def scan_markdown(text: str, where: str = "md") -> list[dict]:
    """CB-2 WARN rows for a blind-stage markdown file (storyboard, script). Front matter is skipped."""
    out = []
    for n, line in _body_lines(text):
        hits = direction_hits(line)
        if hits:
            out.append(row("warn", f"{where}:{n}", f"names a position ({', '.join(hits)}); a blind stage says what "
                                                  f"appears, the maker places it (CB-2)"))
    return out


# ---------- structure file ----------

def load_deviations(path: Path | None = None) -> dict:
    d = json.loads((path or HERE / "deviations.json").read_text(encoding="utf-8"))
    return {r["id"]: r for r in d.get("deviations", [])}


def check_deviations(doc: dict, where: str, devs: dict | None = None) -> list[dict]:
    devs = load_deviations() if devs is None else devs
    out, allowed = [], set()
    named = doc.get("x-deviation", [])
    if not isinstance(named, list):
        return [row("error", f"{where}.x-deviation", "must be a list of DV ids")]
    for dv in named:
        r = devs.get(dv)
        if r is None:
            out.append(row("error", f"{where}.x-deviation", f"{dv} is not in deviations.json (register it with the "
                                                            f"user's words first)"))
        elif r.get("status") != "active":
            out.append(row("error", f"{where}.x-deviation", f"{dv} is {r.get('status')}, not active"))
        else:
            allowed |= set(r.get("keys", []))
    for k in doc:
        if k.startswith("x-") and k != "x-deviation" and k not in allowed:
            out.append(row("error", f"{where}.{k}", "an x- key needs a registered deviation listing it (但書)"))
    return out


def check_relations(rels, where: str, none_reason=None, end: float | None = None,
                    anchors: set | None = None) -> list[dict]:
    out = []
    if not isinstance(rels, list):
        return [row("error", where, "relations must be a list")]
    if not rels and not str(none_reason or "").strip():
        out.append(row("error", where, "an empty relations list needs none_reason"))
    ids = set()
    for r in rels:
        rid = r.get("id") if isinstance(r, dict) else None
        w = f"{where}[{rid}]"
        if not isinstance(r, dict):
            out.append(row("error", where, "a relation must be an object"))
            continue
        if not isinstance(rid, str) or not rid.strip() or rid in ids:
            out.append(row("error", w, "id missing or repeated"))
        ids.add(rid)
        stray = sorted(k for k in r if k in ("a_s", "b_s", "intent"))
        if stray:
            out.append(row("error", w, f"{', '.join(stray)} are not fields: use a, b (seconds or key:/clip: anchor) "
                                       f"and what"))
        if r.get("kind") not in REL_KINDS:
            out.append(row("error", w, f"kind must be one of {', '.join(REL_KINDS)}"))
        if r.get("source") not in REL_SOURCES:
            out.append(row("error", w, "source must be declared or detector"))
        if not str(r.get("what") or "").strip():
            out.append(row("error", w, "what is empty (what in A does B answer)"))
        ends = []
        for side in ("a", "b"):
            v = r.get(side)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                ends.append(float(v))
            elif isinstance(v, str) and ANCHOR_RE.match(v):
                if anchors is not None and v not in anchors:
                    out.append(row("error", w, f"{side} = {v} names nothing in the telling"))
                ends.append(None)
            else:
                out.append(row("error", w, f"{side} must be seconds or an anchor like key:K1 / clip:S2"))
                ends.append(None)
        if None not in ends and len(ends) == 2:
            a, b = ends
            if not (0.0 <= a < b and (end is None or b <= end)):
                out.append(row("error", w, f"needs 0 <= a < b" + (f" <= film end ({end} s)" if end is not None else "")))
    return out


def check_structure(doc, where: str = "structure", devs: dict | None = None, anchors: set | None = None,
                    end: float | None = None) -> list[dict]:
    if not isinstance(doc, dict):
        return [row("error", where, "top level must be an object")]
    out = check_deviations(doc, where, devs)
    if doc.get("schema") not in (None, SCHEMA):
        out.append(row("error", f"{where}.schema", f"expected {SCHEMA}"))
    for k in doc:
        if k not in TOP_KEYS and not k.startswith("x-"):
            out.append(row("error", f"{where}.{k}", f"unknown key; keys are {sorted(TOP_KEYS)}"))
    ids = set()
    for j, n in enumerate(doc.get("nodes", []) or []):
        w = f"{where}.nodes[{j}]"
        if not isinstance(n, dict):
            out.append(row("error", w, "a node must be an object"))
            continue
        nid = n.get("id")
        if not isinstance(nid, str) or not NODE_ID_RE.match(nid) or nid in ids:
            out.append(row("error", w, "id must match n-<slug> and be unique"))
        ids.add(nid)
        k = n.get("kind", "point")
        if k in PARKED_KINDS:
            out.append(row("error", w, f"kind {k} is layer {PARKED_KINDS[k]}, parked until a work needs it "
                                       f"(user ruling 2026-11-26); use point"))
        elif k not in NODE_KINDS:
            out.append(row("error", w, f"kind must be one of {', '.join(NODE_KINDS)}"))
        if not str(n.get("label") or "").strip():
            out.append(row("error", w, "label is empty"))
        extra = set(n) - {"id", "kind", "label", "required", "note"}
        if extra:
            out.append(row("error", w, f"unknown key(s) {sorted(extra)}"))
        for t in ("label", "note"):
            hits = direction_hits(str(n.get(t) or ""))
            if hits:
                out.append(row("warn", f"{w}.{t}", f"names a position ({', '.join(hits)}) (CB-2)"))
    if "relations" in doc:
        out += check_relations(doc["relations"], f"{where}.relations", doc.get("none_reason"), end, anchors)
        for r in doc["relations"] if isinstance(doc["relations"], list) else []:
            if isinstance(r, dict):
                hits = direction_hits(str(r.get("what") or ""))
                if hits:
                    out.append(row("warn", f"{where}.relations[{r.get('id')}].what",
                                   f"names a position ({', '.join(hits)}) (CB-2)"))
    return out


def node_ids(doc: dict) -> dict:
    return {n["id"]: n for n in doc.get("nodes", []) or [] if isinstance(n, dict) and "id" in n}


def check_coverage(doc: dict, covers: dict, where: str = "telling") -> list[dict]:
    """covers: {unit id: [node ids]} in telling order. Required nodes must be covered; unknown ids are errors;
    a unit with no covers is a warn (a unit that says nothing has no reason to exist, whole-film-rules §2a)."""
    nodes = node_ids(doc)
    out, seen = [], set()
    for unit, ids in covers.items():
        if not ids:
            out.append(row("warn", f"{where}.{unit}", "covers no node: what does this unit say?"))
            continue
        for nid in ids:
            if nid not in nodes:
                out.append(row("error", f"{where}.{unit}", f"covers {nid}, which the structure file does not define"))
            seen.add(nid)
    for nid, n in nodes.items():
        if n.get("required") and nid not in seen:
            out.append(row("error", f"structure.{nid}", f"required point '{n.get('label')}' is covered by no unit"))
    return out


_COVERS_HEAD = ("covers", "涵蓋")


def parse_md_covers(text: str) -> dict:
    """covers from a markdown storyboard table whose header has a column named covers or 涵蓋.
    First cell = unit id; the covers cell lists node ids separated by commas or spaces."""
    out, col = {}, None
    for _, line in _body_lines(text):
        s = line.strip()
        if not s.startswith("|"):
            col = None
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if col is None:
            low = [c.lower() for c in cells]
            col = next((i for i, c in enumerate(low) if c in _COVERS_HEAD), None)
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        if col < len(cells):
            out[cells[0]] = [t for t in re.split(r"[,\s、，]+", cells[col]) if t]
    return out
