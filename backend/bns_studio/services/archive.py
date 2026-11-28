""".bnsproj project archives: one study area's experiments, runs, inputs and records, with every file's SHA-256.

    export_project(root, db, store, area, ...) -> (artifact, record)   built in staging, verified, published
    validate_archive(path) -> Archive                                    every check, nothing written
    import_archive(root, db, store, path, ...) -> report                 validated, planned, then written

Archive layout (ZIP; format "bns-project-archive", schema_version 1):

    EXPORT.json                                   what the archive holds: every file with its SHA-256 and kind, the
                                                  commit and engine versions, the project's study-area definition,
                                                  each run's classification, the scene builds, what was left out
    database.json                                 the database rows that matter (project, study area, snapshots,
                                                  scene builds, experiments, runs, building observations)
    experiments/<id>.json                         the experiment files (the authoritative store)
    runs/<mode>/<run id>/<file>                   whole run folders: manifest, summary, arrays (.npz), tables, figures
    raw/osm/<snapshot>.json|.meta.json|.source.osm    the OpenStreetMap snapshot (immutable input, ODbL)
    raw/heights/3d_globfp/<snapshot>.*            the 3D-GloBFP extract (CC BY 4.0) when a variant uses its footprints
    raw/heights/<area>/<file>.csv                 observation files the area's variants were built from
    scenes/<area>/<variant>/[meshes/]<file>       the scene builds the runs and experiments use (optional)
    cache/pathgain/<kk>/<key>.json|.npz           the path-gain cache entries the runs recorded (optional)
    photos/<sha256>-<name>                        observation photographs

GlobalBuildingAtlas (CC BY-NC 4.0) per-building values never enter an archive: runs and scene variants whose height
provenance names GBA (bns.reporting.report.gba_derived), the raw extract (data/raw/heights/gba) and the evaluation
tables are left out and named in EXPORT.json ("excluded").

Import. Everything is validated before anything is written: the archive's size, entry count, total uncompressed
size and compression ratio (zip bombs), every entry name against the folder whitelist (no absolute path, drive
letter, UNC path, "..", backslash or control character; no symbolic link; no duplicate), the schema, every file's
SHA-256 against EXPORT.json (counting the bytes actually decompressed), the study area (it must be configured here
with the same definition). Then every target is planned: absent -> written, present with the same content ->
skipped, present with another content -> a conflict. Any conflict refuses the whole import (nothing written): runs,
snapshots, scenes and cache entries are immutable records, and an experiment or observation with the same id but
another content is the user's to reconcile (duplicate or rename it here first). Files are written next to their
target and linked into place without replacing anything (os.link); a run folder is assembled in a hidden folder
and renamed into place. The legacy importer then mirrors the files into the database (run_import, idempotent,
under the cross-process import lock); observations and photographs are added; every imported record gets an audit
row "imported from archive <name> (<sha256>)". Importing the same archive again changes nothing.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from bns.app import experiments as xp
from bns.app import results
from bns.reporting.report import _gba_sources, gba_derived
from bns_studio.artifacts import ArtifactStore
from bns_studio.database import Database
from bns_studio.database import models as m
from bns_studio.database.events import publish

FORMAT, SCHEMA_VERSION, SUFFIX = "bns-project-archive", 1, ".bnsproj"
MAX_ARCHIVE_BYTES = 4 * 1024 ** 3
MAX_ENTRIES = 20_000
MAX_TOTAL_BYTES = 8 * 1024 ** 3                    # uncompressed
MAX_ENTRY_BYTES = 2 * 1024 ** 3
MAX_RATIO = 200                                    # uncompressed / compressed, per entry (zip bombs)
MAX_JSON_BYTES = 64 * 1024 ** 2                    # EXPORT.json, database.json
GBA_NOTE = ("GlobalBuildingAtlas per-building values (CC BY-NC 4.0) are never included: runs and scene variants "
            "whose height provenance names GBA, the raw extract (data/raw/heights/gba) and the evaluation tables are "
            "left out (scripts/make_distribution.py, configs/distribution.yaml).")
_ID = r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,255}"
_FILE = r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,200}"
_AREA = r"[a-z0-9][a-z0-9_]{0,63}"
WHITELIST = [re.compile(p) for p in (
    r"EXPORT\.json", r"database\.json",
    r"experiments/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.json",
    rf"runs/(research|development)/{_ID}/{_FILE}",
    rf"raw/osm/{_FILE}\.(json|meta\.json|source\.osm)",
    rf"raw/heights/3d_globfp/{_FILE}\.(geojson|manifest\.json)",
    rf"raw/heights/{_AREA}/{_FILE}\.csv",
    rf"scenes/{_AREA}/{_ID}/(meshes/)?{_FILE}",
    r"cache/pathgain/[0-9a-f]{2}/[0-9a-f]{64}\.(json|npz)",
    r"photos/[0-9a-f]{64}-[A-Za-z0-9][A-Za-z0-9_.-]{0,120}")]
GBA_PATH = re.compile(r"(^|/)(gba|gba_[^/]*|[^/]*\+gba[^/]*)(/|$)|gba_buildings|gba_evaluation", re.IGNORECASE)
OBSERVATION_FIELDS = ("building_key", "height_m", "levels", "method_class", "method", "uncertainty_m", "source",
                      "note", "observed_at", "observer", "priority", "status")


class ArchiveError(ValueError):
    """`code`: too_large, not_zip, too_many_entries, zip_bomb, unsafe_name, symlink, not_allowed, duplicate,
    gba_content, missing_export, schema, checksum, unlisted, missing_file, area_not_configured, area_differs,
    conflicts, busy."""

    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code, self.details = code, details or {}


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def _commit(root: Path) -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True,
                             timeout=10, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""
    return out or "unknown"


def engine_versions() -> dict:
    from importlib import metadata

    import bns_studio

    out = {"python": platform.python_version(), "bns_studio": bns_studio.__version__}
    for name in ("sionna-rt", "mitsuba", "drjit", "numpy", "pyproj", "shapely"):
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    return out


# ---------------------------------------------------------------- export
@dataclass
class _Entry:
    path: str                       # archive path
    source: Path | None = None      # file on disk
    data: bytes | None = None       # or bytes in memory
    kind: str = ""


def _area_config(root: Path, area: str) -> dict:
    from bns_studio.services.areas import area_entry

    return area_entry(root, area)


def scene_has_gba(folder: Path) -> bool:
    for name in ("quality_report.json", "buildings.geojson"):
        path = folder / name
        if path.is_file():
            st = path.stat()
            if _gba_sources(str(path), st.st_mtime_ns, st.st_size):
                return True
    return "gba" in folder.name.lower()


def _rows(s, model, *where) -> list:
    return list(s.scalars(select(model).where(*where)))


def _row_dict(row, names) -> dict:
    return {n: getattr(row, n) for n in names}


def plan_export(root: Path, db: Database, store: ArtifactStore, area: str, *, run_ids: list[str] | None = None,
                experiment_ids: list[str] | None = None, include_cache: bool = True,
                include_scenes: bool = True) -> tuple[list[_Entry], dict]:
    """The files and the EXPORT.json record (without its file list) of one area's archive."""
    root = Path(root)
    config = _area_config(root, area)
    excluded: list[dict] = []
    entries: list[_Entry] = []
    # runs
    chosen = []
    for run in results.list_runs(root):
        if (run.manifest.get("area") or {}).get("name") != area:
            continue
        if run_ids is not None and run.path.name not in run_ids:
            continue
        if gba_derived(run.manifest, root):
            excluded.append({"item": f"run {run.path.name}", "reason": GBA_NOTE})
            continue
        chosen.append(run)
    for run in chosen:
        for p in sorted(run.path.iterdir()):
            if p.is_file() and not p.is_symlink():
                entries.append(_Entry(f"runs/{run.path.parent.name}/{run.path.name}/{p.name}", p, kind="run"))
    # experiments
    exps = []
    for e in xp.list_all(root):
        if e.area == area and (experiment_ids is None or e.experiment_id in experiment_ids):
            exps.append(e)
            entries.append(_Entry(f"experiments/{e.experiment_id}.json",
                                  xp.folder(root) / f"{e.experiment_id}.json", kind="experiment"))
    # immutable inputs: the snapshot, the 3D-GloBFP extract, observation files
    snapshot = str(config.get("snapshot") or area)
    osm = root / "data" / "raw" / "osm"
    snapshots = []
    for suffix in (".json", ".meta.json", ".source.osm"):
        p = osm / f"{snapshot}{suffix}"
        if p.is_file():
            entries.append(_Entry(f"raw/osm/{p.name}", p, kind="snapshot"))
            if suffix == ".json":
                snapshots.append({"name": snapshot, "path": f"data/raw/osm/{p.name}", "sha256": sha256_file(p)})
    variants = sorted(({(r.manifest.get("area") or {}).get("variant") for r in chosen} | {e.variant for e in exps})
                      - {None})
    if any("3d_globfp" in v for v in variants):
        for p in sorted((root / "data" / "raw" / "heights" / "3d_globfp").glob(f"{snapshot}.*")):
            entries.append(_Entry(f"raw/heights/3d_globfp/{p.name}", p, kind="height_dataset"))
    for p in sorted((root / "data" / "raw" / "heights" / area).glob("*.csv")):
        entries.append(_Entry(f"raw/heights/{area}/{p.name}", p, kind="observations_file"))
    excluded.append({"item": "data/raw/heights/gba, outputs/datasets/*/gba_*", "reason": GBA_NOTE})
    # scene builds: identity always, files optionally
    from bns.simulation.cache import scene_fingerprint

    scenes = []
    for v in variants:
        folder = root / "data" / "scenes" / area / v
        if not (folder / "scene.xml").is_file():
            scenes.append({"variant": v, "present": False})
            continue
        if scene_has_gba(folder):
            excluded.append({"item": f"scene {area}/{v}", "reason": GBA_NOTE})
            continue
        quality = folder / "quality_report.json"
        scenes.append({"variant": v, "present": True, "scene_fingerprint": scene_fingerprint(folder),
                       "quality_report_sha256": sha256_file(quality) if quality.is_file() else None,
                       "buildings_sha256": sha256_file(folder / "buildings.geojson")
                       if (folder / "buildings.geojson").is_file() else None, "included": include_scenes})
        if include_scenes:
            for p in sorted(folder.rglob("*")):
                if p.is_file() and not p.is_symlink():
                    entries.append(_Entry(f"scenes/{area}/{v}/{p.relative_to(folder).as_posix()}", p, kind="scene"))
    # path-gain cache entries the runs recorded
    keys = sorted({str(j.get("key")) for r in chosen for j in r.manifest.get("jobs") or []
                   if isinstance(j, dict) and re.fullmatch(r"[0-9a-f]{64}", str(j.get("key")))})
    cache = {"included": include_cache, "recorded_keys": len(keys), "entries": 0, "missing": 0}
    if include_cache:
        for k in keys:
            pair = [root / "data" / "cache" / "pathgain" / k[:2] / f"{k}{s}" for s in (".json", ".npz")]
            if all(p.is_file() for p in pair):
                cache["entries"] += 1
                entries += [_Entry(f"cache/pathgain/{k[:2]}/{p.name}", p, kind="pathgain") for p in pair]
            else:
                cache["missing"] += 1
    # database rows and photographs
    rows = {"project": None, "study_area": None, "osm_snapshots": [], "scene_builds": [], "experiments": [],
            "runs": [], "building_observations": []}
    with db.session() as s:
        sa = s.scalar(select(m.StudyArea).join(m.Project, m.StudyArea.project_id == m.Project.id)
                      .where(m.StudyArea.name == area, m.Project.legacy_area == area))
        if sa is not None:
            project = s.get(m.Project, sa.project_id)
            rows["project"] = _row_dict(project, ("name", "description", "legacy_area"))
            rows["study_area"] = _row_dict(sa, ("name", "role", "approved", "snapshot", "primary_variant",
                                                "margin_m", "center_lat", "center_lon", "config_sha256"))
            rows["scene_builds"] = [_row_dict(b, ("variant", "scene_fingerprint", "building_count",
                                                  "buildings_sha256"))
                                    for b in _rows(s, m.SceneBuild, m.SceneBuild.study_area_id == sa.id)
                                    if b.variant in variants]
            for o in _rows(s, m.BuildingObservation, m.BuildingObservation.study_area_id == sa.id):
                d = _row_dict(o, OBSERVATION_FIELDS)
                d["photo"] = None
                if o.photo_artifact_id:
                    a = store.lookup(o.photo_artifact_id)
                    if a is not None and store.path_of(a).is_file():
                        name = f"photos/{a.sha256}-{a.filename}"
                        d["photo"] = {"path": name, "sha256": a.sha256, "filename": a.filename,
                                      "media_type": a.media_type}
                        entries.append(_Entry(name, store.path_of(a), kind="photo"))
                rows["building_observations"].append(d)
        rows["osm_snapshots"] = [_row_dict(o, ("name", "source", "fetched_at", "bbox", "sha256", "license_note"))
                                 for o in _rows(s, m.OsmSnapshot, m.OsmSnapshot.name == snapshot)]
        rows["experiments"] = [_row_dict(e, ("legacy_id", "name", "area", "variant", "deleted", "source_sha256"))
                               for e in _rows(s, m.Experiment, m.Experiment.legacy_id.in_([e.experiment_id
                                                                                         for e in exps]))]
        rows["runs"] = [_row_dict(r, ("run_key", "kind", "source", "mode_folder", "area", "variant", "profile",
                                      "backend", "created_utc", "classification", "classification_result",
                                      "scene_fingerprint", "engine_versions", "manifest_sha256", "summary_sha256",
                                      "arrays_sha256", "status", "legacy_experiment_id"))
                        for r in _rows(s, m.Run, m.Run.run_key.in_([r.path.name for r in chosen]))]
    entries.append(_Entry("database.json", data=json.dumps(rows, indent=1, ensure_ascii=False, sort_keys=True,
                                                          default=str).encode("utf-8"), kind="database"))
    record = {
        "format": FORMAT, "schema_version": SCHEMA_VERSION, "created_utc": _now(), "commit": _commit(root),
        "engine_versions": engine_versions(),
        "project": {"area": area, "config": config,
                    "config_sha256": sha256_bytes(json.dumps(config, sort_keys=True, default=str).encode())},
        "runs": [{"run_id": r.path.name, "mode": r.path.parent.name, "kind": r.kind,
                  "created_utc": r.manifest.get("created_utc"),
                  "variant": (r.manifest.get("area") or {}).get("variant"),
                  "classification": r.classification.as_dict(), "label": r.classification.label,
                  "engine_versions": r.manifest.get("versions"), "invalid_reason": r.invalid} for r in chosen],
        "experiments": [{"experiment_id": e.experiment_id, "name": e.name, "variant": e.variant} for e in exps],
        "snapshots": snapshots, "scene_builds": scenes, "cache": cache,
        "observations": len(rows["building_observations"]), "excluded": excluded, "gba": GBA_NOTE,
        "licences": ["OpenStreetMap data (c) OpenStreetMap contributors, ODbL 1.0",
                     "3D-GloBFP (Che et al. 2024), CC BY 4.0"],
        "note": "Every result is a simulation, not a measurement; each run carries its classification."}
    return entries, record


def export_project(root: Path, db: Database, store: ArtifactStore, area: str, **options) -> tuple[Any, dict]:
    """Build the archive in the artifact store's staging folder, verify every entry, publish it (kind "project")."""
    entries, record = plan_export(root, db, store, area, **options)
    files = []
    staged = store.stage("project", f"{area}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}{SUFFIX}")
    try:
        with zipfile.ZipFile(staged, "x") as z:
            for e in entries:
                raw = e.data if e.data is not None else e.source.read_bytes()
                files.append({"path": e.path, "bytes": len(raw), "sha256": sha256_bytes(raw), "kind": e.kind})
                packed = e.path.endswith((".npz", ".png", ".zip"))
                z.writestr(zipfile.ZipInfo(e.path, date_time=(1980, 1, 1, 0, 0, 0)), raw,
                           compress_type=zipfile.ZIP_STORED if packed else zipfile.ZIP_DEFLATED)
            record["files"] = files
            record["total_bytes"] = sum(f["bytes"] for f in files)
            z.writestr(zipfile.ZipInfo("EXPORT.json", date_time=(1980, 1, 1, 0, 0, 0)),
                       json.dumps(record, indent=1, ensure_ascii=False, default=str).encode("utf-8"),
                       compress_type=zipfile.ZIP_DEFLATED)
        validate_archive(staged)                       # the archive this server would accept, checked as published
        artifact = store.publish(staged, media_type="application/zip",
                                 meta={"export": "project", "area": area, "runs": len(record["runs"]),
                                       "experiments": len(record["experiments"]), "files": len(files)})
    except BaseException:
        store.discard(staged)
        raise
    return artifact, record


# ---------------------------------------------------------------- validation
@dataclass
class Archive:
    path: Path
    record: dict
    database: dict
    names: list[str]
    sha256: str
    bytes: int


def safe_name(name: str) -> str | None:
    """Why an entry name is unsafe, or None."""
    if not name or len(name) > 400:
        return "empty or too long"
    if "\\" in name:
        return "backslash"
    if name.startswith("/") or name.startswith("//") or re.match(r"^[A-Za-z]:", name):
        return "absolute path or drive"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        return "control character"
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return "empty, '.' or '..' component"
    return None


def validate_archive(path: Path) -> Archive:
    path = Path(path)
    size = path.stat().st_size
    if size > MAX_ARCHIVE_BYTES:
        raise ArchiveError("too_large", f"An archive is limited to {MAX_ARCHIVE_BYTES // 1024 ** 3} GiB")
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ArchiveError("not_zip", f"Not a ZIP archive: {exc}") from None
    with z:
        infos = z.infolist()
        if len(infos) > MAX_ENTRIES:
            raise ArchiveError("too_many_entries", f"At most {MAX_ENTRIES} entries")
        total, seen = 0, set()
        for info in infos:
            name = info.filename
            problem = safe_name(name)
            if problem:
                raise ArchiveError("unsafe_name", f"Unsafe entry name ({problem})", {"name": name[:200]})
            mode = (info.external_attr >> 16) & 0o170000
            if mode == stat.S_IFLNK:
                raise ArchiveError("symlink", "Symbolic links are refused", {"name": name})
            if info.is_dir():
                continue
            if name in seen:
                raise ArchiveError("duplicate", "An entry appears twice", {"name": name})
            seen.add(name)
            if GBA_PATH.search(name):
                raise ArchiveError("gba_content", "GlobalBuildingAtlas files are never imported (CC BY-NC 4.0)",
                                   {"name": name})
            if not any(p.fullmatch(name) for p in WHITELIST):
                raise ArchiveError("not_allowed", "An entry is outside the archive's folders", {"name": name})
            if info.file_size > MAX_ENTRY_BYTES:
                raise ArchiveError("zip_bomb", "An entry is too large", {"name": name})
            if info.compress_size and info.file_size / info.compress_size > MAX_RATIO and info.file_size > 1 << 20:
                raise ArchiveError("zip_bomb", f"An entry is compressed more than {MAX_RATIO}:1", {"name": name})
            total += info.file_size
            if total > MAX_TOTAL_BYTES:
                raise ArchiveError("zip_bomb", "The archive unpacks to more than the limit")
        if "EXPORT.json" not in seen:
            raise ArchiveError("missing_export", "No EXPORT.json")

        def read_json(name: str) -> Any:
            info = z.getinfo(name)
            if info.file_size > MAX_JSON_BYTES:
                raise ArchiveError("zip_bomb", f"{name} is too large")
            data = _read_limited(z, info)
            try:
                return json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                raise ArchiveError("schema", f"{name} is not JSON: {exc}") from None

        record = read_json("EXPORT.json")
        if not isinstance(record, dict) or record.get("format") != FORMAT:
            raise ArchiveError("schema", "Not a project archive (format)")
        if record.get("schema_version") != SCHEMA_VERSION:
            raise ArchiveError("schema", f"Archive schema {record.get('schema_version')!r}; this studio reads "
                               f"{SCHEMA_VERSION}")
        listed = {f.get("path"): f for f in record.get("files") or [] if isinstance(f, dict)}
        present = seen - {"EXPORT.json"}
        if set(listed) - present:
            raise ArchiveError("missing_file", "Files listed in EXPORT.json are missing",
                               {"names": sorted(set(listed) - present)[:20]})
        if present - set(listed):
            raise ArchiveError("unlisted", "Files not listed in EXPORT.json",
                               {"names": sorted(present - set(listed))[:20]})
        for name in sorted(present):
            info = z.getinfo(name)
            h, n = hashlib.sha256(), 0
            with z.open(info) as f:
                while block := f.read(1 << 20):
                    n += len(block)
                    if n > info.file_size or n > MAX_ENTRY_BYTES:     # a lying header: stop reading
                        raise ArchiveError("zip_bomb", "An entry unpacks to more than it declares", {"name": name})
                    h.update(block)
            if h.hexdigest() != listed[name].get("sha256") or n != listed[name].get("bytes"):
                raise ArchiveError("checksum", "A file's SHA-256 differs from EXPORT.json", {"name": name})
        database = read_json("database.json") if "database.json" in present else {}
        area = (record.get("project") or {}).get("area")
        if not isinstance(area, str) or not re.fullmatch(_AREA, area):
            raise ArchiveError("schema", "The archive names no valid study area")
        for name in present:                          # every area-scoped folder must be the archive's own area
            parts = name.split("/")
            if parts[0] == "scenes" and parts[1] != area or parts[:2] == ["raw", "heights"] and parts[2] not in (
                    area, "3d_globfp"):
                raise ArchiveError("not_allowed", "A file belongs to another study area", {"name": name})
        return Archive(path=path, record=record, database=database or {}, names=sorted(present),
                       sha256=sha256_file(path), bytes=size)


def _read_limited(z: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    out, n = io.BytesIO(), 0
    with z.open(info) as f:
        while block := f.read(1 << 20):
            n += len(block)
            if n > info.file_size or n > MAX_JSON_BYTES:
                raise ArchiveError("zip_bomb", "An entry unpacks to more than it declares", {"name": info.filename})
            out.write(block)
    return out.getvalue()


# ---------------------------------------------------------------- import
@dataclass
class Plan:
    write: list[tuple[str, Path]] = field(default_factory=list)          # (archive name, target)
    run_folders: dict[str, list[str]] = field(default_factory=dict)      # target folder -> archive names
    skip: list[str] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    observations: list[dict] = field(default_factory=list)               # to insert
    observations_skipped: int = 0


def _target(root: Path, name: str) -> Path:
    parts = name.split("/")
    if parts[0] == "experiments":
        return xp.folder(root) / parts[1]
    if parts[0] == "runs":
        return root / "outputs" / "runs" / parts[1] / parts[2] / parts[3]
    if parts[0] == "raw":
        return root / "data" / "raw" / Path(*parts[1:])
    if parts[0] == "scenes":
        return root / "data" / "scenes" / Path(*parts[1:])
    if parts[0] == "cache":
        return root / "data" / "cache" / Path(*parts[1:])
    raise ArchiveError("not_allowed", "No target for an entry", {"name": name})


def _definition(config: dict) -> dict:
    keys = ("center", "receiver_area_m", "margin_m", "snapshot")
    return {k: config.get(k) for k in keys}


def plan_import(root: Path, db: Database, archive: Archive) -> Plan:
    root = Path(root)
    area = archive.record["project"]["area"]
    from bns_studio.services.areas import area_entry

    try:
        here = area_entry(root, area)
    except Exception:                               # noqa: BLE001 - ApiError 404: not configured
        here = None
    if not here:
        raise ArchiveError("area_not_configured", f"The study area {area!r} is not configured here: create it with "
                           "the same definition first", {"area": area})
    theirs = archive.record["project"].get("config") or {}
    if json.dumps(_definition(here), sort_keys=True, default=str) != json.dumps(_definition(theirs), sort_keys=True,
                                                                                 default=str):
        raise ArchiveError("area_differs", f"The study area {area!r} is defined differently here",
                           {"here": _definition(here), "archive": _definition(theirs)})
    plan = Plan()
    listed = {f["path"]: f for f in archive.record["files"]}
    runs: dict[str, list[str]] = {}
    for name in archive.names:
        if name in ("EXPORT.json", "database.json") or name.startswith("photos/"):
            continue
        parts = name.split("/")
        if parts[0] == "runs":
            runs.setdefault("/".join(parts[:3]), []).append(name)
            continue
        target = _target(root, name)
        if not target.exists():
            plan.write.append((name, target))
        elif target.is_file() and sha256_file(target) == listed[name]["sha256"]:
            plan.skip.append(name)
        else:
            plan.conflicts.append({"item": name, "target": target.relative_to(root).as_posix()
                                   if target.is_relative_to(root) else target.name,
                                   "reason": "exists with another content"})
    for prefix, names in runs.items():
        folder = root / "outputs" / "runs" / prefix.split("/")[1] / prefix.split("/")[2]
        if not folder.exists():
            plan.run_folders[str(folder)] = names
            continue
        here_files = {p.name for p in folder.iterdir() if p.is_file()}
        theirs_files = {n.split("/")[-1] for n in names}
        same = here_files == theirs_files and all(sha256_file(folder / n.split("/")[-1]) == listed[n]["sha256"]
                                                  for n in names)
        if same:
            plan.skip += names
        else:
            plan.conflicts.append({"item": prefix, "target": folder.relative_to(root).as_posix(),
                                   "reason": "a run folder of this id exists with other files (runs are immutable)"})
    # observations: one per building and area
    with db.session() as s:
        from bns_studio.services.areas import area_row_id

        sa_id = area_row_id(s, area)
        mine = {o.building_key: o for o in (_rows(s, m.BuildingObservation, m.BuildingObservation.study_area_id
                                                  == sa_id) if sa_id else [])}
        for o in archive.database.get("building_observations") or []:
            here_o = mine.get(o.get("building_key"))
            if here_o is None:
                plan.observations.append(o)
                continue
            ours = _row_dict(here_o, OBSERVATION_FIELDS)
            if all(ours[k] == o.get(k) for k in OBSERVATION_FIELDS if k != "status"):
                plan.observations_skipped += 1
            else:
                plan.conflicts.append({"item": f"observation {o.get('building_key')}", "target": "database",
                                       "reason": "this building has another observation here"})
    return plan


def _link_new(data: bytes, target: Path) -> None:
    """Write `data` to `target`, which must not exist: through a temporary file and a hard link (never replaces)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.importing")
    tmp.write_bytes(data)
    try:
        os.link(tmp, target)                      # FileExistsError if something appeared meanwhile
    except FileExistsError:
        raise ArchiveError("conflicts", "A target appeared during the import", {"target": target.name}) from None
    except OSError:                               # no hard links on this volume: exclusive create
        with open(target, "xb") as f:
            f.write(data)
    finally:
        tmp.unlink(missing_ok=True)


def import_archive(root: Path, db: Database, store: ArtifactStore, path: Path, *, data_dir: Path,
                   wait: float = 120.0, display_name: str | None = None) -> dict:
    """Validate, plan, write the new files, mirror them into the database through the legacy importer, add the
    observations and photographs, record the provenance. Raises ArchiveError (nothing written) on any problem found
    before writing."""
    from bns_studio.migration import lock
    from bns_studio.migration.importer import run_import
    from bns_studio.services.areas import area_row_id

    root = Path(root)
    archive = validate_archive(path)
    plan = plan_import(root, db, archive)
    if plan.conflicts:
        raise ArchiveError("conflicts", f"{len(plan.conflicts)} item(s) exist here with another content; nothing "
                           "was written", {"conflicts": plan.conflicts})
    written = []
    with zipfile.ZipFile(archive.path) as z:
        for name, target in plan.write:
            _link_new(z.read(name), target)
            written.append(name)
        for folder_s, names in plan.run_folders.items():
            folder = Path(folder_s)
            staging = folder.with_name(f".{folder.name}.{uuid.uuid4().hex}.importing")
            staging.mkdir(parents=True)
            for n in names:
                (staging / n.split("/")[-1]).write_bytes(z.read(n))
            try:
                os.rename(staging, folder)        # refuses an existing folder: never merged into one
            except OSError as exc:
                shutil.rmtree(staging, ignore_errors=True)
                raise ArchiveError("conflicts", "A run folder appeared during the import",
                                   {"target": folder.name}) from exc
            written += names
        photos = {o["photo"]["sha256"]: o["photo"] for o in plan.observations if o.get("photo")}
        published = {}
        for sha, p in photos.items():
            staged = store.stage("photo", p["filename"])
            staged.write_bytes(z.read(p["path"]))
            published[sha] = store.publish(staged, sha, media_type=p.get("media_type"))
    try:
        with lock.import_lock(db.path, wait=wait):
            report = run_import(root, db, Path(data_dir) / "migrations", backup_dir=Path(data_dir) / "backups")
    except lock.ImportBusy as exc:
        raise ArchiveError("busy", f"{exc}: the files are in place and the next import adds them") from exc
    area = archive.record["project"]["area"]
    provenance = {"archive": display_name or archive.path.name, "archive_sha256": archive.sha256,
                  "export_created_utc": archive.record.get("created_utc"),
                  "source_commit": archive.record.get("commit")}
    added_obs = []
    with db.session() as s:
        sa_id = area_row_id(s, area)
        for a in published.values():
            if s.get(m.Artifact, a.id) is None:
                s.add(m.Artifact(id=a.id, kind=a.kind, path=a.relative_path, filename=a.filename,
                                 media_type=a.media_type, bytes=a.bytes, sha256=a.sha256))
        s.flush()
        if sa_id is not None:
            for o in plan.observations:
                row = m.BuildingObservation(study_area_id=sa_id, **{k: o.get(k) for k in OBSERVATION_FIELDS},
                                            photo_artifact_id=published[o["photo"]["sha256"]].id if o.get("photo")
                                            else None)
                s.add(row)
                s.flush()
                added_obs.append(row.id)
                publish(s, "dataset", "dataset.observation.imported", row.id, revision=row.revision,
                        payload={"area": area, "building_id": row.building_key}, journal="building_observation",
                        audit={**provenance, "imported": "observation"}, action="import")
        run_keys = [r["run_id"] for r in archive.record.get("runs") or []]
        for r in _rows(s, m.Run, m.Run.run_key.in_(run_keys)):
            if any(n.startswith(f"runs/{r.mode_folder}/{r.run_key}/") for n in written):
                publish(s, "run", "run.imported_from_archive", r.id, payload={"run_key": r.run_key, **provenance},
                        audit={**provenance, "imported": "run"}, action="import")
        exp_ids = [e["experiment_id"] for e in archive.record.get("experiments") or []]
        for e in _rows(s, m.Experiment, m.Experiment.legacy_id.in_(exp_ids)):
            if f"experiments/{e.legacy_id}.json" in written:
                publish(s, "experiment", "experiment.imported_from_archive", e.id,
                        payload={"legacy_id": e.legacy_id, **provenance}, audit={**provenance,
                                                                                 "imported": "experiment"},
                        action="import")
        publish(s, "data", "data.archive.imported", archive.sha256,
                payload={**provenance, "written": len(written), "skipped": len(plan.skip),
                         "observations": len(added_obs)})
    out = {"archive": provenance["archive"], "sha256": archive.sha256, "area": area, "written": written,
           "skipped": plan.skip, "observations_added": len(added_obs),
           "observations_skipped": plan.observations_skipped, "photos": len(published),
           "migration": {"id": report.migration_id, "state": report.state},
           "scene_builds": archive.record.get("scene_builds"), "excluded": archive.record.get("excluded"),
           "provenance": provenance}
    folder = Path(data_dir) / "archives" / "imports"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{archive.sha256[:12]}-{uuid.uuid4().hex[:6]}.json") \
        .write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


def stage_upload(data_dir: Path) -> Path:
    """A fresh path for an uploaded archive (outside every data folder; removed after the import)."""
    folder = Path(data_dir) / "archives" / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{uuid.uuid4().hex}{SUFFIX}"

