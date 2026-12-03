""".bnsproj project archives: one study area's experiments, runs, inputs and records, with every file's SHA-256.

    export_project(root, db, store, area, ...) -> (artifact, record)   built in staging, verified, published
    validate_archive(path[, extract_to]) -> Archive                      the ZIP, the records, every checksum
    staged_archive(root, path, data_dir) -> (Archive, Contents)          ... and every file's content, in a staging tree
    import_archive(root, db, store, path, ...) -> report                 validated, planned, then moved into place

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

GlobalBuildingAtlas (CC BY-NC 4.0) per-building values never enter an archive: runs, experiments and scene variants
whose height provenance names GBA (bns.reporting.report.gba_derived, scene_has_gba), the raw extract
(data/raw/heights/gba) and the evaluation tables are left out and named in EXPORT.json ("excluded"); an import
refuses any of them.

Import. Nothing is written into the project tree before everything is valid:
  1. the ZIP (validate_archive): size, entry count, compression ratio per entry and for the whole archive, total
     uncompressed size (zip bombs); every entry name (no absolute path, drive letter, UNC path, "..", backslash,
     colon, control character, trailing dot or space, Windows device name such as con.json or nul; no two names that
     differ only in case; no symbolic link; no duplicate; only the folders above); encryption and compression
     methods; the EXPORT.json and database.json schemas; every file's SHA-256 against EXPORT.json, counting the bytes
     actually decompressed while each entry is streamed into a staging tree (outside the project tree);
  2. the contents, read from the staging tree through the core (check_contents): the study area is configured here
     with the same definition; every run folder parses through bns.app.results.load_run, is complete, names its own
     folder and the archive's study area and is not GBA-derived; every experiment parses through
     bns.app.experiments.Experiment.from_dict, names its own file and the archive's area; every scene variant has its
     scene.xml, its recorded fingerprint and no GBA provenance; every path-gain entry is named by a run of the
     archive, lies in its key's folder, records its own key and the SHA-256 of its array, and its job record
     recomputes the key; every photograph passes the studio's own image checks and is stripped of its metadata
     (bns_studio.services.areas); every observation passes the API's model and the service's checks;
  3. the plan: an item (file, run folder, scene variant folder, cache entry) is absent -> written whole, identical ->
     skipped, anything else -> a conflict, and any conflict refuses the whole import;
  4. under the cross-process import lock (busy: refused, nothing written): every item is moved into place without
     replacing anything (hard links, whole folders renamed), the legacy importer mirrors the files into the database
     (run_import) and every placed run and experiment must have its row. Any failure up to here rolls back every
     file and folder placed, the folders made for them, the rows the importer made from them and the photographs
     published, except a run the importer already recorded: runs are never deleted (migration 0005), so it keeps its
     folder and importing the archive again completes the import. Then the observations, photographs and provenance
     ("imported from archive <name> (<sha256>)", once per record and archive) are written in one transaction; if it
     fails, none of them is recorded and importing the archive again records them (an unfinished attempt is
     remembered in <data>/archives/pending/<sha256>.json).
Importing a completed archive again changes nothing (no file, row or event).
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import uuid
import warnings
import zipfile
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select

from bns.app import experiments as xp
from bns.app import results
from bns.reporting.report import _gba_sources, gba_derived
from bns.storage import for_root
from bns_studio.artifacts import ArtifactStore
from bns_studio.database import Database
from bns_studio.database import models as m
from bns_studio.database.events import publish

FORMAT, SCHEMA_VERSION, SUFFIX = "bns-project-archive", 2, ".bnsproj"
MAX_ARCHIVE_BYTES = 4 * 1024 ** 3
MAX_ENTRIES = 20_000
MAX_TOTAL_BYTES = 8 * 1024 ** 3                    # uncompressed
MAX_ENTRY_BYTES = 2 * 1024 ** 3
MAX_RATIO = 200                                    # uncompressed / compressed: per entry above SMALL_ENTRY, and whole
SMALL_ENTRY = 1 << 20
MAX_JSON_BYTES = 64 * 1024 ** 2                    # EXPORT.json, database.json, manifests
FREE_MARGIN = 256 * 1024 ** 2                      # disk space kept free beyond the staged archive
GBA_NOTE = ("GlobalBuildingAtlas per-building values (CC BY-NC 4.0) are never included: runs, experiments and scene "
            "variants whose height provenance names GBA, the raw extract (data/raw/heights/gba) and the evaluation "
            "tables are left out (scripts/make_distribution.py, configs/distribution.yaml).")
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
    rf"datasets/{_AREA}/{_ID}/(dataset_manifest\.json|quality_report\.json|quality_report\.md)",
    r"cache/pathgain/[0-9a-f]{2}/[0-9a-f]{64}\.(json|npz)",
    r"photos/[0-9a-f]{64}-[A-Za-z0-9][A-Za-z0-9_.-]{0,120}")]
GBA_PATH = re.compile(r"(^|/)(gba|gba_[^/]*|[^/]*\+gba[^/]*)(/|$)|gba_buildings|gba_evaluation", re.IGNORECASE)
# names Windows maps to devices whatever their extension (con.json opens the console, nul discards)
DEVICES = frozenset({"con", "prn", "aux", "nul", "conin$", "conout$", "clock$"}
                    | {f"{p}{d}" for p in ("com", "lpt") for d in "0123456789¹²³"})
OBSERVATION_FIELDS = ("building_key", "height_m", "levels", "method_class", "method", "uncertainty_m", "source",
                      "note", "observed_at", "observer", "priority", "status")
OBSERVATION_STATUS = ("recorded", "exported", "superseded")
PHOTO_NOTE = "stripped on import (primary image only: no APPn, comments, text or private chunks)"
SHA = re.compile(r"[0-9a-f]{64}")


# every refusal code (the API answers `archive_<code>`); the interface has a text for each in both languages
# (backend/tests/test_phase7_audit.py checks that every code raised here is listed and has its texts)
ARCHIVE_CODES = ("too_large", "no_space", "not_zip", "damaged", "too_many_entries", "zip_bomb", "unsafe_name",
                 "symlink", "encrypted", "unsupported", "not_allowed", "duplicate", "gba_content", "missing_export",
                 "schema", "checksum", "unlisted", "missing_file", "area_not_configured", "area_differs",
                 "other_area", "invalid_run", "invalid_experiment", "invalid_scene", "invalid_cache",
                 "invalid_photo", "invalid_observation", "conflicts", "busy", "import_failed")
# what an item of an import plan conflicts with (`code` beside the English `reason`), translated the same way
CONFLICT_CODES = ("folder_differs", "cache_differs", "file_differs", "observation_differs")


class ArchiveError(ValueError):
    """`code`: one of ARCHIVE_CODES."""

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


# ---------------------------------------------------------------- shared checks
def scene_has_gba(folder: Path) -> bool:
    for name in ("quality_report.json", "buildings.geojson"):
        path = folder / name
        if path.is_file():
            st = path.stat()
            try:
                if _gba_sources(str(path), st.st_mtime_ns, st.st_size):
                    return True
            except (ValueError, AttributeError, TypeError):
                return True                         # unreadable provenance: treated as GBA (conservative)
    return "gba" in folder.name.lower()


def experiment_gba(root: Path | None, area: str, variant: str) -> bool:
    """An experiment's dataset uses GlobalBuildingAtlas heights: the run test (gba_derived) on its area and variant,
    and the scene variant's provenance (scene_has_gba) when it is on this computer."""
    if gba_derived({"area": {"name": area, "variant": variant}}, root):
        return True
    folder = for_root(root).scenes / area / variant if root is not None else None
    return folder is not None and folder.is_dir() and scene_has_gba(folder)


def cache_entry_problem(meta_path: Path | bytes, npz: Path | str, key: str) -> str | None:
    """Why a path-gain entry is not the core's entry `key` (None when it is): its metadata records its own key and
    the SHA-256 of its array, and its job record recomputes the key (bns.simulation.jobs.PropagationJob).
    `meta_path`: the metadata file or its bytes; `npz`: the array file or its SHA-256 (already verified)."""
    from bns.simulation.jobs import PropagationJob

    try:
        raw = meta_path if isinstance(meta_path, bytes) else Path(meta_path).read_bytes()
        meta = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError) as exc:
        return f"unreadable metadata ({type(exc).__name__})"
    if not isinstance(meta, dict) or meta.get("key") != key:
        return "the metadata records another key"
    if meta.get("npz_sha256") != (npz if isinstance(npz, str) else sha256_file(npz)):
        return "the array's SHA-256 is not the recorded npz_sha256"
    try:
        again = PropagationJob.from_dict(meta["job"]).key()
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return f"the job record does not parse ({type(exc).__name__})"
    if again != key:
        return "the job record gives another key"
    return None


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


def _rows(s, model, *where) -> list:
    return list(s.scalars(select(model).where(*where)))


def _row_dict(row, names) -> dict:
    return {n: getattr(row, n) for n in names}


def plan_export(root: Path, db: Database, store: ArtifactStore, area: str, *, run_ids: list[str] | None = None,
                experiment_ids: list[str] | None = None, include_cache: bool = True,
                include_scenes: bool = True, project_id: str | None = None,
                include_sources: bool = True, include_observations: bool = True) -> tuple[list[_Entry], dict]:
    """The files and the EXPORT.json record (without its file list) of one area's archive."""
    root = Path(root)
    config = _area_config(root, area)
    storage = for_root(root)
    with db.session() as s:
        owned_runs = dict(s.execute(select(m.Run.run_key, m.Run.project_id)).all())
        owned_exps = dict(s.execute(select(m.Experiment.legacy_id, m.Experiment.project_id)).all())
        if project_id and not s.scalar(select(m.StudyArea.id).where(
                m.StudyArea.name == area, m.StudyArea.project_id == project_id)):
            raise ArchiveError("conflicts", "The area does not belong to the selected project")
    excluded: list[dict] = []
    entries: list[_Entry] = []
    # runs
    chosen = []
    for run in results.list_runs(root):
        if (run.manifest.get("area") or {}).get("name") != area:
            continue
        owner = (((run.manifest.get("execution_snapshot") or {}).get("ownership") or {}).get("project_id")
                 or owned_runs.get(run.path.name))
        if project_id and owner != project_id:
            continue
        if run_ids is not None and run.path.name not in run_ids:
            continue
        if gba_derived(run.manifest, root):
            excluded.append({"item": f"run {run.path.name}", "reason": GBA_NOTE})
            continue
        if run.run_id != run.path.name:
            excluded.append({"item": f"run {run.path.name}", "reason": "its manifest names another run id"})
            continue
        chosen.append(run)
    for run in chosen:
        for p in sorted(run.path.iterdir()):
            if p.is_file() and not p.is_symlink():
                entries.append(_Entry(f"runs/{run.path.parent.name}/{run.path.name}/{p.name}", p, kind="run"))
    # experiments (the files themselves: an experiment is its file, named by its id)
    exps = []
    folder = xp.folder(root)
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            e = xp.Experiment.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
        if (e.area != area or (project_id and owned_exps.get(e.experiment_id) != project_id)
                or (experiment_ids is not None and e.experiment_id not in experiment_ids)):
            continue
        if e.experiment_id != path.stem:
            excluded.append({"item": f"experiment file {path.name}", "reason": "it names another experiment id"})
            continue
        if experiment_gba(root, e.area, str(e.variant)):
            excluded.append({"item": f"experiment {e.experiment_id}", "reason": GBA_NOTE})
            continue
        exps.append(e)
        entries.append(_Entry(f"experiments/{path.name}", path, kind="experiment"))
    # immutable inputs: the snapshot, the 3D-GloBFP extract, observation files
    snapshot = str(config.get("snapshot") or area)
    osm = storage.find_raw("osm", f"{snapshot}.json").parent
    snapshots = []
    for suffix in (".json", ".meta.json", ".source.osm"):
        p = osm / f"{snapshot}{suffix}"
        if include_sources and p.is_file() and not p.is_symlink():
            entries.append(_Entry(f"raw/osm/{p.name}", p, kind="snapshot"))
            if suffix == ".json":
                snapshots.append({"name": snapshot, "path": f"data/raw/osm/{p.name}", "sha256": sha256_file(p)})
    variants = sorted(({(r.manifest.get("area") or {}).get("variant") for r in chosen} | {e.variant for e in exps})
                      - {None})
    if project_id and (storage.scenes / area).is_dir():
        variants = sorted(set(variants) | {d.name for d in (storage.scenes / area).iterdir()
                                         if d.is_dir() and (d / "scene.xml").is_file()})
    if include_sources and any("3d_globfp" in v for v in variants):
        for p in sorted(storage.find_raw("heights", "3d_globfp", f"{snapshot}.geojson").parent.glob(f"{snapshot}.*")):
            entries.append(_Entry(f"raw/heights/3d_globfp/{p.name}", p, kind="height_dataset"))
    if include_observations:
        for p in sorted((storage.raw / "heights" / area).glob("*.csv")):
            if not p.is_symlink() and not GBA_PATH.search(p.name):
                entries.append(_Entry(f"raw/heights/{area}/{p.name}", p, kind="observations_file"))
    excluded.append({"item": "data/raw/heights/gba, outputs/datasets/*/gba_*", "reason": GBA_NOTE})
    # scene builds: identity always, files optionally
    from bns.simulation.cache import scene_fingerprint

    scenes = []
    for v in variants:
        folder = for_root(root).scenes / area / v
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
        if include_scenes:
            for name in ("dataset_manifest.json", "quality_report.json", "quality_report.md"):
                p = storage.datasets / area / v / name
                if p.is_file() and not p.is_symlink():
                    entries.append(_Entry(f"datasets/{area}/{v}/{name}", p, kind="scene_metadata"))
    # path-gain cache entries the runs recorded (only entries an import accepts: cache_entry_problem)
    keys = sorted({str(j.get("key")) for r in chosen for j in r.manifest.get("jobs") or []
                   if isinstance(j, dict) and SHA.fullmatch(str(j.get("key")))})
    cache = {"included": include_cache, "recorded_keys": len(keys), "entries": 0, "missing": 0, "refused": 0}
    if include_cache:
        for k in keys:
            meta, npz = (for_root(root).pathgain_cache / k[:2] / f"{k}{s}" for s in (".json", ".npz"))
            if not (meta.is_file() and npz.is_file()):
                cache["missing"] += 1
                continue
            problem = cache_entry_problem(meta, npz, k)
            if problem:
                cache["refused"] += 1
                excluded.append({"item": f"path-gain entry {k}", "reason": problem})
                continue
            cache["entries"] += 1
            entries += [_Entry(f"cache/pathgain/{k[:2]}/{p.name}", p, kind="pathgain") for p in (meta, npz)]
    # database rows and photographs
    rows = {"project": None, "study_area": None, "osm_snapshots": [], "scene_builds": [], "experiments": [],
            "runs": [], "building_observations": []}
    with db.session() as s:
        sa = s.scalar(select(m.StudyArea).join(m.Project, m.StudyArea.project_id == m.Project.id)
                      .where(m.StudyArea.name == area,
                             m.Project.id == project_id if project_id else m.Project.legacy_area == area))
        if sa is not None:
            project = s.get(m.Project, sa.project_id)
            rows["project"] = _row_dict(project, ("name", "description", "legacy_area"))
            if project_id:
                rows["project"]["id"] = project.id
            rows["study_area"] = _row_dict(sa, ("name", "role", "approved", "snapshot", "primary_variant",
                                                "margin_m", "center_lat", "center_lon", "config_sha256"))
            rows["scene_builds"] = [_row_dict(b, ("variant", "scene_fingerprint", "building_count",
                                                  "buildings_sha256"))
                                    for b in _rows(s, m.SceneBuild, m.SceneBuild.study_area_id == sa.id)
                                    if b.variant in variants]
            if project_id:
                rows["study_area"].update(_row_dict(sa, ("id", "display_name", "description", "archived_at",
                                                         "revised_from", "duplicated_from")))
            for o in (_rows(s, m.BuildingObservation, m.BuildingObservation.study_area_id == sa.id)
                      if include_observations else []):
                d = _row_dict(o, OBSERVATION_FIELDS)
                d["photo"] = None
                if o.photo_artifact_id:
                    a = store.lookup(o.photo_artifact_id)
                    if a is not None and store.path_of(a).is_file():
                        name = f"photos/{a.sha256}-{a.filename}"
                        d["photo"] = {"path": name, "sha256": a.sha256, "filename": a.filename,
                                      "media_type": a.media_type}
                        if not any(e.path == name for e in entries):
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
        "scope": {"sources": include_sources, "observations": include_observations, "scenes": include_scenes,
                  "cache": include_cache},
        "note": "Every result is a simulation, not a measurement; each run carries its classification."}
    return entries, record


def plan_project_export(root, db, store, area, **options):
    """One v2 .bnsproj with the existing payload layout, shared files listed only once."""
    project_id = options.get("project_id")
    if not project_id:
        raise ArchiveError("schema", "Select the source project for whole-project export")
    with db.session() as s:
        project = s.get(m.Project, project_id)
        if project is None:
            raise ArchiveError("conflicts", "The source project no longer exists")
        areas = list(s.scalars(select(m.StudyArea).where(m.StudyArea.project_id == project_id,
                                                       m.StudyArea.deleted_at.is_(None)).order_by(m.StudyArea.name)))
        names = [a.name for a in areas]
        project_row = _row_dict(project, ("id", "name", "description", "legacy_area"))
    if not names or area not in names:
        raise ArchiveError("conflicts", "Select an area of the source project")
    entries, records, databases = {}, {}, {}
    for name in names:
        selected, record = plan_export(root, db, store, name, **options)
        database = next(e for e in selected if e.path == "database.json")
        databases[name] = json.loads(database.data)
        payload = [e for e in selected if e.path != "database.json"]
        records[name] = {**record, "members": [e.path for e in payload]}
        for e in payload:
            if e.path in entries:
                prev = entries[e.path]
                if prev.source != e.source and sha256_file(prev.source) != sha256_file(e.source):
                    raise ArchiveError("conflicts", "Shared archive file differs", {"name": e.path})
            else:
                entries[e.path] = e
    record = {**records[area]}
    record.pop("members")
    record["project"] = {**record["project"], "id": project_id, "areas": names}
    record["area_records"] = records
    for key in ("runs", "experiments", "snapshots", "scene_builds", "excluded"):
        record[key] = [dict(v, area=name) for name in names for v in records[name][key]]
    record["observations"] = sum(rec["observations"] for rec in records.values())
    entries["database.json"] = _Entry("database.json", data=json.dumps(
        {"project": project_row, "area_records": databases}, ensure_ascii=False, default=str).encode(), kind="database")
    return list(entries.values()), record


def export_project(root: Path, db: Database, store: ArtifactStore, area: str, **options) -> tuple[Any, dict]:
    """Build the archive in the artifact store's staging folder, check it as an import would (every check of
    staged_archive, in a staging tree that is removed), publish it (kind "project")."""
    all_areas = options.pop("all_areas", False)
    entries, record = (plan_project_export(root, db, store, area, **options) if all_areas
                       else plan_export(root, db, store, area, **options))
    files = []
    staged = store.stage("project", f"{area}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}{SUFFIX}")
    try:
        with zipfile.ZipFile(staged, "x") as z:
            for e in entries:
                raw = e.data if e.data is not None else e.source.read_bytes()
                files.append({"path": e.path, "bytes": len(raw), "sha256": sha256_bytes(raw), "kind": e.kind})
                packed = e.path.endswith((".npz", ".png", ".jpg", ".zip"))
                z.writestr(zipfile.ZipInfo(e.path, date_time=(1980, 1, 1, 0, 0, 0)), raw,
                           compress_type=zipfile.ZIP_STORED if packed else zipfile.ZIP_DEFLATED)
            record["files"] = files
            record["total_bytes"] = sum(f["bytes"] for f in files)
            z.writestr(zipfile.ZipInfo("EXPORT.json", date_time=(1980, 1, 1, 0, 0, 0)),
                       json.dumps(record, indent=1, ensure_ascii=False, default=str).encode("utf-8"),
                       compress_type=zipfile.ZIP_DEFLATED)
        with staged_archive(root, staged, store.root.parent):
            pass                                       # the archive this server would accept, checked as published
        artifact = store.publish(staged, media_type="application/zip",
                                 meta={"export": "project", "area": area, "runs": len(record["runs"]),
                                       "experiments": len(record["experiments"]), "files": len(files)})
    except BaseException:
        store.discard(staged)
        raise
    return artifact, record


# ---------------------------------------------------------------- validation of the ZIP and its records
@dataclass
class Archive:
    path: Path
    record: dict
    database: dict
    names: list[str]
    sha256: str
    bytes: int
    listed: dict[str, dict] = field(default_factory=dict)       # archive path -> its EXPORT.json file entry
    small: dict[str, bytes] = field(default_factory=dict)        # path-gain metadata kept in memory while unpacked


def safe_name(name: str) -> str | None:
    """Why an entry name is unsafe, or None."""
    if not name or len(name) > 400:
        return "empty or too long"
    if "\\" in name:
        return "backslash"
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return "absolute path or drive"
    if ":" in name:
        return "colon (a drive or an alternate data stream on Windows)"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        return "control character"
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return "empty, '.' or '..' component"
    for p in parts:
        if p[-1] in ". ":
            return "a component ends with a dot or a space (Windows drops them: another file's name)"
        if p.split(".")[0].rstrip(" ").lower() in DEVICES:
            return "a Windows device name (con, nul, com1, ...)"
    return None


def _schema(message: str, **details) -> ArchiveError:
    return ArchiveError("schema", message, details)


def _list_of_dicts(value: Any, what: str) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise _schema(f"{what} must be a list of records", field=what)
    return value


def _check_record(record: Any) -> None:
    if not isinstance(record, dict) or record.get("format") != FORMAT:
        raise _schema("Not a project archive (format)")
    if record.get("schema_version") not in (1, SCHEMA_VERSION):
        raise _schema(f"Archive schema {record.get('schema_version')!r}; this studio reads {SCHEMA_VERSION}")
    files = record.get("files")
    if not isinstance(files, list):
        raise _schema("EXPORT.json lists no files", field="files")
    paths = set()
    for f in files:
        if not (isinstance(f, dict) and isinstance(f.get("path"), str) and isinstance(f.get("sha256"), str)
                and SHA.fullmatch(f["sha256"]) and isinstance(f.get("bytes"), int) and not isinstance(f["bytes"], bool)
                and f["bytes"] >= 0):
            raise _schema("A file entry of EXPORT.json is not {path, bytes, sha256}", field="files")
        if f["path"] in paths:
            raise _schema("EXPORT.json lists a file twice", field="files", name=f["path"][:200])
        paths.add(f["path"])
    project = record.get("project")
    if not isinstance(project, dict):
        raise _schema("EXPORT.json names no project", field="project")
    area = project.get("area")
    if not isinstance(area, str) or not re.fullmatch(_AREA, area):
        raise _schema("The archive names no valid study area", field="project.area")
    if not isinstance(project.get("config", {}), dict):
        raise _schema("The project's study-area definition is not a record", field="project.config")
    for key in ("runs", "experiments", "scene_builds", "excluded", "snapshots"):
        _list_of_dicts(record.get(key), key)
    if "area_records" in record:
        areas = project.get("areas")
        if (record["schema_version"] != 2 or not isinstance(areas, list) or not areas or len(areas) > 100
                or any(not isinstance(n, str) or not re.fullmatch(_AREA, n) for n in areas)
                or len(set(areas)) != len(areas) or area not in areas):
            raise _schema("Invalid project area list")
        records = record["area_records"]
        if not isinstance(records, dict) or set(records) != set(areas):
            raise _schema("Missing area records")
        for name, rec in records.items():
            if (not isinstance(rec, dict) or not isinstance(rec.get("project"), dict)
                    or rec["project"].get("area") != name or not isinstance(rec.get("members"), list)
                    or any(not isinstance(n, str) for n in rec["members"])):
                raise _schema("Invalid area record")
    for key in ("created_utc", "commit"):
        if record.get(key) is not None and not isinstance(record[key], str):
            raise _schema(f"{key} must be text", field=key)


def _check_database(database: Any) -> None:
    if not isinstance(database, dict):
        raise _schema("database.json is not a record", field="database.json")
    for key in ("project", "study_area"):
        if database.get(key) is not None and not isinstance(database[key], dict):
            raise _schema(f"database.json {key} is not a record", field=key)
    for key in ("osm_snapshots", "scene_builds", "experiments", "runs", "building_observations"):
        _list_of_dicts(database.get(key), f"database.json {key}")
    for o in database.get("building_observations") or []:
        photo = o.get("photo")
        if photo is not None and not (isinstance(photo, dict) and all(isinstance(photo.get(k), str)
                                                                      for k in ("path", "sha256", "filename"))):
            raise _schema("An observation's photograph is not {path, sha256, filename}",
                          field="building_observations.photo")


def _read_json(z: zipfile.ZipFile, info: zipfile.ZipInfo) -> Any:
    if info.file_size > MAX_JSON_BYTES:
        raise ArchiveError("zip_bomb", f"{info.filename} is too large")
    chunks, n = [], 0
    with z.open(info) as f:
        while block := f.read(1 << 20):
            n += len(block)
            if n > info.file_size or n > MAX_JSON_BYTES:
                raise ArchiveError("zip_bomb", "An entry unpacks to more than it declares", {"name": info.filename})
            chunks.append(block)
    try:
        return json.loads(b"".join(chunks).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise _schema(f"{info.filename} is not JSON: {exc}") from None


def validate_archive(path: Path, extract_to: Path | None = None) -> Archive:
    """Every check of the ZIP and its records; with `extract_to` (an empty folder outside the project tree) every
    entry is also streamed into it while its SHA-256 is computed. Raises ArchiveError (422 for anything malformed)."""
    path = Path(path)
    size = path.stat().st_size
    if size > MAX_ARCHIVE_BYTES:
        raise ArchiveError("too_large", f"An archive is limited to {MAX_ARCHIVE_BYTES // 1024 ** 3} GiB")
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, ValueError, EOFError) as exc:
        raise ArchiveError("not_zip", f"Not a ZIP archive: {exc}") from None
    with z, warnings.catch_warnings():
        # zipfile only warns about overlapped entries (two directory records sharing bytes: a zip-bomb pattern)
        warnings.filterwarnings("error", message="Overlapped entries", category=UserWarning)
        try:
            return _validate(z, path, size, extract_to)
        except ArchiveError:
            raise
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, ValueError, KeyError,
                OverflowError, UserWarning) as exc:
            raise ArchiveError("damaged", f"The archive is damaged: {type(exc).__name__}: {exc}"[:500]) from None


def _validate(z: zipfile.ZipFile, path: Path, size: int, extract_to: Path | None) -> Archive:
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES:
        raise ArchiveError("too_many_entries", f"At most {MAX_ENTRIES} entries")
    total, seen, folded = 0, {}, {}
    for info in infos:
        name = info.filename
        problem = safe_name(name)
        if problem:
            raise ArchiveError("unsafe_name", f"Unsafe entry name ({problem})", {"name": name[:200]})
        if (info.external_attr >> 16) & 0o170000 == stat.S_IFLNK:
            raise ArchiveError("symlink", "Symbolic links are refused", {"name": name})
        if name in seen:
            raise ArchiveError("duplicate", "An entry appears twice", {"name": name})
        if name.casefold() in folded:
            raise ArchiveError("duplicate", "Two entries differ only in case (one file on Windows)",
                               {"names": [folded[name.casefold()], name]})
        seen[name], folded[name.casefold()] = info, name
        if GBA_PATH.search(name):
            raise ArchiveError("gba_content", "GlobalBuildingAtlas files are never imported (CC BY-NC 4.0)",
                               {"name": name})
        if not any(p.fullmatch(name) for p in WHITELIST):
            raise ArchiveError("not_allowed", "An entry is outside the archive's folders", {"name": name})
        if (info.external_attr >> 16) & 0o170000 not in (0, stat.S_IFREG):
            raise ArchiveError("not_allowed", "Non-regular archive entry", {"name": name})
        if name.startswith(("runs/", "scenes/")) and Path(name).suffix.lower() not in (
                ".json", ".npz", ".csv", ".geojson", ".md", ".png", ".jpg", ".jpeg", ".xml", ".ply", ".pdf", ".txt",
                ".svg"):
            raise ArchiveError("not_allowed", "Unexpected run or scene file type", {"name": name})
        if info.flag_bits & 0x1:
            raise ArchiveError("encrypted", "Encrypted entries are refused", {"name": name})
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ArchiveError("unsupported", "Only stored and deflated entries are read", {"name": name})
        if info.file_size > MAX_ENTRY_BYTES:
            raise ArchiveError("zip_bomb", "An entry is too large", {"name": name})
        if info.file_size > SMALL_ENTRY and info.file_size > MAX_RATIO * max(info.compress_size, 1):
            raise ArchiveError("zip_bomb", f"An entry is compressed more than {MAX_RATIO}:1", {"name": name})
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise ArchiveError("zip_bomb", "The archive unpacks to more than the limit")
    if total > MAX_RATIO * max(size, 1):
        raise ArchiveError("zip_bomb", f"The archive as a whole is compressed more than {MAX_RATIO}:1")
    if "EXPORT.json" not in seen:
        raise ArchiveError("missing_export", "No EXPORT.json")
    record = _read_json(z, seen["EXPORT.json"])
    _check_record(record)
    listed = {f["path"]: f for f in record["files"]}
    present = set(seen) - {"EXPORT.json"}
    if set(listed) - present:
        raise ArchiveError("missing_file", "Files listed in EXPORT.json are missing",
                           {"names": sorted(set(listed) - present)[:20]})
    if present - set(listed):
        raise ArchiveError("unlisted", "Files not listed in EXPORT.json", {"names": sorted(present - set(listed))[:20]})
    area = record["project"]["area"]
    areas = set(record["project"].get("areas") or [area])
    for name in present:                          # every area-scoped folder must be the archive's own area
        parts = name.split("/")
        if (parts[0] in ("scenes", "datasets") and parts[1] not in areas
                or parts[:2] == ["raw", "heights"] and parts[2] not in (areas | {"3d_globfp"})):
            raise ArchiveError("not_allowed", "A file belongs to another study area", {"name": name})
    if extract_to is not None:
        try:
            free = shutil.disk_usage(extract_to).free
        except OSError:
            free = None
        if free is not None and free < total + FREE_MARGIN:
            raise ArchiveError("no_space", "Not enough free disk space to check and import the archive",
                               {"needed": total + FREE_MARGIN, "free": free})
    small: dict[str, bytes] = {}
    folders: set[Path] = set()
    kept = 0
    for name in sorted(present):
        info = seen[name]
        h, n = hashlib.sha256(), 0
        out = None
        keep = (name.startswith("cache/") and name.endswith(".json") and info.file_size <= SMALL_ENTRY
                and kept + info.file_size <= MAX_JSON_BYTES)
        chunks: list[bytes] = []
        if extract_to is not None:
            target = extract_to / name
            if target.parent not in folders:
                target.parent.mkdir(parents=True, exist_ok=True)
                folders.add(target.parent)
            out = open(target, "xb")              # noqa: SIM115 - closed below
        try:
            with z.open(info) as f:
                while block := f.read(1 << 20):
                    n += len(block)
                    if n > info.file_size:        # a lying header: stop reading
                        raise ArchiveError("zip_bomb", "An entry unpacks to more than it declares", {"name": name})
                    h.update(block)
                    if out is not None:
                        out.write(block)
                    if keep:
                        chunks.append(block)
        finally:
            if out is not None:
                out.close()
        if h.hexdigest() != listed[name]["sha256"] or n != listed[name]["bytes"]:
            raise ArchiveError("checksum", "A file's SHA-256 differs from EXPORT.json", {"name": name})
        if keep:                                  # read again for its content check without reopening the file
            small[name] = b"".join(chunks)
            kept += n
    database = _read_json(z, seen["database.json"]) if "database.json" in present else {}
    _check_database(database)
    return Archive(path=path, record=record, database=database, names=sorted(present), sha256=sha256_file(path),
                   bytes=size, listed=listed, small=small)


# ---------------------------------------------------------------- the contents, read through the core
@dataclass
class Contents:
    staging: Path
    runs: dict[str, Any] = field(default_factory=dict)            # "runs/<mode>/<id>" -> bns.app.results.Run
    experiments: dict[str, Any] = field(default_factory=dict)     # "experiments/<id>.json" -> Experiment
    scenes: dict[str, list[str]] = field(default_factory=dict)    # "scenes/<area>/<variant>" -> archive names
    cache: dict[str, list[str]] = field(default_factory=dict)     # key -> [json name, npz name]
    photos: dict[str, dict] = field(default_factory=dict)         # archive name -> the cleaned photograph
    observations: list[dict] = field(default_factory=list)        # validated, cleaned values


def _definition(config: dict) -> dict:
    keys = ("center", "receiver_area_m", "margin_m", "snapshot")
    return {k: config.get(k) for k in keys}


def check_area(root: Path, archive: Archive) -> dict:
    from bns_studio.services.areas import area_entry

    area = archive.record["project"]["area"]
    try:
        here = area_entry(root, area)
    except Exception:                               # noqa: BLE001 - no configuration file: not configured
        here = None
    theirs = archive.record["project"].get("config") or {}
    validate_definition(area, theirs)
    if not here or not isinstance(here, dict):
        return theirs
    if json.dumps(_definition(here), sort_keys=True, default=str) != json.dumps(_definition(theirs), sort_keys=True,
                                                                                 default=str):
        raise ArchiveError("area_differs", f"The study area {area!r} is defined differently here",
                           {"here": _definition(here), "archive": _definition(theirs)})
    return here


def validate_definition(area, entry):
    from math import isfinite

    from bns.geospatial.study_area import study_area_from_entry

    try:
        value = study_area_from_entry(area, entry)
        numbers = [value.center_lat, value.center_lon, *value.receiver_size_m, value.margin_m]
        if len(value.receiver_size_m) != 2 or not all(isfinite(v) for v in numbers):
            raise ValueError("Invalid geometry")
        if not re.fullmatch(_FILE, value.snapshot) or safe_name(value.snapshot):
            raise ValueError("Unsafe snapshot name")
        variant = entry.get("primary_variant")
        if variant and (not re.fullmatch(_ID, variant) or safe_name(variant)):
            raise ValueError("Unsafe scene version")
        worklist = (entry.get("observations") or {}).get("worklist")
        if worklist and (not isinstance(worklist, str) or safe_name(worklist) or
                         not worklist.startswith(f"outputs/datasets/{area}/") or not worklist.endswith(".csv")):
            raise ValueError("Unsafe observation worklist")
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ArchiveError("schema", f"Invalid study-area definition: {exc}", {"area": area}) from exc
    return value


def archive_views(archive):
    """Use existing single-area validators without duplicating payloads or accepting orphan files."""
    records = archive.record.get("area_records")
    if records is None:
        return [archive]
    databases = archive.database.get("area_records")
    if not isinstance(databases, dict) or set(databases) != set(records):
        raise _schema("Missing per-area database records")
    claimed = set()
    views = []
    for name in archive.record["project"]["areas"]:
        rec = records[name]
        members = rec["members"]
        if len(set(members)) != len(members) or not set(members) <= set(archive.names) - {"database.json"}:
            raise _schema("Invalid area file membership", area=name)
        for member in members:
            if member in claimed and member.startswith(("runs/", "experiments/", "scenes/", "datasets/")):
                raise _schema("A project record is listed by two areas", name=member)
            if member.startswith(("scenes/", "datasets/")) and member.split("/")[1] != name:
                raise _schema("Scene belongs to another area", name=member)
            if member.startswith("raw/heights/") and member.split("/")[2] not in (name, "3d_globfp"):
                raise _schema("Observations belong to another area", name=member)
        claimed.update(members)
        _check_database(databases[name])
        views.append(replace(archive, record=rec, database=databases[name], names=members,
                             listed={n: archive.listed[n] for n in members}))
    if claimed != set(archive.names) - {"database.json"}:
        raise _schema("Unassigned project archive files")
    return views


def _groups(names: list[str], prefix: str, depth: int) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for n in names:
        if n.startswith(prefix):
            out.setdefault("/".join(n.split("/")[:depth]), []).append(n)
    return out


def _check_runs(archive: Archive, c: Contents, area: str) -> None:
    listed = {(r.get("mode"), r.get("run_id")) for r in archive.record.get("runs") or []}
    found = set()
    for prefix in sorted(_groups(archive.names, "runs/", 3)):
        _, mode, run_id = prefix.split("/")
        found.add((mode, run_id))
        folder = c.staging / prefix
        try:
            run = results.load_run(folder)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ArchiveError("invalid_run", f"The run {run_id} has no readable manifest.json and summary.json "
                               f"({type(exc).__name__})", {"run": run_id}) from None
        if not isinstance(run.manifest, dict) or not isinstance(run.summary, dict):
            raise ArchiveError("invalid_run", f"The run {run_id}'s manifest or summary is not a record",
                               {"run": run_id})
        named = run.manifest.get("area")
        if not isinstance(named, dict) or named.get("name") != area:
            other = named.get("name") if isinstance(named, dict) else None
            raise ArchiveError("other_area", f"The run {run_id} belongs to the study area {other!r}, not to the "
                               f"archive's {area!r}", {"run": run_id, "area": other})
        if run.manifest.get("run_id", run_id) != run_id or run.manifest.get("mode", mode) != mode:
            raise ArchiveError("invalid_run", f"The run {run_id}'s manifest names another run or mode",
                               {"run": run_id})
        arrays = results.ARRAYS.get(run.kind) if isinstance(run.kind, str) else None
        if not arrays or not (folder / arrays).is_file():
            raise ArchiveError("invalid_run", f"The run {run_id} is incomplete (no {arrays or 'result arrays'})",
                               {"run": run_id})
        jobs = run.manifest.get("jobs") or []
        if not isinstance(jobs, list) or not all(isinstance(j, dict) for j in jobs):
            raise ArchiveError("invalid_run", f"The run {run_id}'s jobs are not a list of records", {"run": run_id})
        if gba_derived(run.manifest, None):
            raise ArchiveError("gba_content", f"The run {run_id} uses GlobalBuildingAtlas heights (CC BY-NC 4.0)",
                               {"run": run_id})
        try:
            run.classification.as_dict()
        except Exception as exc:                    # noqa: BLE001 - any failure: not a readable run
            raise ArchiveError("invalid_run", f"The run {run_id}'s classification is not readable "
                               f"({type(exc).__name__})", {"run": run_id}) from None
        c.runs[prefix] = run
    if found != listed:
        raise _schema("The run folders differ from the runs EXPORT.json lists",
                      names=sorted(f"{a}/{b}" for a, b in found ^ listed)[:20])


def _check_experiments(archive: Archive, c: Contents, area: str) -> None:
    listed = {e.get("experiment_id") for e in archive.record.get("experiments") or []}
    found = set()
    for name in archive.names:
        if not name.startswith("experiments/"):
            continue
        stem = name[len("experiments/"):-len(".json")]
        found.add(stem)
        try:
            data = json.loads((c.staging / name).read_text(encoding="utf-8"))
            e = xp.Experiment.from_dict(data) if isinstance(data, dict) else None
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise ArchiveError("invalid_experiment", f"{name} is not an experiment ({type(exc).__name__})",
                               {"name": name}) from None
        if e is None:
            raise ArchiveError("invalid_experiment", f"{name} is not an experiment", {"name": name})
        if e.experiment_id != stem:
            raise ArchiveError("invalid_experiment", f"{name} names the experiment {str(e.experiment_id)[:80]!r}: an "
                               "experiment file is named by its id", {"name": name})
        if e.area != area:
            raise ArchiveError("other_area", f"The experiment {stem} belongs to another study area",
                               {"name": name, "area": str(e.area)[:80]})
        typed = (isinstance(e.name, str) and isinstance(e.variant, str) and re.fullmatch(_ID, e.variant)
                 and isinstance(e.radio, dict) and isinstance(e.template or {}, dict)
                 and isinstance(e.stations, list) and all(isinstance(s, dict) for s in e.stations)
                 and isinstance(e.carriers, list) and all(isinstance(x, dict) for x in e.carriers))
        if not typed:
            raise ArchiveError("invalid_experiment", f"{name} does not have an experiment's fields", {"name": name})
        if experiment_gba(None, e.area, e.variant):
            raise ArchiveError("gba_content", f"The experiment {stem} uses GlobalBuildingAtlas heights",
                               {"name": name})
        c.experiments[name] = e
    if found != listed:
        raise _schema("The experiment files differ from the experiments EXPORT.json lists",
                      names=sorted(str(x) for x in found ^ listed)[:20])


def _check_inputs(archive: Archive, c: Contents, area: str, snapshot: str) -> None:
    from bns.simulation.cache import scene_fingerprint

    for name in archive.names:
        if name.startswith(("raw/osm/", "raw/heights/3d_globfp/")):
            base = name.rsplit("/", 1)[1]
            stem = next((base[:-len(s)] for s in (".meta.json", ".manifest.json", ".source.osm", ".geojson",
                                                  ".json") if base.endswith(s)), base)
            if stem != snapshot:
                raise ArchiveError("not_allowed", f"{name} is not the study area's snapshot {snapshot!r}",
                                   {"name": name})
    recorded = {s.get("variant"): s for s in archive.record.get("scene_builds") or []}
    for prefix, names in sorted(_groups(archive.names, "scenes/", 3).items()):
        variant, folder = prefix.split("/")[2], c.staging / prefix
        if not (folder / "scene.xml").is_file():
            raise ArchiveError("invalid_scene", f"The scene {variant} has no scene.xml", {"variant": variant})
        _check_scene_xml(folder)
        if scene_has_gba(folder):
            raise ArchiveError("gba_content", f"The scene {variant} uses GlobalBuildingAtlas heights",
                               {"variant": variant})
        rec = recorded.get(variant)
        if rec is None or rec.get("scene_fingerprint") != scene_fingerprint(folder):
            raise ArchiveError("invalid_scene", f"The scene {variant} is not the build EXPORT.json records "
                               "(scene fingerprint)", {"variant": variant})
        c.scenes[prefix] = names


def _check_scene_xml(folder):
    from xml.etree import ElementTree

    try:
        raw = (folder / "scene.xml").read_bytes()
        if len(raw) > MAX_JSON_BYTES or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
            raise ValueError("Unsafe XML")
        scene = ElementTree.fromstring(raw)
        if scene.tag != "scene":
            raise ValueError("Expected scene root")
        for node in scene.iter():
            if node.tag not in {"scene", "shape", "bsdf", "string", "float", "boolean", "ref"}:
                raise ValueError("Unsupported scene XML element")
            if (node.tag == "shape" and node.get("type") != "ply"
                    or node.tag == "bsdf" and node.get("type") != "itu-radio-material"):
                raise ValueError("Unsupported scene plugin")
            if node.tag == "string" and node.get("name") == "filename":
                value = node.get("value") or ""
                if (not re.fullmatch(r"meshes/[A-Za-z0-9_.+-]+\.ply", value) or safe_name(value)
                        or not (folder / value).is_file()):
                    raise ValueError("Missing or unsafe scene mesh")
    except (OSError, ValueError, ElementTree.ParseError) as exc:
        raise ArchiveError("invalid_scene", str(exc), {"variant": folder.name}) from exc


def _check_cache(archive: Archive, c: Contents) -> None:
    named = {j["key"] for run in c.runs.values() for j in run.manifest.get("jobs") or []
             if isinstance(j.get("key"), str)}
    entries: dict[str, dict[str, str]] = {}
    for name in archive.names:
        if name.startswith("cache/"):
            _, _, kk, file = name.split("/")
            key, ext = file.split(".")
            if kk != key[:2]:
                raise ArchiveError("invalid_cache", "A path-gain entry is outside its key's folder", {"name": name})
            entries.setdefault(key, {})[ext] = name
    for key, pair in sorted(entries.items()):
        if set(pair) != {"json", "npz"}:
            raise ArchiveError("invalid_cache", f"The path-gain entry {key} is incomplete (.json and .npz)",
                               {"key": key})
        if key not in named:
            raise ArchiveError("invalid_cache", f"No run of the archive names the path-gain entry {key}", {"key": key})
        meta = archive.small.get(pair["json"]) or (c.staging / pair["json"]).read_bytes()
        problem = cache_entry_problem(meta, archive.listed[pair["npz"]]["sha256"], key)
        if problem:
            raise ArchiveError("invalid_cache", f"The path-gain entry {key}: {problem}", {"key": key})
        c.cache[key] = [pair["json"], pair["npz"]]


def _check_photos_and_observations(root: Path, archive: Archive, c: Contents) -> None:
    from pydantic import ValidationError

    from bns_studio.api.areas import ObservationValues
    from bns_studio.api.common import BUILDING_ID
    from bns_studio.errors import ApiError
    from bns_studio.services import areas as sa

    observations = archive.database.get("building_observations") or []
    referenced: dict[str, dict] = {}
    for o in observations:
        p = o.get("photo")
        if not p:
            continue
        path = p["path"]
        if not path.startswith("photos/") or path not in archive.listed:
            raise ArchiveError("missing_file", "An observation's photograph is not in the archive",
                               {"name": path[:200]})
        if archive.listed[path]["sha256"] != p["sha256"] or not path.startswith(f"photos/{p['sha256']}-"):
            raise ArchiveError("checksum", "An observation's photograph has another SHA-256", {"name": path})
        referenced[path] = p
    stray = sorted(n for n in archive.names if n.startswith("photos/") and n not in referenced)
    if stray:
        raise ArchiveError("invalid_photo", "Photographs no observation names", {"names": stray[:20]})
    for path, p in sorted(referenced.items()):
        raw_path = c.staging / path
        if raw_path.stat().st_size > sa.MAX_PHOTO_BYTES:
            raise ArchiveError("invalid_photo", f"{path} is larger than a photograph may be", {"name": path})
        raw = raw_path.read_bytes()
        try:
            media, ext = sa.photo_type(raw)
            clean = sa.strip_metadata(raw, media)
            width, height = sa._check_image(clean)
        except ApiError as exc:
            raise ArchiveError("invalid_photo", f"{path}: {exc.message}", {"name": path}) from None
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(p["filename"]).stem)[:60].strip("_") or "photo"
        cleaned = c.staging / ".clean" / f"{sha256_bytes(clean)}{ext}"
        cleaned.parent.mkdir(exist_ok=True)
        if not cleaned.exists():
            cleaned.write_bytes(clean)
        c.photos[path] = {"file": cleaned, "sha256": sha256_bytes(clean), "media_type": media,
                          "filename": f"{stem}{ext}", "width": width, "height": height}
    policy = sa.height_policy(root)
    keys = set()
    for o in observations:
        key = o.get("building_key")
        if not isinstance(key, str) or not BUILDING_ID.fullmatch(key):
            raise ArchiveError("invalid_observation", "An observation names no valid building", {})
        if key in keys:
            raise ArchiveError("invalid_observation", f"Two observations of the building {key}", {"building": key})
        keys.add(key)
        status, priority = o.get("status") or "recorded", o.get("priority")
        if status not in OBSERVATION_STATUS or (priority is not None and not (isinstance(priority, str)
                                                                             and len(priority) <= 16)):
            raise ArchiveError("invalid_observation", f"The observation of {key} has an unknown status or priority",
                               {"building": key})
        values = {"method_class": o.get("method_class"), "height_m": o.get("height_m"), "storeys": o.get("levels"),
                  "uncertainty_m": o.get("uncertainty_m"), "observed_at": o.get("observed_at"),
                  **{k: "" if o.get(k) is None else o.get(k) for k in ("method", "source", "note", "observer")}}
        try:
            v = ObservationValues.model_validate(values, strict=True).model_dump()
            v = sa._clean_fields(v)
            sa._validate(v, key, policy)
        except ValidationError as exc:
            problems = [f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()][:10]
            raise ArchiveError("invalid_observation", f"The observation of {key} is not valid: {'; '.join(problems)}",
                               {"building": key, "problems": problems}) from None
        except ApiError as exc:
            raise ArchiveError("invalid_observation", f"The observation of {key} is not valid: {exc.message}",
                               {"building": key, **exc.details}) from None
        c.observations.append({"building_key": key, "height_m": v["height_m"], "levels": v["storeys"],
                               "method_class": v["method_class"], "method": v.get("method") or "",
                               "uncertainty_m": v["uncertainty_m"], "source": v.get("source") or "",
                               "note": v.get("note") or "", "observed_at": v.get("observed_at"),
                               "observer": v.get("observer") or "", "priority": priority, "status": status,
                               "photo": (o.get("photo") or {}).get("path")})


def check_contents(root: Path, archive: Archive, staging: Path) -> Contents:
    """Every file's content, read from the staging tree through the core (see the module docstring, step 2)."""
    c = Contents(staging=staging)
    for view in archive_views(archive):
        here = check_area(root, view)
        area = view.record["project"]["area"]
        part = Contents(staging=staging)
        _check_runs(view, part, area)
        _check_experiments(view, part, area)
        _check_inputs(view, part, area, str(here.get("snapshot") or area))
        _check_cache(view, part)
        _check_photos_and_observations(root, view, part)
        for key in ("runs", "experiments", "scenes", "cache", "photos"):
            getattr(c, key).update(getattr(part, key))
        c.observations.extend(dict(o, _area=area) for o in part.observations)
    return c


@contextmanager
def staged_archive(root: Path, path: Path, data_dir: Path) -> Iterator[tuple[Archive, Contents]]:
    """The archive validated, unpacked into <data>/archives/s/<id>/ (outside the project tree) and its contents
    checked; the staging tree is removed afterwards (whatever was moved into place from it stays)."""
    base = Path(data_dir) / "archives" / "s"
    base.mkdir(parents=True, exist_ok=True)
    staging = base / uuid.uuid4().hex[:12]
    staging.mkdir()
    try:
        archive = validate_archive(path, extract_to=staging)
        yield archive, check_contents(Path(root), archive, staging)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


# ---------------------------------------------------------------- the plan
@dataclass
class Plan:
    write: list[tuple[str, Path]] = field(default_factory=list)              # single files: (archive name, target)
    folders: dict[str, tuple[Path, list[str]]] = field(default_factory=dict)  # run / scene folder -> (target, names)
    skip: list[str] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    observations: list[dict] = field(default_factory=list)                   # to insert
    observations_skipped: int = 0

    @property
    def files(self) -> int:
        return len(self.write) + sum(len(names) for _, names in self.folders.values())


def _target(root: Path, name: str) -> Path:
    parts = name.split("/")
    if parts[0] == "experiments":
        return xp.folder(root) / parts[1]
    if parts[0] == "runs":
        return for_root(root).runs / Path(*parts[1:])
    if parts[0] in ("raw", "scenes", "cache", "datasets"):
        storage = for_root(root)
        return getattr(storage, parts[0]) / Path(*parts[1:])
    raise ArchiveError("not_allowed", "No target for an entry", {"name": name})


def _shown(root: Path, target: Path) -> str:
    return target.relative_to(root).as_posix() if target.is_relative_to(root) else target.name


def _same_file(target: Path, sha: str) -> bool:
    return target.is_file() and not target.is_symlink() and sha256_file(target) == sha


def _same_folder(folder: Path, names: list[str], prefix: str, listed: dict) -> bool:
    here = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file() or p.is_symlink()}
    theirs = {n[len(prefix) + 1:]: listed[n]["sha256"] for n in names}
    return set(here) == set(theirs) and all(_same_file(here[r], sha) for r, sha in theirs.items())


def plan_import(root: Path, db: Database, archive: Archive, contents: Contents) -> Plan:
    """What the import would write, skip or refuse (conflicts); nothing is written."""
    root = Path(root)
    area = archive.record["project"]["area"]
    plan = Plan()
    listed = archive.listed
    whole = {**{p: n for p, n in _groups(archive.names, "runs/", 3).items()}, **contents.scenes}
    for prefix, names in sorted(whole.items()):              # run folders and scene variants: whole or nothing
        folder = _target(root, prefix + "/x").parent
        if not folder.exists():
            plan.folders[prefix] = (folder, names)
        elif folder.is_dir() and _same_folder(folder, names, prefix, listed):
            plan.skip += names
        else:
            plan.conflicts.append({"item": prefix, "target": _shown(root, folder), "code": "folder_differs",
                                   "reason": "a folder of this id exists with other files (runs and scene builds "
                                   "are immutable: never changed in place)"})
    for key, pair in sorted(contents.cache.items()):         # a cache entry: both files or none
        targets = [(n, _target(root, n)) for n in pair]
        if not any(t.exists() for _, t in targets):
            plan.write += targets
        elif all(_same_file(t, listed[n]["sha256"]) for n, t in targets):
            plan.skip += pair
        else:
            plan.conflicts.append({"item": f"cache/pathgain/{key[:2]}/{key}", "target": _shown(root, targets[0][1]),
                                   "code": "cache_differs",
                                   "reason": "this path-gain entry exists with another content"})
    for name in archive.names:                               # single files
        if name in ("EXPORT.json", "database.json") or name.startswith(("photos/", "runs/", "scenes/", "cache/")):
            continue
        target = _target(root, name)
        if not target.exists():
            plan.write.append((name, target))
        elif _same_file(target, listed[name]["sha256"]):
            plan.skip.append(name)
        else:
            plan.conflicts.append({"item": name, "target": _shown(root, target), "code": "file_differs",
                                   "reason": "exists with another content"})
    with db.session() as s:                                  # observations: one per building and area
        from bns_studio.services.areas import area_row_id

        for o in contents.observations:
            sa_id = area_row_id(s, o.get("_area", area))
            here_o = s.scalar(select(m.BuildingObservation).where(m.BuildingObservation.study_area_id == sa_id,
                          m.BuildingObservation.building_key == o["building_key"])) if sa_id else None
            if here_o is None:
                plan.observations.append(o)
                continue
            ours = _row_dict(here_o, OBSERVATION_FIELDS)
            if all(ours[k] == o.get(k) for k in OBSERVATION_FIELDS if k != "status"):
                plan.observations_skipped += 1
            else:
                plan.conflicts.append({"item": f"observation {o['building_key']}", "target": "database",
                                       "code": "observation_differs",
                                       "reason": "this building has another observation here"})
    _project_conflicts(db, archive, plan)
    for target in [t for _, t in plan.write] + [t for t, _ in plan.folders.values()]:
        if any(p.is_symlink() for p in (target, *target.parents)):
            plan.conflicts.append({"item": target.name, "target": _shown(root, target), "code": "file_differs",
                                   "reason": "Symbolic link in destination path"})
    return plan


# ---------------------------------------------------------------- moving into place, and back
def _mkdirs(folder: Path, made: list[Path]) -> None:
    missing = []
    p = folder
    while not p.exists():
        missing.append(p)
        p = p.parent
    for d in reversed(missing):
        try:
            d.mkdir()
        except FileExistsError:
            continue
        made.append(d)


def _appeared(target: Path) -> ArchiveError:
    return ArchiveError("conflicts", "A target appeared during the import; everything was rolled back",
                        {"target": target.name})


def _place_file(src: Path, target: Path, placed: list[Path], made: list[Path]) -> None:
    """`src` at `target`, which must not exist: a hard link (never replaces); on another volume, a copy next to the
    target linked (or created exclusively) into place."""
    _mkdirs(target.parent, made)
    try:
        os.link(src, target)
        placed.append(target)
        return
    except FileExistsError:
        raise _appeared(target) from None
    except OSError:
        pass
    tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex[:8]}.importing")
    try:
        shutil.copyfile(src, tmp)
        try:
            os.link(tmp, target)
        except FileExistsError:
            raise _appeared(target) from None
        except OSError:
            try:
                with open(target, "xb") as out, open(tmp, "rb") as f:
                    shutil.copyfileobj(f, out)
            except FileExistsError:
                raise _appeared(target) from None
        placed.append(target)
    finally:
        tmp.unlink(missing_ok=True)


def _place_folder(src: Path, target: Path, placed: list[Path], made: list[Path]) -> None:
    """The whole staged folder renamed into place (refused when the target exists: never merged into one)."""
    _mkdirs(target.parent, made)
    if target.exists():
        raise _appeared(target)
    try:
        os.rename(src, target)
    except FileExistsError:
        raise _appeared(target) from None
    except OSError:                                   # another volume: copied next to the target, then renamed
        tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex[:8]}.importing")
        shutil.copytree(src, tmp)
        try:
            os.rename(tmp, target)
        except OSError:
            shutil.rmtree(tmp, ignore_errors=True)
            raise _appeared(target) from None
    placed.append(target)


# entities the legacy importer makes from archive files that a rollback may remove (runs and their results are never
# deleted: migration 0005; a run the importer recorded keeps its folder)
ENTITIES = {"experiment": (m.Experiment, m.Experiment.id), "scene_build": (m.SceneBuild, m.SceneBuild.id),
            "osm_snapshot": (m.OsmSnapshot, m.OsmSnapshot.id),
            "pathgain_cache": (m.PathgainCacheEntry, m.PathgainCacheEntry.key)}


def _entity_ids(s) -> dict[str, set[str]]:
    return {name: {str(i) for i in s.scalars(select(col))} for name, (_model, col) in ENTITIES.items()}


def _rel(root: Path, p: Path) -> str | None:
    try:
        return for_root(root).record_key(p.resolve())
    except ValueError:
        return None


def _rollback(root: Path, db: Database, store: ArtifactStore, placed: list[Path], made: list[Path],
              new_artifacts: list[str], mark: int, before: dict[str, set[str]], staging: Path,
              reason: str) -> list[str]:
    """Undo a failed import: the rows the legacy importer made from the placed files (import records after `mark`
    whose entity did not exist before), the placed files and folders, the folders made for them, the photographs
    published. A run the importer already recorded stays with its folder (runs are never deleted). Returns the kept
    run folders (relative paths)."""
    rels = {p: _rel(root, p) for p in placed}
    with db.session() as s:
        recs = list(s.scalars(select(m.ImportRecord).where(m.ImportRecord.id > mark)))
    under = {p: [r for r in recs if rel and (r.path == rel or r.path.startswith(rel + "/"))] for p, rel in rels.items()}
    kept = [p for p, rs in under.items() if any(r.entity == "run" and r.status == "imported" for r in rs)]
    removed: dict[str, int] = {}
    with db.session() as s:
        doomed: dict[str, set[str]] = {}
        drop_records = []
        for p, rs in under.items():
            if p in kept:
                continue
            for r in rs:
                drop_records.append(r.id)
                if r.status == "imported" and r.entity in ENTITIES and r.entity_id and \
                        r.entity_id not in before.get(r.entity, set()):
                    doomed.setdefault(r.entity, set()).add(r.entity_id)
        for entity, ids in doomed.items():
            model, col = ENTITIES[entity]
            s.execute(delete(model).where(col.in_(sorted(ids))))
            removed[entity] = len(ids)
        if drop_records:
            s.execute(delete(m.ImportRecord).where(m.ImportRecord.id.in_(drop_records)))
        publish(s, "data", "data.archive.import_rolled_back", None,
                payload={"reason": reason[:500], "rows_removed": removed, "files_removed": len(placed) - len(kept),
                         "runs_kept": [rels[p] for p in kept]})
    for p in reversed(placed):
        if p in kept:
            continue
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)
    for d in reversed(made):
        try:
            d.rmdir()                                 # only if empty (a kept run's folder keeps its parents)
        except OSError:
            pass
    for aid in new_artifacts:
        try:
            store.retire(aid, staging / ".rolled-back").unlink(missing_ok=True)
        except Exception:                             # noqa: BLE001 - best effort; the artifact stays recorded
            continue
    return [rels[p] or p.name for p in kept]


def _pending_path(data_dir: Path, sha: str) -> Path:
    return data_dir / "archives" / "pending" / f"{sha}.json"


def _provenance_missing(s, entity: str, ids: list[str], sha: str) -> list[str]:
    done = {a.entity_id for a in s.scalars(select(m.AuditLog).where(
        m.AuditLog.entity == entity, m.AuditLog.action == "import", m.AuditLog.entity_id.in_(ids)))
        if (a.diff or {}).get("archive_sha256") == sha}
    return [i for i in ids if i not in done]


def _record(db: Database, archive: Archive, plan: Plan, published: dict, runs: list[tuple[str, str]],
            experiments: list[str], written: list[str], provenance: dict) -> list[str]:
    """Observations, photographs and the provenance of the archive's imported runs and experiments, in one
    transaction (a failure leaves none of them; importing the archive again records them). Provenance is written
    once per record and archive."""
    from bns_studio.services.areas import area_row_id

    area = archive.record["project"]["area"]
    added = []
    with db.session() as s:
        # Each observation keeps its original scientific area key.
        for a in published.values():
            if s.get(m.Artifact, a.id) is None:
                s.add(m.Artifact(id=a.id, kind=a.kind, path=a.relative_path, filename=a.filename,
                                 media_type=a.media_type, bytes=a.bytes, sha256=a.sha256))
        s.flush()
        for o in plan.observations:
            observation_area = o.get("_area", area)
            sa_id = area_row_id(s, observation_area)
            if sa_id is None:
                raise ArchiveError("import_failed", "Observation area is not imported", {"area": observation_area})
            row = m.BuildingObservation(study_area_id=sa_id, **{k: o.get(k) for k in OBSERVATION_FIELDS},
                                        photo_artifact_id=published[o["photo"]].id if o.get("photo") else None)
            s.add(row)
            s.flush()
            added.append(row.id)
            publish(s, "dataset", "dataset.observation.imported", row.id, revision=row.revision,
                    payload={"area": observation_area, "building_id": row.building_key}, journal="building_observation",
                    audit={**provenance, "imported": "observation"}, action="import")
        rows = {r.id: r for r in s.scalars(select(m.Run).where(m.Run.run_key.in_([k for _, k in runs])))
                if (r.mode_folder, r.run_key) in set(runs)}
        for rid in _provenance_missing(s, "run", sorted(rows), archive.sha256):
            r = rows[rid]
            publish(s, "run", "run.imported_from_archive", r.id, payload={"run_key": r.run_key, **provenance},
                    audit={**provenance, "imported": "run"}, action="import")
        exps = {e.id: e for e in s.scalars(select(m.Experiment).where(m.Experiment.legacy_id.in_(experiments)))}
        for eid in _provenance_missing(s, "experiment", sorted(exps), archive.sha256):
            e = exps[eid]
            publish(s, "experiment", "experiment.imported_from_archive", e.id,
                    payload={"legacy_id": e.legacy_id, **provenance},
                    audit={**provenance, "imported": "experiment"}, action="import")
        if written or added or rows or exps:
            publish(s, "data", "data.archive.imported", archive.sha256,
                    payload={**provenance, "written": len(written), "skipped": len(plan.skip),
                             "observations": len(added)})
    return added


def _check_imported(db: Database, report, runs: list[tuple[str, str]], experiments: list[str]) -> None:
    """Every placed run and experiment has its database row (else the importer refused it: a failure)."""
    if report.state != "completed":
        raise ArchiveError("import_failed", f"The database import {report.state}: {report.error or ''}".strip(),
                           {"migration_id": report.migration_id})
    with db.session() as s:
        found = {(r.mode_folder, r.run_key) for r in s.scalars(select(m.Run).where(
            m.Run.run_key.in_([k for _, k in runs])))}
        exps = set(s.scalars(select(m.Experiment.legacy_id).where(m.Experiment.legacy_id.in_(experiments))))
    missing = [f"run {key}" for mode, key in runs if (mode, key) not in found] + \
              [f"experiment {e}" for e in experiments if e not in exps]
    if missing:
        raise ArchiveError("import_failed", "The database import did not take every imported record",
                           {"missing": missing[:20], "migration_id": report.migration_id})


def _project_conflicts(db, archive, plan):
    source = archive.database.get("project") or {}
    pid = source.get("id")
    if not pid:
        return
    try:
        uuid.UUID(pid)
    except (ValueError, TypeError, AttributeError) as exc:
        raise _schema("Invalid source project id") from exc
    with db.session() as s:
        project = s.get(m.Project, pid)
        if project is not None and (project.name != source.get("name")
                                    or project.description != source.get("description")
                                    or project.deleted_at or project.archived_at):
            plan.conflicts.append({"item": pid, "target": "project", "code": "file_differs",
                                   "reason": "Source project id already has different metadata or is inactive"})
        for view in archive_views(archive):
            area = view.record["project"]["area"]
            rows = list(s.scalars(select(m.StudyArea).where(m.StudyArea.name == area)))
            if any(row.project_id != pid for row in rows):
                plan.conflicts.append({"item": area, "target": "project", "code": "file_differs",
                                       "reason": "Study area already belongs to a different project"})
            for rec in view.record.get("experiments") or []:
                row = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == rec.get("experiment_id")))
                if row is not None and row.project_id != pid:
                    plan.conflicts.append({"item": row.legacy_id, "target": "database", "code": "file_differs",
                                           "reason": "Experiment belongs to a different project"})
            for rec in view.record.get("runs") or []:
                row = s.scalar(select(m.Run).where(m.Run.run_key == rec.get("run_id")))
                if row is not None and row.project_id != pid:
                    plan.conflicts.append({"item": row.run_key, "target": "database", "code": "file_differs",
                                           "reason": "Run belongs to a different project"})


def ensure_project_areas(root, db, archive):
    """Append missing definitions under the existing area lock, then attach source IDs before mirroring files.
    Additive records are retained on failure so retry can finish without changing historic IDs."""
    import yaml

    from bns.geospatial.study_area import area_entries
    from bns_studio.migration.importer import area_values
    from bns_studio.services import areas as sa

    storage = for_root(root)
    views = archive_views(archive)
    source = archive.database.get("project") or {}
    with sa.config_lock(root):
        existing = area_entries(storage.area_configs)
        missing = {}
        for view in views:
            name = view.record["project"]["area"]
            check_area(root, view)
            if name not in existing:
                missing[name] = view.record["project"]["config"]
        if missing:
            path = storage.user_area_config
            if path.is_symlink():
                raise ArchiveError("conflicts", "The user area configuration is a symbolic link")
            before = path.read_bytes() if path.exists() else None
            doc = yaml.safe_load(before.decode("utf-8")) if before else {}
            doc = doc or {}
            doc.setdefault("areas", {}).update(missing)
            path.parent.mkdir(parents=True, exist_ok=True)
            if before is not None:
                sa._exclusive_copy(before, storage.backups, "archive-area-" + archive.sha256[:12], ".yaml")
            sa.atomic_write(path, yaml.safe_dump(doc, allow_unicode=True, sort_keys=False).encode(),
                            unchanged_from=before, must_not_exist=before is None)
    with db.session() as s:
        pid = source.get("id")
        project = s.get(m.Project, pid) if pid else None
        if pid and project is None:
            if not isinstance(source.get("name"), str) or not source["name"].strip() or len(source["name"]) > 200:
                raise _schema("Invalid project name")
            project = m.Project(id=pid, name=source["name"], description=source.get("description") or "",
                                legacy_area=source.get("legacy_area"))
            s.add(project)
            s.flush()
        for view in views:
            name = view.record["project"]["area"]
            row = s.scalar(select(m.StudyArea).where(m.StudyArea.name == name).limit(1))
            if row is not None:
                continue
            if project is None:
                # Legacy single-area archives retain the existing natural-key import convention.
                project = s.scalar(select(m.Project).where(m.Project.legacy_area == name))
                if project is None:
                    project = m.Project(name=name, description="", legacy_area=name)
                    s.add(project)
                    s.flush()
            entry = view.record["project"]["config"]
            recorded = view.database.get("study_area") or {}
            values = area_values(name, validate_definition(name, entry), entry)
            if recorded.get("id") and pid:
                try:
                    uuid.UUID(recorded["id"])
                except (ValueError, TypeError, AttributeError) as exc:
                    raise _schema("Invalid study area id") from exc
                values["id"] = recorded["id"]
                for k in ("display_name", "description", "archived_at", "revised_from", "duplicated_from"):
                    values[k] = recorded.get(k)
            s.add(m.StudyArea(project_id=project.id, **values))
            s.flush()


def import_archive(root: Path, db: Database, store: ArtifactStore, path: Path, *, data_dir: Path,
                   wait: float = 120.0, display_name: str | None = None) -> dict:
    """Validate, check, plan; then (under the import lock) move into place, mirror into the database, record the
    observations, photographs and provenance (see the module docstring, step 4). Raises ArchiveError."""
    from bns_studio.migration import lock

    root = Path(root)
    with staged_archive(root, path, data_dir) as (archive, contents):
        plan = plan_import(root, db, archive, contents)
        if plan.conflicts:
            raise ArchiveError("conflicts", f"{len(plan.conflicts)} item(s) exist here with another content; nothing "
                               "was written", {"conflicts": plan.conflicts})
        try:
            with lock.import_lock(db.path, wait=wait):
                plan = plan_import(root, db, archive, contents)
                if plan.conflicts:
                    raise ArchiveError("conflicts", "Import targets changed; inspect again",
                                       {"conflicts": plan.conflicts})
                # Preserve a retry record before publishing any new configuration or payload.
                pending = _pending_path(data_dir, archive.sha256)
                if not pending.exists():
                    pending.parent.mkdir(parents=True, exist_ok=True)
                    with open(pending, "x", encoding="utf-8") as handle:
                        json.dump({"runs": [], "experiments": [], "state": "prepared"}, handle)
                ensure_project_areas(root, db, archive)
                return _import_into(root, db, store, archive, contents, plan, Path(data_dir), display_name)
        except lock.ImportBusy as exc:
            raise ArchiveError("busy", f"{exc}: nothing was written; import the archive again when the other import "
                               "has finished") from exc


def _import_into(root: Path, db: Database, store: ArtifactStore, archive: Archive, contents: Contents, plan: Plan,
                 data_dir: Path, display_name: str | None) -> dict:
    from bns_studio.database import uuid7
    from bns_studio.migration import importer
    from bns_studio.migration.report import Report

    staging = contents.staging
    provenance = {"archive": display_name or archive.path.name, "archive_sha256": archive.sha256,
                  "export_created_utc": archive.record.get("created_utc"),
                  "source_commit": archive.record.get("commit")}
    placed: list[Path] = []
    made: list[Path] = []
    new_artifacts: list[str] = []
    written: list[str] = []
    runs = [(p.split("/")[1], p.split("/")[2]) for p in plan.folders if p.startswith("runs/")]
    experiments = [n[len("experiments/"):-len(".json")] for n, _ in plan.write if n.startswith("experiments/")]
    pending = _pending_path(data_dir, archive.sha256)        # placed by an earlier attempt that did not finish
    if pending.is_file():
        try:
            earlier = json.loads(pending.read_text(encoding="utf-8"))
            runs += [tuple(r) for r in earlier.get("runs") or [] if tuple(r) not in runs]
            experiments += [e for e in earlier.get("experiments") or [] if e not in experiments]
        except (OSError, ValueError, TypeError):
            pass
    with db.session() as s:
        mark = int(s.scalar(select(func.max(m.ImportRecord.id))) or 0)
        before = _entity_ids(s)
    report = None
    try:
        for name, target in plan.write:
            _place_file(staging / name, target, placed, made)
            written.append(name)
        for prefix, (target, names) in plan.folders.items():
            _place_folder(staging / prefix, target, placed, made)
            written += names
        existing = {a.id for a in store.all()}
        published = {}
        for o in plan.observations:
            if o.get("photo") and o["photo"] not in published:
                ph = contents.photos[o["photo"]]
                staged = store.stage("photo", ph["filename"])
                shutil.copyfile(ph["file"], staged)
                a = store.publish(staged, ph["sha256"], media_type=ph["media_type"],
                                  meta={"width": ph["width"], "height": ph["height"], "metadata": PHOTO_NOTE})
                if a.id not in existing:
                    new_artifacts.append(a.id)
                    existing.add(a.id)
                published[o["photo"]] = a
        if placed:
            pending.parent.mkdir(parents=True, exist_ok=True)
            pending.write_text(json.dumps({"runs": runs, "experiments": experiments}), encoding="utf-8")
            report = Report(migration_id=uuid7(), root=str(root.resolve()), database=str(db.path))
            importer.run_import(root, db, data_dir / "migrations", report=report, backup_dir=data_dir / "backups")
            _check_imported(db, report, runs, experiments)
    except BaseException as exc:
        kept = _rollback(root, db, store, placed, made, new_artifacts, mark, before, staging,
                         f"{type(exc).__name__}: {exc}")
        # Keep the recovery marker: appended area definitions and project rows are not rolled back.
        if kept:
            raise ArchiveError("import_failed", f"The import failed ({type(exc).__name__}: {exc}) and was rolled "
                               "back, except the runs the database had already recorded (runs are never deleted): "
                               "import the archive again to complete it", {"kept": kept}) from exc
        raise
    try:
        added = _record(db, archive, plan, published, runs, experiments, written, provenance)
    except BaseException as exc:
        for aid in new_artifacts:
            try:
                store.retire(aid, staging / ".rolled-back").unlink(missing_ok=True)
            except Exception:                         # noqa: BLE001 - best effort
                continue
        raise ArchiveError("import_failed", f"The files and runs are imported, but the observations, photographs "
                           f"and provenance were not recorded ({type(exc).__name__}: {exc}): import the archive "
                           "again to complete it", {"written": len(written)}) from exc
    pending.unlink(missing_ok=True)
    out = {"archive": provenance["archive"], "sha256": archive.sha256, "area": archive.record["project"]["area"],
           "written": written, "skipped": plan.skip, "observations_added": len(added),
           "observations_skipped": plan.observations_skipped, "photos": len(published),
           "migration": {"id": report.migration_id, "state": report.state} if report else
           {"id": None, "state": "not_needed"},
           "scene_builds": archive.record.get("scene_builds"), "excluded": archive.record.get("excluded"),
           "provenance": provenance}
    if written or added:
        folder = data_dir / "archives" / "imports"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{archive.sha256[:12]}-"
                  f"{uuid.uuid4().hex[:6]}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False),
                                                             encoding="utf-8")
    return out


def stage_upload(data_dir: Path) -> Path:
    """A fresh path for an uploaded archive (outside every data folder; removed after the import)."""
    folder = Path(data_dir) / "archives" / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{uuid.uuid4().hex}{SUFFIX}"
