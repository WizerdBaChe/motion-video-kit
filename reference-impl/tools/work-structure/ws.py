"""work-structure CLI.

  python -X utf8 ws.py check <structure.json> [--storyboard <分鏡.md>]   shape + deviations (+ coverage from the md)
  python -X utf8 ws.py relations <relations.json> [--end <s>]           a relations-only file (film review/relations.json)
  python -X utf8 ws.py directions <file.md|file.json> ...               CB-2 warn rows for a blind-stage text
Exit: 0 no error rows (warns allowed), 1 error rows, 2 usage or unreadable input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib  # noqa: E402


def _print(rows: list[dict]) -> int:
    for r in rows:
        print(f"{r['level'].upper():5} {r['where']}: {r['msg']}")
    errs = sum(r["level"] == "error" for r in rows)
    print(f"-- {errs} error, {sum(r['level'] == 'warn' for r in rows)} warn")
    return 1 if errs else 0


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
    a = ap.parse_args(argv)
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
            return _print(wslib.check_relations(doc.get("relations"), "relations", doc.get("none_reason"), a.end))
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
