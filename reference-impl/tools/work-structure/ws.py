"""work-structure CLI.

  python -X utf8 ws.py check <structure.json> [--storyboard <分鏡.md>]   shape + deviations (+ coverage from the md)
  python -X utf8 ws.py relations <relations.json> [--end <s>]           a relations-only file (film review/relations.json)
  python -X utf8 ws.py directions <file.md|file.json> ...               CB-2 warn rows for a blind-stage text
  python -X utf8 ws.py find [--kind K] [--text T] [--all]               recorded reasons of other works (--all: also without a why)
  python -X utf8 ws.py usage                                            who used each reason; refs to nothing; works with no record
Exit: 0 no error rows (warns allowed), 1 error rows, 2 usage or unreadable input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reluse  # noqa: E402
import wslib  # noqa: E402


def _print(rows: list[dict]) -> int:
    for r in rows:
        print(f"{r['level'].upper():5} {r['where']}: {r['msg']}")
    errs = sum(r["level"] == "error" for r in rows)
    print(f"-- {errs} error, {sum(r['level'] == 'warn' for r in rows)} warn")
    return 1 if errs else 0


def _find(a) -> int:
    works, bad = reluse.load(Path(a.root))
    hits = reluse.find(works, a.kind, a.text, not a.all)
    for h in hits:
        r = h["relation"]
        print(f"{h['ref']}  [{r.get('kind')}]  {reluse.standing(r)}\n  what: {r.get('what')}")
        for k, v in (("feel", r.get("feel")), ("why", reluse.part(r, "why").get("text")),
                     ("user", reluse.part(r, "owner").get("words")),
                     ("result", reluse.part(r, "outcome").get("note"))):
            if v:
                print(f"  {k}: {v}")
        gone = r.get("rejected") or []
        for x in gone if isinstance(gone, list) else [gone]:
            print(f"  not chosen: {x.get('option')} ({x.get('why')})" if isinstance(x, dict) else f"  not chosen: {x}")
        if odd := reluse.off_shape(r):
            print(f"  OFF-SHAPE {', '.join(odd)}: written as plain text in {h['path']}")
    return _read_line(works, bad, f"{len(hits)} found; record what you did with each one you read in this work's "
                                  f"relations file: \"consulted\": [{{\"ref\", \"decision\": \"used|set-aside\", \"for\", \"why\"}}]")


def _usage(a) -> int:
    works, bad = reluse.load(Path(a.root))
    u = reluse.usage(works)
    for ref, s in sorted(u["reasons"].items()):
        print(f"{ref}: used {len(s['used'])}, set aside {len(s['set-aside'])}" + "".join(f"\n  used by {x}" for x in s["used"]))
    for d in u["dangling"]:
        print(f"ERROR {d}: no such recorded reason")
    if u["silent"]:
        print(f"no usage record: {', '.join(u['silent'])}")
    code = _read_line(works, bad, f"{len(u['reasons'])} reasons, {sum(bool(s['used']) for s in u['reasons'].values())} used")
    return code or (1 if u["dangling"] else 0)


def _read_line(works, bad, msg) -> int:
    for b in bad:
        print(f"UNREAD {b}")
    if not works:
        print("no verdict: no work with a relations list was read")
        return 2
    print(f"-- {msg}\n-- read {len(works)} works, {len(bad)} unread")
    return 0


def _json_texts(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _json_texts(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _json_texts(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ws.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("structure")
    c.add_argument("--storyboard")
    r = sub.add_parser("relations")
    r.add_argument("file")
    r.add_argument("--end", type=float)
    d = sub.add_parser("directions")
    d.add_argument("files", nargs="+")
    f = sub.add_parser("find")
    f.add_argument("--kind", choices=wslib.REL_KINDS)
    f.add_argument("--text")
    f.add_argument("--all", action="store_true")
    u = sub.add_parser("usage")
    for q in (f, u):
        q.add_argument("--root", default=str(reluse.WORKS_ROOT))
    a = ap.parse_args(argv)
    if a.cmd in ("find", "usage"):
        return _find(a) if a.cmd == "find" else _usage(a)
    try:
        if a.cmd == "check":
            doc = json.loads(Path(a.structure).read_text(encoding="utf-8"))
            rows = wslib.check_structure(doc)
            if a.storyboard:
                rows += wslib.check_coverage(doc, wslib.parse_md_covers(Path(a.storyboard).read_text(encoding="utf-8")),
                                             Path(a.storyboard).name)
            return _print(rows)
        if a.cmd == "relations":
            doc = json.loads(Path(a.file).read_text(encoding="utf-8"))
            rows = wslib.check_relations(doc.get("relations"), "relations", doc.get("none_reason"), a.end)
            return _print(rows + (wslib.check_consulted(doc["consulted"]) if "consulted" in doc else []))
        rows = []
        for f in a.files:
            p = Path(f)
            if p.suffix == ".json":
                for where, s in _json_texts(json.loads(p.read_text(encoding="utf-8"))):
                    hits = wslib.direction_hits(s)
                    if hits:
                        rows.append(wslib.row("warn", f"{p.name}:{where}", f"names a position ({', '.join(hits)}) (CB-2)"))
            else:
                rows += wslib.scan_markdown(p.read_text(encoding="utf-8"), p.name)
        return _print(rows)
    except (OSError, json.JSONDecodeError) as e:
        print(f"unreadable input: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
