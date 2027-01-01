"""voice --import (PSM 8.1.3): pre-recorded narration whose real length is known.

The source wavs are copied as they are: no conversion, no trimming. The voice tool already trims, and a copy that
is byte-identical to its source keeps one hash and one length.
"""
from __future__ import annotations

import hashlib
import io
import unicodedata
import wave
from pathlib import Path

from . import model as M
from .common import SpecInvalid, dumps, posix, r6, row, tmp_dir_for, write_bytes_atomic
from .messages_zh import zh
from .nhash import file_nsha

RATE = 48000
EXPECTED = "48 kHz mono 16-bit PCM WAV"


def _chunks(data: bytes):
    """(id, body offset, size) of each well-formed RIFF chunk; (None, offset, bytes left) when something else follows."""
    pos = 12
    while pos < len(data):
        cid, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        if pos + 8 + size > len(data) or not all(0x20 <= c < 0x7F for c in cid):
            yield None, pos, len(data) - pos
            return
        yield cid, pos + 8, size
        pos += 8 + size + (size & 1)


def words_nsha(line: dict) -> str | None:
    """Hash of what the line has the voice say (`say`, else `text`; NFC, stripped). None for a line with neither."""
    said = line.get("say") or line.get("text")
    if not isinstance(said, str):
        return None
    return hashlib.sha256(unicodedata.normalize("NFC", said).strip().encode("utf-8")).hexdigest()


def wav_frames(data: bytes) -> int:
    """Frame count of a 48 kHz mono 16-bit PCM WAV; ValueError saying what was found otherwise."""
    if not data:
        raise ValueError("zero-length file")
    try:
        with wave.open(io.BytesIO(data)) as w:
            channels, rate, n = w.getnchannels(), w.getframerate(), w.getnframes()
            held = len(w.readframes(n))
    except Exception as e:  # noqa: BLE001 - wave raises several types on a damaged file; all of them refuse it
        raise ValueError(f"not a readable PCM WAV ({type(e).__name__}: {e})")
    bits, data_seen, stray = None, False, 0
    for cid, body, size in _chunks(data):
        if cid == b"fmt ":  # read here: `wave` rounds up to whole bytes, so 12-bit would read as 16
            bits = int.from_bytes(data[body + 14:body + 16], "little")
        elif cid == b"data":
            data_seen = True
        elif cid is None and data_seen:  # e.g. samples past a data size that is too small
            stray = size
    if rate != RATE or channels != 1 or bits != 16:
        raise ValueError(f"{rate} Hz, {channels} channel(s), {bits}-bit")
    if stray:
        raise ValueError(f"{stray} byte(s) after the data chunk are not a chunk")
    if n <= 0:
        raise ValueError("0 audio frames")
    if held != n * 2:
        raise ValueError(f"truncated: the header says {n} frames, the file holds {held // 2}")
    return n


def duration_s(frames: int) -> float:
    """A measured duration is never frame-snapped and is written to 6 decimals (PSM 4 preamble)."""
    return r6(frames / RATE)


# ---------------------------------------------------------------- the import
def import_wavs(film: Path, narration: list, src: Path, swap: dict[str, float] | None = None) -> dict:
    """Read <src>/<line_id>.wav for every narration line; all of them are checked before anything is written.

    swap = {line id: start} of the resolved film: only the lines <src> holds are replaced, the others keep their
    recording, and every line keeps its start (`at`)."""
    film, src = Path(film), Path(src)
    line_ids = [ln.get("id") if isinstance(ln, dict) else None for ln in narration]
    if not line_ids:
        raise SpecInvalid("tracks.narration has no line: nothing to import", hint="add the narration lines first")
    odd = [x for x in line_ids if not (isinstance(x, str) and M.LINE_ID_RE.match(x))]
    if odd or len(set(line_ids)) != len(line_ids):
        raise SpecInvalid(f"narration line ids are missing, malformed or repeated: {line_ids}",
                          hint="run tl.py validate --static (TV-1)")
    words = {ln["id"]: words_nsha(ln) for ln in narration}
    if None in words.values():
        raise SpecInvalid(f"narration line(s) without text: {[k for k, v in words.items() if v is None]}",
                          hint="run tl.py validate --static (TV-1)")
    if not src.is_dir():
        raise SpecInvalid(f"--import is not a folder: {posix(src)}", hint="pass the folder that holds <line_id>.wav")
    good, bad = {}, []
    prior = (M.lines_json_obj(film) or {}).get("lines") or {}
    if swap is not None and not any((src / f"{lid}.wav").is_file() for lid in line_ids):
        raise SpecInvalid(f"--swap found no <line_id>.wav in {posix(src)}", hint="put the retaken line(s) there")
    for lid in line_ids:
        p = src / f"{lid}.wav"
        if swap is not None and not p.is_file() and isinstance(prior.get(lid), dict) and "wav" in prior[lid]:
            p = film / prior[lid]["wav"]
        if not p.is_file():
            bad.append(f"{p.name}: missing")
            continue
        data = p.read_bytes()
        try:
            good[lid] = (data, wav_frames(data))
        except ValueError as e:
            bad.append(f"{p.name}: {e}")
    if bad:
        raise SpecInvalid(f"{len(bad)} of {len(line_ids)} recording(s) refused, expected {EXPECTED} in {posix(src)}: "
                          + "; ".join(bad), hint="nothing was written; fix each file and import again")

    old = M.lines_json_obj(film)
    old_entries = old.get("lines") if isinstance(old, dict) and isinstance(old.get("lines"), dict) else {}
    dropped = sorted(k for k in old_entries if k not in good)

    entries, copied, reworded, seconds = {}, [], [], 0.0
    for lid in line_ids:
        data, frames = good[lid]
        rel = f"voice/{lid}-imp{hashlib.sha256(data).hexdigest()[:8]}.wav"
        dst = film / rel
        if not (dst.is_file() and dst.read_bytes() == data):
            write_bytes_atomic(dst, data, tmp_dir_for(film, dst))
            copied.append(rel)
        entries[lid] = {"state": "imported", "wav": rel, "wav_nsha": file_nsha(dst), "dur_s": duration_s(frames),
                        "key": None, "words_nsha": words[lid]}
        if swap is not None and not (src / f"{lid}.wav").is_file():
            entries[lid]["words_nsha"] = prior[lid]["words_nsha"]       # kept: it still says what it was recorded from
        if swap is not None and lid in swap:
            entries[lid]["at"] = swap[lid]
        was = old_entries.get(lid)
        if isinstance(was, dict) and was.get("words_nsha") not in (None, words[lid]) \
                and was.get("wav_nsha") == entries[lid]["wav_nsha"]:
            reworded.append(lid)
        seconds += frames / RATE
    target = film / "voice" / "lines.json"
    new = dumps({"schema_version": 1, "lines": entries}).encode("utf-8")
    changed = not (target.is_file() and target.read_bytes() == new)
    if changed:
        write_bytes_atomic(target, new, tmp_dir_for(film, target))
    return {"lines": len(entries), "seconds": r6(seconds), "copied": copied, "lines_json_written": changed,
            "swapped": [lid for lid in line_ids if (prior.get(lid) or {}).get("wav") != entries[lid]["wav"]] if swap is not None else None,
            "dropped": dropped, "words_changed_wav_same": reworded}


# ---------------------------------------------------------------- is what lines.json says still true?
def _wav_problem(film: Path, e: dict) -> str | None:
    wav = e["wav"]
    p = film / wav
    if not p.is_file():
        return f"recorded wav {wav} is missing"
    if file_nsha(p) != e["wav_nsha"]:
        return f"{wav} differs from wav_nsha (changed after import)"
    try:
        held = duration_s(wav_frames(p.read_bytes()))
    except ValueError as x:
        return f"{wav} is not a {EXPECTED}: {x}"
    if abs(held - e["dur_s"]) > 1e-6:
        return f"dur_s {e['dur_s']} but {wav} holds {held} s"
    return None


def recording_problems(film: Path, lines_json, narration: list) -> tuple[list, int]:
    """([(line id, why)], entries read) over every well-shaped `imported` entry of voice/lines.json.

    A recording answers for its file and for the words it was recorded from. A malformed entry is TV-1's
    (model.validate_lines_json) and is not read here."""
    film = Path(film)
    words = {ln["id"]: words_nsha(ln) for ln in narration if isinstance(ln, dict) and isinstance(ln.get("id"), str)}
    entries = lines_json.get("lines") if isinstance(lines_json, dict) else None
    problems, n = [], 0
    for lid, e in (entries.items() if isinstance(entries, dict) else []):
        if not isinstance(e, dict) or e.get("state") != "imported" or M.imported_problem(lid, e):
            continue
        n += 1
        why = [_wav_problem(film, e)]
        if words.get(lid) not in (None, e["words_nsha"]):
            why.append("the line's words changed since its recording was imported")
        if any(why):
            problems.append((lid, "; ".join(w for w in why if w)))
    return problems, n


def recording_rows(film: Path, lines_json, narration: list, stage: str) -> tuple[list, int]:
    problems, n = recording_problems(film, lines_json, narration)
    rows = [row("TV-12", f"voice/lines.json:{lid}", "blocking", stage=stage, measured=f"{lid}: {why}",
                expected="the recording that wav_nsha, dur_s and words_nsha describe", basis="PSM 8.1.3 / BR-8",
                message_key="tv12.wav", message=zh("tv12.wav", clip=lid, detail=why))
            for lid, why in problems]
    return rows, n
