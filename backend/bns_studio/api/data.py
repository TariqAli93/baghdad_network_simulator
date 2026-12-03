"""Data management (Phase 5): project archives (.bnsproj), station import, storage and safe cleanup, integrity and
recovery, the offline basemap of an area.

    GET  /data/storage                       usage by category, cleanup offers, recycle batches, disk
    GET  /data/cleanup/{category}            what a cleanup would move (work_folders | exports | pathgain_unreferenced)
    POST /data/cleanup/{category}            move it to a recycle batch ({count, bytes} as confirmed; 409 if changed)
    GET  /data/recycle                       recycle batches
    POST /data/recycle/{batch}/restore       put a batch back
    POST /data/recycle/{batch}/empty         delete a batch for good ({count, bytes} as confirmed)
    POST /data/integrity                     every artifact's SHA-256 against its record (damaged files are reported)
    GET  /data/backups, POST /data/backups, POST /data/backups/{name}/verify   studio backups (restore: command line)
    POST /data/archives/export               a .bnsproj of one study area, published as an artifact
    POST /data/archives/inspect              validate an uploaded archive and plan its import (nothing written)
    POST /data/archives/import               validate, then import it (409 with the conflicts; nothing written)
    POST /data/station-import/preview        stations of a CSV / GeoJSON / KML file placed by the core (not saved)
    GET  /data/basemap, POST /data/basemap   the offline basemap: prepared only on an explicit, confirmed request

Nothing scientific is computed here; every rule is in bns or the services (archive, storage, station import).
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, Request, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from bns.app import experiments as xp
from bns.app import station_import as si
from bns.app import workspace as ws
from bns_studio import backup as bk
from bns_studio.api.artifacts import ArtifactOut, _out, store
from bns_studio.api.common import AREA_ID, checked, root, study_area, to_wgs84
from bns_studio.errors import ApiError
from bns_studio.services import archive as ar
from bns_studio.services import storage as st

router = APIRouter(prefix="/api/v1/data", tags=["data"])
log = logging.getLogger("bns_studio.data")
Category = Literal["work_folders", "exports", "pathgain_unreferenced"]


def _data_dir(request: Request) -> Path:
    return Path(request.app.state.settings.data_dir)


def _db(request: Request):
    return request.app.state.db


def _storage_error(exc: st.StorageError) -> ApiError:
    status = {"confirmation_mismatch": 409, "taken": 409, "not_recycled": 409, "busy": 409, "in_use": 409,
              "incomplete": 409, "not_found": 404, "unknown_category": 404, "not_cleanable": 422}.get(exc.code, 422)
    return ApiError(status, exc.code, str(exc), exc.details)


# ---------------------------------------------------------------- storage and cleanup
class StorageCategory(BaseModel):
    id: str
    cleanable: bool
    bytes: int
    files: int
    entries: int | None = None


class Offer(BaseModel):
    count: int
    bytes: int
    files: int


class RecycleBatch(BaseModel):
    batch: str
    category: str | None
    created_utc: str | None
    count: int
    bytes: int
    state: str


class StorageUsage(BaseModel):
    measured_utc: str
    categories: list[StorageCategory]
    cleanup: dict[str, Offer] = Field(description="what each cleanup category would move now")
    disk: dict[str, int] | None
    recycle_batches: list[RecycleBatch]
    policy: str = ("Cleanups move regenerable data to a recycle batch (restorable); only emptying a batch deletes. "
                   "Runs, experiments, raw data, backups, scenes, the database and referenced artifacts are never "
                   "offered.")


@router.get("/storage", response_model=StorageUsage)
async def get_storage_usage(request: Request) -> StorageUsage:
    u = await run_in_threadpool(st.usage, root(request), _data_dir(request), _db(request), store(request.app))
    return StorageUsage(**u)


class CleanupItem(BaseModel):
    id: str
    path: str
    bytes: int
    files: int


class CleanupPreview(BaseModel):
    category: str
    count: int
    bytes: int
    files: int
    items: list[CleanupItem] = Field(description="the first 200 candidates")


class Confirm(BaseModel):
    count: int = Field(ge=0)
    bytes: int = Field(ge=0)


def _rel(base: Path, p) -> str:
    p = p[0] if isinstance(p, list) else p
    try:
        return Path(p).relative_to(base).as_posix()
    except ValueError:
        return Path(p).name


@router.get("/cleanup/{category}", response_model=CleanupPreview)
def preview_cleanup(category: Category, request: Request) -> CleanupPreview:
    base = root(request)
    try:
        items = st.candidates(base, _db(request), store(request.app), category)
    except st.StorageError as exc:
        raise _storage_error(exc) from exc
    return CleanupPreview(category=category, **st.summary(items),
                          items=[CleanupItem(id=i["id"], path=_rel(base if category != "exports" else
                                                                    store(request.app).root, i["path"]),
                                             bytes=i["bytes"], files=i["files"]) for i in items[:200]])


class CleanupResult(BaseModel):
    batch: str | None
    count: int
    bytes: int
    files: int


@router.post("/cleanup/{category}", response_model=CleanupResult)
async def run_cleanup(category: Category, body: Confirm, request: Request) -> CleanupResult:
    """Move the category's candidates to a new recycle batch; the count and size must be the ones the user confirmed
    (409 `confirmation_mismatch` with what was found otherwise). Audited."""
    try:
        out = await run_in_threadpool(st.cleanup, root(request), _data_dir(request), _db(request),
                                      store(request.app), category, body.model_dump())
    except st.StorageError as exc:
        raise _storage_error(exc) from exc
    return CleanupResult(**out)


@router.get("/recycle", response_model=list[RecycleBatch])
def list_recycle(request: Request) -> list[RecycleBatch]:
    return [RecycleBatch(**b) for b in st.recycle_batches(_data_dir(request))]


@router.post("/recycle/{batch}/restore", response_model=CleanupResult)
def restore_recycle(batch: str, request: Request) -> CleanupResult:
    try:
        out = st.restore(root(request), _data_dir(request), _db(request), store(request.app), batch)
    except st.StorageError as exc:
        raise _storage_error(exc) from exc
    return CleanupResult(**out, files=0)


@router.post("/recycle/{batch}/empty", response_model=CleanupResult)
def empty_recycle(batch: str, body: Confirm, request: Request) -> CleanupResult:
    """Delete one recycle batch for good (its count and size confirmed). Audited."""
    try:
        out = st.empty(_data_dir(request), _db(request), batch, body.model_dump())
    except st.StorageError as exc:
        raise _storage_error(exc) from exc
    return CleanupResult(**out)


# ---------------------------------------------------------------- integrity
class Integrity(BaseModel):
    checked_at: str
    checked: int
    ok: int
    damaged: list[dict[str, Any]]
    missing: list[str]
    start_up: dict[str, Any] | None = Field(description="the start-up check (reconcile: sizes, no hashing)")
    background: dict[str, Any] | None = Field(None, description="the check that hashes every artifact after start-up "
                                                                "(state, checked, ok, checksum_failed, missing, "
                                                                "seconds)")


@router.post("/integrity", response_model=Integrity)
async def verify_artifacts(request: Request) -> Integrity:
    """Hash every artifact against its recorded SHA-256 (on demand; the server also does it in the background after
    start-up). Damaged or missing files are reported, never deleted."""
    r = await run_in_threadpool(store(request.app).verify)
    start = getattr(request.app.state, "artifacts_reconcile", None)
    background = getattr(request.app.state, "artifacts_verify", None)
    return Integrity(checked_at=r.checked_at, checked=r.checked, ok=len(r.ok), damaged=r.damaged, missing=r.missing,
                     start_up=asdict(start) if start else None, background=dict(background) if background else None)


def _verify_after_start(app) -> None:
    """Every artifact's SHA-256, hashed in a background thread once the server serves (the start-up reconcile reads
    sizes only, so a large store never delays the start); damaged files are named in a warning (checksum_failed)."""
    state: dict[str, Any] = {"state": "running", "started_utc": ar._now()}
    app.state.artifacts_verify = state

    def work():
        t0 = time.perf_counter()
        try:
            r = store(app).verify()
            state.update(state="completed", checked=r.checked, ok=len(r.ok), checksum_failed=[d["id"] for d in
                                                                                             r.damaged],
                         missing=r.missing, finished_utc=ar._now(), seconds=round(time.perf_counter() - t0, 3))
            if r.damaged or r.missing:
                log.warning("artifacts: background check after start-up: %d checked, checksum_failed %d (%s), "
                            "missing %d (%s)", r.checked, len(r.damaged),
                            ", ".join(d["id"] for d in r.damaged[:20]), len(r.missing), ", ".join(r.missing[:20]))
        except Exception as exc:                       # noqa: BLE001 - reported, never stops the server
            state.update(state="failed", error=f"{type(exc).__name__}: {exc}"[:500], finished_utc=ar._now())
            log.exception("artifacts: background check after start-up failed")

    threading.Thread(target=work, name="artifact-verify", daemon=True).start()


def install(app) -> None:
    app.state.on_start.append(_verify_after_start)


# ---------------------------------------------------------------- backups
class BackupItem(BaseModel):
    name: str
    created_utc: str | None
    database_bytes: int | None
    schema_revision: str | None
    experiments: int
    verified: bool
    restore: str | None = Field(description="the restore command (run it with the studio stopped)")


class BackupCheck(BaseModel):
    name: str
    ok: bool
    problems: list[str]


RESTORE_NOTE = ("Restore with the studio stopped: uv run python -m bns_studio.backup restore <name>. It refuses "
                "while a studio server, an import, a job or any other Python process uses the database, and keeps "
                "whatever it replaces in backups/pre-restore-<UTC>/ with its journal RESTORE.json.")


class Backups(BaseModel):
    backups: list[BackupItem]
    restore_procedure: str = RESTORE_NOTE


@router.get("/backups", response_model=Backups)
def list_studio_backups(request: Request) -> Backups:
    return Backups(backups=[BackupItem(**b) for b in bk.list_backups(_data_dir(request) / "backups")])


@router.post("/backups", status_code=201, response_model=BackupItem)
async def create_studio_backup(request: Request) -> BackupItem:
    """Back up the database (online backup, consistent while the server runs) and every experiment file; verified."""
    out = _data_dir(request) / "backups"
    try:
        record = await run_in_threadpool(bk.studio_backup, _db(request).path, xp.folder(root(request)), out)
    except bk.BackupError as exc:
        raise ApiError(500, "backup_failed", str(exc)) from exc
    with _db(request).session() as s:
        from bns_studio.database.events import publish

        publish(s, "data", "data.backup.created", record["name"], payload={"name": record["name"]},
                audit={"name": record["name"], "database_sha256": record["database"]["sha256"],
                       "experiments_sha256": record["experiments"]["sha256"]}, action="create")
    return next(BackupItem(**b) for b in bk.list_backups(out) if b["name"] == record["name"])


@router.post("/backups/{name}/verify", response_model=BackupCheck)
def verify_studio_backup(name: str, request: Request) -> BackupCheck:
    if not re.fullmatch(r"backup-\d{8}T\d{6}Z(-\d{1,3})?", name):
        raise ApiError(404, "not_found", f"No backup {name!r}")
    folder = _data_dir(request) / "backups" / name
    if not (folder / "BACKUP.json").is_file():
        raise ApiError(404, "not_found", f"No backup {name!r}")
    return BackupCheck(**bk.verify_backup(folder))


# ---------------------------------------------------------------- project archives
class ExportIn(BaseModel):
    area: str
    project_id: str | None = None
    all_areas: bool = False
    include_sources: bool = True
    include_observations: bool = True
    run_ids: list[str] | None = Field(None, description="runs to include (default: every run of the area)")
    experiment_ids: list[str] | None = None
    include_cache: bool = True
    include_scenes: bool = True


class ArchiveExport(BaseModel):
    artifact: ArtifactOut
    runs: int
    experiments: int
    files: int
    total_bytes: int
    excluded: list[dict[str, Any]]
    gba: str


@router.post("/archives/export", status_code=201, response_model=ArchiveExport)
async def export_archive(body: ExportIn, request: Request) -> ArchiveExport:
    """A .bnsproj of one study area: experiments, run folders with their arrays, the input snapshots, scene builds,
    the path-gain cache entries the runs need, the database rows, photographs; EXPORT.json with every SHA-256."""
    base = root(request)
    checked(body.area, AREA_ID, "study area")
    study_area(base, body.area)
    s = store(request.app)
    artifact, record = await run_in_threadpool(
        lambda: ar.export_project(base, _db(request), s, body.area, run_ids=body.run_ids,
                                  experiment_ids=body.experiment_ids, include_cache=body.include_cache,
                                  include_scenes=body.include_scenes, project_id=body.project_id,
                                  all_areas=body.all_areas, include_sources=body.include_sources,
                                  include_observations=body.include_observations))
    return ArchiveExport(artifact=_out(s, artifact), runs=len(record["runs"]), experiments=len(record["experiments"]),
                         files=len(record["files"]), total_bytes=record["total_bytes"], excluded=record["excluded"],
                         gba=record["gba"])


def _archive_error(exc: ar.ArchiveError) -> ApiError:
    status = {"conflicts": 409, "busy": 409, "too_large": 413, "area_not_configured": 409, "area_differs": 409,
              "no_space": 507, "import_failed": 500}.get(exc.code, 422)
    return ApiError(status, f"archive_{exc.code}", str(exc), exc.details)


async def _upload(request: Request, file: UploadFile) -> Path:
    path = ar.stage_upload(_data_dir(request))
    limit = ar.MAX_ARCHIVE_BYTES
    written = 0
    with open(path, "xb") as out:
        while chunk := await file.read(1 << 20):
            written += len(chunk)
            if written > limit:
                out.close()
                path.unlink(missing_ok=True)
                raise ApiError(413, "archive_too_large", "The archive is larger than the studio accepts")
            out.write(chunk)
    return path


class ArchivePlan(BaseModel):
    schema_version: int = 1
    areas: list[str] = Field(default_factory=list)
    compatibility: list[str] = Field(default_factory=list)
    sha256: str
    bytes: int
    area: str
    created_utc: str | None
    commit: str | None
    runs: list[dict[str, Any]]
    experiments: list[dict[str, Any]]
    write: int
    skip: int
    conflicts: list[dict[str, Any]]
    observations_new: int
    excluded: list[dict[str, Any]]


@router.post("/archives/inspect", response_model=ArchivePlan)
async def inspect_archive(request: Request, file: Annotated[UploadFile, File()]) -> ArchivePlan:
    """Validate an archive (every security and content check, in a staging tree that is removed) and plan its
    import; nothing is written into the project or the database."""
    path = await _upload(request, file)
    try:
        def work():
            with ar.staged_archive(root(request), path, _data_dir(request)) as (a, contents):
                return a, ar.plan_import(root(request), _db(request), a, contents)
        a, plan = await run_in_threadpool(work)
    except ar.ArchiveError as exc:
        raise _archive_error(exc) from exc
    finally:
        path.unlink(missing_ok=True)
    r = a.record
    differences = [name for name, version in (r.get("engine_versions") or {}).items()
                   if ar.engine_versions().get(name) != version]
    return ArchivePlan(schema_version=r["schema_version"], areas=r["project"].get("areas") or [r["project"]["area"]],
                       compatibility=differences, sha256=a.sha256, bytes=a.bytes, area=r["project"]["area"],
                       created_utc=r.get("created_utc"),
                       commit=r.get("commit"), runs=r.get("runs") or [], experiments=r.get("experiments") or [],
                       write=plan.files, skip=len(plan.skip),
                       conflicts=plan.conflicts, observations_new=len(plan.observations),
                       excluded=r.get("excluded") or [])


class ArchiveImport(BaseModel):
    archive: str
    sha256: str
    area: str
    written: int
    skipped: int
    observations_added: int
    observations_skipped: int
    photos: int
    migration: dict[str, Any]
    provenance: dict[str, Any]


_IMPORT = threading.Lock()


@router.post("/archives/import", response_model=ArchiveImport)
async def import_project_archive(request: Request, file: Annotated[UploadFile, File()]) -> ArchiveImport:
    """Validate everything, then import (non-destructive, idempotent; any conflict refuses the whole import)."""
    path = await _upload(request, file)
    shown = (Path(file.filename or "").name or "archive.bnsproj")[:120]
    try:
        if not _IMPORT.acquire(blocking=False):
            raise ApiError(409, "archive_busy", "Another archive is being imported")
        try:
            out = await run_in_threadpool(lambda: ar.import_archive(root(request), _db(request), store(request.app),
                                                                    path, data_dir=_data_dir(request),
                                                                    display_name=shown))
        finally:
            _IMPORT.release()
    except ar.ArchiveError as exc:
        raise _archive_error(exc) from exc
    finally:
        path.unlink(missing_ok=True)
    return ArchiveImport(**{**out, "written": len(out["written"]), "skipped": len(out["skipped"])})


# ---------------------------------------------------------------- station import
class StationImportRow(BaseModel):
    index: int
    name: str
    code: str | None = Field(description="why the row is refused: the core's placement codes (outside, monument, "
                                         "rooftop_only, height_needed) or the reader's (missing_coordinates, "
                                         "not_a_number, out_of_range, not_a_point, bad_properties, bad_height, "
                                         "duplicate)")
    message: str
    values: dict[str, Any]
    station: dict[str, Any] | None
    lon: float | None
    lat: float | None


class StationImportPreview(BaseModel):
    format: str
    experiment_id: str
    rows: list[StationImportRow]
    accepted: int
    refused: int
    template: dict[str, Any]
    note: str = "Nothing is saved: the Studio applies the accepted stations as one undoable edit."


@router.post("/station-import/preview", response_model=StationImportPreview)
async def preview_station_import(request: Request, file: Annotated[UploadFile, File()],
                                 experiment_id: Annotated[str, Form()],
                                 format: Annotated[Literal["csv", "geojson", "kml"], Form()],  # noqa: A002
                                 config: Annotated[str | None, Form()] = None) -> StationImportPreview:
    """The stations of a CSV, GeoJSON or KML file, each placed by bns.app.workspace exactly as a click on the map
    would place it (after the experiment's stations and the rows before it). `config`: the Studio's unsaved
    configuration (JSON), else the saved experiment."""
    from bns.simulation import experiment as ex
    from bns_studio.services import design as dz

    base = root(request)
    raw = await file.read(si.MAX_BYTES + 1)
    try:
        e = xp.load(base, experiment_id)
    except (FileNotFoundError, ValueError) as exc:
        raise ApiError(404, "not_found", f"No experiment {experiment_id!r}") from exc
    if config:
        try:
            data = json.loads(config)
            if data.get("experiment_id") != experiment_id:
                raise ApiError(422, "experiment_id_mismatch", "The configuration names another experiment.")
            e = xp.Experiment.from_dict(data)
        except (ValueError, TypeError, AttributeError) as exc:
            raise ApiError(422, "experiment_invalid", f"Not an experiment configuration: {exc}") from exc
        issues = dz.dataset_issues(base, e.area, e.variant) + dz.structure_issues(e)
        if issues:
            raise dz.DesignError(issues)

    def work():
        ctx = dz.context(base, e)
        stations = xp.stations(e)
        fields = set(ws.StationTemplate.__dataclass_fields__)
        own = {k: v for k, v in (e.template or {}).items() if k in fields}
        template = ws.StationTemplate(**{**asdict(ws.StationTemplate.baseline(ctx)), **own})
        area = study_area(base, e.area)
        t = area.transformer()
        points = si.read_points(raw, format)
        rows = si.place_points(ctx, points, template, stations, lambda lon, lat: t.transform(lon, lat))
        return area, template, rows

    try:
        area, template, rows = await run_in_threadpool(work)
    except si.StationImportError as exc:
        raise ApiError(413 if exc.code == "too_large" else 422, f"station_file_{exc.code}", str(exc)) from exc
    except (ex.ExperimentError, TypeError, ValueError) as exc:
        raise ApiError(422, "experiment_unavailable", dz.relative(base, str(exc))) from exc
    placed = [r.station for r in rows if r.station is not None]
    lonlat = iter(to_wgs84(area, [s.x for s in placed], [s.y for s in placed]))
    out = []
    for r in rows:
        lon = lat = None
        if r.station is not None:
            lon, lat = next(lonlat)
        out.append(StationImportRow(index=r.index, name=r.name, code=r.code, message=r.message,
                                    values={k: v for k, v in r.values.items() if isinstance(v, (int, float, str))},
                                    station=asdict(r.station) if r.station else None, lon=lon, lat=lat))
    return StationImportPreview(format=format, experiment_id=experiment_id, rows=out,
                                accepted=sum(1 for r in rows if r.station),
                                refused=sum(1 for r in rows if not r.station),
                                template=asdict(template))


# ---------------------------------------------------------------- offline basemap of an area (A2)
class BasemapIn(BaseModel):
    area: str
    confirm: bool = Field(description="true: the user confirmed downloading map tiles from the internet")


class BasemapState(BaseModel):
    state: Literal["idle", "running", "completed", "failed"]
    area: str | None = None
    started_utc: str | None = None
    finished_utc: str | None = None
    archive: str | None = None
    record: dict[str, Any] | None = None
    error: str | None = None
    archives: list[dict[str, Any]] = Field(default_factory=list, description="prepared archives in data/tiles")
    note: str = ("Map tiles are downloaded only on this explicit request (range requests to a public PMTiles build, "
                 "OpenStreetMap data, ODbL); the studio never contacts the internet otherwise.")


_BASEMAP = threading.Lock()


def _tiles(request: Request) -> Path:
    return Path(request.app.state.settings.tiles_dir)


@router.get("/basemap", response_model=BasemapState)
def get_basemap(request: Request) -> BasemapState:
    state = dict(getattr(request.app.state, "basemap", None) or {"state": "idle"})
    return BasemapState(**state, archives=st.basemap_archives(_tiles(request)))


@router.post("/basemap", status_code=202, response_model=BasemapState)
def prepare_basemap(body: BasemapIn, request: Request) -> BasemapState:
    """Prepare the offline basemap of a study area (its box plus a context margin) into data/tiles/<area>.pmtiles:
    internet, explicitly confirmed, never automatic, one at a time; an existing archive is never replaced."""
    if not body.confirm:
        raise ApiError(422, "confirmation_needed", "Confirm the download of map tiles from the internet")
    checked(body.area, AREA_ID, "study area")
    study_area(root(request), body.area)
    out = _tiles(request) / f"{body.area}.pmtiles"
    with _BASEMAP:                                     # the check and the start are one step (one at a time)
        current = getattr(request.app.state, "basemap", None) or {}
        if current.get("state") == "running":
            raise ApiError(409, "basemap_running", "A basemap is being prepared", {"area": current.get("area")})
        if out.exists():
            raise ApiError(409, "basemap_exists", f"{out.name} exists; it is never replaced", {"archive": out.name})
        state = {"state": "running", "area": body.area, "started_utc": ar._now(), "archive": out.name}
        request.app.state.basemap = state
    base, db = root(request), _db(request)

    def work():
        try:
            record = st.prepare_area_basemap(base, body.area, out)
            state.update(state="completed", record=record, finished_utc=ar._now())
            with db.session() as s:
                from bns_studio.database.events import publish

                publish(s, "data", "data.basemap.prepared", body.area,
                        payload={"archive": out.name, "sha256": record.get("sha256"), "bytes": record.get("bytes")})
        except Exception as exc:                       # noqa: BLE001 - reported to the user, never raised
            state.update(state="failed", error=str(exc)[:500], finished_utc=ar._now())

    threading.Thread(target=work, name="basemap", daemon=True).start()
    return BasemapState(**state, archives=st.basemap_archives(_tiles(request)))
