"""The student's own recommendation per roadmap stage, kept apart from configs/roadmap.yaml (the evidence).

Stored in outputs/roadmap/student_recommendations.json as the legacy Roadmap page writes it (app/views/roadmap.py):
{stage id: {"text": ..., "saved_utc": ISO time}}, two-space indented, non-ASCII kept. A save replaces one stage's
entry and keeps the others; it is written to a temporary file and moved into place (os.replace). Passing
base_token (token() of the note the editor started from, None for "no note yet") refuses a save over any other
content: the token is a SHA-256 of the stored entry, so two saves within the same second still differ (saved_utc
alone has a one-second resolution). The token is computed, never stored: the file keeps the legacy format.
The texts are the student's conclusions: nothing here generates or changes them.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

MAX_CHARS = 20_000
RELATIVE = "outputs/roadmap/student_recommendations.json"     # how answers name the file (never an absolute path)
_UNCHECKED = object()
_LOCK = threading.Lock()


class NoteError(ValueError):
    pass


class NoteConflict(NoteError):
    def __init__(self, current: dict | None):
        super().__init__("the note was saved again since it was opened")
        self.current = current


def path(root: Path) -> Path:
    return Path(root) / "outputs" / "roadmap" / "student_recommendations.json"


def read(root: Path) -> tuple[dict, str | None]:
    """(notes, problem): an unreadable file gives no notes and says why (it is never overwritten silently)."""
    p = path(root)
    if not p.exists():
        return {}, None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {}, f"{RELATIVE} could not be read: {exc.msg} (line {exc.lineno}, column {exc.colno})"
    except ValueError as exc:
        return {}, f"{RELATIVE} could not be read: {type(exc).__name__}"
    except OSError as exc:                       # its message names the absolute path: only the reason is kept
        return {}, f"{RELATIVE} could not be read: {exc.strerror or type(exc).__name__}"
    if not isinstance(data, dict):
        return {}, f"{RELATIVE} is not a mapping of stages"
    return {k: v for k, v in data.items() if isinstance(v, dict)}, None


def token(note: dict | None) -> str | None:
    """The version token of a stored note (None: no note)."""
    if note is None:
        return None
    return hashlib.sha256(json.dumps(note, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def save(root: Path, stage: str, text: str, *, stages, now: str | None = None,
         base_token=_UNCHECKED) -> dict:
    if stage not in tuple(stages):
        raise NoteError(f"unknown roadmap stage {stage!r}")
    if len(text) > MAX_CHARS:
        raise NoteError(f"a recommendation holds at most {MAX_CHARS} characters")
    with _LOCK:
        notes, problem = read(root)
        if problem:
            raise NoteError(problem)
        current = notes.get(stage)
        if base_token is not _UNCHECKED and token(current) != base_token:
            raise NoteConflict(current)
        note = {"text": text, "saved_utc": now or datetime.now(UTC).isoformat(timespec="seconds")}
        notes[stage] = note
        p = path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{uuid.uuid4().hex}.tmp")
        try:
            tmp.write_text(json.dumps(notes, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)
        return note
