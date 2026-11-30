"""The legacy import (bns_studio.migration.importer) behind REST: start one in the background, read its reports.

POST /api/v1/migration/import starts an import in a background thread (one at a time; 409 while one runs) and
answers 202 with its id; GET /api/v1/migration/imports lists the reports (the running one first, with its live
phase and counts) and GET /api/v1/migration/imports/{id} returns one (per-file checksums on request). Before an
import into a database that already holds imports, the database is copied with SQLite's online backup API into
<data>/backups/. Reports are the files <data>/migrations/<id>.json|.md.

A report is written as `running` before the import starts and again when it ends; one import into a database
runs at a time across processes (bns_studio.migration.lock: the command line, another server). At server start,
reports left `running` by a process that was killed are marked `interrupted` and, with the automatic import on,
the import starts again (it is idempotent and continues where the files were not yet recorded); when the database
holds no import yet, the first import starts in the background (never blocking start-up). The automatic import is
on for the studio's own database (outputs/studio of this repository); BNS_STUDIO_AUTO_IMPORT = 1 or 0 forces it on
or off.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from bns_studio.database import Database, uuid7
from bns_studio.database.models import ImportRecord
from bns_studio.errors import ApiError
from bns_studio.migration import lock
from bns_studio.migration.report import Report, list_reports, mark_interrupted, read_report
from bns_studio.settings import Settings

router = APIRouter(prefix="/api/v1/migration", tags=["migration"])
log = logging.getLogger("bns_studio.migration")
AUTO_IMPORT_ENV = "BNS_STUDIO_AUTO_IMPORT"


# ------------------------------------------------------------------ models
class MigrationIssue(BaseModel):
    path: str | None = Field(description="the legacy file, relative to the project root")
    entity: str | None
    message: str


class MissingArtifact(BaseModel):
    path: str
    what: str = Field(description="what is missing (a run folder's manifest, a run's array file, ...)")
    files_present: list[str] = Field(description="files found in the folder (run folders without a manifest)")


class FileChecksum(BaseModel):
    path: str
    sha256: str | None
    kind: str
    status: Literal["imported", "skipped", "conflict", "unsupported", "error"]


class MigrationReport(BaseModel):
    migration_id: str
    state: Literal["running", "completed", "failed", "interrupted"]
    dry_run: bool = Field(description="imported into a temporary copy of the database; nothing was kept")
    phase: str | None = Field(description="while running: the current step")
    started_at: str
    finished_at: str | None
    seconds: float | None
    root: str
    database: str
    backup: str | None = Field(description="the database copy made before the import, when the database held data")
    discovered: dict[str, int]
    imported: dict[str, int] = Field(description="entities imported, by type")
    updated: dict[str, int] = Field(description="entities imported again (a changed experiment the studio had not "
                                                "edited, configuration mirrors that followed their file)")
    skipped: dict[str, int] = Field(description="entities already imported from the same files (same SHA-256)")
    conflicts: list[MigrationIssue] = Field(description="changed files left alone (immutable records, or "
                                                        "experiments edited in the studio since their import)")
    unsupported: list[MigrationIssue] = Field(description="records the database cannot hold: nothing imported")
    errors: list[MigrationIssue]
    missing_artifacts: list[MissingArtifact] = Field(description="run folders without a manifest, missing arrays, "
                                                                 "cache metadata without data, ...")
    warnings: list[str]
    notes: list[str]
    checksum_count: int
    checksums: list[FileChecksum] = Field(description="every file read, with its SHA-256 (empty unless requested)")
    timings: dict[str, float]
    rows: dict[str, int] = Field(description="row counts of the database tables after the import")
    error: str | None
    report_files: list[str] = Field(description="the written report (Markdown and JSON), once finished")


class MigrationListItem(BaseModel):
    migration_id: str
    state: Literal["running", "completed", "failed", "interrupted"]
    dry_run: bool
    phase: str | None
    started_at: str
    finished_at: str | None
    seconds: float | None
    imported: int
    updated: int
    skipped: int
    conflicts: int
    unsupported: int
    errors: int
    missing_artifacts: int
    warnings: int


class MigrationRequest(BaseModel):
    dry_run: bool = Field(False, description="import into a temporary copy of the database and keep only the report")


class MigrationStarted(BaseModel):
    migration_id: str
    state: Literal["running"] = "running"
    report_url: str


# ------------------------------------------------------------------ the background runner
class ImportRunning(RuntimeError):
    def __init__(self, migration_id: str | None):
        super().__init__(migration_id)
        self.migration_id = migration_id


INTERRUPTED = "the process running this import stopped before it finished (found at the next server start)"


class LegacyImports:
    """One import at a time, in a daemon thread; the live report while it runs."""

    def __init__(self, settings: Settings, db: Database):
        self.settings, self.db = settings, db
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None
        self.report: Report | None = None
        self.cancel = threading.Event()

    @property
    def reports_dir(self) -> Path:
        return Path(self.settings.data_dir) / "migrations"

    def running(self) -> Report | None:
        with self.lock:
            return self.report if self.thread is not None and self.thread.is_alive() else None

    def start(self, dry_run: bool = False) -> Report:
        with self.lock:
            if self.thread is not None and self.thread.is_alive() and self.report is not None:
                raise ImportRunning(self.report.migration_id)
            if lock.busy(self.db.path):
                raise ImportRunning(None)            # another process (the command line, another server)
            report = Report(migration_id=uuid7(), root=str(Path(self.settings.root).resolve()),
                            database=str(self.db.path), dry_run=dry_run)
            report.write(self.reports_dir)           # `running` on disk: a killed server leaves a trace
            self.report, self.cancel = report, threading.Event()
            self.thread = threading.Thread(target=self._work, args=(report, dry_run), daemon=True,
                                           name=f"legacy-import-{report.migration_id[:8]}")
            self.thread.start()
        return report

    def _work(self, report: Report, dry_run: bool) -> None:
        from bns_studio.migration.importer import run_import

        try:
            with lock.import_lock(self.db.path):
                run_import(self.settings.root, self.db, self.reports_dir, report=report, dry_run=dry_run,
                           backup_dir=Path(self.settings.data_dir) / "backups", cancel=self.cancel)
        except Exception as exc:                      # the import itself records phase errors; this is the rest
            log.exception("legacy import %s failed", report.migration_id)
            report.state, report.error = "failed", f"{type(exc).__name__}: {exc}"
            try:
                report.write(self.reports_dir)
            except OSError:
                log.exception("legacy import %s: the report could not be written", report.migration_id)

    def stop(self, timeout: float = 15.0) -> None:
        self.cancel.set()
        thread = self.thread
        if thread is not None and thread.is_alive():
            thread.join(timeout)
            if thread.is_alive():
                log.warning("legacy import still running at shutdown; it stops at its next step")

    def has_imports(self) -> bool:
        if list_reports(self.reports_dir):
            return True
        with self.db.session() as s:
            return bool(s.scalar(select(func.count()).select_from(ImportRecord)))


def auto_import_enabled(settings: Settings) -> bool:
    """A first legacy import at start-up only on request (BNS_STUDIO_AUTO_IMPORT=1): a fresh workspace starts empty,
    and the import stays available from Projects and `launcher --migrate`."""
    return os.environ.get(AUTO_IMPORT_ENV, "").strip().lower() in ("1", "true", "yes", "on")


def resume_enabled(settings: Settings) -> bool:
    """An import that a stopped server left unfinished is started again, unless BNS_STUDIO_AUTO_IMPORT=0: it was
    already under way in this workspace (an existing installation), so continuing it imports nothing new."""
    return os.environ.get(AUTO_IMPORT_ENV, "").strip().lower() not in ("0", "false", "no", "off")


def install(app: FastAPI) -> None:
    app.state.legacy_imports = LegacyImports(app.state.settings, app.state.db)

    def first_import(app: FastAPI) -> None:
        runner: LegacyImports = app.state.legacy_imports
        try:
            stale = [] if lock.busy(runner.db.path) else mark_interrupted(runner.reports_dir, INTERRUPTED)
            if stale:
                log.warning("legacy import(s) %s were interrupted by a stopped process", ", ".join(stale))
            settings = app.state.settings
            if not (resume_enabled(settings) if stale else auto_import_enabled(settings) and not runner.has_imports()):
                return
            report = runner.start()
            log.info("legacy import %s started in the background (%s)", report.migration_id,
                     "continuing an interrupted import" if stale else "no import yet")
        except Exception:                             # never block or break start-up
            log.exception("the first legacy import could not be started")

    app.state.on_start.append(first_import)
    app.state.on_stop.append(lambda app: app.state.legacy_imports.stop())


def _runner(request: Request) -> LegacyImports:
    return request.app.state.legacy_imports


def _report(runner: LegacyImports, data: dict, checksums: bool = True) -> MigrationReport:
    d = dict(data)
    if not checksums:
        d["checksums"] = []
    d.setdefault("checksum_count", len(data.get("checksums") or []))
    files = [runner.reports_dir / f"{d['migration_id']}{ext}" for ext in (".md", ".json")]
    d["report_files"] = [str(p) for p in files if p.is_file()]
    root = Path(runner.settings.root)
    for key in ("root", "database", "backup"):
        d[key] = _shown(d.get(key), root)
    d["report_files"] = [_shown(p, root) for p in d["report_files"]]
    return MigrationReport(**d)


def _shown(path: str | None, root: Path) -> str | None:
    """A path as the API shows it: relative to the project root (`.` for the root), else only its name."""
    if not path:
        return path
    try:
        rel = Path(path).resolve().relative_to(root.resolve()).as_posix()
        return rel or "."
    except (ValueError, OSError):
        return Path(path).name


def _item(d: dict) -> MigrationListItem:
    return MigrationListItem(
        migration_id=d["migration_id"], state=d["state"], dry_run=bool(d.get("dry_run")), phase=d.get("phase"),
        started_at=d["started_at"], finished_at=d.get("finished_at"), seconds=d.get("seconds"),
        imported=sum((d.get("imported") or {}).values()), updated=sum((d.get("updated") or {}).values()),
        skipped=sum((d.get("skipped") or {}).values()), conflicts=len(d.get("conflicts") or []),
        unsupported=len(d.get("unsupported") or []), errors=len(d.get("errors") or []),
        missing_artifacts=len(d.get("missing_artifacts") or []), warnings=len(d.get("warnings") or []))


# ------------------------------------------------------------------ routes
@router.post("/import", status_code=202, response_model=MigrationStarted)
def start_import(request: Request, body: MigrationRequest | None = None) -> MigrationStarted:
    """Start a legacy import in the background (idempotent: files imported before are skipped). 409 while one
    runs; follow it with GET /imports/{migration_id}."""
    try:
        report = _runner(request).start(dry_run=bool(body and body.dry_run))
    except ImportRunning as exc:
        message = ("A legacy import is already running" if exc.migration_id else
                   "Another process (the command line or another server) is importing into this database")
        raise ApiError(409, "migration_running", message, {"migration_id": exc.migration_id}) from exc
    return MigrationStarted(migration_id=report.migration_id,
                            report_url=f"/api/v1/migration/imports/{report.migration_id}")


@router.get("/imports", response_model=list[MigrationListItem])
def list_imports(request: Request, limit: int = Query(20, ge=1, le=200)) -> list[MigrationListItem]:
    """Reports, newest first; a running import first, with its live counts."""
    runner = _runner(request)
    live = runner.running()
    out = [_item(live.snapshot(checksums=False))] if live else []
    for d in list_reports(runner.reports_dir):
        if live is None or d.get("migration_id") != live.migration_id:
            try:
                out.append(_item(d))
            except (KeyError, TypeError, ValueError):
                continue
    return out[:limit]


@router.get("/imports/{migration_id}", response_model=MigrationReport)
def get_import(migration_id: str, request: Request,
               checksums: bool = Query(False, description="include every file's checksum (large)")) -> MigrationReport:
    runner = _runner(request)
    live = runner.running()
    if live is not None and live.migration_id == migration_id:
        return _report(runner, live.snapshot(checksums=checksums))
    data = read_report(runner.reports_dir, migration_id)
    if data is None:
        if runner.report is not None and runner.report.migration_id == migration_id:   # finished, being written
            return _report(runner, runner.report.snapshot(checksums=checksums))
        raise ApiError(404, "not_found", f"No legacy import {migration_id!r}")
    return _report(runner, data, checksums)
