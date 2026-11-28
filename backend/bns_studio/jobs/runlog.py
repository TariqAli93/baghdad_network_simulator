"""Reading a run's log.txt incrementally (the line protocol of bns.app.workspace_runs).

Every line becomes one job event, numbered by its position in the file, so a supervisor that restarts continues
after the last recorded line (no duplicates, nothing skipped). While the run process writes, a last line without
its newline is left for the next read.
"""

from __future__ import annotations

import json
from pathlib import Path

JSON_HEADS = {"POWER", "WORKLOAD", "PLAN", "CURRENT", "ATTEMPT", "DONE"}
TEXT_LIMIT = 4000


def read_lines(path: Path, start: int = 0, *, complete_only: bool = True) -> list[str]:
    try:
        text = Path(path).read_bytes().decode("utf-8", errors="replace")
    except FileNotFoundError:
        return []
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()                          # the file ends with a newline
    elif complete_only and lines:
        lines.pop()                          # the last line is still being written
    return [line.rstrip("\r") for line in lines[start:]]


def classify(line: str) -> tuple[str, dict]:
    """(job event type, data) of one log line: attempt, progress, error or log."""
    head, _, rest = line.partition(" ")
    data: dict | None = None
    if head in JSON_HEADS:
        try:
            parsed = json.loads(rest or "{}")
            data = parsed if isinstance(parsed, dict) else None
        except ValueError:
            data = None
    elif head == "PROGRESS":
        try:
            part = rest.split()
            done, total = part[0].split("/")
            seconds = float(part[1]) if len(part) > 1 and part[1] != "None" else None
            data = {"done": int(done), "total": int(total), "seconds": seconds}
        except (ValueError, IndexError):
            data = None
    elif head == "OUTPUT":
        data = {"folder": rest.strip()}
    kind = {"ATTEMPT": "attempt", "PROGRESS": "progress", "ERROR": "error", "Traceback": "error"}.get(head, "log")
    return kind, {"head": head if head.isupper() or head == "Traceback" else None, "data": data}


def event_payload(number: int, line: str) -> tuple[str, dict]:
    kind, info = classify(line)
    return kind, {"line": number, "text": line[:TEXT_LIMIT], **info}
