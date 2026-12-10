"""Director brief: the user-facing design summary shown before approval (user ruling 2026-11-29).

The user approves a timeline before any build, and must be able to see how the film is
designed without opening film.timeline.json. `tl.py view` writes build/brief.md from the
current timeline + resolve output; `approve --by user` refuses when that file is missing or
differs from a fresh render (the approval would otherwise rest on a summary of another
draft), then copies it to versions/<n>/brief.md and records its nsha in approval.json.

The text is deterministic (no clock, no paths outside the film) so equality is the
currency test. Reader: the user (Traditional Chinese); field names stay as in the file.
"""
from __future__ import annotations

from pathlib import Path

from . import model as M

ROLE_ZH = {"opening": "開場", "feature": "段落", "chapter-card": "章節卡", "end-card": "片尾卡",
           "interlude": "間奏"}
DECISION_ZH = [("film_type", "片型"), ("audience", "給誰看"), ("energy", "基調"),
               ("rhythm_source", "換段跟著什麼"), ("remember_one", "看完要記住的一件事"), ("ground", "底色")]
BUILD_ZH = {"page": "整支片做成一個時間驅動頁面，核可後才開始做", "clips": "每段一支 clips/<id>.js 片段程式"}


def _cell(s) -> str:
    return str(s).replace("|", "／").replace("\r", " ").replace("\n", " ").strip() or "—"


def _sec(t: float) -> str:
    return f"{t:.2f}"


def render_brief(obj: dict, res: dict) -> str:
    meta = obj.get("meta") or {}
    fmt = meta.get("format") or {}
    t = M.tracks(obj)
    out = [f"# 導演摘要：{meta.get('film_id', '?')}", "",
           "核可前請看這份：整支片怎麼設計，一頁看完。完整內容在 film.timeline.json。", "",
           "## 整支片", "", "| 項目 | 內容 |", "|---|---|",
           f"| 長度 | {_sec(res.get('film_end_s') or 0)} 秒，{_cell(fmt.get('size'))}，{_cell(fmt.get('fps'))} fps |",
           f"| 怎麼做 | {_cell(BUILD_ZH[M.build_mode(obj)])} |"]
    for k, zh in DECISION_ZH:
        v = M.decision(obj, k)
        if v is not None:
            out.append(f"| {zh} | {_cell(v)} |")
    music = t.get("music") if isinstance(t, dict) else None
    if music:
        out.append(f"| 音樂 | {_cell(music.get('asset'))}（歌詞檔 {_cell(music.get('lyrics'))}，{len(res.get('lyrics') or [])} 句） |")
    out.append(f"| 段數 | {len(res['picture'])} 段畫面、{len(res['overlay'])} 段疊加、{len(res['lines'])} 句旁白 |")

    lyr = res.get("lyrics") or []
    say = {ln.get("id"): (ln.get("text") or "") for ln in t.get("narration") or [] if isinstance(ln, dict)}
    clip_src = {c.get("id"): c for c in t["picture"] + t["overlay"] if isinstance(c, dict)}
    keys_by = {}
    for k in res.get("keys") or []:
        keys_by.setdefault(k.get("clip"), []).append(k)
    out += ["", "## 每一段", "", "| # | 秒數 | 段 | 這段的歌詞／旁白 | 動作在說什麼 | 關鍵畫面 |", "|---|---|---|---|---|---|"]
    # Clip bounds are frame-snapped while line starts are not (a line anchored at a clip start
    # can sit up to half a frame before it), so membership uses a half-frame tolerance.
    tol = 0.5 / (fmt.get("fps") or 30)
    for i, p in enumerate(res["picture"] + res["overlay"], 1):
        c = clip_src.get(p["id"]) or {}
        t0, e = p["t0"], p["e"]
        words = [ln.get("text") or ln["id"] for ln in lyr if t0 - tol <= ln["t0"] < e - tol]
        words += [say.get(ln["id"]) or ln["id"] for ln in res["lines"] if t0 - tol <= ln["t0"] < e - tol]
        intent = c.get("motion_intent")
        intent = "；".join(intent) if isinstance(intent, list) else (intent or "")
        keys = [f"{_sec(k['t'])} 秒：{k.get('what') or k['id']}" + (f"（停 {k['hold']} 秒）" if k.get("hold") else "")
                for k in keys_by.get(p["id"], [])]
        out.append(f"| {i} | {_sec(t0)}–{_sec(e)} | {_cell(p['id'])} {ROLE_ZH.get(p.get('role'), _cell(p.get('role')))} "
                   f"| {_cell(' ／ '.join(words))} | {_cell(intent)} | {_cell('；'.join(keys))} |")
    out += ["", "## 核可時不會檢查的", "",
            "- 畫面效果、動作做不做得出來：核可的是設計，畫面做出來之後由你看片判斷。",
            "- TV-6、TV-9b：這一層還沒有工具檢查。", ""]
    return "\n".join(out)


def brief_path(film: Path) -> Path:
    return Path(film) / "build" / "brief.md"


def brief_state(film: Path, obj: dict, res: dict) -> str | None:
    """None when build/brief.md equals a fresh render; otherwise what is wrong."""
    p = brief_path(film)
    if not p.is_file():
        return "no build/brief.md (the director brief the user reads before approving)"
    try:
        cur = p.read_text(encoding="utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as e:
        return f"build/brief.md unreadable ({e.__class__.__name__})"
    if cur != render_brief(obj, res):
        return "build/brief.md describes another draft"
    return None
