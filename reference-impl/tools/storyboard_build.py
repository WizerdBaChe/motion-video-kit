"""Turn a film's inputs/storyboard.json into film.timeline.json, with every key tied to a narration line.

tl.py takes a key's time as seconds after its clip starts, which goes wrong the moment a line is re-recorded. Here the
director says which line a key belongs to, and the seconds are worked out from the lengths in voice/lines.json.

Usage:
    python -X utf8 tools/storyboard_build.py <film> [--meta <voice meta.json>]
    python -X utf8 tools/storyboard_build.py --selftest

inputs/storyboard.json is film.timeline.json with two differences:
  - a key has "on": {"line": "L07", "edge": "start"|"end", "plus": 0.4} instead of "at" (seconds; "at" still works);
  - a section's lines are "lines": "L07-L09" instead of "at"/"dur"; "lead_in": 0.3 starts it that much before its first
    line. A section without lines keeps its own "at" and "dur".
--meta: write voice/lines.json first, from the narration tool's meta.json (items.<id>.seconds), each length rounded up
to the frame so that a line cannot end past its section. Entries already imported by `tl.py voice --import` are never
overwritten: with --meta the run stops instead.
A key is pulled back so that its hold ends inside its section; every key that moved is printed. Exit 1 on a fault.
"""
from __future__ import annotations

import json
import math
import sys
import tempfile
from pathlib import Path


class Fault(Exception):
    pass


def _read(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def lengths(lines_json: dict) -> dict[str, float]:
    return {k: float(v["dur_s"] if "dur_s" in v else v["est_dur"]) for k, v in lines_json["lines"].items()}


def from_meta(meta: dict, ids: list[str], fps: int) -> dict:
    items = meta["items"]
    bad = [i for i in ids if "seconds" not in items.get(i, {})]
    if bad:
        raise Fault(f"no recorded length for {', '.join(bad)}")
    return {"schema_version": 1, "lines": {i: {"est_dur": round(math.ceil(items[i]["seconds"] * fps) / fps - 0.0005, 4)}
                                           for i in ids}}


def build(board: dict, dur: dict[str, float]) -> tuple[dict, list[str]]:
    """The timeline object and one note per key that had to move."""
    out = json.loads(json.dumps(board))
    narration = out["tracks"]["narration"]
    order = [ln["id"] for ln in narration]
    missing = [i for i in order if i not in dur]
    if missing:
        raise Fault(f"voice/lines.json has no length for {', '.join(missing)}")
    gap = float(out["meta"]["line_gap"])
    notes, seen = [], []
    for clip in out["tracks"]["picture"]:
        cid, span = clip["id"], clip.pop("lines", None)
        lead = float(clip.pop("lead_in", 0.0))
        at: dict[str, tuple[float, float]] = {}
        end = float(clip["dur"]) if span is None and isinstance(clip.get("dur"), (int, float)) else None
        if span is not None:
            a, _, b = span.partition("-")
            b = b or a
            if a not in order or b not in order or order.index(b) < order.index(a):
                raise Fault(f"{cid}: lines {span!r} is not a range of the narration")
            ids = order[order.index(a): order.index(b) + 1]
            seen += ids
            t = lead
            for i in ids:
                at[i] = (t, t + dur[i])
                t += dur[i] + gap
            end = t - gap
            clip["at"] = {"anchor": f"line:{a}.start", **({"offset": -lead} if lead else {})}
            clip["dur"] = {"lines": f"{a}-{b}"}
            for ln in narration:
                if ln["id"] in ids:
                    ln["section"] = cid
        for key in clip.get("keys", []):
            on = key.pop("on", None)
            if on is None:
                continue
            if on["line"] not in at:
                raise Fault(f"{cid}.{key['id']}: line {on['line']} is not in this section")
            if on.get("edge", "start") not in ("start", "end"):
                raise Fault(f"{cid}.{key['id']}: edge {on['edge']!r} is neither start nor end")
            want = at[on["line"]][on.get("edge", "start") == "end"] + float(on.get("plus", 0.0))
            last = end - float(key.get("hold", 0.0)) - 0.05
            got = max(0.0, min(want, last))
            if abs(got - want) > 0.005:
                notes.append(f"{cid}.{key['id']}: {want:.2f} s moved to {got:.2f} s so that its hold fits")
            key["at"] = round(got, 2)
    if seen != order:
        raise Fault("the sections do not cover the narration once each, in order: "
                    + (", ".join(sorted(set(order) ^ set(seen))) or "order differs"))
    return out, notes


def run(film: Path, meta: Path | None) -> int:
    board = _read(film / "inputs" / "storyboard.json")
    ids, lj = [ln["id"] for ln in board["tracks"]["narration"]], film / "voice" / "lines.json"
    if meta:
        if lj.is_file() and any("state" in e for e in _read(lj)["lines"].values()):
            raise Fault("voice/lines.json holds imported lines; import the new recording with tl.py voice --import")
        _write(lj, from_meta(_read(meta), ids, board["meta"]["format"]["fps"]))
    timeline, notes = build(board, lengths(_read(lj)))
    _write(film / "film.timeline.json", timeline)
    for n in notes:
        print("moved", n)
    print(f"{film.name}: {len(timeline['tracks']['picture'])} sections, {len(ids)} lines, "
          f"{sum(len(c.get('keys', [])) for c in timeline['tracks']['picture'])} keys, {len(notes)} moved")
    return 0


def selftest() -> int:
    board = {"meta": {"line_gap": 0.25, "format": {"fps": 30}}, "tracks": {
        "narration": [{"id": "L01", "text": "a"}, {"id": "L02", "text": "b"}, {"id": "L03", "text": "c"}],
        "picture": [{"id": "S1", "lines": "L01-L02", "lead_in": 0.3, "keys": [
                        {"id": "K1", "on": {"line": "L02", "edge": "start", "plus": 0.5}, "hold": 1.0},
                        {"id": "K2", "on": {"line": "L02", "edge": "end"}, "hold": 1.0}]},
                    {"id": "S2", "lines": "L03", "keys": [{"id": "K3", "at": 0.7}]},
                    {"id": "END", "at": {"anchor": "clip:S2.end"}, "dur": 2.0, "keys": [{"id": "KE", "at": 0.5}]}]}}
    dur = {"L01": 2.0, "L02": 3.0, "L03": 1.5}
    fails, ran = [], []

    def check(name, ok, got=""):
        ran.append(name)
        print("PASS" if ok else "FAIL", name, "" if ok else got)
        if not ok:
            fails.append(name)

    def refused(b, d, words):
        try:
            build(b, d)
        except Fault as e:
            return words in str(e)
        return False

    t, notes = build(board, dur)
    s1, s2, end = t["tracks"]["picture"]
    check("a key sits on its line: 0.3 lead + 2.0 + 0.25 + 0.5", s1["keys"][0]["at"] == 3.05, s1["keys"])
    check("a key whose hold leaves the section is pulled back and named", s1["keys"][1]["at"] == 4.5 and len(notes) == 1, notes)
    check("anchor, offset and line range are written", s1["at"] == {"anchor": "line:L01.start", "offset": -0.3}
          and s1["dur"] == {"lines": "L01-L02"} and s2["dur"] == {"lines": "L03-L03"}, s1)
    check("a plain key and a section without lines stay as written", s2["keys"][0]["at"] == 0.7 and end["dur"] == 2.0, end)
    check("narration lines get their section", [ln["section"] for ln in t["tracks"]["narration"]] == ["S1", "S1", "S2"])
    longer, _ = build(board, {**dur, "L01": 4.0})
    check("a longer first line moves the key by the same amount", longer["tracks"]["picture"][0]["keys"][0]["at"] == 5.05)
    bad = json.loads(json.dumps(board))
    bad["tracks"]["picture"][1]["lines"] = "L02-L03"
    check("a line in two sections is refused", refused(bad, dur, "once each"))
    bad = json.loads(json.dumps(board))
    bad["tracks"]["picture"][0]["keys"][0]["on"]["line"] = "L03"
    check("a key on another section's line is refused", refused(bad, dur, "not in this section"))
    check("a line without a length is refused", refused(board, {"L01": 1.0, "L02": 1.0}, "L03"))
    lj = from_meta({"items": {"L01": {"seconds": 1.01}}}, ["L01"], 30)
    check("a recorded length is rounded up to the frame", lj["lines"]["L01"]["est_dur"] == round(31 / 30 - 0.0005, 4), lj)
    with tempfile.TemporaryDirectory() as d:
        film = Path(d) / "f"
        _write(film / "inputs" / "storyboard.json", board)
        _write(film / "voice" / "lines.json", {"schema_version": 1, "lines": {"L01": {"state": "imported", "dur_s": 1.0}}})
        _write(film / "meta.json", {"items": {i: {"seconds": 1.0} for i in dur}})
        before = (film / "voice" / "lines.json").read_bytes()
        try:
            run(film, film / "meta.json")
            ok = False
        except Fault as e:
            ok = "imported" in str(e)
        check("--meta never overwrites imported lines", ok and (film / "voice" / "lines.json").read_bytes() == before)
    print(f"storyboard_build selftest: {len(ran) - len(fails)} pass, {len(fails)} fail")
    return 1 if fails else 0


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    meta = None
    if "--meta" in argv:
        i = argv.index("--meta")
        if i + 1 >= len(argv):
            sys.exit(__doc__)
        meta = Path(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    if len(argv) != 1 or argv[0].startswith("-"):
        sys.exit(__doc__)
    try:
        return run(Path(argv[0]), meta)
    except (Fault, OSError, KeyError, ValueError) as e:
        print(f"storyboard_build: {type(e).__name__}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
