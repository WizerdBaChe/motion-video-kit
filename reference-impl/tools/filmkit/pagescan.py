"""pagescan: per-frame page scan for build errors (convergence design §2; rows QF-1..QF-10).

usage: python -X utf8 pagescan.py <page.html> --duration S --size WxH [--fps N] [--plan film_plan.json]
                                  [--t0 S] [--t1 S] [--stride K] [--font-stride K] [--out-prefix P] [--json]
                                  [--timeline FILM_DIR]

Reads the page (never the MP4). Every row is a look or an information row: it reports what it read,
never whether the picture is good (INV-6). Exit 0 read, 3 a row is undetermined, 1 nothing read.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _fk import pagescan as ps  # noqa: E402
from _fk.spec import load_plan  # noqa: E402

LIMITS = [
    "畫面好壞未判斷：每一列只說量到什麼。",
    "畫在 canvas／WebGL 裡的字沒有頁面節點，量不到；canvas 佔畫面一半以上時，文字相關各列回「無法判定」。",
    "QF-1c 只看頁面數字（縮放速率每秒 0.2%–15% 持續至少 1 秒）；QF-1 只在這些段落裡量像素，門檻 0.25 px 由一個頁面（r33 B2 慢推對關掉慢推）定出，屬暫定。",
    "QF-2 需要逐格讀（stride 1）；宣告在 film_plan.json `cuts` 的硬切不列。",
    "QF-3 每隔 font-stride 格讀一次；只看渲染最多字的那個字型。",
    "QF-6 量元素的縮放與透明度來回；宣告在 `pulses` 的內容型脈動（T12）不列。整頁濾鏡或 canvas 畫出的脈動量不到。"
    "float-y／float-x 是慢速上下（左右）飄：10 秒內折返一次、每段 0.5 秒以上且 2 px 以上、大部分時間在動；門檻暫定，只有一個真實正對照。",
    "QF-7／QF-8 只在給了 --timeline 導演表資料夾時出現。QF-7 比對狀態表裡字串與數字的事實是否出現在該鏡頭時段的頁面文字（不分大小寫與空白，子字串比對：事實 5 也會在「15」裡找到），不看是非值，也不看圖片裡的字。",
    "QF-8 只認帶 data-asset 的元素；可見＝透明度 0.5 以上且有一部分在畫面內；秒數以讀到的格數乘 stride 計。",
    "QF-9 量的是文字節點本身的行框（不是元素外框）：透明度 0.15 以上、幾乎靜止（中心每格移動 3 px 以內）且露出不到 98% 持續 0.4 秒以上算出框；被 overflow／clip-path 祖先裁到、裁切比例穩定持續 0.4 秒以上算被裁；透明度 0.5 以上的兩段不同文字互相重疊（行框上下各內縮 15% 後，交集佔較小框 15% 以上）持續 0.4 秒以上算重疊。可見部分中心被不透明的非文字方塊蓋住的字不列。進出場、滑入、擦除顯示會動或在變，不列；父元素的字包著子元素的字、文字相同的裝飾雙層不列。量不到：canvas／WebGL 的字、圖片裡的字、文字壓在花紋上看不清（對比）、ellipsis 截斷、只蓋住半個字的方塊。門檻都是暫定。",
    "QF-10 只追同一個文字節點（或同一條文字軌）：數字顯示為 0 持續 0.3 秒以上、之後同一處變成非 0 的數字才列；回到 0 超過一次的是閃爍（二進位數字雨），不列；每格重建節點又換字的計數器追不到。",
]


def qf_params_from(rules: str | None, cand: str | None) -> tuple[dict, list[str]]:
    """QF-9/QF-10 thresholds: code defaults < rules file params.pagescan < candidate file. Returns the overrides
    and where they came from (recorded in the result, so a number always names the thresholds behind it)."""
    params: dict = {}
    source = ["code defaults"]
    rp = Path(rules) if rules else Path(__file__).resolve().parent.parent / "filmkit_rules.json"
    if rules or rp.is_file():
        got = (json.loads(rp.read_text(encoding="utf-8")).get("params") or {}).get("pagescan") or {}
        params.update({k: v for k, v in got.items() if not k.startswith("_")})
        source.append(f"{rp.resolve().as_posix()} params.pagescan")
    if cand:
        got = json.loads(Path(cand).read_text(encoding="utf-8"))
        params.update({k: v for k, v in got.items() if not k.startswith("_")})
        source.append(f"{Path(cand).resolve().as_posix()} (candidate)")
    ps.use_params(params)          # refuse unknown keys before any page is read
    return params, source


def md_report(page: Path, res: dict) -> str:
    rows = res["rows"]
    out = [f"# pagescan：{page.name}", "", f"- 讀了 {res['frames_read']} 格；canvas 佔畫面中位數 {res['canvas_share_median']:.0%}", ""]
    names = {"QF-1": "文字逐格抖動", "QF-1c": "文字上的慢速縮放（成因）", "QF-2": "文字一格內出現",
             "QF-3": "字型被替換", "QF-6": "反覆脈動", "QF-7": "狀態表文字", "QF-8": "指定素材",
             "QF-9": "文字出框、被裁、互疊", "QF-10": "計數器停在 0"}
    for key, row in rows.items():
        head = f"## {key} {names.get(key, row['name'])}"
        if "undetermined" in row:
            out += [head, "", f"- 無法判定：{row['undetermined']}", ""]
            continue
        listed = row.get("listed", [])
        out += [head, "", f"- 需要看：{len(listed)} 筆" + (f"；宣告過的 {len(row['declared'])} 筆" if row.get("declared") else "")]
        for it in listed[:12]:
            out.append("  - " + json.dumps(it, ensure_ascii=False))
        out.append("")
    out += ["## 限制", ""] + [f"- {x}" for x in LIMITS]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "pagescan").splitlines()[0])
    ap.add_argument("page")
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--size", required=True)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--plan")
    ap.add_argument("--t0", type=float, default=0.0)
    ap.add_argument("--t1", type=float)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--font-stride", type=int, default=15)
    ap.add_argument("--out-prefix")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--jobs", type=int, default=1, help="read the page with N processes (render.py --revise sets it)")
    ap.add_argument("--run-id", help="the render this read belongs to; kept in the raw file")
    ap.add_argument("--keep-run", help="with --changed: the render the kept raw read must belong to, else every frame is read")
    ap.add_argument("--changed", metavar="A-B,..", help="with --jobs: read only these frame numbers again and keep the rest "
                                                       "of <prefix>.pagescan.raw.json (render.py --revise passes what it redrew)")
    ap.add_argument("--gpu", action="store_true",
                    help="read on the hardware GPU, as render.py --gpu does; render.py forwards its own choice")
    ap.add_argument("--from-raw", help="re-analyse a <prefix>.pagescan.raw.json instead of reading the page")
    ap.add_argument("--timeline", help="film folder: film.timeline.json (+ build/timeline.resolved.json) for QF-7/QF-8")
    ap.add_argument("--rules", help="rules file whose params.pagescan sets QF-9/QF-10 thresholds "
                                    "(default: ../filmkit_rules.json beside the kit when present, else code defaults)")
    ap.add_argument("--params", help="JSON file of QF-9/QF-10 threshold overrides on top of --rules "
                                     "(a candidate under evaluation; tools/pagescan_feedback.py eval)")
    a = ap.parse_args(argv)
    try:
        params, params_source = qf_params_from(a.rules, a.params)
    except (OSError, ValueError) as e:
        print(f"pagescan: params refused: {e}", file=sys.stderr)
        return 1
    tl = None
    if a.timeline:
        fd = Path(a.timeline)
        try:
            tobj = json.loads((fd / "film.timeline.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"pagescan: timeline not read: {e}", file=sys.stderr)
            return 1
        rp = fd / "build" / "timeline.resolved.json"
        resolved = json.loads(rp.read_text(encoding="utf-8")) if rp.is_file() else None
        tl = ps.timeline_inputs(tobj, resolved)
    page = Path(a.page).resolve()
    w, h = (int(v) for v in a.size.lower().split("x"))
    plan = None
    if a.plan:
        plan, err = load_plan(Path(a.plan), a.fps)
        if err:
            print(f"pagescan: plan refused: {err}", file=sys.stderr)
            return 1
    prefix = Path(a.out_prefix) if a.out_prefix else page.with_name(page.stem)
    env: dict = {"gpu_requested": a.gpu, "webgl_renderer": None}
    if a.from_raw:
        raw = json.loads(Path(a.from_raw).read_text(encoding="utf-8"))
        frames, fonts = raw["frames"], raw["fonts"]
    else:
        keep, changed = None, None
        if a.changed is not None and Path(f"{prefix}.pagescan.raw.json").is_file():
            keep = json.loads(Path(f"{prefix}.pagescan.raw.json").read_text(encoding="utf-8"))
            if keep.get("run_id") != a.keep_run or a.keep_run is None:
                keep = None
            changed = [k for r in a.changed.split(",") if r for k in range(int(r.split("-")[0]), int(r.split("-")[1]) + 1)]
        try:
            frames, fonts = ps.read_page(page, a.duration, (w, h), a.fps, a.stride, a.font_stride, a.t0, a.t1,
                                         gpu=a.gpu, info=env, jobs=a.jobs, keep=keep, changed=changed)
        except Exception as e:  # the kit's typed errors carry a readable message
            print(f"pagescan: page not read: {type(e).__name__}: {e}", file=sys.stderr)
            return 1
        Path(f"{prefix}.pagescan.raw.json").write_text(json.dumps({"frames": frames, "fonts": fonts,
                                                                       "stamped_dom": env.pop("stamped_dom", None), "run_id": a.run_id}), encoding="utf-8")
    try:
        res = ps.analyse(frames, fonts, a.fps, plan, tl, params)
    except ValueError as e:
        print(f"pagescan: params refused: {e}", file=sys.stderr)
        return 1
    res.update({"env": env, "qf_params_source": params_source,"page": page.as_posix(), "size": f"{w}x{h}", "fps": a.fps, "stride": a.stride,
                "window": [a.t0, a.t1 if a.t1 is not None else a.duration],
                "plan": None if not a.plan else Path(a.plan).resolve().as_posix(),
                "timeline": None if not a.timeline else Path(a.timeline).resolve().as_posix(), "limits": LIMITS})
    Path(f"{prefix}.pagescan.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    Path(f"{prefix}.pagescan.md").write_text(md_report(page, res), encoding="utf-8")
    undetermined = any("undetermined" in r for r in res["rows"].values())
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        counts = {k: ("undetermined" if "undetermined" in r else len(r["listed"])) for k, r in res["rows"].items()}
        print(f"pagescan {page.name}: frames={res['frames_read']} " + " ".join(f"{k}={v}" for k, v in counts.items()))
        print(f"written: {prefix}.pagescan.json, {prefix}.pagescan.md")
    return 3 if undetermined else 0


if __name__ == "__main__":
    sys.exit(main())
