"""The revision lane of render.py (--revise): draw in parallel, in 2 s chunks, and only the chunks that changed.

A film is cut into chunks of CHUNK_S seconds. Each chunk is captured and encoded by itself and the chunks are joined
with a stream copy, so a chunk nobody touched keeps its bytes. What changed is found, never declared:
  same inputs (audio apart)  nothing is drawn; a new sound track or a new record costs a mux
  other inputs               every STRIDE-th frame (random phase) is drawn again and compared with the last published
                             render; a chunk with one difference is redrawn whole, and so are its two neighbours
  --revise full              every frame is drawn, still in parallel
What the probe cannot see: a change that shows ONLY on frames between two probed ones (shorter than STRIDE frames).
Files: <page>/.filmkit/chunks/index.json + chunk-*.mp4 (regenerable; only the last published set is kept).
"""
from __future__ import annotations

import ctypes
import json
import multiprocessing as mp
import os
import queue
import signal
import subprocess
import time
from fractions import Fraction
from pathlib import Path

from .common import (ERROR_CLASSES, EncodeError, Internal, Timeout, last_line, one_line, sha256_bytes, sha256_file,
                     write_bytes_atomic)

CHUNK_S = 2
STRIDE = 5
MAX_JOBS = 12
GB_PER_JOB = 0.9
ENC_THREADS = ("-threads", "3")        # fixed: x264's output depends on it


def default_jobs() -> int:
    """Half the logical processors, at most MAX_JOBS, and no more than the free memory holds."""
    n = min(MAX_JOBS, max(1, (os.cpu_count() or 2) // 2))
    if os.name == "nt":
        class M(ctypes.Structure):
            _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(f"v{i}", ctypes.c_ulonglong) for i in range(7)]
        m = M()
        m.n = ctypes.sizeof(M)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            n = min(n, max(1, int(min(m.v1, m.v3) / 2**30 / GB_PER_JOB)))     # v1 free physical, v3 free commit
    return n


def settings_hash(**parts) -> str:
    return sha256_bytes(json.dumps(parts, sort_keys=True).encode("utf-8"))


def spans(n: int, size: int) -> list[tuple[int, int]]:
    return [(a, min(n, a + size)) for a in range(0, n, size)]


MOVED_MIN = 15          # distinct pictures a shifted stretch must hold before it counts as moved


def moved(old: list[str], new: list[str]) -> set[int]:
    """Frames of `new` inside a stretch the old film shows at another moment. A stretch is moved when new[i] == old[i + d]
    holds over it for one shift d and it has MOVED_MIN distinct pictures: an edit that blanks a scene to a frame used
    elsewhere repeats one picture, so it stays a new picture."""
    where: dict[str, list[int]] = {}
    for j, s in enumerate(old):
        where.setdefault(s, []).append(j)
    votes: dict[int, int] = {}
    for i, s in enumerate(new):
        js = where.get(s, ())
        if len(js) == 1 and js[0] != i:
            votes[js[0] - i] = votes.get(js[0] - i, 0) + 1
    out: set[int] = set()
    for d in (d for d, n in sorted(votes.items(), key=lambda x: -x[1])[:50] if n >= MOVED_MIN):
        run: list[int] = []
        for i in range(len(new) + 1):
            if i < len(new) and 0 <= i + d < len(old) and new[i] == old[i + d]:
                run.append(i)
                continue
            if len({new[k] for k in run}) >= MOVED_MIN:
                out.update(run)
            run = []
    return out


def ranges(frames: list[int], fps: int, start: float, gap: int = 15) -> list[list[float]]:
    """Frame numbers -> [[t0, t1], ...] in page seconds; holes of `gap` frames or fewer are bridged."""
    out: list[list[int]] = []
    for i in frames:
        if out and i - out[-1][1] <= gap:
            out[-1][1] = i
        else:
            out.append([i, i])
    return [[round(start + a / fps, 3), round(start + (b + 1) / fps, 3)] for a, b in out]


def load_index(folder: Path, settings_id: str, run_id: str | None) -> dict | None:
    """The set of render `run_id` (the last published one), or None: absent, another render (one without --revise came
    between), other settings, or a chunk missing or damaged."""
    try:
        d = json.loads((folder / "index.json").read_text(encoding="utf-8"))
        if d["settings_id"] != settings_id or d["run_id"] != run_id or len(d["sha256"]) != d["n"] or len(d["live"]) != d["n"]:
            return None
        for c in d["chunks"]:
            if sha256_file(folder / c["file"]) != c["sha256"]:
                return None
        return d
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ------------------------------------------------------------------ worker process
def _worker(cfg: dict, tasks, results) -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, signal.SIG_IGN)
    from .capture import PlaywrightBackend
    from .encode import Encoder, encoder_argv
    backend, enc = None, None
    aside: list = []
    parent = mp.parent_process()
    try:
        backend = PlaywrightBackend(cfg["run_id"])
        backend.gpu = cfg["gpu"]
        backend.open(Path(cfg["page"]), cfg["w"], cfg["h"])
        backend.load(cfg["ready_s"])
        fps, start = cfg["fps"], Fraction(cfg["start"])
        while True:
            try:
                task = tasks.get(timeout=2)
            except queue.Empty:
                if parent is not None and not parent.is_alive():
                    return
                continue
            if task is None:
                break
            kind, c, frames = task
            shas, live, text = [], [], None
            if kind == "draw":
                aside.append(backend.take_canvas_text())        # text drawn at load or while probing
                tmp = Path(cfg["dir"]) / f"chunk-{c:05d}.{cfg['run_id']}.part.mp4"
                enc = Encoder(encoder_argv(cfg["pargs"], cfg["w"], cfg["h"], fps, tmp))
            for i in frames:
                backend.seek(start + Fraction(i, fps))
                png = backend.snapshot()
                backend.check_errors(f"frame {i}")
                backend.check_requests(f"frame {i}")
                shas.append(sha256_bytes(png))
                live.append(backend.live_animations())
                if enc is not None:
                    enc.write(png)
            if enc is not None:
                enc.close_stdin()
                enc.wait(300)
                enc = None
                text = backend.take_canvas_text()
            results.put((kind, c, frames, shas, live, text))
        results.put(("bye", dict(backend.first_hashes), list(backend.report.console), aside))
    except BaseException as e:
        results.put(("error", getattr(e, "kind", "internal"), getattr(e, "message", None) or last_line(e),
                     getattr(e, "hint", None)))
    finally:
        if enc is not None:
            enc.kill()
        if backend is not None:
            backend.close()


class Lane:
    """One revision render: capture() fills sha / live per frame, join() writes the video, commit() keeps the set."""

    def __init__(self, *, folder: Path, settings_id: str, n: int, fps: int, start: Fraction, jobs: int, full: bool,
                 cfg: dict, inputs: dict[str, str], seed: int, last_run: str | None):
        self.dir, self.settings_id, self.n, self.fps, self.start = folder, settings_id, n, fps, start
        self.jobs, self.full, self.cfg, self.inputs = jobs, full, cfg, inputs
        self.size = CHUNK_S * fps
        self.chunks = spans(n, self.size)
        self.phase = seed % STRIDE
        folder.mkdir(parents=True, exist_ok=True)
        for p in folder.glob("*.part.mp4"):
            p.unlink(missing_ok=True)
        self.old = load_index(folder, settings_id, last_run)
        self.first_hashes: dict[str, str] = {}
        self.console: list[str] = []
        self.sha: list = [None] * n
        self.live: list = [0] * n
        self.drawn: set[int] = set()
        self.rows: list[dict] = []
        self.text: dict[int, dict | None] = {}      # chunk -> the canvas text it drew
        self.aside: list = []
        self.probed = 0
        self.same_inputs = False

    def reused(self, i: int) -> bool:
        return i // self.size not in self.drawn

    def _plan(self) -> tuple[set[int], list[tuple]]:
        """(chunks to draw at once, probe tasks)."""
        every = set(range(len(self.chunks)))
        if self.full or self.old is None:
            return every, []
        old = spans(self.old["n"], self.size)
        missing = {c for c in every if c >= len(old) or old[c] != self.chunks[c]}
        self.same_inputs = not missing and self.inputs == self.old["inputs"]
        if self.same_inputs:
            return set(), []
        probes = []
        for c in sorted(every - missing):
            a, b = self.chunks[c]
            probes.append(("probe", c, sorted({a, b - 1, *range(a + self.phase, b, STRIDE)})))
        return missing, probes

    def capture(self, tick) -> None:
        """tick(done, total) is called about once a second; it raises to stop the run (signal, deadline)."""
        draw, todo = self._plan()
        asked = set(draw)
        todo = [("draw", c, list(range(*self.chunks[c]))) for c in sorted(draw)] + todo
        if self.old is not None:
            for c, (a, b) in enumerate(self.chunks):
                if c not in draw:
                    self.sha[a:b], self.live[a:b] = self.old["sha256"][a:b], self.old["live"][a:b]
        if todo:
            self._run(todo, asked, tick)
        self.drawn = asked

    def redraw_all(self, tick) -> None:
        """The re-seek sample found a reused frame that is not what the page draws now: nothing is reused."""
        self.full = True
        self.capture(tick)

    def _run(self, todo: list[tuple], asked: set[int], tick) -> None:
        ctx = mp.get_context("spawn")
        tasks, results = ctx.Queue(), ctx.Queue()
        for t in todo:
            tasks.put(t)
        procs = [ctx.Process(target=_worker, args=(self.cfg, tasks, results), daemon=True)
                 for _ in range(min(self.jobs, len(todo)))]
        for p in procs:
            p.start()
        left = total = len(todo)
        byes, last, silent = 0, 0.0, 0
        try:
            while byes < len(procs):
                if time.monotonic() - last > 1:
                    last = time.monotonic()
                    tick(total - left, total)
                try:
                    r = results.get(timeout=0.5)
                except queue.Empty:
                    gone = sum(not p.is_alive() for p in procs)
                    silent = silent + 1 if gone > byes else 0       # a report may still be in the pipe
                    if silent > 4:
                        raise Internal("a capture process ended without a report")
                    continue
                if r[0] == "error":
                    cls = next((k for k in ERROR_CLASSES if k.kind == r[1]), Internal)
                    raise cls(r[2], hint=r[3])
                if r[0] == "bye":
                    byes += 1
                    self.first_hashes.update(r[1])
                    self.console += [x for x in r[2] if x not in self.console]
                    self.aside += r[3]
                    continue
                kind, c, frames, shas, live, text = r
                left -= 1
                if kind == "draw":
                    for i, s, v in zip(frames, shas, live):
                        self.sha[i], self.live[i] = s, v
                    self.text[c] = text
                else:
                    self.probed += len(frames)
                    if any(self.old["sha256"][i] != s for i, s in zip(frames, shas)):
                        for k in (c - 1, c, c + 1):
                            if 0 <= k < len(self.chunks) and k not in asked:
                                asked.add(k)
                                tasks.put(("draw", k, list(range(*self.chunks[k]))))
                                left += 1
                                total += 1
                if left == 0:
                    for _ in procs:
                        tasks.put(None)
        finally:
            if byes < len(procs):
                for p in procs:
                    p.terminate()
            for p in procs:
                p.join(timeout=10)
            for q in (tasks, results):      # unread tasks would otherwise keep this process from exiting
                q.close()
                q.cancel_join_thread()

    def canvas_text(self) -> list:
        """The canvas text of every chunk, drawn now or kept, for the glyph fallback report."""
        return self.aside + [self.text.get(c) if c in self.drawn else self.old["chunks"][c].get("text")
                             for c in range(len(self.chunks))]

    # -------------------------------------------------------------- join, then keep for the next run
    def join(self, video: Path, container_args: tuple, timeout_s: float) -> None:
        self.rows = []
        for c, (a, b) in enumerate(self.chunks):
            if c in self.drawn:
                name = f"chunk-{c:05d}-{sha256_bytes((self.settings_id + ''.join(self.sha[a:b])).encode())[:16]}.mp4"
                os.replace(self.dir / f"chunk-{c:05d}.{self.cfg['run_id']}.part.mp4", self.dir / name)
                self.rows.append({"file": name, "sha256": sha256_file(self.dir / name), "text": self.text.get(c)})
            else:
                self.rows.append(self.old["chunks"][c])
        lst = self.dir / "join.txt"
        lst.write_text("".join(f"file '{r['file']}'\n" for r in self.rows), encoding="utf-8", newline="\n")
        try:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-loglevel", "error", "-y", "-f", "concat", "-safe",
                                "0", "-i", str(lst), "-map", "0:v:0", "-c", "copy", *container_args, "-f", "mp4", str(video)],
                               capture_output=True, timeout=max(1.0, timeout_s))
        except subprocess.TimeoutExpired:
            raise Timeout(f"ffmpeg did not finish joining the chunks within {timeout_s:.0f} s")
        finally:
            lst.unlink(missing_ok=True)
        if r.returncode != 0:
            raise EncodeError(f"ffmpeg join exited {r.returncode}: {one_line(r.stderr.decode('utf-8', 'replace'), 400)}")

    def facts(self) -> dict:
        """render.json `revise`. changed = frames unlike the same moment of the last published render; new = the changed
        ones outside every stretch that only moved (see moved())."""
        start = float(self.start)
        probing = not (self.full or self.old is None or self.same_inputs)
        out = {"mode": "full" if self.full else "probe", "first": self.old is None, "same_inputs": self.same_inputs,
               "jobs": self.jobs, "chunk_s": CHUNK_S, "chunks": len(self.chunks), "drawn_chunks": len(self.drawn),
               "drawn_frames": [[self.chunks[c][0], self.chunks[c][1] - 1] for c in sorted(self.drawn)],
               "probed_frames": self.probed, "probe_stride": STRIDE if probing else None,
               "against_run": (self.old or {}).get("run_id"), "changed": None, "new": None}
        if self.old is not None:
            o = self.old["sha256"]
            diff = [i for i, s in enumerate(self.sha) if i >= len(o) or o[i] != s]
            gone = moved(o, self.sha) if diff else set()
            out["changed"] = ranges(diff, self.fps, start)
            out["new"] = ranges([i for i in diff if i not in gone], self.fps, start, gap=6)
        return out

    def commit(self, run_id: str) -> None:
        """After the publish: this set is what the next run is compared with; chunks it does not use are removed."""
        doc = {"schema_version": 1, "settings_id": self.settings_id, "run_id": run_id, "n": self.n,
               "inputs": self.inputs, "sha256": self.sha, "live": self.live, "chunks": self.rows}
        write_bytes_atomic(self.dir / "index.json", json.dumps(doc).encode("utf-8"))
        keep = {r["file"] for r in self.rows}
        for p in self.dir.glob("chunk-*.mp4"):
            if p.name not in keep:
                p.unlink(missing_ok=True)
