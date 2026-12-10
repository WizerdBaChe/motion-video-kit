"""Glyph fallback (FK-R-21): a character drawn by a font other than the page's own @font-face font.

The font probe of FK-R-6 asks whether a family loads; this module asks whether each character is drawn by it. The
browser side lives in capture.py (CDP CSS.getPlatformFontsForNode per DOM text node; canvas text recorded at fillText
and probed per font); this file holds the pure parts: which text counts, how hits merge, how a row reads.
"""
from __future__ import annotations

import re

SAMPLE_EVERY_S = 1.0           # DOM text is sampled at the first frame, every whole second and the last frame
MAX_TEXT_NODES = 3000          # text nodes read per sample; more is reported as truncated, never skipped silently
EXCERPT_CHARS = 30
CHARS_IN_ROW = 40
EXCERPTS_IN_ROW = 3

_FONT_TAIL = re.compile(r"[\d.]+px(?:/\S+)?\s+(.*)$", re.S)


def family_of_font_shorthand(font: str) -> str:
    """The font-family list of a serialised CSS font shorthand ('bold 30px SUB, sans-serif' -> 'SUB, sans-serif')."""
    m = _FONT_TAIL.search(font or "")
    return m.group(1).strip() if m else ""


def is_visible_char(ch: str) -> bool:
    return not ch.isspace() and ch.isprintable() and ch not in "​‌‍﻿"


def excerpt_around(text: str, ch: str | None, width: int = EXCERPT_CHARS) -> str:
    """A short one-line piece of `text` that contains `ch` (the start of the text when ch is None or absent)."""
    t = " ".join((text or "").split())
    if len(t) <= width:
        return t
    i = t.find(ch) if ch else -1
    if i < 0:
        return t[:width] + "..."
    a = max(0, min(i - width // 3, len(t) - width))
    return ("..." if a else "") + t[a:a + width] + ("..." if a + width < len(t) else "")


def fallback_fonts(cdp_fonts: list[dict]) -> list[dict]:
    """The fonts a node was drawn with that are not a page @font-face font, as [{family, glyphs}]."""
    return [{"family": f.get("familyName") or f.get("postScriptName") or "?", "glyphs": int(f.get("glyphCount") or 0)}
            for f in cdp_fonts if not f.get("isCustomFont") and int(f.get("glyphCount") or 0) > 0]


def merge_hit(hits: dict, key: tuple, new: dict) -> None:
    """Add a hit under `key`; a repeat widens the character list, the fallback list and the moments."""
    cur = hits.get(key)
    if cur is None:
        hits[key] = new
        return
    seen = set(cur["chars"])
    cur["chars"] += "".join(c for c in new["chars"] if c not in seen and not seen.add(c))
    names = {f["family"] for f in cur["fallback"]}
    cur["fallback"] += [f for f in new["fallback"] if f["family"] not in names]
    for m in new.get("moments", []):
        if m not in cur["moments"]:
            cur["moments"].append(m)


def rows_for_family(fam_hits: list[dict]) -> dict:
    """Digest of one family's hits for a row: characters, fallback font names, excerpts, sources."""
    chars, seen = "", set()
    for h in fam_hits:
        for c in h["chars"]:
            if c not in seen:
                seen.add(c)
                chars += c
    fonts = []
    for h in fam_hits:
        for f in h["fallback"]:
            if f["family"] not in fonts:
                fonts.append(f["family"])
    excerpts = []
    for h in fam_hits:
        for e in h.get("excerpts") or []:
            if e and e not in excerpts:
                excerpts.append(e)
    return {"chars": chars, "fonts": fonts, "excerpts": excerpts[:EXCERPTS_IN_ROW],
            "sources": sorted({h["source"] for h in fam_hits}), "n_hits": len(fam_hits)}


def describe_family(fam: str, fam_hits: list[dict]) -> str:
    d = rows_for_family(fam_hits)
    chars = d["chars"]
    shown = chars[:CHARS_IN_ROW] + (f" (+{len(chars) - CHARS_IN_ROW} more)" if len(chars) > CHARS_IN_ROW else "")
    what = f"{len(chars)} characters not in the font: {shown}" if chars else "text drawn by another font"
    ex = "; ".join(f"「{e}」" for e in d["excerpts"])
    return (f"{fam}: {what}; drawn by {', '.join(d['fonts']) or 'another font'} "
            f"({'+'.join(d['sources'])}){'; e.g. ' + ex if ex else ''}")
