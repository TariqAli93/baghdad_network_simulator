"""The record of one legacy import: what was found, imported, skipped, refused or missing, with checksums and timings.

A report is written twice into <data_dir>/migrations/: <migration_id>.json (complete, machine-readable) and
<migration_id>.md (the same facts for a reader; per-file checksums of the path-gain cache are only counted there).
While an import runs, the live object is read through `snapshot()` (the importer's thread updates it under a
lock), so the API can show progress before the files exist.

Counters count entities (one run, one experiment, one cache entry), not files; the per-file outcome is in
`checksums` (and in the database's import_records).
"""

from __future__ import annotations

import json
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MIGRATION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
STATES = ("running", "completed", "failed", "interrupted")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


@dataclass
class Report:
    migration_id: str
    root: str
    database: str
    dry_run: bool = False
    state: str = "running"
    phase: str | None = None
    started_at: str = field(default_factory=now)
    finished_at: str | None = None
    seconds: float | None = None
    backup: str | None = None
    discovered: dict[str, int] = field(default_factory=dict)
    imported: Counter = field(default_factory=Counter)
    updated: Counter = field(default_factory=Counter)
    skipped: Counter = field(default_factory=Counter)
    conflicts: list[dict] = field(default_factory=list)
    unsupported: list[dict] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    missing_artifacts: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    checksums: list[dict] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=dict)
    rows: dict[str, int] = field(default_factory=dict)
    error: str | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    # ------------------------------------------------------------------ updates (importer thread)
    def count(self, outcome: str, entity: str, n: int = 1) -> None:
        with self._lock:
            {"imported": self.imported, "updated": self.updated, "skipped": self.skipped}[outcome][entity] += n

    def issue(self, kind: str, message: str, path: str | None = None, entity: str | None = None) -> None:
        """kind: conflicts | unsupported | errors."""
        with self._lock:
            getattr(self, kind).append({"path": path, "entity": entity, "message": message})

    def missing(self, path: str, what: str, files_present: list[str] | None = None) -> None:
        with self._lock:
            self.missing_artifacts.append({"path": path, "what": what, "files_present": list(files_present or [])})

    def warn(self, text: str) -> None:
        with self._lock:
            self.warnings.append(text)

    def note(self, text: str) -> None:
        with self._lock:
            self.notes.append(text)

    def checksum(self, path: str, sha256: str | None, kind: str, status: str) -> None:
        with self._lock:
            self.checksums.append({"path": path, "sha256": sha256, "kind": kind, "status": status})

    def set_phase(self, phase: str | None) -> None:
        with self._lock:
            self.phase = phase

    def timing(self, phase: str, seconds: float) -> None:
        with self._lock:
            self.timings[phase] = round(seconds, 3)

    # ------------------------------------------------------------------ reading
    def snapshot(self, checksums: bool = True) -> dict[str, Any]:
        with self._lock:
            out = {
                "migration_id": self.migration_id, "state": self.state, "dry_run": self.dry_run, "phase": self.phase,
                "started_at": self.started_at, "finished_at": self.finished_at, "seconds": self.seconds,
                "root": self.root, "database": self.database, "backup": self.backup,
                "discovered": dict(self.discovered), "imported": dict(self.imported), "updated": dict(self.updated),
                "skipped": dict(self.skipped), "conflicts": list(self.conflicts), "unsupported": list(self.unsupported),
                "errors": list(self.errors), "missing_artifacts": list(self.missing_artifacts),
                "warnings": list(self.warnings), "notes": list(self.notes),
                "checksum_count": len(self.checksums), "checksums": list(self.checksums) if checksums else [],
                "timings": dict(self.timings), "rows": dict(self.rows), "error": self.error}
        return out

    # ------------------------------------------------------------------ files
    def write(self, folder: Path) -> tuple[Path, Path]:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        data = self.snapshot()
        js, md = folder / f"{self.migration_id}.json", folder / f"{self.migration_id}.md"
        tmp = js.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        tmp.replace(js)
        md.write_text(markdown(data), encoding="utf-8")
        return js, md


def _table(rows: list[tuple], header: tuple) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |" for r in rows]
    return out


def markdown(d: dict) -> str:
    """The report for a reader (Markdown)."""
    lines = [f"# Legacy import {d['migration_id']}", ""]
    lines += [f"- State: **{d['state']}**" + (" (dry run: database copy, nothing kept)" if d["dry_run"] else ""),
              f"- Started {d['started_at']}, finished {d['finished_at'] or '—'}, {d['seconds'] or 0:.1f} s",
              f"- Project root: `{d['root']}`", f"- Database: `{d['database']}`"]
    if d.get("backup"):
        lines.append(f"- Database backup before the import: `{d['backup']}`")
    if d.get("error"):
        lines.append(f"- Error: {d['error']}")
    lines += ["", "## Discovered", ""] + _table(sorted(d["discovered"].items()), ("item", "count"))
    entities = sorted(set(d["imported"]) | set(d["updated"]) | set(d["skipped"]))
    lines += ["", "## Entities", ""] + _table(
        [(e, d["imported"].get(e, 0), d["updated"].get(e, 0), d["skipped"].get(e, 0)) for e in entities],
        ("entity", "imported", "updated", "skipped (already imported)"))
    if d.get("rows"):
        lines += ["", "## Database rows after the import", ""] + _table(sorted(d["rows"].items()), ("table", "rows"))
    for key, title in (("conflicts", "Conflicts (left alone)"),
                       ("unsupported", "Unsupported records (nothing imported)"), ("errors", "Errors")):
        lines += ["", f"## {title}: {len(d[key])}", ""]
        lines += [f"- `{i.get('path') or '—'}` ({i.get('entity') or '—'}): {i['message']}" for i in d[key]]
    lines += ["", f"## Missing artifacts: {len(d['missing_artifacts'])}", ""]
    lines += [f"- `{m['path']}`: {m['what']}" + (f" (present: {', '.join(m['files_present'])})"
                                                  if m["files_present"] else "") for m in d["missing_artifacts"]]
    lines += ["", f"## Warnings: {len(d['warnings'])}", ""] + [f"- {w}" for w in d["warnings"]]
    if d.get("notes"):
        lines += ["", "## Notes", ""] + [f"- {n}" for n in d["notes"]]
    lines += ["", "## Timings (s)", ""] + _table(list(d["timings"].items()), ("phase", "seconds"))
    cache = [c for c in d["checksums"] if c["kind"] == "pathgain_metadata"]
    other = [c for c in d["checksums"] if c["kind"] != "pathgain_metadata"]
    by_status = Counter(c["status"] for c in cache)
    lines += ["", f"## Checksums ({d['checksum_count']} files)", "",
              f"Path-gain cache metadata: {len(cache)} files ({dict(by_status)}); listed in the JSON report.", ""]
    lines += _table([(f"`{c['path']}`", c["kind"], c["status"], f"`{c['sha256'] or '—'}`") for c in other],
                    ("file", "kind", "status", "SHA-256"))
    return "\n".join(lines) + "\n"


def list_reports(folder: Path) -> list[dict]:
    """Every written report, newest first (UUIDv7 ids sort by time); unreadable files are left out."""
    out = []
    for p in sorted(Path(folder).glob("*.json"), reverse=True) if Path(folder).is_dir() else []:
        if not MIGRATION_ID.fullmatch(p.stem):
            continue
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def read_report(folder: Path, migration_id: str) -> dict | None:
    if not MIGRATION_ID.fullmatch(migration_id):
        return None
    p = Path(folder) / f"{migration_id}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def mark_interrupted(folder: Path, warning: str) -> list[str]:
    """Reports left `running` by a process that ended without finishing (a killed server or command line) become
    `interrupted`, with `warning`; returns their ids. Only while no process holds the import lock (migration.lock)."""
    out = []
    for d in list_reports(folder):
        if d.get("state") != "running":
            continue
        d["state"], d["phase"] = "interrupted", None
        d["warnings"] = [*(d.get("warnings") or []), warning]
        js = Path(folder) / f"{d['migration_id']}.json"
        tmp = js.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        tmp.replace(js)
        try:
            js.with_suffix(".md").write_text(markdown(d), encoding="utf-8")
        except (KeyError, TypeError, ValueError):     # a report from an older writer: the JSON is the record
            pass
        out.append(d["migration_id"])
    return out
