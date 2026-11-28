"""The student's own recommendation per roadmap stage, kept apart from configs/roadmap.yaml (the evidence).

Stored in outputs/roadmap/student_recommendations.json as the legacy Roadmap page writes it (app/views/roadmap.py):
{stage id: {"text": ..., "saved_utc": ISO time}}, two-space indented, non-ASCII kept. A save replaces one stage's
entry and keeps the others; it is written to a temporary file and moved into place (os.replace). Passing
base_saved_utc (the saved_utc the editor started from, None for "no note yet") refuses a save over a newer note.
The texts are the student's conclusions: nothing here generates or changes them.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

MAX_CHARS = 20_000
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
    except (ValueError, OSError) as exc:
        return {}, f"{p.name} could not be read: {exc}"
    if not isinstance(data, dict):
        return {}, f"{p.name} is not a mapping of stages"
    return {k: v for k, v in data.items() if isinstance(v, dict)}, None


def save(root: Path, stage: str, text: str, *, stages, now: str | None = None,
         base_saved_utc=_UNCHECKED) -> dict:
    if stage not in tuple(stages):
        raise NoteError(f"unknown roadmap stage {stage!r}")
    if len(text) > MAX_CHARS:
        raise NoteError(f"a recommendation holds at most {MAX_CHARS} characters")
    with _LOCK:
        notes, problem = read(root)
        if problem:
            raise NoteError(problem)
        current = notes.get(stage)
        if base_saved_utc is not _UNCHECKED and (current or {}).get("saved_utc") != base_saved_utc:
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
