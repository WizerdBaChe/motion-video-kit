"""CaptureBackend protocol, PlaywrightBackend, font fingerprint probe (PSM 6.3; SG-1/2/6/10/12; FK-INV-3, FK-INV-9)."""
from __future__ import annotations

import json
import re
from fractions import Fraction
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse
from urllib.request import url2pathname

from .common import AssetLoad, EnvError, Internal, NotReady, PageContract, PageRuntime, one_line, sha256_file
from .glyphs import (EXCERPTS_IN_ROW, MAX_TEXT_NODES, excerpt_around, fallback_fonts, family_of_font_shorthand,
                     is_visible_char, merge_hit)
from .types import FamilyCheck, FontLoad, LoadReport

GENERIC_FAMILIES = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-serif", "ui-sans-serif",
                    "ui-monospace", "ui-rounded", "emoji", "math", "fangsong"}
PLATFORM_ALIASES = {"-apple-system", "blinkmacsystemfont"}
PROBE_TEXT = {"latin": "Hamburgefonstiv 0123", "cjk": "永和九年歲在癸丑"}
FALLBACKS = ("serif", "sans-serif", "monospace")
CONSOLE_CAP = 200
CONSOLE_CHARS = 500


class CaptureBackend(Protocol):
    def open(self, page_path: Path, width: int, height: int) -> None: ...
    def load(self, ready_timeout_s: float) -> LoadReport: ...
    def seek(self, t: Fraction) -> None: ...
    def snapshot(self) -> bytes: ...
    def live_animations(self) -> int: ...
    def sample_font_families(self, moment: str) -> list[FamilyCheck]: ...
    def sample_glyph_fallback(self, moment: str) -> None: ...
    def glyph_fallback_report(self) -> dict | None: ...
    def close(self) -> None: ...


# ------------------------------------------------------------------ font fingerprint (pure part)
def first_family(css_value: str) -> str | None:
    """The family a computed font-family value asks for first. Platform aliases (-apple-system,
    BlinkMacSystemFont) are skipped, as Chromium skips them on Windows (Q-7d); a generic family ends the
    search with None (it always resolves, so later names are never used)."""
    for m in re.finditer(r'''\s*(?:"([^"]*)"|'([^']*)'|([^,]*))\s*(?:,|$)''', css_value or ""):
        name = (m.group(1) or m.group(2) or m.group(3) or "").strip()
        if not name:
            continue
        if name.lower() in PLATFORM_ALIASES:
            continue
        if name.lower() in GENERIC_FAMILIES:
            return None
        return name
    return None


def decide_script(lists: dict[str, list[str]], baselines: dict[str, list[str]]) -> str:
    for fb in FALLBACKS:
        if not baselines.get(fb) or not lists.get(fb):
            raise ValueError("font probe returned an empty font list (probe element not laid out)")
    if len({json.dumps(baselines[fb]) for fb in FALLBACKS}) == 1:
        return "undetermined"
    if all(lists[fb] == baselines[fb] for fb in FALLBACKS):
        return "substituted"
    return "present"


def decide_family(family: str, lists: dict, baselines: dict, sampled_at: tuple) -> FamilyCheck:
    per = {s: decide_script(lists[s], baselines[s]) for s in PROBE_TEXT}
    decided_by = next((s for s in PROBE_TEXT if per[s] == "present"), None)
    decidable = [v for v in per.values() if v != "undetermined"]
    if decided_by:
        result = "present"
    elif decidable and all(v == "substituted" for v in decidable):
        result = "substituted"       # includes R-9: an undetermined script does not block a decision
    else:
        result = "undetermined"
    return FamilyCheck(family=family, result=result, decided_by=decided_by, per_script=per, lists=lists,
                       baselines=baselines, sampled_at=tuple(sampled_at))


# ------------------------------------------------------------------ Playwright backend
_SEEK_JS = """async (t) => {
  try { window.__setTime(t); } catch (e) { return {error: String(e && e.stack || e)}; }
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  let live = 0;
  try { live = document.getAnimations().filter(a => a.playState === 'running').length; } catch (e) {}
  return {live};
}"""

_FONTS_JS = """async () => {
  const srcs = {};
  for (const sh of document.styleSheets) {
    let rules; try { rules = sh.cssRules; } catch (e) { continue; }
    for (const r of rules) if (r.type === 5) {
      const fam = r.style.getPropertyValue('font-family').replace(/^["']|["']$/g, '').trim();
      srcs[fam] = (srcs[fam] ? srcs[fam] + ' | ' : '') + r.style.getPropertyValue('src');
    }
  }
  const out = [];
  for (const f of document.fonts) {
    try { await f.load(); } catch (e) {}
    const fam = f.family.replace(/^["']|["']$/g, '');
    out.push([fam, f.status, srcs[fam] || '']);
  }
  return out;
}"""

_READY_SHAPE_JS = """() => { const r = window.__ready;
  if (r === undefined) return 'absent';
  if (r && typeof r.then === 'function') return 'promise';
  return r ? 'true' : 'flag'; }"""

_FAMILIES_JS = """() => { const fams = new Set(); const root = document.body || document.documentElement;
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) { if (!n.nodeValue.trim()) continue; const el = n.parentElement; if (!el) continue;
    if (['SCRIPT','STYLE','NOSCRIPT','TEMPLATE','TITLE'].includes(el.tagName)) continue;
    fams.add(getComputedStyle(el).fontFamily); }
  return [...fams]; }"""

_PROBE_INSERT_JS = """([probes, placement]) => {
  const host = document.createElement('fk-probe-host');
  host.id = 'fk-probe-host';
  let root;
  if (placement === 'body-unsafe') { (document.body || document.documentElement).appendChild(host); root = host; }
  else { document.documentElement.appendChild(host); host.style.setProperty('all', 'initial', 'important');
         root = host.attachShadow({mode: 'open'}); }
  for (const [id, family, text] of probes) {
    const s = document.createElement('span'); s.id = id; s.textContent = text;
    for (const [k, v] of [['font-family', family], ['font-size', '16px'], ['visibility', 'hidden'],
                          ['position', 'absolute'], ['left', '-10000px']]) s.style.setProperty(k, v, 'important');
    root.appendChild(s);
  }
  for (const s of root.querySelectorAll('span')) s.getBoundingClientRect();
  return new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))));
}"""

_PROBE_REMOVE_JS = "() => { const h = document.getElementById('fk-probe-host'); if (h) h.remove(); }"

# -- glyph fallback (FK-R-21): which font drew each character
_GLYPH_NODES_JS = """(() => { const nodes = [], meta = []; const root = document.body || document.documentElement;
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) { const t = n.nodeValue; if (!t.trim()) continue; const el = n.parentElement; if (!el) continue;
    if (['SCRIPT','STYLE','NOSCRIPT','TEMPLATE','TITLE'].includes(el.tagName)) continue;
    const cs = getComputedStyle(el); nodes.push(n); meta.push([cs.fontFamily, cs.fontWeight, cs.fontStyle, t]); }
  return {nodes, meta}; })()"""

_GLYPH_PROBE_INSERT_JS = """(probes) => {
  const host = document.createElement('fk-glyph-host'); host.id = 'fk-glyph-host';
  document.documentElement.appendChild(host); host.style.setProperty('all', 'initial', 'important');
  const root = host.attachShadow({mode: 'open'});
  for (const [id, font, text] of probes) {
    const s = document.createElement('span'); s.id = id; s.textContent = text;
    for (const [k, v] of [['font', font], ['visibility', 'hidden'], ['position', 'absolute'], ['left', '-10000px'],
                          ['white-space', 'pre']]) s.style.setProperty(k, v, 'important');
    root.appendChild(s);
  }
  for (const s of root.querySelectorAll('span')) s.getBoundingClientRect();
  return new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))));
}"""
# Canvas text has no DOM node to ask: every fillText / strokeText is logged (the font string with its size set to 16px,
# and each distinct character with a piece of the text that held it), the page's own behaviour is untouched.
_CANVAS_LOG_JS = """(() => {
  if (window.__fkGlyphLog) return;
  const log = {calls: 0, fonts: new Map()};
  Object.defineProperty(window, '__fkGlyphLog', {value: log, enumerable: false});
  const rec = (font, text) => {
    log.calls++;
    const key = String(font).replace(/[\\d.]+px/, '16px');
    let e = log.fonts.get(key);
    if (!e) { if (log.fonts.size >= 300) return; e = {calls: 0, chars: new Map()}; log.fonts.set(key, e); }
    e.calls++;
    const t = String(text);
    for (const ch of t) { if (e.chars.size >= 4000) break; if (!e.chars.has(ch)) e.chars.set(ch, t.slice(0, 80)); }
  };
  for (const name of ['CanvasRenderingContext2D', 'OffscreenCanvasRenderingContext2D']) {
    const P = window[name] && window[name].prototype; if (!P) continue;
    for (const m of ['fillText', 'strokeText']) {
      const orig = P[m];
      const w = {[m](...a) { try { rec(this.font, a[0]); } catch (e) {} return orig.apply(this, a); }}[m];
      Object.defineProperty(P, m, {value: w, writable: true, configurable: true, enumerable: true});
    }
  }
})();"""
_CANVAS_READ_JS = """() => { const L = window.__fkGlyphLog; if (!L) return null;
  return {calls: L.calls, fonts: [...L.fonts].map(([k, e]) => [k, e.calls, [...e.chars]])}; }"""
_CANVAS_TAKE_JS = """() => { const L = window.__fkGlyphLog; if (!L) return null;
  const out = {calls: L.calls, fonts: [...L.fonts].map(([k, e]) => [k, e.calls, [...e.chars]])};
  L.calls = 0; L.fonts.clear(); return out; }"""
_CANVAS_ADD_JS = """(d) => { const L = window.__fkGlyphLog; if (!L || !d) return;
  L.calls += d.calls;
  for (const [k, n, chars] of d.fonts) { let e = L.fonts.get(k);
    if (!e) { e = {calls: 0, chars: new Map()}; L.fonts.set(k, e); }
    e.calls += n; for (const [c, t] of chars) if (!e.chars.has(c)) e.chars.set(c, t); } }"""
_GLYPH_PROBE_REMOVE_JS ="() => { const h = document.getElementById('fk-glyph-host'); if (h) h.remove(); }"


def _walk_ids(node, prefix: str, ids: dict) -> None:
    a = node.get("attributes") or []
    for i in range(0, len(a), 2):
        if a[i] == "id" and a[i + 1].startswith(prefix):
            ids[a[i + 1]] = node["nodeId"]
    for k in ("children", "shadowRoots"):
        for c in node.get(k) or []:
            _walk_ids(c, prefix, ids)
    if node.get("contentDocument"):
        _walk_ids(node["contentDocument"], prefix, ids)
_PROBE_DISPLAY_NONE_JS = "() => { const h = document.getElementById('fk-probe-host'); const r = h.shadowRoot || h; for (const s of r.querySelectorAll('span')) s.style.setProperty('display','none','important'); void document.documentElement.offsetHeight; return new Promise(res => requestAnimationFrame(() => requestAnimationFrame(res))); }"


def _family_css(name: str) -> str:
    return '"' + name.replace('"', '\\"') + '"'


class PlaywrightBackend:
    """Chromium via Playwright screenshots (D6). probe_placement: shadow (real) | body-unsafe | off |
    display-none (the last three are selftest fixtures)."""

    def __init__(self, run_id: str, probe_placement: str = "shadow"):
        self.run_id = run_id
        self.placement = probe_placement
        self.report = LoadReport()
        self.page_dir: Path | None = None
        self.page_path: Path | None = None
        self.first_hashes: dict[str, str] = {}
        self.errors: list[str] = []
        self.new_blocked: list[str] = []
        self.failed_requests: list[str] = []
        self._live = 0
        self._pw = None
        self.browser = None
        self.page = None
        self._fams: dict[str, dict] = {}       # family -> {"lists":..., "moments": [...]}
        self._baselines: dict | None = None
        self._deferred_remove = 0
        self.chromium_version = None
        self.gpu = False                 # set by the caller before open(); True = hardware GPU flags
        self.webgl_renderer = None       # UNMASKED_RENDERER_WEBGL seen by a blank page, or None
        self._gf_hits: dict = {}         # glyph fallback (FK-R-21): merged hits, the runs already asked, the moments sampled
        self._gf_runs: dict = {}
        self._gf_moments: list[str] = []
        self._gf_char_cache: dict = {}
        self._gf_truncated = False
        self._gf_error: str | None = None

    # -- request policy (FK-INV-9)
    def _route(self, route):
        url = route.request.url
        if url.startswith("file:"):
            try:
                p = Path(url2pathname(urlparse(url).path)).resolve()
                rel = p.relative_to(self.page_dir)
            except (ValueError, OSError):
                rel = None
            if rel is not None:
                rp = rel.as_posix()
                if rp not in self.report.local_files:
                    self.report.local_files.append(rp)
                    if p.is_file():
                        self.first_hashes[rp] = sha256_file(p)
                route.continue_()
                return
        self.report.blocked_requests.append(one_line(url, 300))
        self.new_blocked.append(url)
        route.abort()

    def _on_console(self, msg):
        if len(self.report.console) < CONSOLE_CAP:
            self.report.console.append(f"{msg.type}: {msg.text}"[:CONSOLE_CHARS])
        else:
            self.report.console_truncated = True

    def _on_failed(self, req):
        # The DevTools CSS agent used by the font probe re-fetches the page document (type "other"); that
        # internal fetch fails with "origin" and is not a page request.
        if req.resource_type == "other" and self.page_path is not None and req.url == self.page_path.as_uri():
            return
        if req.url.startswith("file:") and req.url not in self.new_blocked:
            self.failed_requests.append(f"{req.url} ({req.failure})")

    def open(self, page_path: Path, width: int, height: int) -> None:
        from playwright.sync_api import sync_playwright
        self.page_path = Path(page_path).resolve()
        self.page_dir = self.page_path.parent
        try:
            self._pw = sync_playwright().start()
            # Python owns the browser's lifetime: the driver must not close Chromium on the console's Ctrl-C
            gpu_args = (["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist", "--force_high_performance_gpu"]
                        if self.gpu else [])
            self.browser = self._pw.chromium.launch(handle_sigint=False, handle_sigterm=False, handle_sighup=False,
                                                    args=gpu_args)
        except Exception as e:
            raise EnvError(f"Chromium did not start: {one_line(e, 200)}")
        self.chromium_version = self.browser.version
        self.webgl_renderer = self._probe_webgl_renderer()
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
        ctx.route("**/*", self._route)
        if self.placement != "off":
            ctx.add_init_script(_CANVAS_LOG_JS)
        self.page = ctx.new_page()
        self.page.on("pageerror", lambda e: self.errors.append(one_line(f"{e}", 400)))
        self.page.on("crash", lambda *_: self.errors.append("page crashed"))
        self.page.on("console", self._on_console)
        self.page.on("requestfailed", self._on_failed)

    def _probe_webgl_renderer(self):
        """Which adapter WebGL lands on, read from a throwaway blank page (never the film page)."""
        try:
            pg = self.browser.new_page()
            try:
                return pg.evaluate("""() => { const c = document.createElement('canvas');
                    const g = c.getContext('webgl2') || c.getContext('webgl');
                    if (!g) return 'no-webgl';
                    const d = g.getExtension('WEBGL_debug_renderer_info');
                    return d ? g.getParameter(d.UNMASKED_RENDERER_WEBGL) : g.getParameter(g.RENDERER); }""")
            finally:
                pg.close()
        except Exception:
            return None

    def check_requests(self, where: str) -> None:
        if self.new_blocked:
            url = self.new_blocked[0]
            raise AssetLoad(f"request blocked ({where}): {one_line(url, 200)} (outside the page folder)")
        if self.failed_requests:
            raise AssetLoad(f"request failed ({where}): {one_line(self.failed_requests[0], 200)}")

    def check_errors(self, where: str) -> None:
        if self.errors:
            raise PageRuntime(f"page error ({where}): {self.errors[0]}")

    def load(self, ready_timeout_s: float) -> LoadReport:
        from playwright.sync_api import Error as PwError
        try:
            self.page.goto(self.page_path.as_uri(), wait_until="load", timeout=max(1.0, ready_timeout_s) * 1000)
        except PwError as e:
            self.check_errors("frame: loading")
            self.check_requests("frame: loading")
            if "Timeout" in str(e):
                raise NotReady(f"page did not reach 'load' within {ready_timeout_s:g} s", ready_timeout_s=ready_timeout_s)
            raise PageRuntime(f"page load failed (frame: loading): {one_line(e, 200)}")
        fonts = self.page.evaluate(_FONTS_JS)
        self.report.fonts = [FontLoad(f, src, "loaded" if st == "loaded" else "error") for f, st, src in fonts]
        # page errors are read after the __ready step: a rejected __ready also raises an unhandled-rejection
        # pageerror, and the ready outcome is the more specific kind (not_ready)
        bad = [f for f in self.report.fonts if f.status != "loaded"]
        if bad:
            raise AssetLoad(f"font failed: {bad[0].family} ({one_line(bad[0].src, 150) or 'no src'}) (status error)")
        self.check_requests("frame: loading")
        shape = self.page.evaluate(_READY_SHAPE_JS)
        self.report.ready_shape = shape
        ms = int(ready_timeout_s * 1000)
        if shape == "promise":
            r = self.page.evaluate(
                "(ms) => Promise.race([window.__ready.then(() => 'ok', e => 'rejected:' + (e && e.message || String(e))),"
                " new Promise(r => setTimeout(() => r('timeout'), ms))])", ms)
            if r == "timeout":
                raise NotReady(f"window.__ready did not settle within {ready_timeout_s:g} s", ready_timeout_s=ready_timeout_s)
            if r.startswith("rejected:"):
                raise NotReady(f"window.__ready rejected: {one_line(r[9:], 200)}", ready_timeout_s=ready_timeout_s)
        elif shape == "flag":
            ok = self.page.evaluate(
                "(ms) => new Promise(r => { const t0 = performance.now(); (function poll() {"
                " if (window.__ready === true) return r(true); if (performance.now() - t0 > ms) return r(false);"
                " setTimeout(poll, 50); })(); })", ms)
            if not ok:
                raise NotReady(f"window.__ready stayed false for {ready_timeout_s:g} s", ready_timeout_s=ready_timeout_s)
        else:
            self.page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
        self.check_errors("frame: loading")
        self.check_requests("frame: loading")
        if not self.page.evaluate("() => typeof window.__setTime === 'function'"):
            raise PageContract("page has no window.__setTime")
        return self.report

    def seek(self, t: Fraction) -> None:
        from playwright.sync_api import Error as PwError
        try:
            r = self.page.evaluate(_SEEK_JS, float(t))
        except PwError as e:
            raise PageRuntime(f"page failed at t={float(t):.6g} s: {one_line(e, 200)}")
        if r.get("error"):
            raise PageRuntime(f"__setTime threw at t={float(t):.6g} s: {one_line(r['error'], 300)}")
        self._live = int(r.get("live") or 0)

    def snapshot(self) -> bytes:
        from playwright.sync_api import Error as PwError
        try:
            png = self.page.screenshot(type="png", timeout=30000)
        except PwError as e:
            raise PageRuntime(f"screenshot failed: {one_line(e, 200)}")
        if self._deferred_remove:
            self._deferred_remove -= 1
            if not self._deferred_remove:
                self.page.evaluate(_PROBE_REMOVE_JS)
        return png

    def live_animations(self) -> int:
        return self._live

    # -- font fingerprint (SG-12 v4.2, Q-1, Q-7, R-5)
    def _probe_lists(self, families: list[str], need_baseline: bool) -> tuple[dict, dict | None]:
        sentinel = f"fk-missing-{self.run_id}"
        probes, keys = [], []
        targets = ([sentinel] if need_baseline else []) + families
        for fi, fam in enumerate(targets):
            for script, text in PROBE_TEXT.items():
                for fb in FALLBACKS:
                    pid = f"fkp-{fi}-{script}-{fb}"
                    probes.append([pid, f"{_family_css(fam)}, {fb}", text])
                    keys.append((fam, script, fb, pid))
        self.page.evaluate(_PROBE_INSERT_JS, [probes, "body-unsafe" if self.placement == "body-unsafe" else "shadow"])
        if self.placement == "display-none":
            self.page.evaluate(_PROBE_DISPLAY_NONE_JS)
        cdp = self.page.context.new_cdp_session(self.page)
        try:
            cdp.send("DOM.enable")
            cdp.send("CSS.enable")
            doc = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
            ids = {}

            def walk(node):
                a = node.get("attributes") or []
                for i in range(0, len(a), 2):
                    if a[i] == "id" and a[i + 1].startswith("fkp-"):
                        ids[a[i + 1]] = node["nodeId"]
                for k in ("children", "shadowRoots"):
                    for c in node.get(k) or []:
                        walk(c)
                if node.get("contentDocument"):
                    walk(node["contentDocument"])
            walk(doc["root"])
            raw: dict = {}
            for fam, script, fb, pid in keys:
                fonts = []
                if pid in ids:
                    fonts = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": ids[pid]}).get("fonts", [])
                raw.setdefault(fam, {}).setdefault(script, {})[fb] = sorted({f["familyName"] for f in fonts})
        finally:
            try:
                cdp.detach()
            except Exception:
                pass
            if self.placement == "body-unsafe":
                self._deferred_remove = 2        # fixture: host stays through the next frame's __setTime
            else:
                self.page.evaluate(_PROBE_REMOVE_JS)
        base = raw.pop(sentinel) if need_baseline else None
        return raw, base

    def sample_font_families(self, moment: str) -> list[FamilyCheck]:
        if self.placement == "off":
            return []
        values = self.page.evaluate(_FAMILIES_JS)
        seen = []
        for v in values:
            f = first_family(v)
            if f and f not in seen:
                seen.append(f)
        new = [f for f in seen if f not in self._fams]
        if new or (seen and self._baselines is None):
            raw, base = self._probe_lists(new, self._baselines is None)
            if base is not None:
                self._baselines = base
            for f in new:
                self._fams[f] = {"lists": raw[f], "moments": []}
        out = []
        for f in seen:
            self._fams[f]["moments"].append(moment)
            try:
                out.append(decide_family(f, self._fams[f]["lists"], self._baselines, tuple(self._fams[f]["moments"])))
            except ValueError as e:
                raise Internal(f"font probe for {f}: {e}")
        return out

    # -- glyph fallback (FK-R-21)
    def _page_font_names(self) -> dict[str, str]:
        """lower-case -> declared name of every page @font-face family."""
        return {f.family.lower(): f.family for f in self.report.fonts}

    def _probe_fonts(self, cdp, items: list[tuple[str, str]]) -> list[list[dict]]:
        """items = [(css font shorthand, text)] -> per item the CDP platform-font list of a probe span set in it."""
        probes = [[f"fkg-{i}", font, text] for i, (font, text) in enumerate(items)]
        self.page.evaluate(_GLYPH_PROBE_INSERT_JS, probes)
        try:
            doc = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
            ids: dict = {}
            _walk_ids(doc["root"], "fkg-", ids)
            return [cdp.send("CSS.getPlatformFontsForNode", {"nodeId": ids[p[0]]}).get("fonts", []) if p[0] in ids else []
                    for p in probes]
        finally:
            self.page.evaluate(_GLYPH_PROBE_REMOVE_JS)

    def _missing_chars(self, cdp, font: str, text: str) -> str:
        """The characters of `text` that a span set in `font` draws with a font that is not a page font."""
        chars = []
        for c in text:
            if is_visible_char(c) and c not in chars and (font, c) not in self._gf_char_cache:
                chars.append(c)
        if chars:
            for c, fonts in zip(chars, self._probe_fonts(cdp, [(font, c) for c in chars])):
                self._gf_char_cache[(font, c)] = bool(fallback_fonts(fonts))
        out = []
        for c in text:
            if self._gf_char_cache.get((font, c)) and c not in out:
                out.append(c)
        return "".join(out)

    def sample_glyph_fallback(self, moment: str) -> None:
        """One DOM pass: every text node set in a page @font-face family gets CSS.getPlatformFontsForNode; glyphs drawn
        by a font that is not a page font make a hit. A run already seen (same text and style) is not asked again."""
        if self.placement == "off":
            return
        self._gf_moments.append(moment)
        declared = self._page_font_names()
        if not declared or self._gf_error:
            return
        try:
            cdp = self.page.context.new_cdp_session(self.page)
            try:
                cdp.send("DOM.enable")
                cdp.send("CSS.enable")
                cdp.send("DOM.getDocument", {"depth": 0})
                res = cdp.send("Runtime.evaluate", {"expression": _GLYPH_NODES_JS, "objectGroup": "fk-glyph"})
                oid = res["result"]["objectId"]
                meta = cdp.send("Runtime.callFunctionOn", {"objectId": oid, "functionDeclaration": "function(){return this.meta}",
                                                           "returnByValue": True})["result"]["value"]
                todo = []
                for i, (ff, wt, st, text) in enumerate(meta):
                    fam = first_family(ff)
                    if not fam or fam.lower() not in declared:
                        continue
                    key = (ff, wt, st, text)
                    if key in self._gf_runs:      # already drawn and decided; its moment is where it was first drawn
                        continue
                    if len(todo) >= MAX_TEXT_NODES:
                        self._gf_truncated = True
                        break
                    todo.append((i, key, declared[fam.lower()]))
                if todo:
                    arr = cdp.send("Runtime.callFunctionOn", {"objectId": oid, "functionDeclaration": "function(){return this.nodes}"})
                    props = cdp.send("Runtime.getProperties", {"objectId": arr["result"]["objectId"], "ownProperties": True})["result"]
                    by_idx = {int(p["name"]): p["value"]["objectId"] for p in props if p["name"].isdigit() and "value" in p}
                    for i, key, fam in todo:
                        ff, wt, st, text = key
                        nid = cdp.send("DOM.requestNode", {"objectId": by_idx[i]})["nodeId"]
                        fonts = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": nid}).get("fonts", [])
                        fb = fallback_fonts(fonts)
                        if not fb:
                            if fonts:                      # drawn, all by page fonts: not asked again
                                self._gf_runs[key] = None  # (no fonts at all = not laid out now, e.g. display:none: ask again)
                            continue
                        font = f"{st} {wt} 16px {ff}"
                        chars = self._missing_chars(cdp, font, text)
                        ex = [excerpt_around(text, chars[:1] or None)]
                        hit = {"source": "dom", "family": fam, "font": f"{st} {wt} {ff}", "fallback": fb, "chars": chars,
                               "excerpts": ex, "moments": [moment]}
                        self._gf_runs[key] = hit
                        merge_hit(self._gf_hits, ("dom", fam, ff, wt, st, text), hit)
                cdp.send("Runtime.releaseObjectGroup", {"objectGroup": "fk-glyph"})
            finally:
                try:
                    cdp.detach()
                except Exception:
                    pass
        except Exception as e:           # reported as an undetermined row, never a failed render
            self._gf_error = one_line(f"{type(e).__name__}: {e}", 300)

    def _canvas_pass(self, declared: dict[str, str]) -> tuple[int, int]:
        """Canvas text drawn in a page font (fillText / strokeText, every frame of the render): each font string's
        characters are probed as one span in that font; when part of it fell back, per character. Returns
        (text calls logged, page-font font strings examined)."""
        data = self.page.evaluate(_CANVAS_READ_JS)
        if not data:
            return 0, 0
        examined = 0
        cdp = self.page.context.new_cdp_session(self.page)
        try:
            cdp.send("DOM.enable")
            cdp.send("CSS.enable")
            cdp.send("DOM.getDocument", {"depth": 0})
            for key, _calls, chars in data["fonts"]:
                fam = first_family(family_of_font_shorthand(key))
                if not fam or fam.lower() not in declared:
                    continue
                examined += 1
                texts = {c: t for c, t in chars if is_visible_char(c)}
                whole = "".join(texts)
                if not whole:
                    continue
                fb = fallback_fonts(self._probe_fonts(cdp, [(key, whole)])[0])
                if not fb:
                    continue
                missing = self._missing_chars(cdp, key, whole)
                ex = []
                for c in missing:
                    e = excerpt_around(texts[c], c)
                    if e not in ex:
                        ex.append(e)
                    if len(ex) >= EXCERPTS_IN_ROW:
                        break
                hit = {"source": "canvas", "family": declared[fam.lower()], "font": key, "fallback": fb,
                       "chars": missing, "excerpts": ex or [excerpt_around(whole, None)], "moments": []}
                merge_hit(self._gf_hits, ("canvas", fam, key), hit)
        finally:
            try:
                cdp.detach()
            except Exception:
                pass
        return int(data["calls"]), examined

    def take_canvas_text(self) -> dict | None:
        """The canvas text logged since the last call, and the log emptied (a capture process of the revision lane)."""
        return self.page.evaluate(_CANVAS_TAKE_JS)

    def add_canvas_text(self, data: dict | None) -> None:
        """Canvas text another process logged, so that glyph_fallback_report() reads every frame of the film."""
        self.page.evaluate(_CANVAS_ADD_JS, data)

    def glyph_fallback_report(self) -> dict | None:
        """The facts for load_report.glyph_fallback; None when the probe is off (a selftest fixture)."""
        if self.placement == "off":
            return None
        declared = self._page_font_names()
        calls = fonts = 0
        if declared and not self._gf_error:
            try:
                calls, fonts = self._canvas_pass(declared)
            except Exception as e:           # reported as an undetermined row, never a failed render
                self._gf_error = one_line(f"{type(e).__name__}: {e}", 300)
        hits = [h for h in self._gf_hits.values()]
        return {"families": sorted(declared.values()), "dom_moments": list(self._gf_moments),
                "dom_text_runs": len(self._gf_runs), "dom_truncated": self._gf_truncated,
                "canvas_text_calls": calls, "canvas_fonts": fonts, "hits": hits, "error": self._gf_error}

    def close(self) -> None:
        try:
            if self.browser:
                self.browser.close()
        except BaseException:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except BaseException:
            pass
