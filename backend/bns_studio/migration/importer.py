"""Non-destructive, idempotent import of the legacy data into the studio database.

What is read (never written, renamed or deleted; every file's SHA-256 goes into import_records):

  configs/study_area.yaml        one project per configured study area that has data (a built scene, an
                                 experiment or a run), and its study area (receiver and clip boxes in WGS84 as
                                 /api/v1/study-areas computes them)
  configs/scenarios.yaml         the five carrier presets (bns.app.carriers.presets) as technologies
  data/raw/osm/*.json            OSM snapshots with their .meta.json (source, query, time, bbox, licence)
  data/scenes/<area>/<variant>/  scene builds (fingerprint of bns.simulation.cache.scene_fingerprint, quality
                                 report, buildings.geojson) and every building with its height record as
                                 recorded (one building_height_history row, origin "import") and its WGS84 bounds
                                 in buildings_rtree
  outputs/experiments/           experiments (and .deleted/ ones, deleted=True), their radio profile, carriers
                                 (definition verbatim) and stations (carriers_mode "all" for carriers: null,
                                 "explicit" with one station_carriers row per stored StationCarrier)
  outputs/runs/*/*/              runs with a manifest (all four generations, manifest verbatim), their result
                                 index (grids, metrics, distributions, site plans); folders without a manifest are
                                 reported as incomplete and nothing is imported from them
  outputs/validation/*/          TR 38.901 comparisons (RMSE, mean error, n per model, band and LOS class)
  data/cache/pathgain/*/*.json   the path-gain cache index (the metadata as recorded; the npz is not re-hashed)
  configs/roadmap.yaml, docs/references.md, configs/radio_system.yaml: roadmap stages, the source registry and
                                 the parameters' source ids

Rules. A file whose path and SHA-256 were imported before is skipped. A changed experiment file is imported
again only if its database copy was not edited since the import (the experiment's revision and a hash of its
rebuilt configuration are recorded in the audit log at import); otherwise it is a conflict and left alone.
Runs, scene builds, OSM snapshots, validation results and cache entries are immutable records: a changed file
is reported as a conflict and never merged. Configuration mirrors (technologies, roadmap, registry, parameter
sources) follow their files. Nothing is invented for a missing or unreadable record: it is reported
("unsupported" or "error", with the reason). One transaction per entity (a run with its results, a scene with
its buildings); one "migration" event when the import finishes. Legacy app run folders (outputs/app_runs) are
adopted by the job manager, not here.

experiment_dict() rebuilds an experiment's JSON from the database; every import checks that it equals the
file it read (keys a legacy file omitted are recorded in the import's audit row and left out again while the
value is still the default), and refuses the experiment otherwise.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import logging
import math
import re
import tempfile
import threading
import time
import traceback
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import MISSING, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.orm import Session

from bns.app import carriers as ca
from bns.app import experiments as xp
from bns.app import results
from bns.app import workspace as ws
from bns.app.area_statistics import display_category
from bns.geospatial import sites
from bns.geospatial.osm_source import LICENCE as OSM_LICENCE
from bns.geospatial.study_area import StudyArea as AreaConfig
from bns.geospatial.study_area import load_area_configs
from bns.simulation.cache import scene_fingerprint
from bns.simulation.experiment import load_scenarios
from bns.storage import for_root
from bns_studio.api import runs as runs_api
from bns_studio.api.catalog import raw_unit
from bns_studio.api.common import densified_box, finite, proj_string, to_wgs84
from bns_studio.database import Database, upgrade, uuid7
from bns_studio.database import models as m
from bns_studio.database.events import publish
from bns_studio.migration.discover import discover, generation
from bns_studio.migration.report import Report, now

log = logging.getLogger("bns_studio.migration")
_LOCK = threading.Lock()        # one writer of legacy records at a time: a full import or import_run()

DISTRIBUTION_METRICS = ("sinr_db", "rate_bps")
VALIDATION_CLASSES = ("LOS", "NLOS", "all")
REGISTRY_ROW = re.compile(r"^\| `([A-Z0-9][A-Z0-9-]+)` \|")      # as tests/unit/test_references.py reads it
URL = re.compile(r"https?://[^\s|<>\]\)]+")
ROW_TABLES = ("projects", "study_areas", "osm_snapshots", "scene_builds", "buildings", "building_height_history",
              "buildings_rtree", "technologies", "radio_profiles", "experiments", "experiment_technologies",
              "stations", "station_carriers", "runs", "result_grids", "result_metrics", "result_distributions",
              "planning_results", "validation_results", "pathgain_cache", "roadmap_stages", "references",
              "parameter_sources", "import_records")


class RoundTripError(ValueError):
    """The database cannot hold the experiment exactly as the file records it."""


def _default(f) -> Any:
    if f.default is not MISSING:
        return f.default
    if f.default_factory is not MISSING:
        return f.default_factory()
    return MISSING


EXPERIMENT_FIELDS = [f.name for f in fields(xp.Experiment)]
CARRIER_FIELDS = [f.name for f in fields(ws.StationCarrier)]
EXPERIMENT_DEFAULTS = {f.name: _default(f) for f in fields(xp.Experiment) if _default(f) is not MISSING}
STATION_DEFAULTS = {f.name: _default(f) for f in fields(ws.Station) if _default(f) is not MISSING}
CARRIER_DEFAULTS = {f.name: _default(f) for f in fields(ws.StationCarrier) if _default(f) is not MISSING}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _plain(obj: Any) -> Any:
    """YAML values as JSON values (dates as ISO text)."""
    return json.loads(json.dumps(obj, default=lambda v: v.isoformat() if hasattr(v, "isoformat") else str(v)))


def canonical_sha(obj: Any) -> str:
    return _sha(json.dumps(_plain(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")


def _diff(a: Any, b: Any, path: str = "$", out: list[str] | None = None) -> list[str]:
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                out.append(f"{path}.{k} {'missing in the database copy' if k not in a else 'not in the file'}")
            else:
                _diff(a[k], b[k], f"{path}.{k}", out)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            _diff(x, y, f"{path}[{i}]", out)
    elif a != b:
        out.append(f"{path}: {a!r} != {b!r}")
    return out


def excluded_kind(tags: dict) -> str | None:
    """Monument, memorial or artwork when bns.geospatial.sites says the object is not a building (never a site)."""
    if not sites.is_structure_not_building(tags or {}):
        return None
    if tags.get("tourism") == "artwork":
        return "artwork"
    if tags.get("man_made") in ("monument", "obelisk") or tags.get("historic") == "monument":
        return "monument"
    if tags.get("memorial") or tags.get("historic") == "memorial":
        return "memorial"
    return f"historic:{tags.get('historic')}"[:32]


def _bounds(geometry: dict | None) -> tuple[float, float, float, float] | None:
    """(min_lon, max_lon, min_lat, max_lat) over every ring of a (Multi)Polygon."""
    coords: list = []

    def walk(c):
        if c and isinstance(c[0], (int, float)):
            coords.append(c)
        else:
            for x in c or []:
                walk(x)

    walk((geometry or {}).get("coordinates"))
    if not coords:
        return None
    lons, lats = [float(c[0]) for c in coords], [float(c[1]) for c in coords]
    return min(lons), max(lons), min(lats), max(lats)


def parse_registry(text_: str) -> tuple[list[dict], list[str]]:
    """Rows of the registry tables of docs/references.md (header-mapped), and what could not be read."""
    header, rows, problems = None, [], []
    for line in text_.splitlines():
        if line.startswith("| ID |"):
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            continue
        mt = REGISTRY_ROW.match(line)
        if not mt or header is None:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != len(header):
            problems.append(f"{mt.group(1)}: {len(cells)} cells, the table header has {len(header)}")
            continue
        col = dict(zip(header, cells, strict=True))
        doc = col.get("Document") or col.get("Reference") or col.get("Source") or ""
        url = URL.search(doc)
        rows.append({"key": mt.group(1), "title": doc, "url": url.group(0).rstrip(".,;") if url else None,
                     "clause": col.get("Used for"), "checked": col.get("Check"), "licence": col.get("Licence")})
    return rows, problems


# ---------------------------------------------------------------------------- experiments from the database
def _last_import_audit(s: Session, entity: str, entity_id: str) -> m.AuditLog | None:
    return s.scalar(select(m.AuditLog).where(m.AuditLog.entity == entity, m.AuditLog.entity_id == entity_id,
                                             m.AuditLog.action == "import").order_by(m.AuditLog.id.desc()).limit(1))


def _drop_absent(d: dict, keys, defaults: dict) -> dict:
    for k in keys or []:
        if k in d and k in defaults and d[k] == defaults[k]:
            del d[k]
    return d


def _carrier_dict(c: m.ExperimentTechnology) -> dict:
    """The stored carrier dict, with the indexed columns laid over it (they are what an editor changes)."""
    d = copy.deepcopy(dict(c.definition))
    d["id"] = c.carrier_key
    for k, v in (("label", c.label), ("frequency_hz", c.frequency_hz), ("bandwidth_hz", c.bandwidth_hz),
                 ("gas", c.gas)):
        if k in d and d[k] != v:
            d[k] = v
    for k, v, dflt in (("selected", c.selected, True), ("added", c.added, False), ("custom", c.custom, False)):
        if (k in d and d[k] != v) or (k not in d and v != dflt):
            d[k] = v
    return d


def _station_dict(st: m.Station, absent: dict) -> dict:
    d = {"station_id": st.station_key, "x": st.x_m, "y": st.y_m, "antenna_height_m": st.antenna_height_m,
         "mount": st.mount, "tx_power_dbm": st.tx_power_dbm, "pattern": st.pattern, "sectors": st.sectors,
         "azimuth_deg": st.azimuth_deg, "downtilt_deg": st.downtilt_deg, "building_id": st.building_key,
         "roof_height_m": st.roof_height_m, "height_category": st.height_category,
         "meets_site_rule": st.meets_site_rule, "enabled": st.enabled, "origin": st.origin,
         "antenna_position": st.antenna_position, "source_run": st.source_run, "carriers": None}
    if st.carriers_mode == "explicit":
        own = (absent.get("station_carriers") or {})
        d["carriers"] = [_drop_absent({"carrier_id": c.carrier_key, "tx_power_dbm": c.tx_power_dbm,
                                       "pattern": c.pattern, "sectors": c.sectors, "azimuth_deg": c.azimuth_deg,
                                       "downtilt_deg": c.downtilt_deg, "enabled": c.enabled},
                                      own.get(f"{st.station_key}/{c.carrier_key}"), CARRIER_DEFAULTS)
                         for c in st.carriers]
    return _drop_absent(d, (absent.get("stations") or {}).get(st.station_key), STATION_DEFAULTS)


def same_json(a: Any, b: Any) -> bool:
    """Equal as JSON, types included: 100 and 100.0, True and 1 differ (a value comparison would let them pass);
    key order does not matter."""
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def experiment_dict(s: Session, experiment_id: str) -> dict:
    """The experiment as bns.app.experiments stores it (outputs/experiments/<id>.json), rebuilt from the database.
    `experiment_id`: the database id or the legacy experiment id."""
    row = s.get(m.Experiment, experiment_id) or s.scalar(
        select(m.Experiment).where(m.Experiment.legacy_id == experiment_id))
    if row is None:
        raise KeyError(experiment_id)
    rp = s.get(m.RadioProfile, row.radio_profile_id) if row.radio_profile_id else None
    audit = _last_import_audit(s, "experiment", row.id)
    absent = ((audit.diff if audit else None) or {}).get("absent_keys") or {}
    out = {"experiment_id": row.legacy_id, "name": row.name, "area": row.area, "variant": row.variant,
           "profile": row.profile, "cell_size_m": row.cell_size_m, "rays_per_site": row.rays_per_site,
           "backend": row.backend, "rx_height_m": row.rx_height_m,
           "radio": copy.deepcopy(rp.radio) if rp else {},
           "carriers": [_carrier_dict(c) for c in row.carriers],
           "stations": [_station_dict(st, absent) for st in row.stations],
           "template": copy.deepcopy(rp.template) if rp else {},
           "created_utc": row.legacy_created_utc if row.legacy_created_utc is not None else "",
           "modified_utc": row.legacy_modified_utc if row.legacy_modified_utc is not None else "",
           "origin": copy.deepcopy(row.origin), "notes": row.notes, "schema": row.schema_version}
    return _drop_absent(out, absent.get("experiment"), EXPERIMENT_DEFAULTS)


# ---------------------------------------------------------------------------- the importer
@dataclass
class _Prev:
    sha256: str
    entity_id: str | None


class Importer:
    def __init__(self, root: Path, db: Database, report: Report, cancel: threading.Event | None = None):
        self.root = Path(root).resolve()
        self.db, self.r, self.cancel = db, report, cancel
        self.prev: dict[tuple[str, str | None], _Prev] = {}     # (path, entity) -> the last import of it
        self.areas: dict[str, AreaConfig] = {}
        self.area_rows: dict[str, tuple[str, str]] = {}         # area -> (project id, study area id)
        self.inv = None
        self._pending: list | None = None

    # ------------------------------------------------------------------ helpers
    def rel(self, path: Path) -> str:
        return for_root(self.root).record_key(Path(path).resolve())    # layout-independent (bns.storage)

    def cancelled(self) -> bool:
        return bool(self.cancel and self.cancel.is_set())

    def _later(self, fn: Callable, *args) -> None:
        """Report updates wait for the transaction's commit (a rolled-back import never appears as imported)."""
        if self._pending is None:
            fn(*args)
        else:
            self._pending.append((fn, args))

    @contextmanager
    def tx(self) -> Iterator[Session]:
        outer, self._pending = self._pending, []
        pending = self._pending
        try:
            with self.db.session() as s:
                yield s
        finally:
            self._pending = outer
        for fn, args in pending:
            fn(*args)

    def record(self, s: Session, path: str, sha: str | None, kind: str, entity: str | None, entity_id: str | None,
               status: str, message: str = "") -> None:
        s.add(m.ImportRecord(path=path, sha256=sha or "", kind=kind, entity=entity, entity_id=entity_id,
                             status=status, message=message, migration_id=self.r.migration_id))
        self._later(self.r.checksum, path, sha, kind, status)

    def count(self, outcome: str, entity: str, n: int = 1) -> None:
        if n:
            self._later(self.r.count, outcome, entity, n)

    def issue(self, kind: str, message: str, path: str | None = None, entity: str | None = None) -> None:
        self._later(self.r.issue, kind, message, path, entity)

    def fail(self, kind: str, path: str, sha: str | None, file_kind: str, entity: str, message: str) -> None:
        """An unsupported or failed record, in its own small transaction (status unsupported | error)."""
        status = "unsupported" if kind == "unsupported" else "error"
        with self.tx() as s:
            self.record(s, path, sha, file_kind, entity, None, status, message)
            self.issue("unsupported" if kind == "unsupported" else "errors", message, path, entity)

    def audit(self, s: Session, entity: str, entity_id: str, revision: int | None, diff: dict) -> None:
        """The import of one entity in the audit log (with the revision it had) and the change journal."""
        s.add(m.AuditLog(entity=entity, entity_id=entity_id, action="import", revision=revision,
                         diff={"migration_id": self.r.migration_id, **diff}, actor="migration"))
        s.add(m.ChangeJournal(entity=entity, entity_id=entity_id, op="import", revision=revision))

    def seen(self, path: str, entity: str | None, sha: str) -> bool:
        p = self.prev.get((path, entity))
        return p is not None and p.sha256 == sha

    def _load_prev(self) -> None:
        with self.db.session() as s:
            last = (select(m.ImportRecord.path, m.ImportRecord.entity, func.max(m.ImportRecord.id).label("id"))
                    .where(m.ImportRecord.status == "imported")
                    .group_by(m.ImportRecord.path, m.ImportRecord.entity).subquery())
            q = select(m.ImportRecord.path, m.ImportRecord.entity, m.ImportRecord.sha256, m.ImportRecord.entity_id) \
                .join(last, m.ImportRecord.id == last.c.id)
            self.prev = {(p, e): _Prev(sha, eid) for p, e, sha, eid in s.execute(q)}

    # ------------------------------------------------------------------ driver
    def run(self) -> Report:
        t0 = time.perf_counter()
        phases = [("discover", self.discover), ("study_areas", self.study_areas), ("technologies", self.technologies),
                  ("osm_snapshots", self.osm_snapshots), ("scenes", self.scenes), ("experiments", self.experiments),
                  ("runs", self.runs), ("job_links", self.job_links), ("validation", self.validations),
                  ("pathgain_cache", self.pathgain_cache),
                  ("roadmap", self.roadmap), ("references", self.references),
                  ("parameter_sources", self.parameter_sources)]
        try:
            self._load_prev()
            for name, fn in phases:
                if self.cancelled():
                    self.r.state = "interrupted"
                    self.r.warn(f"interrupted before {name} (the server stopped); run the import again to finish")
                    break
                self._phase(name, fn)
            else:
                self.r.state = "completed"
        except Exception as exc:                       # the driver itself failed (database unreachable, ...)
            self.r.state, self.r.error = "failed", f"{type(exc).__name__}: {exc}"
            log.exception("legacy import %s failed", self.r.migration_id)
        finally:
            self.r.set_phase(None)
            self._finish(time.perf_counter() - t0)
        return self.r

    def _phase(self, name: str, fn: Callable[[], None]) -> None:
        self.r.set_phase(name)
        t = time.perf_counter()
        try:
            fn()
        except Exception as exc:
            log.exception("legacy import %s: phase %s failed", self.r.migration_id, name)
            self.r.issue("errors", f"phase {name} stopped: {type(exc).__name__}: {exc}", None, name)
            self.r.warn(traceback.format_exc(limit=3).strip().splitlines()[-1])
        self.r.timing(name, time.perf_counter() - t)

    def _finish(self, seconds: float) -> None:
        try:
            with self.db.session() as s:
                self.r.rows = {t: int(s.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar() or 0) for t in ROW_TABLES}
                snap = self.r.snapshot(checksums=False)
                publish(s, "migration", self.r.state, self.r.migration_id, payload={
                    "state": self.r.state, "dry_run": self.r.dry_run, "imported": sum(snap["imported"].values()),
                    "updated": sum(snap["updated"].values()), "skipped": sum(snap["skipped"].values()),
                    "conflicts": len(snap["conflicts"]), "unsupported": len(snap["unsupported"]),
                    "errors": len(snap["errors"]), "missing_artifacts": len(snap["missing_artifacts"]),
                    "warnings": len(snap["warnings"])})
        except Exception as exc:
            log.exception("legacy import %s: could not record the finish", self.r.migration_id)
            self.r.warn(f"the finish event could not be recorded: {exc}")
        self.r.finished_at, self.r.seconds = now(), round(seconds, 3)

    # ------------------------------------------------------------------ jobs
    def job_links(self) -> None:
        """Jobs adopted from legacy run folders (or finished while no importer existed) that recorded the run they
        wrote get the imported run linked; a job whose run folder lost its manifest stays unlinked."""
        with self.db.session() as s:
            pairs = s.execute(select(m.Job.id, m.Run.id).join(m.Run, m.Run.run_key == m.Job.output_run_key)
                              .where(m.Job.run_id.is_(None))).all()
            for job_id, run_id in pairs:
                job = s.get(m.Job, job_id)
                job.run_id = run_id
                s.flush()                               # revision + 1 (optimistic version)
                s.add(m.JobEvent(job_id=job_id, type="run_linked", payload={"run_id": run_id, "by": "import"}))
                publish(s, "job", "job.run_linked", job_id, revision=job.revision, payload={"run_id": run_id})
        if pairs:
            self.r.count("updated", "job_links", len(pairs))

    # ------------------------------------------------------------------ discovery
    def discover(self) -> None:
        self.inv = inv = discover(self.root)
        cache = for_root(self.root).pathgain_cache
        exp_dir = for_root(self.root).experiments
        self.r.discovered = {
            "experiments": len(inv.experiments), "deleted_experiments": len(inv.deleted_experiments),
            "runs_with_manifest": len(inv.runs), "incomplete_run_folders": len(inv.incomplete_runs),
            "validation_folders": len(list((for_root(self.root).validation).glob("*/summary.json"))),
            "scenes": len(inv.scenes),
            "osm_snapshots": sum(len(list((d / "osm").glob("*.meta.json"))) for d in for_root(self.root).raw_dirs),
            "pathgain_metadata": len(list(cache.glob("*/*.json"))), "pathgain_entries": inv.pathgain_cache["entries"],
            "other_result_folders": len(inv.other_result_folders),
            "app_run_folders": sum(inv.app_runs.values()) if inv.app_runs else 0}
        for r in inv.incomplete_runs:
            self.r.missing(r["path"], "manifest.json (run folder without a manifest: nothing imported)",
                           r["files_present"])
        for r in inv.runs:
            for name in r.missing:
                self.r.missing(r.path, f"{name} (the manifest is imported; results that need it are not)")
        for w in inv.warnings:
            if "no manifest.json" not in w:
                self.r.warn(w)
        if inv.app_runs:
            self.r.note(f"outputs/app_runs: {inv.app_runs.get('workspace', 0)} workspace and "
                        f"{inv.app_runs.get('script', 0)} script run-control folders are adopted as jobs by the job "
                        "manager, not by this import")
        if inv.other_result_folders:
            self.r.note("result folders of other experiments (convergence, height sensitivity, Phase 0) are not "
                        f"runs and are not imported: {', '.join(inv.other_result_folders)}")
        if not exp_dir.exists():
            self.r.note("outputs/experiments does not exist")

    def _areas_with_data(self) -> set[str]:
        found = {p.parent.parent.name for p in (for_root(self.root).scenes).glob("*/*/scene.xml")}
        for p in [*(for_root(self.root).experiments).glob("*.json"),
                  *(for_root(self.root).experiments / ".deleted").glob("*.json")]:
            try:
                found.add(str(json.loads(p.read_text(encoding="utf-8")).get("area")))
            except (OSError, ValueError, AttributeError):
                continue
        for r in self.inv.runs if self.inv else []:
            try:
                area = (json.loads((self.root / r.manifest.path).read_text(encoding="utf-8")).get("area") or {})
                found.add(str(area.get("name")))
            except (OSError, ValueError, AttributeError):
                continue
        return found

    # ------------------------------------------------------------------ study areas and projects
    def _area_values(self, name: str, a: AreaConfig, entry: dict) -> dict:
        return area_values(name, a, entry)

    def study_areas(self) -> None:
        """Projects from the study areas of the workspace: the research configuration, then (outside the
        repository's own layout) the workspace's user areas (bns.storage); each keeps its own file as source."""
        files = [p for p in for_root(self.root).area_configs if p.is_file()]
        if not files:
            self.r.issue("unsupported", "no configs/study_area.yaml: no project can be imported", None, "study_area")
            return
        self.areas = load_area_configs(self.root)
        with_data = self._areas_with_data()
        for path in files:
            self._study_areas_of(path, with_data)

    def _study_areas_of(self, path: Path, with_data: set[str]) -> None:
        raw = path.read_bytes()
        cfg_sha, cfg_rel = _sha(raw), self.rel(path)
        entries = (yaml.safe_load(raw.decode("utf-8")) or {}).get("areas") or {}
        for name, a in ((n, self.areas[n]) for n in entries):
            if name not in with_data:
                self.r.note(f"study area {name}: configured, but no scene, experiment or run: no project imported")
                continue
            values = self._area_values(name, a, entries.get(name) or {})
            content = canonical_sha(values)
            key = f"{cfg_rel}#areas/{name}"
            try:
                with self.tx() as s:
                    self._study_area(s, key, name, a, values, content, cfg_sha)
            except Exception as exc:
                log.exception("study area %s", name)
                self.fail("errors", key, content, "study_area_config", "study_area", f"{type(exc).__name__}: {exc}")

    def _study_area(self, s: Session, key: str, name: str, a: AreaConfig, values: dict, content: str,
                    cfg_sha: str) -> None:
        project = s.scalar(select(m.Project).where(m.Project.legacy_area == name))
        if project is None:                         # an area the user attached to a project of their own
            project = s.scalar(select(m.Project).join(m.StudyArea, m.StudyArea.project_id == m.Project.id)
                               .where(m.StudyArea.name == name).limit(1))
        if project is None:
            if (key, "project") in self.prev:
                self.record(s, key, content, "study_area_config", "project", None, "conflict",
                            "the project was deleted in the studio after its import; not created again")
                self.issue("conflicts", f"project {name}: deleted in the studio after its import; not created again",
                           key, "project")
                return
            project = m.Project(name=name, description=" ".join(a.description.split()), legacy_area=name)
            s.add(project)
            s.flush()
            self.audit(s, "project", project.id, project.revision, {"path": key, "sha256": content})
            self.record(s, key, content, "study_area_config", "project", project.id, "imported")
            self.count("imported", "project")
        else:
            self.record(s, key, content, "study_area_config", "project", project.id, "skipped",
                        "project exists (projects are created once; their name and description are the user's)")
            self.count("skipped", "project")
        row = s.scalar(select(m.StudyArea).where(m.StudyArea.project_id == project.id, m.StudyArea.name == name))
        if row is None:
            row = m.StudyArea(project_id=project.id, config_sha256=cfg_sha, **values)
            s.add(row)
            s.flush()
            self.audit(s, "study_area", row.id, row.revision, {"path": key, "sha256": content,
                                                               "content_sha256": content})
            self.record(s, key, content, "study_area_config", "study_area", row.id, "imported")
            self.count("imported", "study_area")
        elif self.seen(key, "study_area", content):
            self.record(s, key, content, "study_area_config", "study_area", row.id, "skipped")
            self.count("skipped", "study_area")
        elif self._edited(s, "study_area", row.id, row.revision, canonical_sha(self._area_row_values(row))):
            self.record(s, key, content, "study_area_config", "study_area", row.id, "conflict",
                        "configs/study_area.yaml changed and the study area was edited in the studio; left alone")
            self.issue("conflicts", f"study area {name}: changed in configs/study_area.yaml and edited in the studio; "
                       "the database copy is left alone", key, "study_area")
        else:
            for k, v in values.items():
                setattr(row, k, v)
            row.config_sha256 = cfg_sha
            s.flush()
            self.audit(s, "study_area", row.id, row.revision, {"path": key, "sha256": content,
                                                               "content_sha256": content})
            self.record(s, key, content, "study_area_config", "study_area", row.id, "imported",
                        "updated from the changed configs/study_area.yaml")
            self.count("updated", "study_area")
        self.area_rows[name] = (project.id, row.id)

    @staticmethod
    def _area_row_values(row: m.StudyArea) -> dict:
        return {k: getattr(row, k) for k in ("name", "role", "approved", "geometry_geojson", "clip_geojson",
                                              "shape_kind", "shape_params", "local_crs", "center_lat", "center_lon",
                                              "area_m2", "margin_m", "snapshot", "primary_variant", "source")}

    def _edited(self, s: Session, entity: str, entity_id: str, revision: int, content_sha: str) -> bool:
        """Changed in the database since its last import: another revision, or other content than imported."""
        a = _last_import_audit(s, entity, entity_id)
        if a is None:
            return True                                 # created in the studio, never imported
        return a.revision != revision or (a.diff or {}).get("content_sha256") != content_sha

    # ------------------------------------------------------------------ technologies
    def technologies(self) -> None:
        sources = {sc["id"]: [str(x) for x in sc.get("sources") or []] for sc in load_scenarios(self.root)}
        with self.tx() as s:
            for c in ca.presets(self.root):
                values = {"key": c["id"], "label": c["label"], "generation": ws.generation(c),
                          "frequency_hz": float(c["frequency_hz"]), "bandwidth_hz": float(c["bandwidth_hz"]),
                          "status": c.get("status", ""), "is_preset": True, "sources": sources.get(c["id"], []),
                          "definition": c}
                content = canonical_sha(values)
                key = f"configs/scenarios.yaml#scenarios/{c['id']}"
                row = s.scalar(select(m.Technology).where(m.Technology.key == c["id"]))
                if row is None:
                    row = m.Technology(**values)
                    s.add(row)
                    s.flush()
                    self.record(s, key, content, "scenario_config", "technology", row.id, "imported")
                    self.count("imported", "technology")
                elif self.seen(key, "technology", content):
                    self.record(s, key, content, "scenario_config", "technology", row.id, "skipped")
                    self.count("skipped", "technology")
                elif not row.is_preset:
                    self.record(s, key, content, "scenario_config", "technology", row.id, "conflict",
                                "a custom technology has the preset's key")
                    self.issue("conflicts", f"technology {c['id']}: a custom technology has this preset's key",
                               key, "technology")
                else:                                   # a mirror of configs/scenarios.yaml: follows the file
                    for k, v in values.items():
                        setattr(row, k, v)
                    self.record(s, key, content, "scenario_config", "technology", row.id, "imported",
                                "updated from the changed configs/scenarios.yaml")
                    self.count("updated", "technology")

    # ------------------------------------------------------------------ OSM snapshots
    def _area_for_snapshot(self, name: str) -> str | None:
        if name in self.area_rows:
            return self.area_rows[name][1]
        for area, (_, sa_id) in self.area_rows.items():
            if self.areas.get(area) and self.areas[area].snapshot == name:
                return sa_id
        return None

    def osm_snapshots(self) -> None:
        """Snapshots of the workspace's raw folder, then of the committed research data (bns.storage)."""
        for base in for_root(self.root).raw_dirs:
            self._osm_snapshots_in(base / "osm")

    def _osm_snapshots_in(self, folder: Path) -> None:
        metas = sorted(folder.glob("*.meta.json"))
        named = {p.name.removesuffix(".meta.json") for p in metas}
        for p in sorted(folder.glob("*.json")):
            if not p.name.endswith(".meta.json") and p.stem not in named:
                self.fail("unsupported", self.rel(p), _sha(p.read_bytes()), "osm_snapshot", "osm_snapshot",
                          "snapshot without a .meta.json: its source and time are not recorded")
        for meta_path in metas:
            name = meta_path.name.removesuffix(".meta.json")
            data_path = meta_path.with_name(f"{name}.json")
            meta_raw = meta_path.read_bytes()
            meta_rel, meta_sha = self.rel(meta_path), _sha(meta_raw)
            if not data_path.is_file():
                self.r.missing(self.rel(data_path), "OSM snapshot named by its .meta.json")
                self.fail("unsupported", meta_rel, meta_sha, "osm_meta", "osm_snapshot", "the snapshot file is missing")
                continue
            data_rel, data_sha = self.rel(data_path), _sha(data_path.read_bytes())
            try:
                meta = json.loads(meta_raw.decode("utf-8"))
            except ValueError as exc:
                self.fail("errors", meta_rel, meta_sha, "osm_meta", "osm_snapshot", f"unreadable metadata: {exc}")
                continue
            if meta.get("sha256") and meta["sha256"] != data_sha:
                self.fail("errors", data_rel, data_sha, "osm_snapshot", "osm_snapshot",
                          f"the snapshot's SHA-256 differs from the one its metadata records ({meta['sha256']}): "
                          "raw data is immutable; not imported")
                continue
            with self.tx() as s:
                row = s.scalar(select(m.OsmSnapshot).where(m.OsmSnapshot.name == name))
                if row is not None:
                    ok = {data_rel: row.sha256 == data_sha,
                          meta_rel: (meta_rel, "osm_snapshot") not in self.prev
                          or self.seen(meta_rel, "osm_snapshot", meta_sha)}
                    for rel, sha, kind in ((data_rel, data_sha, "osm_snapshot"), (meta_rel, meta_sha, "osm_meta")):
                        self.record(s, rel, sha, kind, "osm_snapshot", row.id, "skipped" if ok[rel] else "conflict",
                                    "" if ok[rel] else "raw snapshots are immutable: changed since the import; "
                                    "not merged")
                    if all(ok.values()):
                        self.count("skipped", "osm_snapshot")
                    else:
                        self.issue("conflicts", f"OSM snapshot {name}: changed since its import (raw data is "
                                   f"immutable): {', '.join(r for r, v in ok.items() if not v)}; not merged",
                                   data_rel, "osm_snapshot")
                    continue
                if not meta.get("licence"):
                    self._later(self.r.warn, f"{meta_rel}: no licence recorded; the OSM licence of the download "
                                f"code is stored ({OSM_LICENCE})")
                row = m.OsmSnapshot(study_area_id=self._area_for_snapshot(name), name=name,
                                    source="overpass" if meta.get("endpoint") else "file",
                                    endpoint=meta.get("endpoint"), query=meta.get("query"),
                                    fetched_at=meta.get("fetched_utc"), bbox=meta.get("bbox_south_west_north_east"),
                                    sha256=data_sha, path=data_rel, license_note=meta.get("licence") or OSM_LICENCE)
                s.add(row)
                s.flush()
                self.audit(s, "osm_snapshot", row.id, None, {"path": data_rel, "sha256": data_sha})
                self.record(s, data_rel, data_sha, "osm_snapshot", "osm_snapshot", row.id, "imported")
                self.record(s, meta_rel, meta_sha, "osm_meta", "osm_snapshot", row.id, "imported")
                self.count("imported", "osm_snapshot")

    # ------------------------------------------------------------------ scenes and buildings
    def scenes(self) -> None:
        found = sorted((for_root(self.root).scenes).glob("*/*/scene.xml"))
        for i, scene_xml in enumerate(found):
            if self.cancelled():
                return
            self.r.set_phase(f"scenes ({i + 1}/{len(found)})")
            folder = scene_xml.parent
            area, variant = folder.parent.name, folder.name
            try:
                self._scene(folder, area, variant)
            except Exception as exc:
                log.exception("scene %s/%s", area, variant)
                self.fail("errors", self.rel(scene_xml), None, "scene", "scene_build", f"{type(exc).__name__}: {exc}")

    def _scene(self, folder: Path, area: str, variant: str) -> None:
        xml_rel = self.rel(folder / "scene.xml")
        files = {}
        for name, kind in (("scene.xml", "scene"), ("buildings.geojson", "buildings"),
                           ("quality_report.json", "quality_report"), ("scene_meta.json", "scene_meta")):
            p = folder / name
            if p.is_file():
                raw = p.read_bytes()
                files[kind] = (self.rel(p), _sha(raw), raw)
        if area not in self.area_rows:
            self.fail("unsupported", xml_rel, files["scene"][1], "scene", "scene_build",
                      f"study area {area!r} is not configured (or has no project): the scene cannot be attached")
            return
        for name, kind in (("buildings.geojson", "buildings"), ("quality_report.json", "quality_report")):
            if kind not in files:
                self.r.missing(f"{self.rel(folder)}/{name}", f"{name} of the built scene")
        fingerprint = scene_fingerprint(folder)
        sa_id = self.area_rows[area][1]
        with self.tx() as s:
            row = s.scalar(select(m.SceneBuild).where(m.SceneBuild.study_area_id == sa_id,
                                                      m.SceneBuild.variant == variant))
            if row is not None:
                changed = {rel for kind, (rel, sha, _) in files.items()
                           if (rel, "scene_build") in self.prev and not self.seen(rel, "scene_build", sha)}
                if row.scene_fingerprint != fingerprint:
                    changed.add(xml_rel)
                if "buildings" in files and row.buildings_sha256 != files["buildings"][1]:
                    changed.add(files["buildings"][0])
                for kind, (rel, sha, _) in files.items():
                    self.record(s, rel, sha, kind, "scene_build", row.id, "conflict" if rel in changed else "skipped",
                                "scene builds are immutable records: changed since the import; not merged"
                                if rel in changed else "")
                if changed:
                    self.issue("conflicts", f"scene {area}/{variant} changed since its import (rebuilt?): "
                               f"{', '.join(sorted(changed))}. Not merged: the imported buildings stay",
                               xml_rel, "scene_build")
                else:
                    self.count("skipped", "scene_build")
                return
            quality, replaced = None, []
            if "quality_report" in files:
                quality, replaced = finite(json.loads(files["quality_report"][2].decode("utf-8")))
                if replaced:
                    self._later(self.r.warn, f"{files['quality_report'][0]}: non-finite numbers (not JSON) stored as "
                                f"null, as /quality shows them: {', '.join(replaced)}")
            snapshot_id = None
            if "scene_meta" in files:
                meta = json.loads(files["scene_meta"][2].decode("utf-8"))   # json reads its bare Infinity
                if meta.get("osm_snapshot_sha256"):
                    snapshot_id = s.scalar(select(m.OsmSnapshot.id).where(
                        m.OsmSnapshot.sha256 == meta["osm_snapshot_sha256"]))
            features = []
            if "buildings" in files:
                features = json.loads(files["buildings"][2].decode("utf-8")).get("features") or []
            row = m.SceneBuild(study_area_id=sa_id, osm_snapshot_id=snapshot_id, variant=variant,
                               scene_path=self.rel(folder), scene_fingerprint=fingerprint, quality_report=quality,
                               building_count=len(features), buildings_sha256=files.get("buildings", (None, None))[1])
            s.add(row)
            s.flush()
            t = time.perf_counter()
            # building_count is the scene's (the file's features); rows not indexed are reported
            n, left_out = self._buildings(s, row.id, features, files.get("buildings", ("", ""))[0])
            self.audit(s, "scene_build", row.id, None, {"path": xml_rel, "scene_fingerprint": fingerprint,
                                                         "buildings_indexed": n, "buildings_not_indexed": left_out})
            for kind, (rel, sha, _) in files.items():
                self.record(s, rel, sha, kind, "scene_build", row.id, "imported")
            self.count("imported", "scene_build")
            self.count("imported", "building", n)
            self._later(self.r.timing, f"buildings {area}/{variant} ({n})", time.perf_counter() - t)

    def _buildings(self, s: Session, scene_build_id: str, features: list, rel: str) -> tuple[int, int]:
        """Footprints, height records and R*Tree bounds in three bulk inserts; (inserted, left out). Footprints that
        share a building id (pieces of one split building in scenes built before the '#p' suffixes) are numbered
        0, 1, ... in file order (`piece`); every recorded value is kept as recorded."""
        next_id = int(s.scalar(select(func.max(m.Building.id))) or 0) + 1
        stamp = now()
        pieces: dict[str, int] = defaultdict(int)
        rows, history, boxes, left_out = [], [], [], []
        for f in features:
            p = f.get("properties") or {}
            key = p.get("building_id")
            if key is None or p.get("height_category") is None:
                left_out.append(str(key))
                continue
            piece = pieces[str(key)]
            pieces[str(key)] += 1
            bounds = _bounds(f.get("geometry"))
            bid = next_id + len(rows)
            rows.append({"id": bid, "uuid": uuid7(), "scene_build_id": scene_build_id, "building_key": str(key),
                         "piece": piece, "footprint_geojson": f.get("geometry"),
                         "footprint_area_m2": p.get("footprint_area_m2"), "height_m": p.get("height_m"),
                         "height_category": p["height_category"], "height_source": p.get("height_source"),
                         "display_category": display_category(p), "structure_tags": p.get("structure_tags"),
                         "excluded_kind": excluded_kind(p.get("structure_tags") or {})})
            history.append({"id": uuid7(), "building_id": bid, "height_m": p.get("height_m"),
                            "category": p["height_category"], "source": p.get("height_source"),
                            "method": p.get("height_method"), "reference": p.get("height_reference"),
                            "uncertainty_m": p.get("height_uncertainty_m"),
                            "alternatives": p.get("height_alternatives") if p.get("height_alternatives") is not None
                            else [], "warnings": p.get("height_warnings") if p.get("height_warnings") is not None
                            else [], "original_height_tag": p.get("original_height_tag"),
                            "original_levels_tag": p.get("original_levels_tag"),
                            "height_conflict": p.get("height_conflict"), "origin": "import", "note": "",
                            "recorded_at": stamp})
            if bounds is not None:
                boxes.append({"id": bid, "a": bounds[0], "b": bounds[1], "c": bounds[2], "d": bounds[3]})
        if rows:
            s.execute(insert(m.Building), rows)
            s.execute(insert(m.BuildingHeightHistory), history)
        if boxes:
            s.execute(text("INSERT INTO buildings_rtree (id, min_lon, max_lon, min_lat, max_lat) "
                           "VALUES (:id, :a, :b, :c, :d)"), boxes)
        if left_out:
            self._later(self.r.issue, "unsupported", f"{len(left_out)} feature(s) without a building id or height "
                        f"category, not imported: {', '.join(left_out[:10])}", rel, "building")
        shared = sorted(k for k, n in pieces.items() if n > 1)
        if shared:
            self._later(self.r.note, f"{rel}: {len(shared)} building id(s) stand for several footprints (pieces of "
                        f"one split building, stored as pieces 0, 1, ...): {', '.join(shared[:10])}")
        return len(rows), len(left_out)

    # ------------------------------------------------------------------ experiments
    def experiments(self) -> None:
        exp_dir = for_root(self.root).experiments
        files = [(p, False) for p in sorted(exp_dir.glob("*.json"))] + \
                [(p, True) for p in sorted((exp_dir / ".deleted").glob("*.json"))]
        by_id: dict[str, list] = defaultdict(list)
        for p, deleted in files:
            raw = p.read_bytes()
            rel, sha = self.rel(p), _sha(raw)
            try:
                data = json.loads(raw.decode("utf-8"))
            except ValueError as exc:
                self.fail("errors", rel, sha, "experiment", "experiment", f"unreadable JSON: {exc}")
                continue
            if not isinstance(data, dict) or not isinstance(data.get("experiment_id"), str):
                self.fail("unsupported", rel, sha, "experiment", "experiment", "no experiment_id: not an experiment")
                continue
            by_id[data["experiment_id"]].append((p, rel, sha, deleted, data))
        for legacy_id, items in by_id.items():
            if self.cancelled():
                return
            active = [i for i in items if not i[3]]
            chosen = active[0] if active else max(items, key=lambda i: i[0].name)   # newest deletion stamp
            with self.tx() as s:
                for other in items:
                    if other is chosen:
                        continue
                    if not other[3]:
                        self.record(s, other[1], other[2], "experiment", "experiment", None, "conflict",
                                    f"a second file with experiment id {legacy_id}; {chosen[1]} is imported")
                        self.issue("conflicts", f"two files hold experiment {legacy_id}; only {chosen[1]} is "
                                   "imported", other[1], "experiment")
                    else:
                        self.record(s, other[1], other[2], "experiment", "experiment", None, "skipped",
                                    f"an older copy of {legacy_id}; superseded by {chosen[1]}")
            p, rel, sha, deleted, data = chosen
            try:
                with self.tx() as s:
                    self._experiment(s, rel, sha, deleted, data)
            except RoundTripError as exc:
                self.fail("unsupported", rel, sha, "experiment", "experiment", str(exc))
            except Exception as exc:
                log.exception("experiment %s", rel)
                self.fail("errors", rel, sha, "experiment", "experiment", f"{type(exc).__name__}: {exc}")

    def _experiment(self, s: Session, rel: str, sha: str, deleted: bool, data: dict) -> None:
        unknown = sorted(set(data) - set(EXPERIMENT_FIELDS))
        if unknown:
            raise RoundTripError(f"keys the experiment format does not define ({', '.join(unknown)}): the database "
                                 "cannot keep them")
        try:
            e = xp.Experiment.from_dict(data)
            stations = [ws.Station.from_dict(d) for d in e.stations]
        except (TypeError, ValueError, AttributeError) as exc:
            raise RoundTripError(f"not a readable experiment ({type(exc).__name__}: {exc})") from exc
        for d in e.stations:
            for c in d.get("carriers") or []:
                extra = set(c) - set(CARRIER_FIELDS)
                if extra:
                    raise RoundTripError(f"station {d.get('station_id')}: carrier keys {sorted(extra)} are unknown")
        if e.area not in self.area_rows:
            raise RoundTripError(f"study area {e.area!r} is not configured (or has no project)")
        row = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == e.experiment_id))
        if row is not None:
            if row.source_path == rel and row.source_sha256 == sha:
                self.record(s, rel, sha, "experiment", "experiment", row.id, "skipped")
                self.count("skipped", "experiment")
                return
            if self._edited(s, "experiment", row.id, row.revision, canonical_sha(experiment_dict(s, row.id))):
                self.record(s, rel, sha, "experiment", "experiment", row.id, "conflict",
                            "the file changed and the experiment was edited in the studio since its import")
                self.issue("conflicts", f"experiment {e.experiment_id}: the file changed and the database copy was "
                           "edited since its import; the database copy is left alone", rel, "experiment")
                return
            outcome = "updated"
            row.carriers.clear()
            row.stations.clear()
            s.flush()
        elif (rel, "experiment") in self.prev:
            self.record(s, rel, sha, "experiment", "experiment", None, "conflict",
                        "deleted in the studio after its import; the changed file is not imported again")
            self.issue("conflicts", f"experiment {e.experiment_id}: deleted in the studio after its import; the "
                       "changed file is not imported again", rel, "experiment")
            return
        else:
            outcome, row = "imported", m.Experiment(legacy_id=e.experiment_id)
        project_id, sa_id = self.area_rows[e.area]
        scene_id = s.scalar(select(m.SceneBuild.id).where(m.SceneBuild.study_area_id == sa_id,
                                                          m.SceneBuild.variant == e.variant))
        if scene_id is None:
            self._later(self.r.warn, f"{rel}: dataset variant {e.area}/{e.variant} is not a built scene")
        rp = s.get(m.RadioProfile, row.radio_profile_id) if row.radio_profile_id else None
        if rp is None:
            rp = m.RadioProfile(project_id=project_id, name=e.name, radio={}, template={})
            s.add(rp)
        rp.project_id, rp.name, rp.locked = project_id, e.name, False
        rp.radio, rp.template, rp.rx_height_m = copy.deepcopy(e.radio), copy.deepcopy(e.template), e.rx_height_m
        s.flush()
        for k, v in {"project_id": project_id, "study_area_id": sa_id, "scene_build_id": scene_id,
                     "radio_profile_id": rp.id, "name": e.name, "area": e.area, "variant": e.variant,
                     "profile": e.profile, "cell_size_m": e.cell_size_m, "rays_per_site": e.rays_per_site,
                     "backend": e.backend, "rx_height_m": e.rx_height_m, "origin": copy.deepcopy(e.origin),
                     "notes": e.notes, "schema_version": e.schema, "legacy_created_utc": e.created_utc,
                     "legacy_modified_utc": e.modified_utc, "source_path": rel, "source_sha256": sha,
                     "deleted": deleted}.items():
            setattr(row, k, v)
        if outcome == "imported":
            s.add(row)
        s.flush()
        for i, c in enumerate(e.carriers):
            row.carriers.append(m.ExperimentTechnology(
                technology_id=s.scalar(select(m.Technology.id).where(m.Technology.key == c.get("preset"))),
                carrier_key=c["id"], ordinal=i, label=c.get("label"), frequency_hz=float(c["frequency_hz"]),
                bandwidth_hz=float(c["bandwidth_hz"]), selected=bool(c.get("selected", True)),
                added=bool(c.get("added", False)), custom=bool(c.get("custom", False)), gas=c.get("gas"),
                definition=copy.deepcopy(c)))
        area = self.areas[e.area]
        lonlat = to_wgs84(area, [st.x for st in stations], [st.y for st in stations])
        for i, (st, (lon, lat)) in enumerate(zip(stations, lonlat, strict=True)):
            row.stations.append(m.Station(
                station_key=st.station_id, ordinal=i, x_m=st.x, y_m=st.y, lon=lon, lat=lat,
                antenna_height_m=st.antenna_height_m, mount=st.mount, tx_power_dbm=st.tx_power_dbm,
                pattern=st.pattern, sectors=st.sectors, azimuth_deg=st.azimuth_deg, downtilt_deg=st.downtilt_deg,
                building_key=st.building_id, roof_height_m=st.roof_height_m, height_category=st.height_category,
                meets_site_rule=st.meets_site_rule, enabled=st.enabled, origin=st.origin,
                antenna_position=st.antenna_position, source_run=st.source_run,
                carriers_mode="all" if st.carriers is None else "explicit",
                carriers=[m.StationCarrier(carrier_key=c.carrier_id, ordinal=j, tx_power_dbm=c.tx_power_dbm,
                                           pattern=c.pattern, sectors=c.sectors, azimuth_deg=c.azimuth_deg,
                                           downtilt_deg=c.downtilt_deg, enabled=c.enabled)
                          for j, c in enumerate(st.carriers or ())]))
        s.flush()
        absent = {"experiment": sorted(set(EXPERIMENT_DEFAULTS) - set(data)),
                  "stations": {d["station_id"]: sorted(set(STATION_DEFAULTS) - set(d)) for d in e.stations
                               if set(STATION_DEFAULTS) - set(d)},
                  "station_carriers": {f"{d['station_id']}/{c['carrier_id']}": sorted(set(CARRIER_DEFAULTS) - set(c))
                                       for d in e.stations for c in d.get("carriers") or []
                                       if set(CARRIER_DEFAULTS) - set(c)}}
        self.audit(s, "experiment", row.id, row.revision, {"path": rel, "sha256": sha, "absent_keys": absent,
                                                           "content_sha256": None})
        s.flush()
        rebuilt = experiment_dict(s, row.id)
        if not same_json(rebuilt, data):
            raise RoundTripError("the database copy would differ from the file: "
                                 + "; ".join(_diff(rebuilt, data)[:8]))
        audit = _last_import_audit(s, "experiment", row.id)
        audit.diff = {**audit.diff, "content_sha256": canonical_sha(rebuilt)}
        self.record(s, rel, sha, "experiment", "experiment", row.id, "imported",
                    "re-imported: the file changed and the database copy was not edited"
                    if outcome == "updated" else "")
        self.count(outcome, "experiment")

    # ------------------------------------------------------------------ runs
    def runs(self) -> None:
        inv_path = self.root / "configs" / "invalidated_runs.yaml"
        invalid = results.invalidated(self.root)
        if inv_path.is_file():
            raw = inv_path.read_bytes()
            rel, sha = self.rel(inv_path), _sha(raw)
            with self.tx() as s:
                seen = self.seen(rel, "run_invalidation", sha)
                self.record(s, rel, sha, "invalidated_runs", "run_invalidation", None,
                            "skipped" if seen else "imported", "" if seen else f"{len(invalid)} invalidated runs")
        records = self.inv.runs if self.inv else []
        for i, rec in enumerate(records):
            if self.cancelled():
                return
            self.r.set_phase(f"runs ({i + 1}/{len(records)})")
            try:
                with self.tx() as s:
                    self._run(s, rec, invalid)
            except Exception as exc:
                log.exception("run %s", rec.path)
                self.fail("errors", rec.manifest.path, None, "run_manifest", "run", f"{type(exc).__name__}: {exc}")

    def _run(self, s: Session, rec, invalid: dict[str, str]) -> None:
        folder = for_root(self.root).recorded(rec.path)
        mraw = (folder / "manifest.json").read_bytes()
        manifest = json.loads(mraw.decode("utf-8"))
        files = [(self.rel(folder / "manifest.json"), _sha(mraw), "run_manifest")]
        summary = None
        if (folder / "summary.json").is_file():
            sraw = (folder / "summary.json").read_bytes()
            summary = json.loads(sraw.decode("utf-8"))
            files.append((self.rel(folder / "summary.json"), _sha(sraw), "run_summary"))
        kind = manifest.get("kind") or "single_site"
        arrays_name = results.ARRAYS.get(kind)
        araw = (folder / arrays_name).read_bytes() if arrays_name and (folder / arrays_name).is_file() else None
        if araw is not None:
            files.append((self.rel(folder / arrays_name), _sha(araw), "run_arrays"))
        shas = {k: sha for _, sha, k in files}
        run = results.Run(folder, manifest, summary or {})
        want = ("invalid", invalid[run.run_id]) if run.run_id in invalid else ("completed", None)
        row = s.scalar(select(m.Run).where(m.Run.run_key == folder.name))
        if row is not None:
            recorded = {"run_manifest": row.manifest_sha256, "run_summary": row.summary_sha256,
                        "run_arrays": row.arrays_sha256}
            changed = [rel for rel, sha, k in files if recorded.get(k) != sha]
            changed += [f"{k} (no longer present)" for k, v in recorded.items() if v and k not in shas]
            for rel, sha, k in files:
                self.record(s, rel, sha, k, "run", row.id, "conflict" if rel in changed else "skipped",
                            "runs are immutable: changed since the import; not merged" if rel in changed else "")
            if changed:
                self.issue("conflicts", f"run {folder.name}: files changed since the import ({', '.join(changed)}); "
                           "runs are immutable, nothing merged", files[0][0], "run")
                return
            self.count("skipped", "run")
            if (row.status, row.invalid_reason) != want:
                row.status, row.invalid_reason = want      # configs/invalidated_runs.yaml changed (allowed update)
                self.count("updated", "run_status")
            # a run recorded on its own (import_run) before its project or experiment existed gets its links now
            area_name = (manifest.get("area") or {}).get("name")
            if row.project_id is None and area_name in self.area_rows:
                row.project_id = self.area_rows[area_name][0]
                self.count("updated", "run_link")
            if row.experiment_id is None and row.legacy_experiment_id:
                exp_id = s.scalar(select(m.Experiment.id).where(m.Experiment.legacy_id == row.legacy_experiment_id))
                if exp_id is not None:
                    row.experiment_id = exp_id
                    self.count("updated", "run_link")
            return
        if (files[0][0], "run") in self.prev:
            for rel, sha, k in files:
                self.record(s, rel, sha, k, "run", None, "conflict", "deleted in the studio after its import")
            self.issue("conflicts", f"run {folder.name}: deleted in the studio after its import; not imported again",
                       files[0][0], "run")
            return
        cls = run.classification
        recorded_backend = manifest.get("backend")
        # results.Run.backend reads {"name": ...}; one early kind (antenna_placement) recorded the name as text
        backend = recorded_backend if isinstance(recorded_backend, str) else run.backend
        area_name = (manifest.get("area") or {}).get("name")
        exp = manifest.get("experiment") if isinstance(manifest.get("experiment"), dict) else {}
        legacy_exp = exp.get("id") if exp else None
        recorded_owner = ((manifest.get("execution_snapshot") or {}).get("ownership") or {}).get("project_id")
        exp_owner = (s.scalar(select(m.Experiment.project_id).where(m.Experiment.legacy_id == legacy_exp))
                     if legacy_exp else None)
        owner = (recorded_owner if s.get(m.Project, recorded_owner) is not None else None) if recorded_owner else (
            exp_owner or self.area_rows.get(area_name, (None, None))[0])
        row = m.Run(
            run_key=folder.name, project_id=owner,
            experiment_id=s.scalar(select(m.Experiment.id).where(m.Experiment.legacy_id == legacy_exp))
            if legacy_exp else None, legacy_experiment_id=legacy_exp, kind=kind,
            source="workspace" if run.is_workspace else "script", manifest_generation=generation(manifest),
            mode_folder=folder.parent.name, path=self.rel(folder), area=area_name,
            variant=(manifest.get("area") or {}).get("variant"), profile=(manifest.get("profile") or {}).get("name"),
            backend=backend, created_utc=manifest.get("created_utc"), classification=cls.as_dict(),
            classification_result=cls.result, scene_fingerprint=(manifest.get("area") or {}).get("scene_fingerprint"),
            engine_versions=manifest.get("versions"), manifest=manifest, manifest_sha256=shas["run_manifest"],
            summary_sha256=shas.get("run_summary"), arrays_sha256=shas.get("run_arrays"), status=want[0],
            invalid_reason=want[1])
        s.add(row)
        s.flush()
        if area_name is None:
            self._later(self.r.note, f"{row.path}: the manifest records no study area (kind {kind}); the run is "
                        "imported without a project")
        elif area_name not in self.area_rows:
            self._later(self.r.warn, f"{row.path}: study area {area_name!r} is not configured; imported without a "
                        "project")
        if legacy_exp and row.experiment_id is None:
            self._later(self.r.note, f"{row.path}: its experiment {legacy_exp} is not on disk (the run keeps the "
                        "configuration it executed in its manifest)")
        if summary is not None and araw is not None:
            self._results(s, row, run, araw, summary)
        elif arrays_name:
            self._later(self.r.warn, f"{row.path}: no {'summary.json' if summary is None else arrays_name}; its "
                        "results are not indexed")
        self.audit(s, "run", row.id, None, {"path": row.path, "manifest_sha256": row.manifest_sha256})
        for rel, sha, k in files:
            self.record(s, rel, sha, k, "run", row.id, "imported")
        self.count("imported", "run")

    def _results(self, s: Session, row: m.Run, run: results.Run, araw: bytes, summary: dict) -> None:
        with np.load(io.BytesIO(araw)) as z:
            arrays = {k: z[k] for k in z.files}
        names = list(arrays)
        known = runs_api.carrier_ids(run) + runs_api.generation_ids(names)
        split: dict[str, tuple[str, str]] = {}
        for cid in known:
            layers, alone = runs_api.layers_of(names, cid, known)
            for layer in layers + alone:
                split[f"{cid}_{layer}"] = (cid, layer)
        area = self.areas.get(row.area or "")
        crs = proj_string(area) if area else ""
        cell = float(run.manifest["grid"]["cell_size_m"])
        xs = arrays["x"] if "x" in arrays else run.grid.x_centers
        ys = arrays["y"] if "y" in arrays else run.grid.y_centers
        grids, axes = [], []
        for key in names:
            a = arrays[key]
            if a.ndim != 2:
                axes.append(key)
                continue
            cid, layer = split.get(key, ("", key))
            nan = int(np.isnan(a).sum()) if a.dtype.kind == "f" else 0
            grids.append({"id": uuid7(), "run_id": row.id, "carrier_key": cid, "layer": layer, "array_key": key,
                          "ny": int(a.shape[0]), "nx": int(a.shape[1]), "source_dtype": str(a.dtype),
                          "cell_size_m": cell, "x0": float(xs[0]), "y0": float(ys[0]), "crs": crs,
                          "unit": raw_unit(layer), "nodata": runs_api._nodata(False, layer, nan),
                          "sha256": _sha(np.ascontiguousarray(a).tobytes())})
        if not crs:
            self._later(self.r.warn, f"{row.path}: study area not configured: its grids have no projection")
        if grids:
            s.execute(insert(m.ResultGrid), grids)
        dists = []
        outdoor = arrays.get("outdoor")
        for cid in known if outdoor is not None else []:
            for metric in DISTRIBUTION_METRICS:
                key = f"{cid}_{metric}"
                if split.get(key) != (cid, metric):
                    continue
                d = runs_api.distribution(row.run_key, cid, metric, outdoor, arrays[key])
                dists.append({"id": uuid7(), "run_id": row.id, "carrier_key": cid, "metric": metric,
                              "points": {"x": d.x, "f": d.f, "unit": d.unit, "n": d.finite_cells,
                                         "non_finite": d.non_finite_cells, "outdoor_cells": d.outdoor_cells,
                                         "subsampled": d.subsampled}, "method": d.method})
        if dists:
            s.execute(insert(m.ResultDistribution), dists)
        metrics = []
        sources = []
        for sc in run.manifest.get("scenarios") or []:
            try:
                sources.append((sc["id"], run.scenario_summary(sc["id"]) or {}))
            except (KeyError, TypeError):
                self._later(self.r.warn, f"{row.path}: no recorded summary for carrier {sc.get('id')}")
        for gen, g in (summary.get("generations") or {}).items():
            sources.append((f"generation_{gen}", g or {}))
        for cid, values in sources:
            for k, v in values.items():
                if not _number(v):
                    continue
                if isinstance(v, float) and math.isnan(v):
                    self._later(self.r.warn, f"{row.path}: {cid}.{k} is NaN (stored as null)")
                metrics.append({"id": uuid7(), "run_id": row.id, "carrier_key": cid, "key": k,
                                "value": None if isinstance(v, float) and math.isnan(v) else float(v),
                                "unit": metric_unit(k)})
        if metrics:
            s.execute(insert(m.ResultMetric), metrics)
        plans = []
        if run.kind == "site_plan":
            for cid, r in (summary.get("results") or {}).items():
                plans.append({"id": uuid7(), "run_id": row.id, "carrier_key": cid, "algorithm": "greedy_sinr",
                              "target": r.get("target"), "target_reached": r.get("target_reached"),
                              "selected": list(r.get("selected") or []), "curve": list(r.get("coverage_after") or []),
                              "sites_per_km2": r.get("site_density_per_km2"),
                              "stopped_because": r.get("stopped_because"),
                              "stop_explanation": r.get("stop_explanation")})
            if plans:
                s.execute(insert(m.PlanningResult), plans)
        for entity, rows in (("result_grid", grids), ("result_distribution", dists), ("result_metric", metrics),
                             ("planning_result", plans)):
            self.count("imported", entity, len(rows))

    # ------------------------------------------------------------------ validation
    def validations(self) -> None:
        for path in sorted((for_root(self.root).validation).glob("*/summary.json")):
            folder = path.parent
            raw = path.read_bytes()
            rel, sha = self.rel(path), _sha(raw)
            if not folder.name.startswith("tr38901-"):
                self.fail("unsupported", rel, sha, "validation_summary", "validation_result",
                          "not a TR 38.901 comparison folder (tr38901-*): no known format")
                continue
            try:
                summary = json.loads(raw.decode("utf-8"))
            except ValueError as exc:
                self.fail("errors", rel, sha, "validation_summary", "validation_result", f"unreadable JSON: {exc}")
                continue
            with self.tx() as s:
                existing = s.scalars(select(m.ValidationResult.summary_sha256)
                                     .where(m.ValidationResult.folder == folder.name)).all()
                if existing:
                    same = all(x == sha for x in existing)
                    self.record(s, rel, sha, "validation_summary", "validation_result", folder.name,
                                "skipped" if same else "conflict",
                                "" if same else "validation records are immutable: changed since the import")
                    if same:
                        self.count("skipped", "validation_folder")
                    else:
                        self.issue("conflicts", f"validation {folder.name}: summary.json changed since the import; "
                                   "not merged", rel, "validation_result")
                    continue
                rows = []
                for model, block in summary.items():
                    for band, b in ((block or {}).get("bands") or {}).items():
                        for los in VALIDATION_CLASSES:
                            st = (b or {}).get(los)
                            if not st:
                                continue
                            rows.append(m.ValidationResult(folder=folder.name, carrier_key=band, model=model,
                                                           los_state=los, rmse_db=st.get("rmse_db"),
                                                           mean_error_db=st.get("mean_db"), n_points=st.get("n"),
                                                           source="sionna_vs_tr38901", summary_sha256=sha))
                s.add_all(rows)
                self.record(s, rel, sha, "validation_summary", "validation_result", folder.name, "imported")
                if (folder / "manifest.json").is_file():
                    mraw = (folder / "manifest.json").read_bytes()
                    self.record(s, self.rel(folder / "manifest.json"), _sha(mraw), "validation_manifest",
                                "validation_result", folder.name, "imported")
                self.count("imported", "validation_folder")
                self.count("imported", "validation_result", len(rows))

    # ------------------------------------------------------------------ path-gain cache index
    def pathgain_cache(self) -> None:
        cache = for_root(self.root).pathgain_cache
        metas = sorted(cache.glob("*/*.json"))
        for npz in sorted(cache.glob("*/*.npz")):
            if not npz.with_suffix(".json").is_file():
                self.r.missing(self.rel(npz), "path-gain entry without its metadata (not a cache entry: the core "
                               "never reads it)")
        with self.tx() as s:
            existing = set(s.scalars(select(m.PathgainCacheEntry.key)))
            rows, records = [], []
            for meta in metas:
                raw = meta.read_bytes()
                rel, sha = self.rel(meta), _sha(raw)
                status, message = "imported", ""
                try:
                    data = json.loads(raw.decode("utf-8"))
                except ValueError as exc:
                    data, status, message = {}, "error", f"unreadable metadata: {exc}"
                key = data.get("key")
                npz = meta.with_suffix(".npz")
                if status == "imported" and key != meta.stem:
                    status, message = "unsupported", f"the metadata's key {key!r} is not its file name"
                elif status == "imported" and not npz.is_file():
                    status, message = "unsupported", "metadata without its .npz (not a cache entry)"
                    self._later(self.r.missing, self.rel(npz), "path-gain array of a cache metadata file")
                elif status == "imported" and self.seen(rel, "pathgain_cache", sha):
                    status = "skipped"
                elif status == "imported" and key in existing:
                    status, message = "conflict", ("cache entries are content-addressed and never rewritten: the "
                                                   "metadata changed since the import; not merged")
                elif status == "imported" and (rel, "pathgain_cache") in self.prev:
                    status, message = "skipped", "removed from the index in the studio after its import"
                records.append({"path": rel, "sha256": sha, "kind": "pathgain_metadata", "entity": "pathgain_cache",
                                "entity_id": key, "status": status, "message": message,
                                "migration_id": self.r.migration_id, "imported_at": now()})
                if status in ("error", "unsupported", "conflict"):
                    self.issue({"error": "errors", "unsupported": "unsupported", "conflict": "conflicts"}[status],
                               message, rel, "pathgain_cache")
                if status != "imported":
                    if status == "skipped":
                        self.count("skipped", "pathgain_cache")
                    continue
                job = data.get("job") or {}
                rows.append({"key": key, "path": self.rel(npz), "bytes": npz.stat().st_size,
                             "npz_sha256": data.get("npz_sha256"), "scene_fingerprint": job.get("scene_fingerprint"),
                             "frequency_hz": job.get("frequency_hz"), "rays_per_site": job.get("rays_per_site"),
                             "cell_size_m": (job.get("grid") or {}).get("cell_size_m"),
                             "engine_variant": (job.get("engine") or {}).get("variant"), "seconds": data.get("seconds"),
                             "created_at": _mtime(meta), "last_used_at": None})
                existing.add(key)
            if rows:
                s.execute(insert(m.PathgainCacheEntry), rows)
            if records:
                s.execute(insert(m.ImportRecord), records)
            for rc in records:
                self._later(self.r.checksum, rc["path"], rc["sha256"], rc["kind"], rc["status"])
            self.count("imported", "pathgain_cache", len(rows))
        if metas:
            self.r.note("path-gain cache: created_at is the metadata file's modification time (the metadata records "
                        "no creation time); npz checksums are the recorded ones (not re-hashed)")

    # ------------------------------------------------------------------ roadmap, registry, parameter sources
    def roadmap(self) -> None:
        path = self.root / "configs" / "roadmap.yaml"
        if not path.is_file():
            self.r.note("no configs/roadmap.yaml")
            return
        raw = path.read_bytes()
        rel, sha = self.rel(path), _sha(raw)
        stages = (yaml.safe_load(raw.decode("utf-8")) or {}).get("stages") or []
        with self.tx() as s:
            if self.seen(rel, "roadmap_stage", sha):
                self.record(s, rel, sha, "roadmap", "roadmap_stage", None, "skipped")
                self.count("skipped", "roadmap_stage", len(stages))
                return
            removed = s.execute(delete(m.RoadmapStage).where(m.RoadmapStage.project_id.is_(None))).rowcount
            for i, st in enumerate(stages):
                items = _plain(st.get("items") or [])
                purpose = st.get("purpose")
                s.add(m.RoadmapStage(project_id=None, ordinal=i, stage=str(st.get("id")),
                                     title=str(st.get("title", "")), period=st.get("period"), items=items,
                                     purpose=None if purpose is None else str(purpose),
                                     linked_metrics=[it["metric"] for it in items if isinstance(it, dict)
                                                     and it.get("metric")], source_sha256=sha))
            self.record(s, rel, sha, "roadmap", "roadmap_stage", f"{len(stages)} stages", "imported",
                        "replaced the imported stages: the file changed" if removed else "")
            self.count("updated" if removed else "imported", "roadmap_stage", len(stages))

    def references(self) -> None:
        path = self.root / "docs" / "references.md"
        if not path.is_file():
            self.r.note("no docs/references.md")
            return
        raw = path.read_bytes()
        rel, sha = self.rel(path), _sha(raw)
        rows, problems = parse_registry(raw.decode("utf-8"))
        for p in problems:
            self.r.warn(f"{rel}: registry row not read: {p}")
        with self.tx() as s:
            if self.seen(rel, "reference", sha):
                self.record(s, rel, sha, "references", "reference", None, "skipped")
                self.count("skipped", "reference", len(rows))
                return
            have = {r.key: r for r in s.scalars(select(m.Reference))}
            seen_keys, added, changed = set(), 0, 0
            for r in rows:
                if r["key"] in seen_keys:
                    self._later(self.r.warn, f"{rel}: registry id {r['key']} appears twice; the first row is kept")
                    continue
                seen_keys.add(r["key"])
                values = {k: r[k] for k in ("title", "url", "clause", "checked", "licence")}
                row = have.get(r["key"])
                if row is None:
                    s.add(m.Reference(key=r["key"], **values))
                    added += 1
                elif any(getattr(row, k) != v for k, v in values.items()):
                    for k, v in values.items():
                        setattr(row, k, v)
                    changed += 1
            gone = sorted(set(have) - seen_keys)
            if gone:
                self._later(self.r.warn, f"{rel}: registry ids no longer in the file (rows kept): {', '.join(gone)}")
            self.record(s, rel, sha, "references", "reference", f"{len(seen_keys)} entries", "imported")
            self.count("imported", "reference", added)
            self.count("updated", "reference", changed)

    def parameter_sources(self) -> None:
        groups = []
        rs_path = self.root / "configs" / "radio_system.yaml"
        if rs_path.is_file():
            raw = rs_path.read_bytes()
            data = yaml.safe_load(raw.decode("utf-8")) or {}
            rows = [("radio_system", name, str(src)) for name, e in (data.get("parameters") or {}).items()
                    for src in (e or {}).get("sources") or []]
            rows += [("rate_mapping", name, str(src)) for name, e in (data.get("rate_mappings") or {}).items()
                     for src in (e or {}).get("sources") or []]
            groups.append((rs_path, raw, ("radio_system", "rate_mapping"), rows))
        sc_path = self.root / "configs" / "scenarios.yaml"
        if sc_path.is_file():
            raw = sc_path.read_bytes()
            data = yaml.safe_load(raw.decode("utf-8")) or {}
            rows = [("scenario", str(sc.get("id")), str(src)) for sc in data.get("scenarios") or []
                    for src in sc.get("sources") or []]
            groups.append((sc_path, raw, ("scenario",), rows))
        for path, raw, entities, rows in groups:
            rel, sha = self.rel(path), _sha(raw)
            rows = list(dict.fromkeys(rows))
            with self.tx() as s:
                if self.seen(rel, "parameter_source", sha):
                    self.record(s, rel, sha, "parameter_sources", "parameter_source", None, "skipped")
                    self.count("skipped", "parameter_source", len(rows))
                    continue
                removed = s.execute(delete(m.ParameterSource).where(m.ParameterSource.entity.in_(entities))).rowcount
                s.add_all(m.ParameterSource(entity=e, field=f, reference_key=k) for e, f, k in rows)
                self.record(s, rel, sha, "parameter_sources", "parameter_source", f"{len(rows)} links", "imported",
                            "replaced: the file changed" if removed else "")
                self.count("updated" if removed else "imported", "parameter_source", len(rows))


def metric_unit(key: str) -> str:
    """Unit of a recorded network-summary value, from the naming the core uses (rate_*_bps, *_dbm_*, sinr_db_*)."""
    tokens = key.split("_")
    if "bps" in tokens:
        return "bit/s"
    if "dbm" in tokens:
        return "dBm"
    if "db" in tokens or key == "coverage_threshold":
        return "dB"
    if tokens[-1] in ("fraction", "share"):
        return "fraction"
    if key in ("outdoor_cells", "uncovered_outdoor_cells"):
        return "cells"
    if key in ("transmitters", "sites", "sectors", "evaluations"):
        return "count"
    if key.endswith("_per_km2"):
        return "1/km²"
    if key.endswith("_seconds") or key == "seconds":
        return "s"
    return ""


# ---------------------------------------------------------------------------- entry points
def area_values(name: str, a: AreaConfig, entry: dict) -> dict:
    """The database row of a configured study area (geometry in WGS84, the local frame)."""
    sx, sy = a.receiver_size_m
    hx, hy = a.half_extent_m

    def polygon(x0, y0, x1, y1) -> dict:
        xs, ys = densified_box(x0, y0, x1, y1)
        return {"type": "Polygon", "coordinates": [[[lon, lat] for lon, lat in to_wgs84(a, xs, ys)]]}

    return {"name": name, "role": a.role, "approved": a.approved,
            "geometry_geojson": polygon(-sx / 2, -sy / 2, sx / 2, sy / 2),
            "clip_geojson": polygon(-hx, -hy, hx, hy),
            "shape_kind": "rectangle",
            "shape_params": {"center": {"lat": a.center_lat, "lon": a.center_lon}, "receiver_area_m": [sx, sy],
                             "margin_m": a.margin_m},
            "local_crs": proj_string(a), "center_lat": a.center_lat, "center_lon": a.center_lon,
            "area_m2": sx * sy, "margin_m": a.margin_m, "snapshot": a.snapshot,
            "primary_variant": entry.get("primary_variant"), "source": "config"}


def _has_imports(db: Database) -> bool:
    with db.session() as s:
        return bool(s.scalar(select(func.count()).select_from(m.ImportRecord)))


def run_import(root: Path, db: Database, reports_dir: Path, *, report: Report | None = None, dry_run: bool = False,
               backup_dir: Path | None = None, cancel: threading.Event | None = None) -> Report:
    """Import the legacy data under `root` into `db`; the report is written to `reports_dir`. A dry run imports
    into a temporary copy of the database (or a new one) and keeps nothing but its report."""
    report = report or Report(migration_id=uuid7(), root=str(Path(root).resolve()), database=str(db.path))
    report.dry_run = dry_run
    if dry_run:
        from bns_studio.backup import database_backup

        with tempfile.TemporaryDirectory(prefix="bns-import-dry-", ignore_cleanup_errors=True) as tmp:
            copy_path = database_backup(db.path, Path(tmp)) if db.path.exists() else Path(tmp) / "dry-run.sqlite"
            scratch = Database(copy_path)
            try:
                upgrade(scratch)
                Importer(root, scratch, report, cancel).run()
            finally:
                scratch.dispose()
    else:
        if backup_dir is not None and db.path.exists() and _has_imports(db):
            from bns_studio.backup import database_backup

            report.backup = str(database_backup(db.path, backup_dir))
        with _LOCK:
            Importer(root, db, report, cancel).run()
    report.write(reports_dir)
    log.info("legacy import %s %s in %.1f s", report.migration_id, report.state, report.seconds or 0)
    return report


def import_run(db: Database, root: Path, run_folder: Path) -> str | None:
    """Import one run folder (a job just wrote it) with the rules of the full import: skipped when its files were
    imported before, a conflict (nothing merged) when they changed, linked to its experiment and project when they
    are in the database, with its result index (grids, metrics, distributions, site plans). Publishes a "run" event
    when the run is new. Returns the run's database id, or None when the folder has no manifest. Waits while a full
    import runs (one module lock). Files are recorded in import_records under an id of their own (no report file)."""
    root = Path(root).resolve()
    folder = Path(run_folder)
    folder = (folder if folder.is_absolute() else root / folder).resolve()
    if not (folder / "manifest.json").is_file():
        return None
    with _LOCK:
        imp = Importer(root, db, Report(migration_id=uuid7(), root=str(root), database=str(db.path)))
        imp._load_prev()
        imp.areas = load_area_configs(root)
        with db.session() as s:
            imp.area_rows = {name: (pid, sa_id) for name, pid, sa_id in s.execute(
                select(m.Project.legacy_area, m.Project.id, m.StudyArea.id)
                .join(m.StudyArea, m.StudyArea.project_id == m.Project.id)
                .where(m.StudyArea.name == m.Project.legacy_area))}
        rel = imp.rel(folder)
        rec = _RunRef(rel, _RunRef(f"{rel}/manifest.json", None))
        with imp.tx() as s:
            before = s.scalar(select(m.Run.id).where(m.Run.run_key == folder.name))
            imp._run(s, rec, results.invalidated(root))
            row = s.scalar(select(m.Run).where(m.Run.run_key == folder.name))
            if row is not None and before is None:
                publish(s, "run", "run.imported", row.id, payload={
                    "run_key": row.run_key, "kind": row.kind, "project_id": row.project_id,
                    "experiment_id": row.experiment_id, "legacy_experiment_id": row.legacy_experiment_id,
                    "classification_result": row.classification_result, "status": row.status})
            return row.id if row is not None else None


def _experiment_file(root: Path, experiment_id: str) -> tuple[Path, bool] | None:
    """The experiment's active file (bns.app.experiments.folder: BNS_EXPERIMENTS_DIR is honoured), else its newest
    copy in .deleted/ (deleted=True); None when neither exists."""
    base = xp.folder(root)
    active = base / f"{experiment_id}.json"
    if active.is_file():
        return active, False
    trash = sorted((base / ".deleted").glob(f"{glob_escape(experiment_id)}.*.json"), key=lambda p: p.name)
    trash = [p for p in trash if p.name[len(experiment_id) + 1:-len(".json")].isalnum()]   # <id>.<stamp>.json only
    return (trash[-1], True) if trash else None


def glob_escape(text_: str) -> str:
    return re.sub(r"([*?\[])", r"[\1]", text_)


def project_for_area(s: Session, area: str, *, experiment_id: str | None = None,
                     prefer: str | None = None) -> tuple[str, str] | None:
    """(project id, study-area row id) an experiment of `area` belongs to: the project that already holds this
    experiment, else the `prefer`red project (the project open in the studio) when it has the area, else the project
    imported for the area (legacy_area), else the oldest project that has it. None when no project has the area."""
    rows = s.execute(select(m.StudyArea.project_id, m.StudyArea.id, m.Project.legacy_area, m.Project.created_at)
                     .join(m.Project, m.Project.id == m.StudyArea.project_id)
                     .where(m.StudyArea.name == area)).all()
    if not rows:
        return None
    by_project = {pid: (pid, sa_id) for pid, sa_id, _, _ in rows}
    if experiment_id is not None:
        owner = s.scalar(select(m.Experiment.project_id).where(m.Experiment.legacy_id == experiment_id))
        if owner in by_project:
            return by_project[owner]
    if prefer in by_project:
        return by_project[prefer]
    legacy = [r for r in rows if r[2] == area]
    first = legacy[0] if legacy else min(rows, key=lambda r: (r[3] or "", r[0]))
    return first[0], first[1]


def import_experiment(db: Database, root: Path, experiment_id: str, *,
                      within: Callable[[Session, m.Experiment | None, str], None] | None = None,
                      project_id: str | None = None) -> dict:
    """Mirror one experiment file into the database after the studio wrote it through bns.app.experiments (the file
    stays the authoritative store): its active file, else its newest copy in .deleted/ (imported as deleted). The
    rules of the full import (Importer._experiment): skipped when exactly that file was imported, re-imported when it
    changed and the database copy was not edited since, a conflict otherwise (the database copy is left alone); the
    rebuilt experiment_dict() must equal the file. The study area's project and the preset technologies are imported
    first when the database has none yet (the same idempotent phases as the full import).

    `within(session, row, outcome)` runs in the import's transaction after it, so the caller's audit row and event
    commit together with the mirrored rows. Returns {"id", "outcome", "path", "message"} with outcome imported |
    updated | skipped | conflict | missing (no file). RoundTripError when the database cannot hold the file."""
    root = Path(root).resolve()
    found = _experiment_file(root, experiment_id)
    if found is None:
        return {"id": None, "outcome": "missing", "path": None, "message": "no experiment file"}
    path, deleted = found
    raw = path.read_bytes()
    sha = _sha(raw)
    data = json.loads(raw.decode("utf-8"))
    rel = for_root(root).record_key(path.resolve())     # absolute outside the storage (BNS_EXPERIMENTS_DIR in tests)
    with _LOCK:
        imp = Importer(root, db, Report(migration_id=uuid7(), root=str(root), database=str(db.path)))
        imp._load_prev()
        imp.areas = load_area_configs(root)

        def area_rows() -> dict:
            # the experiment's own area: the project it belongs to (project_for_area), also a user's project
            # (Task 05: before, only an imported project's area was found and a user project's experiment failed)
            with db.session() as s:
                found = project_for_area(s, str(data.get("area")), experiment_id=data.get("experiment_id"),
                                         prefer=project_id)
            return {data.get("area"): found} if found else {}

        imp.area_rows = area_rows()
        if data.get("area") not in imp.area_rows and data.get("area") in imp.areas:
            imp.study_areas()                            # idempotent; projects for the configured areas with data
            imp.area_rows = {**area_rows(), **imp.area_rows}
        with db.session() as s:
            has_technologies = bool(s.scalar(select(func.count()).select_from(m.Technology)))
        if not has_technologies:
            imp.technologies()
        with imp.tx() as s:
            imp._experiment(s, rel, sha, deleted, data)
            s.flush()
            rec = s.scalar(select(m.ImportRecord).where(m.ImportRecord.path == rel,
                                                        m.ImportRecord.migration_id == imp.r.migration_id)
                           .order_by(m.ImportRecord.id.desc()).limit(1))
            status = rec.status if rec is not None else "skipped"
            outcome = "updated" if status == "imported" and (rec.message or "").startswith("re-imported") else status
            row = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == data.get("experiment_id")))
            if within is not None:
                within(s, row, outcome)
            return {"id": row.id if row is not None else None, "outcome": outcome, "path": rel,
                    "message": rec.message if rec is not None else ""}


@dataclass
class _RunRef:
    """The two fields of discover.RunRecord that Importer._run reads (path; manifest.path)."""
    path: str
    manifest: Any
