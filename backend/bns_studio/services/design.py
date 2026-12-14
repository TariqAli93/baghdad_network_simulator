"""A design (an experiment configuration, saved or not) through the workspace functions of the core: live validation,
trace status and evaluation from the path-gain cache. Nothing scientific is computed here.

    validation     hard technical errors (unknown area, variant, profile or backend, values outside the core's
                   ranges, duplicate ids, carriers the core refuses) and scientific warnings (outside the receiver
                   area, hypothetical or off-rule placement, below the site rule's height, spacing, deviations from
                   the research baseline), and the classification the design would have (bns.app.workspace.classify)
    trace status   per selected carrier the propagation jobs its results need (ws.jobs, ws.evaluation_jobs: its own
                   and those of overlapping carriers), how many are cached, and the expected trace time
                   (bns.app.workspace_runs.expected_trace_seconds, batch_size; the run's own estimate at its start,
                   RunState.remaining_seconds)
    evaluation     ws.evaluate from cached path gain only, exactly as scripts/run_workspace.py evaluates (network =
                   the selected carriers and the requested one); else a saved run of this experiment that computed
                   exactly this design (ws.evaluation_from_run); else refused (traces missing). ws.by_generation over
                   the selected carriers whose results exist. Results are kept in a small in-memory LRU keyed by a
                   SHA-256 of what they depend on.

The path-gain cache is content-addressed (a key names every input of its trace) and an entry is valid when its npz
matches its recorded SHA-256 (PathGainCache.get): a valid entry is remembered by its two files' size and modification
time, so a request re-hashes only entries that changed.
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from shapely.geometry import Point

from bns.app import carriers as ca
from bns.app import design_actions as da
from bns.app import experiments as xp
from bns.app import resources as rs
from bns.app import workspace as ws
from bns.app import workspace_runs as wr
from bns.geospatial import sites
from bns.simulation import experiment as ex
from bns.simulation.cache import PathGainCache
from bns.storage import for_root
from bns_studio.api.common import (
    AREA_ID,
    CARRIER_ID,
    EXPERIMENT_ID,
    RUN_ID,
    VARIANT_ID,
    KeyedCache,
    area_config,
    classification_out,
    read_yaml,
    signature,
    study_areas,
    to_wgs84,
)
from bns_studio.errors import ApiError

RADIO_FIELDS = [f.name for f in fields(ws.RadioSettings)]
# optional radio values (None = not set; older experiments do not have them)
OPTIONAL_RADIO_FIELDS = [f.name for f in fields(ws.RadioSettings) if f.default is None]
PATTERNS = ("tr38901", "iso")        # the antenna patterns the workspace offers (app/views/workspace.py)
PROFILES = ("preview", "standard", "custom")
BACKENDS = ("cpu", "gpu")
# station values and the core's names of their ranges (bns.simulation.experiment.OVERRIDES)
STATION_RANGES = {"tx_power_dbm": "tx_power_dbm", "downtilt_deg": "mechanical_downtilt_deg",
                  "sectors": "sectors_per_site"}
CACHE_LABEL = "evaluated from the cache (not a saved run)"
IDENTITY = ("id", "preset", "custom", "frequency_hz", "bandwidth_hz")   # what a carrier is (bns.app.carriers)
TTL_SECONDS = 60.0


# ---------------------------------------------------------------- issues
@dataclass
class Issue:
    code: str
    message: str
    where: str | None = None                 # the configuration path (field in the answer)
    station: str | None = None
    carrier: str | None = None
    values: dict = field(default_factory=dict)

    def out(self) -> dict:
        return {"code": self.code, "message": self.message, "field": self.where, "station": self.station,
                "carrier": self.carrier, "values": plain(self.values)}


class DesignError(ApiError):
    """The configuration cannot be traced or evaluated: 422 with the validation errors."""

    def __init__(self, errors: list[Issue]):
        first = errors[0]
        super().__init__(422, "invalid_configuration", first.message, {"errors": [e.out() for e in errors]})
        self.errors = errors


def plain(obj: Any) -> Any:
    """JSON values: numpy scalars and arrays as Python values, non-finite floats as null (not JSON), tuples as lists."""
    if isinstance(obj, dict):
        return {str(k): plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [plain(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return plain(obj.tolist())
    if isinstance(obj, np.generic):
        obj = obj.item()
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj


def numbers(obj: Any) -> Any:
    """Every number as a float: JSON from a browser does not keep 46.0 apart from 46."""
    obj = plain(obj)
    if isinstance(obj, dict):
        return {k: numbers(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [numbers(v) for v in obj]
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        return float(obj)
    return obj


def canonical(obj: Any) -> str:
    return json.dumps(numbers(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def same(a: Any, b: Any) -> bool:
    """Equal values, numbers compared as numbers (1800000000 == 1800000000.0)."""
    return canonical(a) == canonical(b)


# ---------------------------------------------------------------- the path-gain cache, remembered
class TraceCache:
    """PathGainCache.get/has with a memory of valid entries (by their files' size and modification time)."""

    def __init__(self, folder: Path, size: int = 256):
        self.cache = PathGainCache(folder)
        self.size = size
        self.valid: dict[str, tuple] = {}
        self.entries: OrderedDict[str, tuple] = OrderedDict()
        self.lock = threading.Lock()
        self.root = self.cache.root                  # for workspace_runs.expected_trace_seconds

    def _stamp(self, key: str) -> tuple | None:
        data, meta = self.cache.paths(key)
        try:
            a, b = data.stat(), meta.stat()
        except OSError:
            return None
        return a.st_mtime_ns, a.st_size, b.st_mtime_ns, b.st_size

    def get(self, key: str):
        st = self._stamp(key)
        if st is None:
            return None
        with self.lock:
            hit = self.entries.get(key)
            if hit is not None and hit[0] == st:
                self.entries.move_to_end(key)
                return hit[1]
        entry = self.cache.get(key)
        if entry is None:
            return None
        with self.lock:
            self.valid[key] = st
            self.entries[key] = (st, entry)
            while len(self.entries) > self.size:
                self.entries.popitem(last=False)
        return entry

    def has(self, key: str) -> bool:
        st = self._stamp(key)
        if st is None:
            return False
        with self.lock:
            if self.valid.get(key) == st:
                return True
        return self.get(key) is not None


_TRACE_CACHES: dict[str, TraceCache] = {}
_TC_LOCK = threading.Lock()


def trace_cache(root: Path) -> TraceCache:
    folder = for_root(root).pathgain_cache     # the cache scripts/run_workspace.py uses
    with _TC_LOCK:
        if str(folder) not in _TRACE_CACHES:
            _TRACE_CACHES[str(folder)] = TraceCache(folder)
        return _TRACE_CACHES[str(folder)]


_TIMED: dict[tuple, tuple[float, Any]] = {}


def _timed(key: tuple, compute):
    """A value recomputed at most every TTL_SECONDS (scans of the cache metadata and of run logs)."""
    now = time.monotonic()
    hit = _TIMED.get(key)
    if hit is not None and now - hit[0] < TTL_SECONDS:
        return hit[1]
    value = compute()
    _TIMED[key] = (now, value)
    return value


# ---------------------------------------------------------------- core lookups, remembered by the files they read
_OVERRIDES = KeyedCache(size=64)
_RUNS_OF = KeyedCache(size=256)


def configs_signature(root: Path) -> tuple:
    """Stamps of the configuration files (configs/*.yaml)."""
    return signature((Path(root) / "configs").glob("*.yaml"))


def overrides(root: Path, e: xp.Experiment, configs: tuple | None = None) -> dict:
    """bns.app.experiments.overrides, remembered by what it reads: the profile, its custom cell size and rays, the
    receiver height and the configuration files (it parses four of them: most of a design request's time, measured
    in docs/web-studio/phase6-backend.md). `configs`: configs_signature(root) when the caller has it. A copy."""
    configs = configs_signature(root) if configs is None else configs
    key = (str(root), e.profile, repr(e.cell_size_m), repr(e.rays_per_site), repr(e.rx_height_m), configs)
    return dict(_OVERRIDES.get(key, lambda: xp.overrides(root, e)))


def scene_signature(scene: Path) -> tuple:
    """Stamps of what a scene's context and fingerprint read: its *.json and *.geojson files, scene.xml and every
    mesh (bns.simulation.cache.scene_fingerprint hashes scene.xml and meshes/*.ply; Phase 6 review m8)."""
    scene = Path(scene)
    return signature([*scene.glob("*.json"), *scene.glob("*.geojson"), scene / "scene.xml",
                      *(scene / "meshes").glob("*.ply")])


def validation_signature(root: Path) -> tuple:
    """Stamps of the MATLAB evidence a validation class reads (bns.analysis.readiness.matlab_evidence: every
    comparison.json and its case.json under validation/ and outputs/validation/); the convergence records are in
    configs/simulation.yaml (configs_signature)."""
    root = Path(root)
    return signature([f for base in ("validation", "outputs/validation") for name in ("comparison.json", "case.json")
                      for f in (root / base).glob(f"**/{name}")])


def manifests(root: Path) -> tuple:
    """Stamps of the run manifests bns.app.experiments.runs_of reads (outputs/runs/*/*/manifest.json)."""
    return signature((for_root(root).runs).glob("*/*/manifest.json"))


def runs_of(root: Path, experiment_id: str, stamps: tuple | None = None) -> list[str]:
    """bns.app.experiments.runs_of (it reads every run manifest), remembered by the manifests' stamps: a new, removed
    or rewritten manifest is read again. `stamps`: manifests(root) once for several experiments. A copy."""
    stamps = manifests(root) if stamps is None else stamps
    return list(_RUNS_OF.get((str(root), experiment_id, stamps), lambda: xp.runs_of(root, experiment_id)))


# ---------------------------------------------------------------- contexts
_CONTEXTS = KeyedCache(size=6)


def context(root: Path, e: xp.Experiment) -> ws.Context:
    """The loaded experiment context of a configuration (bns.app.experiments.context), cached by what it depends on:
    dataset, profile, backend, the grid-changing overrides and the configuration and scene files."""
    root = Path(root)
    issues = dataset_issues(root, e.area, e.variant)          # identifiers first: never a path from a raw value
    if issues:
        raise DesignError(issues)
    scene = for_root(root).scenes / e.area / e.variant
    configs = configs_signature(root)
    key = (str(root), e.area, e.variant, xp.base_profile(e), e.backend,
           json.dumps(overrides(root, e, configs), sort_keys=True), configs, scene_signature(scene))
    return _CONTEXTS.get(key, lambda: xp.context(root, e))


# ---------------------------------------------------------------- parsing and hard checks
@dataclass
class Design:
    root: Path
    experiment: xp.Experiment
    stations: list[ws.Station]
    carriers: list[dict]
    radio: ws.RadioSettings
    ctx: ws.Context

    @property
    def selected(self) -> list[dict]:
        return [c for c in self.carriers if c.get("selected", True)]

    def network(self, carrier_id: str | None = None) -> list[dict]:
        """Every carrier that transmits in a run for `carrier_id`: the selected ones and the requested one
        (scripts/run_workspace.py)."""
        return [c for c in self.carriers if c.get("selected", True) or c["id"] == carrier_id]

    def carrier(self, carrier_id: str) -> dict | None:
        return next((c for c in self.carriers if c["id"] == carrier_id), None)


def carriers_of(root: Path, e: xp.Experiment) -> list[dict]:
    """The stored carriers (selected defaults to true, as scripts/run_workspace.py reads them); the five presets when
    none are stored (the workspace opens such an experiment with every preset selected)."""
    if e.carriers:
        return [{**c, "selected": bool(c.get("selected", True))} for c in e.carriers]
    return [{**c, "selected": True} for c in ca.presets(root)]


def _range(errors: list[Issue], name: str, value, where: str, **who) -> None:
    """The core's range of a value; a value that is not a number is refused (never converted: "1.5" is no number)."""
    if not _finite(value):
        errors.append(Issue("value_invalid", f"{where} must be a number, not {_shown(value)}.", where,
                            values={"parameter": name, "value": _shown(value)}, **who))
        return
    try:
        ex.validate_overrides({name: value})
    except ex.ExperimentError as exc:
        errors.append(Issue("value_range", str(exc), where, values={"parameter": name, "value": value}, **who))


def _finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _integer(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _shown(value) -> str:
    """A request value for a message (shortened; never used as a path)."""
    return (value if isinstance(value, str) else repr(value))[:80]


def relative(root: Path, text: str) -> str:
    """A message without the project's absolute path (answers never disclose where the studio's files are)."""
    out = str(text)
    root = Path(root)
    for base in sorted({str(root), str(root.resolve()), root.as_posix(), root.resolve().as_posix()}, key=len,
                       reverse=True):
        out = out.replace(base + "\\", "").replace(base + "/", "").replace(base, ".")
    return out


def dataset_issues(root: Path, area, variant) -> list[Issue]:
    """The study area and dataset of a configuration, checked as identifiers BEFORE any path is built from them: the
    area must be a configured one, the variant a dataset name (no separator, drive, '..' or glob character), and
    only then is its scene looked for. A raw value never reaches the filesystem (a UNC path would open an SMB
    connection; an absolute one would replace the base)."""
    if not isinstance(area, str) or not AREA_ID.fullmatch(area) or area not in study_areas(root):
        return [Issue("area_unknown", f"Unknown study area {_shown(area)}.", "area", values={"area": _shown(area)})]
    if not isinstance(variant, str) or not VARIANT_ID.fullmatch(variant) or ".." in variant:
        return [Issue("variant_invalid", f"Not a dataset name: {_shown(variant)}.", "variant",
                      values={"area": area, "variant": _shown(variant)})]
    if not (for_root(root).scenes / area / variant / "scene.xml").is_file():
        return [Issue("variant_unknown", f"No built dataset {area}/{variant}.", "variant",
                      values={"area": area, "variant": variant})]
    return []


STRING_FIELDS = ("name", "profile", "backend", "created_utc", "modified_utc", "notes")
TEMPLATE_NUMBERS = ("tx_power_dbm", "azimuth_deg", "downtilt_deg", "mast_height_m")
STATION_NUMBERS = ("x", "y", "antenna_height_m", "tx_power_dbm", "azimuth_deg", "downtilt_deg")
STATION_TEXT = ("mount", "pattern", "origin", "antenna_position")
STATION_OPTIONAL_TEXT = ("building_id", "height_category", "source_run")
CARRIER_NUMBERS = ("tx_power_dbm", "azimuth_deg", "downtilt_deg")


def _station_types(d, i: int) -> list[Issue]:
    where = f"stations[{i}]"
    if not isinstance(d, dict):
        return [Issue("station_invalid", f"Station {i + 1} is not an object.", where)]
    sid = d.get("station_id")
    if not isinstance(sid, str) or not sid.strip() or len(sid) > 64:
        return [Issue("station_invalid", f"Station {i + 1} has no valid station_id.", where)]
    who = {"station": sid}
    out = [Issue("value_invalid", f"{sid}: {k} must be a number.", f"{where}.{k}", values={"parameter": k}, **who)
           for k in STATION_NUMBERS if k in d and not _finite(d[k])]
    if "sectors" in d and not _integer(d["sectors"]):
        out.append(Issue("value_invalid", f"{sid}: sectors must be a whole number.", f"{where}.sectors",
                         values={"parameter": "sectors"}, **who))
    if d.get("roof_height_m") is not None and not _finite(d["roof_height_m"]):
        out.append(Issue("value_invalid", f"{sid}: roof_height_m must be a number.", f"{where}.roof_height_m", **who))
    for k in STATION_TEXT:
        if k in d and not isinstance(d[k], str):
            out.append(Issue("station_invalid", f"{sid}: {k} must be text.", f"{where}.{k}", **who))
    for k in STATION_OPTIONAL_TEXT:
        if d.get(k) is not None and not isinstance(d[k], str):
            out.append(Issue("station_invalid", f"{sid}: {k} must be text.", f"{where}.{k}", **who))
    if "enabled" in d and not isinstance(d["enabled"], bool):
        out.append(Issue("station_invalid", f"{sid}: enabled must be true or false.", f"{where}.enabled", **who))
    if d.get("meets_site_rule") is not None and not isinstance(d["meets_site_rule"], bool):
        out.append(Issue("station_invalid", f"{sid}: meets_site_rule must be true, false or null.", where, **who))
    cs = d.get("carriers")
    if cs is not None:
        if not isinstance(cs, list) or not all(isinstance(c, dict) for c in cs):
            return [*out, Issue("station_invalid", f"{sid}: carriers must be a list of carriers or null.",
                                f"{where}.carriers", **who)]
        for j, c in enumerate(cs):
            w = f"{where}.carriers[{j}]"
            if not isinstance(c.get("carrier_id"), str):
                out.append(Issue("station_invalid", f"{sid}: carrier {j + 1} has no carrier_id.", w, **who))
            out += [Issue("value_invalid", f"{sid}: {k} must be a number.", f"{w}.{k}", values={"parameter": k}, **who)
                    for k in CARRIER_NUMBERS if k in c and not _finite(c[k])]
            if "sectors" in c and not _integer(c["sectors"]):
                out.append(Issue("value_invalid", f"{sid}: sectors must be a whole number.", f"{w}.sectors",
                                 values={"parameter": "sectors"}, **who))
            if "enabled" in c and not isinstance(c["enabled"], bool):
                out.append(Issue("station_invalid", f"{sid}: enabled must be true or false.", f"{w}.enabled", **who))
            if "pattern" in c and not isinstance(c["pattern"], str):
                out.append(Issue("station_invalid", f"{sid}: pattern must be text.", f"{w}.pattern", **who))
    return out


def structure_issues(e: xp.Experiment) -> list[Issue]:
    """The shape and types of a configuration (before anything reads it): identifiers, text and numbers where the
    core stores them, carriers, stations and the template as lists and objects of the right kinds."""
    out: list[Issue] = []
    if not isinstance(e.experiment_id, str) or not EXPERIMENT_ID.fullmatch(e.experiment_id) or ".." in e.experiment_id:
        out.append(Issue("experiment_invalid", f"Not an experiment id: {_shown(e.experiment_id)}.", "experiment_id"))
    for k in STRING_FIELDS:
        if not isinstance(getattr(e, k), str):
            out.append(Issue("name_required" if k == "name" else "value_invalid", f"{k} must be text.", k,
                             values={"parameter": k}))
    if not isinstance(e.origin, dict):
        out.append(Issue("origin_invalid", "origin must be an object.", "origin"))
    else:
        run = e.origin.get("opened_from_run")
        if run is not None and (not isinstance(run, str) or not RUN_ID.fullmatch(run) or ".." in run):
            out.append(Issue("origin_invalid", f"Not a run id: {_shown(run)}.", "origin.opened_from_run",
                             values={"run": _shown(run)}))
    if not isinstance(e.template, dict):
        out.append(Issue("template_invalid", "template must be an object.", "template"))
    else:
        t = e.template
        bad = [k for k in TEMPLATE_NUMBERS if k in t and not _finite(t[k])]
        bad += ["sectors"] if "sectors" in t and not _integer(t["sectors"]) else []
        bad += ["hypothetical_height_m"] if t.get("hypothetical_height_m") is not None \
            and not _finite(t["hypothetical_height_m"]) else []
        bad += ["allow_hypothetical"] if "allow_hypothetical" in t and not isinstance(t["allow_hypothetical"], bool) \
            else []
        bad += ["pattern"] if "pattern" in t and t["pattern"] not in PATTERNS else []
        if bad:
            out.append(Issue("template_invalid", f"Template values of the wrong kind: {', '.join(bad)}.", "template",
                             values={"fields": bad}))
    if not isinstance(e.carriers, list):
        out.append(Issue("carriers_invalid", "carriers must be a list.", "carriers"))
    else:
        for i, c in enumerate(e.carriers):
            ok = (isinstance(c, dict) and isinstance(c.get("id"), str) and CARRIER_ID.fullmatch(c["id"])
                  and isinstance(c.get("preset"), str) and _finite(c.get("frequency_hz"))
                  and _finite(c.get("bandwidth_hz"))
                  and all(isinstance(c.get(k, False), bool) for k in ("selected", "added", "custom")))
            if not ok:
                out.append(Issue("carriers_invalid", f"Carrier {i + 1} is not a carrier (id, preset, frequency_hz, "
                                 "bandwidth_hz).", f"carriers[{i}]"))
    if not isinstance(e.stations, list):
        out.append(Issue("stations_invalid", "stations must be a list.", "stations"))
    else:
        for i, d in enumerate(e.stations):
            out += _station_types(d, i)
    return out


def patterns_in_use(stations: list[ws.Station], template_pattern: str | None) -> tuple[str, ...]:
    """Antenna patterns of the stations and of new stations: they bound the supported carrier range (as the
    workspace's patterns_in_use)."""
    return tuple(sorted({s.pattern for s in stations} | {c.pattern for s in stations for c in s.carriers or ()}
                        | ({template_pattern} if template_pattern else set())))


def parse(root: Path, config: dict) -> tuple[Design | None, list[Issue], list[Issue]]:
    """(design, hard technical errors, warnings found on the way); no errors: it can be saved, traced, evaluated."""
    root = Path(root)
    errors: list[Issue] = []
    notes: list[Issue] = []
    if not isinstance(config, dict):
        return None, [Issue("experiment_invalid", "The configuration is not an object.")], notes
    try:
        e = xp.Experiment.from_dict(config)
    except TypeError as exc:
        return None, [Issue("experiment_invalid", f"Not an experiment configuration: {exc}")], notes
    dataset = dataset_issues(root, e.area, e.variant)      # identifiers before any path is built from them
    errors += structure_issues(e)
    if isinstance(e.name, str) and not e.name.strip():
        errors.append(Issue("name_required", "An experiment needs a name.", "name"))
    if any(i.code == "area_unknown" for i in dataset):
        return None, [*errors, *dataset], notes
    errors += dataset
    if any(i.code in ("carriers_invalid", "stations_invalid") for i in errors):
        return None, errors, notes
    if e.profile not in PROFILES:
        errors.append(Issue("profile_unknown", f"Unknown profile {e.profile!r} (preview, standard or custom).",
                            "profile", values={"profile": e.profile}))
    if e.backend not in BACKENDS:
        errors.append(Issue("backend_unknown", f"Unknown backend {e.backend!r} (cpu or gpu).", "backend",
                            values={"backend": e.backend}))
    _range(errors, "rx_height_m", e.rx_height_m, "rx_height_m")
    if e.profile == "custom":
        _range(errors, "cell_size_m", e.cell_size_m, "cell_size_m")
        _range(errors, "rays_per_site", e.rays_per_site, "rays_per_site")
    else:
        if not _finite(e.cell_size_m):
            errors.append(Issue("value_invalid", "cell_size_m must be a number.", "cell_size_m"))
        if not _integer(e.rays_per_site):
            errors.append(Issue("value_invalid", "rays_per_site must be a whole number.", "rays_per_site"))
    radio = e.radio if isinstance(e.radio, dict) else {}
    missing = [k for k in RADIO_FIELDS if k not in radio and k not in OPTIONAL_RADIO_FIELDS]
    if missing:
        errors.append(Issue("radio_missing", f"Radio values missing: {', '.join(missing)}.", "radio",
                            values={"missing": missing}))
    for k in RADIO_FIELDS:
        if k in radio and not (k in OPTIONAL_RADIO_FIELDS and radio[k] is None):
            _range(errors, k, radio[k], f"radio.{k}")

    # carriers: unique ids, known presets, custom values as the core derives them
    carriers = carriers_of(root, e)
    ids = [c.get("id") for c in carriers]
    for cid in sorted({i for i in ids if ids.count(i) > 1}, key=str):
        errors.append(Issue("carrier_duplicate", f"{cid} is twice a carrier of the experiment.", "carriers",
                            carrier=cid, values={"id": cid}))
    preset_ids = {p["id"] for p in ca.presets(root)}

    # stations: readable by the core, unique ids, values inside the core's ranges, known patterns and carriers
    stations: list[ws.Station] = []
    for i, d in enumerate(e.stations if isinstance(e.stations, list) else []):
        sid = d.get("station_id") if isinstance(d, dict) else None
        if _station_types(d, i):                            # reported by structure_issues
            continue
        try:
            s = ws.Station.from_dict(d)
        except (TypeError, ValueError, AttributeError) as exc:
            errors.append(Issue("station_invalid", f"Station {i + 1} is not a station: {exc}", f"stations[{i}]",
                                station=sid))
            continue
        stations.append(s)
        where = f"stations[{i}]"
        if not all(_finite(v) for v in (s.x, s.y, s.antenna_height_m)):
            errors.append(Issue("value_invalid", f"{s.station_id}: position and antenna height must be numbers.",
                                where, station=s.station_id))
            continue
        views = [("", s)] if s.carriers is None else [(f".carriers[{j}]", c) for j, c in enumerate(s.carriers)]
        for suffix, v in views:
            for name, core in STATION_RANGES.items():
                _range(errors, core, getattr(v, name), f"{where}{suffix}.{name}", station=s.station_id,
                       carrier=getattr(v, "carrier_id", None))
            if not _finite(v.azimuth_deg):
                errors.append(Issue("value_invalid", f"{s.station_id}: the sector bearing must be a number.",
                                    f"{where}{suffix}.azimuth_deg", station=s.station_id))
            if v.pattern not in PATTERNS:
                errors.append(Issue("pattern_unknown", f"{s.station_id}: unknown antenna pattern {v.pattern!r}.",
                                    f"{where}{suffix}.pattern", station=s.station_id,
                                    values={"pattern": v.pattern, "patterns": list(PATTERNS)}))
        if s.mount == ws.ROOFTOP:
            if not _finite(s.roof_height_m):
                errors.append(Issue("value_invalid", f"{s.station_id}: a rooftop station needs its roof height.",
                                    where, station=s.station_id))
            else:
                _range(errors, "antenna_height_above_roof_m", s.antenna_height_m - s.roof_height_m,
                       f"{where}.mast_height_m", station=s.station_id)
        elif s.mount == ws.HYPOTHETICAL:
            if s.antenna_height_m <= 0:
                errors.append(Issue("value_range", f"{s.station_id}: the antenna height above ground must be "
                                    "positive.", f"{where}.antenna_height_m", station=s.station_id,
                                    values={"parameter": "antenna_height_m", "value": s.antenna_height_m}))
        else:
            errors.append(Issue("mount_unknown", f"{s.station_id}: mount {s.mount!r} (rooftop or hypothetical).",
                                f"{where}.mount", station=s.station_id, values={"mount": s.mount}))
        own = [c.carrier_id for c in s.carriers or ()]
        for cid in sorted({c for c in own if own.count(c) > 1}):
            errors.append(Issue("station_carrier_duplicate", f"{s.station_id}: {cid} is listed twice.",
                                f"{where}.carriers", station=s.station_id, carrier=cid))
        for cid in own:
            if cid not in ids:
                errors.append(Issue("station_carrier_unknown", f"{s.station_id}: {cid} is not a carrier of the "
                                    "experiment.", f"{where}.carriers", station=s.station_id, carrier=cid))
    sids = [s.station_id for s in stations]
    for sid in sorted({i for i in sids if sids.count(i) > 1}):
        errors.append(Issue("station_duplicate", f"Two stations are called {sid}.", "stations", station=sid))
    if errors:
        return None, errors, notes

    try:
        ctx = context(root, e)
    except ex.ExperimentError as exc:
        code = "backend_unavailable" if e.backend == "gpu" and "GPU" in str(exc) else "experiment_unavailable"
        return None, [Issue(code, relative(root, str(exc)), "backend" if code == "backend_unavailable" else None)], \
            notes
    template_pattern = (e.template or {}).get("pattern") or ws.StationTemplate.baseline(ctx).pattern
    top = da.hypothetical_height_limit(ctx)
    hyp = (e.template or {}).get("hypothetical_height_m")
    if hyp is not None and top is not None and float(hyp) > top:          # finite: checked by structure_issues
        errors.append(height_issue(hyp, top, "template.hypothetical_height_m"))
    patterns = patterns_in_use(stations, template_pattern)
    for c in carriers:
        if c.get("preset") not in preset_ids:
            errors.append(Issue("carrier_preset_unknown", f"{c.get('id')}: no preset {c.get('preset')!r} in "
                                "configs/scenarios.yaml.", "carriers", carrier=c.get("id")))
            continue
        try:
            derived = ca.customize(c, frequency_hz=float(c["frequency_hz"]), bandwidth_hz=float(c["bandwidth_hz"]),
                                   scene_dir=ctx.exp.scene_dir, patterns=patterns)
        except ca.CarrierError as exc:
            errors.append(Issue(f"carrier_{exc.code}", str(exc), "carriers", carrier=c.get("id"), values=exc.values))
            continue
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(Issue("carrier_invalid", f"{c.get('id')}: {exc}", "carriers", carrier=c.get("id")))
            continue
        if not all(same(c.get(k), derived.get(k)) for k in IDENTITY):
            errors.append(Issue("carrier_inconsistent", f"{c['id']} differs from what bns.app.carriers derives for "
                                f"{c['frequency_hz'] / 1e9:g} GHz / {c['bandwidth_hz'] / 1e6:g} MHz.", "carriers",
                                carrier=c["id"], values={"derived_id": derived["id"]}))
        elif not all(same(c.get(k), derived.get(k)) for k in ("gas", "gas_db_per_km")):
            # kept as recorded (e.g. "omitted" carried over from a run before 2026-11-27): never recomputed here
            notes.append(Issue("carrier_gas_differs", f"{c['id']}: gas attenuation recorded as {c.get('gas')} "
                               f"({c.get('gas_db_per_km', '-')} dB/km); bns.app.carriers now gives "
                               f"{derived.get('gas')} "
                               f"({derived.get('gas_db_per_km', '-')} dB/km).", "carriers", carrier=c["id"],
                               values={"recorded": c.get("gas"), "derived": derived.get("gas")}))
    if errors:
        return None, errors, notes
    values = {k: float(radio[k]) for k in RADIO_FIELDS if radio.get(k) is not None}    # optional ones may be absent
    d = Design(root, e, stations, carriers, ws.RadioSettings(**values), ctx)
    errors = station_errors(d)
    return (None if errors else d), errors, notes


def station_errors(d: Design) -> list[Issue]:
    """What the scene refuses (as bns.app.workspace placement does): outside the scene, a host building missing from
    this dataset, a monument, memorial or artwork; and an antenna above open ground higher than the scene's vertical
    extent (design_actions.hypothetical_height_limit: the radio system defines no range for it)."""
    exp, out = d.ctx.exp, []
    hx, hy = exp.area.half_extent_m
    top = da.hypothetical_height_limit(d.ctx)
    for i, s in enumerate(d.stations):
        who = {"station": s.station_id}
        if s.mount == ws.HYPOTHETICAL and top is not None and float(s.antenna_height_m) > top:
            out.append(height_issue(s.antenna_height_m, top, f"stations[{i}].antenna_height_m", station=s.station_id))
        if not (-hx <= s.x <= hx and -hy <= s.y <= hy):
            out.append(Issue("station_outside_scene", f"{s.station_id} at ({s.x:.0f}, {s.y:.0f}) m is outside the "
                             f"scene (±{hx:g} m × ±{hy:g} m).", values={"x": round(s.x), "y": round(s.y)}, **who))
        elif s.mount == ws.ROOFTOP:
            b = d.ctx.building(s.building_id)
            if b is None:
                out.append(Issue("station_building_missing", f"{s.station_id}: building {s.building_id} is not in "
                                 f"the dataset {exp.variant}.", values={"building": s.building_id}, **who))
            elif sites.is_structure_not_building(b.tags or {}):
                out.append(Issue("station_on_monument", f"{s.station_id}: {b.building_id} is a monument, memorial "
                                 "or artwork, never a transmitter site.", values={"building": b.building_id}, **who))
    return out


def height_issue(height_m: float, top_m: float, where: str, station: str | None = None) -> Issue:
    """An antenna above open ground higher than the scene's vertical extent (its tallest building)."""
    who = f"{station}: " if station else "New stations: "
    code = "hypothetical_height_range" if station else "template_hypothetical_height_range"
    return Issue(code, f"{who}an antenna {float(height_m):g} m above open ground is higher than "
                 f"the scene's vertical extent ({top_m:g} m, its tallest building); the radio system defines no range "
                 "for it.", where, station=station, values={"height_m": float(height_m), "max_m": float(top_m)})


def design(root: Path, config: dict) -> Design:
    d, errors, _ = parse(root, config)
    if errors:
        raise DesignError(errors)
    return d


# ---------------------------------------------------------------- validation (errors, warnings, classification)
def _station_view(d: Design, s: ws.Station, lonlat: tuple) -> dict:
    on = []
    for c in d.carriers:
        v = ws.on_carrier(s, c["id"])
        on.append({"carrier_id": c["id"], "transmitting": v is not None} if v is None else {
            "carrier_id": c["id"], "transmitting": True, "tx_power_dbm": v.tx_power_dbm, "pattern": v.pattern,
            "sectors": v.sectors, "azimuth_deg": v.azimuth_deg, "downtilt_deg": v.downtilt_deg,
            "bearings_deg": list(v.bearings_deg)})
    b = d.ctx.building(s.building_id) if s.mount == ws.ROOFTOP and s.building_id else None
    return {"station_id": s.station_id, "x": s.x, "y": s.y, "lon": lonlat[0], "lat": lonlat[1],
            "enabled": s.enabled, "carriers_mode": "all" if s.carriers is None else "explicit", "on_carriers": on,
            "nearest_station_m": ws.nearest_station_m(s, d.stations), "mast_height_m": s.mast_height_m,
            "bearings_deg": list(s.bearings_deg), "height_display": da.height_display(b) if b is not None else None}


def validate(root: Path, config: dict) -> dict:
    """Errors (block saving and simulating), warnings (scientific, never blocking), the classification the design
    would have and what the workspace derives for each station."""
    t0 = time.perf_counter()
    d, errors, notes = parse(root, config)
    out = {"valid": not errors, "errors": [e.out() for e in errors], "warnings": [n.out() for n in notes],
           "classification": None, "classification_note": None, "deviations": [], "stations": [], "carriers": [],
           "profiles": profiles(root), "profile": None, "dataset": None, "template": None, "limitations": [],
           "deviation_texts": [], "candidate_6g": []}
    if d is None:
        out["seconds"] = round(time.perf_counter() - t0, 4)
        return out
    exp, warnings = d.ctx.exp, list(notes)
    receiver = exp.area.receiver_box()
    rule = exp.candidate_rule
    for s in d.stations:
        who = {"station": s.station_id}
        if not receiver.covers(Point(s.x, s.y)):
            warnings.append(Issue("outside_receiver_area", f"{s.station_id} stands outside the receiver area.", **who))
        if s.mount == ws.HYPOTHETICAL:
            warnings.append(Issue("hypothetical", f"{s.station_id}: hypothetical location (an antenna on open ground, "
                                  "not an assessed installation site).", **who))
        else:
            b = d.ctx.building(s.building_id)
            meets = ws.meets_rule(d.ctx, b)
            if not meets:
                warnings.append(Issue("off_rule_roof", f"{s.station_id} on {b.building_id}, a roof outside the "
                                      "candidate rule.", values={
                                          "building": b.building_id, "roof_height_m": float(b.height.height_m),
                                          "roof_area_m2": float(b.polygon.area), "category": b.height.category,
                                          "min_roof_height_m": rule["min_roof_height_m"],
                                          "min_roof_area_m2": rule["min_roof_area_m2"],
                                          "categories": list(rule["categories"])}, **who))
            if float(b.height.height_m) < float(rule["min_roof_height_m"]):
                warnings.append(Issue("below_rule_height", f"{s.station_id}: roof {b.height.height_m:g} m, below the "
                                      f"site rule's {rule['min_roof_height_m']:g} m.",
                                      values={"roof_height_m": float(b.height.height_m),
                                              "min_roof_height_m": rule["min_roof_height_m"]}, **who))
            if s.meets_site_rule is not None and bool(s.meets_site_rule) != meets:
                warnings.append(Issue("site_rule_flag_differs", f"{s.station_id}: recorded as "
                                      f"{'meeting' if s.meets_site_rule else 'outside'} the site rule, which this "
                                      "dataset's roof does not confirm.", **who))
        near = ws.nearest_station_m(s, d.stations) if s.enabled else None
        if near is not None and near < float(rule["min_spacing_m"]):
            warnings.append(Issue("spacing", f"{s.station_id}: {near:.0f} m from the nearest station, closer than the "
                                  f"site rule's {rule['min_spacing_m']:g} m.",
                                  values={"distance_m": near, "min_spacing_m": rule["min_spacing_m"]}, **who))
    for c in d.selected:
        on = ws.transmitting(d.stations, c["id"])
        out["carriers"].append({"carrier_id": c["id"], "transmitting_stations": [v.station_id for _, v in on],
                                "generation": ws.generation(c), "candidate_6g": da.is_candidate_6g(c)})
        if d.stations and not on:
            warnings.append(Issue("no_transmitter", f"No enabled station transmits on {c['id']}.", carrier=c["id"]))
    warnings += spectrum_issues(root, d.carriers)                       # A6: a warning, never an error
    try:
        lonlat = to_wgs84(exp.area, [s.x for s in d.stations], [s.y for s in d.stations])
    except Exception:                                   # noqa: BLE001 - positions are a convenience of the map
        lonlat = [(None, None)] * len(d.stations)
    out["stations"] = [_station_view(d, s, ll) for s, ll in zip(d.stations, lonlat, strict=True)]
    out["profile"] = {"name": exp.profile.name, "cell_size_m": float(exp.profile.cell_size_m),
                      "rays_per_site": int(exp.profile.rays_per_site), "outdoor_cells": int(exp.outdoor.sum())}
    out["dataset"] = dataset_info(d.ctx)
    out["template"] = asdict(da.template(d.ctx, d.experiment.template))
    out["limitations"] = da.limitation_texts(d.ctx.exp)
    out["candidate_6g"] = [c["id"] for c in d.carriers if da.is_candidate_6g(c)]
    classification, _ = run_classification(d, [c["id"] for c in d.selected])
    if classification is not None:
        out["classification"] = classification
        out["deviations"] = list(classification["deviations"])
        out["deviation_texts"] = da.deviation_texts(classification["deviations"])
    else:
        out["classification_note"] = "no enabled station transmits on a selected carrier: no classification"
    out["warnings"] = [w.out() for w in warnings]
    out["seconds"] = round(time.perf_counter() - t0, 4)
    return out


_PROFILES = KeyedCache(size=8)


def profiles(root: Path) -> dict:
    """The profiles a design may name with their cell size, ray count and status (configs/simulation.yaml): what
    the workspace writes into a configuration when the profile changes (on_profile_change). Remembered by the
    configuration files' stamps (every live validation asked for it: two parses of four files); a copy."""
    def compute() -> dict:
        sim = read_yaml(Path(root) / "configs" / "simulation.yaml") or {}
        out = {}
        for name in ("preview", "standard"):
            base = ex.baseline_values(root, name)
            out[name] = {"cell_size_m": float(base["cell_size_m"]), "rays_per_site": int(base["rays_per_site"]),
                         "status": str(((sim.get("profiles") or {}).get(name) or {}).get("status", ""))}
        return out

    found = _PROFILES.get((str(root), configs_signature(root)), compute)
    return {name: dict(values) for name, values in found.items()}


def spectrum_issues(root: Path, carriers: list[dict]) -> list[Issue]:
    """The WRC-27 band check of the candidate 6G carriers (bns.app.design_actions.spectrum_warnings) as validation
    warnings: the channel, the nearest band under study and the source, in MHz for the sentence (the band edges are
    whole MHz; never an error)."""
    out = []
    for w in da.spectrum_warnings(root, carriers):
        v = w["values"]
        lo, hi = v["channel_hz"]
        n = v["nearest"]
        out.append(Issue(w["code"], f"{w['carrier']}: channel {lo / 1e6:g}-{hi / 1e6:g} MHz is outside the bands under "
                         f"study for IMT in ITU Region {v['region']} at WRC-27 (nearest {n['low_hz'] / 1e6:g}-"
                         f"{n['high_hz'] / 1e6:g} MHz; {v['source']}).", "carriers", carrier=w["carrier"],
                         values={"channel_low_mhz": lo / 1e6, "channel_high_mhz": hi / 1e6,
                                 "nearest_low_mhz": n["low_hz"] / 1e6, "nearest_high_mhz": n["high_hz"] / 1e6,
                                 "region": v["region"], "source": v["source"]}))
    return out


# ---------------------------------------------------------------- trace status
def expected_seconds(root: Path, jobs: list) -> tuple[float | None, str | None]:
    """workspace_runs.expected_trace_seconds (a scan of the cache metadata), at most every TTL_SECONDS."""
    if not jobs:
        return None, None
    j = jobs[0]
    key = ("expected", str(root), int(j.rays_per_site), float(j.grid.cell_size_m), j.engine.get("variant"),
           j.scene_fingerprint)
    return _timed(key, lambda: wr.expected_trace_seconds(trace_cache(root), jobs))


def retry_rate(root: Path) -> float | None:
    return _timed(("retry", str(root)), lambda: wr.retry_rate(root))


def estimate_seconds(missing: int, expected: float | None, rate: float | None) -> float | None:
    """The run's own estimate when it starts (bns.app.workspace_runs.RunState.remaining_seconds before any trace)."""
    if not missing or expected is None:
        return None if missing else 0.0
    state = wr.RunState(Path("."), {"started_utc": datetime.now(UTC).isoformat()}, True,
                        {"jobs": missing, "cached": 0, "to_trace": missing},
                        {"batch_size": wr.batch_size(expected), "expected_seconds": expected}, None, 0, missing, None,
                        [], [], False, None, None, None, False, None, False, retry_rate=rate)
    return state.remaining_seconds


def run_resources(root: Path, d: Design, requested: list[str], reader: TraceCache | None = None) -> dict:
    """bns.app.resources for a run of the requested carriers: the estimate, this computer and the issues (errors
    refuse the job, warnings are shown)."""
    reader = reader or trace_cache(root)
    need = rs.for_run(d.ctx, d.stations, d.carriers, requested, reader.has)
    have = rs.machine(for_root(root).pathgain_cache)
    return rs.summary(need, have, rs.check(need, have))


def trace_status(root: Path, config: dict) -> dict:
    t0 = time.perf_counter()
    d = design(root, config)
    reader = trace_cache(root)
    selected = d.selected
    design_jobs = ws.jobs(d.ctx, d.stations, selected) if selected else {}
    per = {c["id"]: ws.evaluation_jobs(design_jobs, selected, c["id"]) for c in selected}
    status = ws.trace_status(per, reader) if d.stations else {}
    every = list(dict.fromkeys(sj.job.key() for js in design_jobs.values() for sj in js))
    missing_all = [k for k in every if not reader.has(k)]
    first = [sj.job for js in design_jobs.values() for sj in js][:1]
    expected, basis = expected_seconds(root, first)
    rate = retry_rate(root)
    per_station = da.traced_per_station(d.ctx, d.stations, selected, reader) if d.stations else {}
    carriers = []
    for c in selected:
        st = status.get(c["id"])
        on = ws.transmitting(d.stations, c["id"])
        n = st.missing if st else 0
        carriers.append({"carrier_id": c["id"], "transmitting": bool(on), "stations": [v.station_id for _, v in on],
                         "jobs": st.jobs if st else 0, "cached": st.cached if st else 0, "missing": n,
                         "complete": bool(st and st.complete), "estimate_seconds": estimate_seconds(n, expected, rate),
                         "per_station": [{"station_id": sid, "cached": k, "jobs": jn}
                                         for sid, (k, jn) in (per_station.get(c["id"]) or {}).items()]})
    return {"carriers": carriers, "resources": run_resources(root, d, [c["id"] for c in selected], reader),
            "all": {"jobs": len(every), "cached": len(every) - len(missing_all), "missing": len(missing_all),
                    "estimate_seconds": estimate_seconds(len(missing_all), expected, rate)},
            "expected_trace_seconds": expected, "basis": basis,
            "batch_size": wr.batch_size(expected) if missing_all else None,
            "worker_start_seconds": wr.WORKER_START_SECONDS, "retry_rate": rate,
            "max_retry_rate": wr.MAX_RETRY_RATE, "coverage_target": coverage_target(root, d.experiment),
            "profile": {"name": d.ctx.exp.profile.name, "cell_size_m": d.ctx.exp.profile.cell_size_m,
                        "rays_per_site": d.ctx.exp.profile.rays_per_site,
                        "outdoor_cells": int(d.ctx.exp.outdoor.sum()), "backend": d.ctx.exp.backend},
            "seconds": round(time.perf_counter() - t0, 4)}


# ---------------------------------------------------------------- evaluation
RUN_LAYERS = ("path_gain_db", "rx_power_dbm", "sinr_db", "rate_bps", "covered", "serving_site", "serving_sector",
              "interference_dbm", "rate_3gpp_bps")      # the names a run records (bns.app.run_record)


@dataclass
class Stored:
    evaluation_id: str
    carrier: str
    area: str
    layers: dict
    index_labels: dict
    x: np.ndarray
    y: np.ndarray
    cell_size_m: float
    outdoor: np.ndarray
    answer: dict
    encoded: dict = field(default_factory=dict)


class Evaluations:
    """A small LRU of evaluations (an evaluation is a pure function of its key's inputs)."""

    def __init__(self, size: int = 48):
        self.size, self.items, self.lock = size, OrderedDict(), threading.Lock()

    def get(self, key: str) -> Stored | None:
        with self.lock:
            hit = self.items.get(key)
            if hit is not None:
                self.items.move_to_end(key)
            return hit

    def put(self, item: Stored) -> Stored:
        with self.lock:
            self.items[item.evaluation_id] = item
            self.items.move_to_end(item.evaluation_id)
            while len(self.items) > self.size:
                self.items.popitem(last=False)
        return item


EVALUATIONS = Evaluations()


def evaluation_key(d: Design, carrier: dict, network: list[dict]) -> str:
    """SHA-256 of what the evaluation depends on: the context (dataset, scene, engine, grid-changing values, the
    configuration files), the stations, radio values, the carrier and the network's carriers."""
    e = d.experiment
    configs = configs_signature(d.root)
    subset = {"kind": "carrier", "area": e.area, "variant": e.variant, "profile": xp.base_profile(e),
              "overrides": overrides(d.root, e, configs), "backend": e.backend, "scene": d.ctx.scene_fingerprint,
              "engine": d.ctx.engine, "configs": [list(s[1:]) for s in configs],
              "stations": [asdict(s) for s in d.stations], "radio": asdict(d.radio), "carrier": carrier,
              "network": network}
    return hashlib.sha256(canonical(subset).encode("utf-8")).hexdigest()


def _runs_to_try(root: Path, e: xp.Experiment) -> list[Path]:
    """The experiment's own runs and the run it was opened from (as the workspace's saved_run_dirs)."""
    origin = (e.origin or {}).get("opened_from_run") if isinstance(e.origin, dict) else None
    names = list(dict.fromkeys([*runs_of(root, e.experiment_id), *([origin] if origin else [])]))
    names = [n for n in names if isinstance(n, str) and RUN_ID.fullmatch(n) and ".." not in n]   # run keys only
    base = for_root(root).runs
    return [base / mode / n for n in names for mode in ("research", "development") if (base / mode / n).is_dir()]


def _store_carrier(d: Design, key: str, carrier: dict, ev: ws.Evaluation, source: str, run_id: str | None,
                   classification: dict | None) -> Stored:
    layers = {("serving_site" if k == "serving_station" else k): v for k, v in ev.layers.items()}
    layers = {k: layers[k] for k in RUN_LAYERS if k in layers}
    exp = d.ctx.exp
    answer = {"evaluation_id": key, "carrier": carrier["id"], "source": source, "run_id": run_id,
              "label": CACHE_LABEL if source == "cache" else f"recorded arrays of run {run_id}",
              "summary": plain(ev.summary), "layers": list(layers), "station_ids": list(ev.station_ids),
              "sectors": [[s, n] for s, n in ev.sectors], "trace_seconds": float(ev.trace_seconds),
              "traces": len(ev.job_keys), "radio": asdict(ev.radio), "classification": classification,
              "grid": {"shape": list(exp.outdoor.shape), "cell_size_m": float(exp.grid.cell_size_m),
                       "outdoor_cells": int(exp.outdoor.sum())}}
    labels = {"serving_site": list(ev.station_ids), "serving_sector": [f"{s} #{n}" for s, n in ev.sectors]}
    return EVALUATIONS.put(Stored(key, carrier["id"], exp.area.name, layers, labels, exp.grid.x_centers,
                                  exp.grid.y_centers, float(exp.grid.cell_size_m), exp.outdoor, answer))


def _evaluate_carrier(d: Design, carrier: dict, classification: dict | None, *, strict: bool) -> Stored | dict:
    """The stored evaluation, or (strict=False) a dict describing why there is none."""
    network = d.network(carrier["id"])
    key = evaluation_key(d, carrier, network)
    hit = EVALUATIONS.get(key)
    if hit is not None:
        return hit
    if not ws.transmitting(d.stations, carrier["id"]):
        err = ApiError(409, "no_transmitter", f"No enabled station transmits on {carrier['id']}.",
                       {"carrier": carrier["id"]})
        if strict:
            raise err
        return {"code": "no_transmitter"}
    reader = trace_cache(d.root)
    js = ws.evaluation_jobs(ws.jobs(d.ctx, d.stations, network), network, carrier["id"])
    st = ws.trace_status({carrier["id"]: js}, reader)[carrier["id"]]
    ev, source, run_id = None, "cache", None
    if st.complete:
        try:
            ev = ws.evaluate(d.ctx, d.stations, carrier, d.radio, reader.get, network)
        except ws.MissingTraces:
            ev = None
    if ev is None:
        for run_dir in _runs_to_try(d.root, d.experiment):
            ev = ws.evaluation_from_run(d.ctx, d.stations, carrier, d.radio, run_dir, network)
            if ev is not None:
                source, run_id = "run", run_dir.name
                break
    if ev is None:
        details = {"carrier": carrier["id"], "jobs": st.jobs, "cached": st.cached, "missing": st.missing}
        if strict:
            raise ApiError(409, "traces_missing", f"{st.missing} of {st.jobs} traces of {carrier['id']} are not in the "
                           "path-gain cache: the result needs ray tracing.", details)
        return {"code": "traces_missing", **details}
    return _store_carrier(d, key, carrier, ev, source, run_id, classification)


def _store_generation(d: Design, base_key: str, g: ws.GenerationResult, station_ids: list[str]) -> Stored:
    key = hashlib.sha256(f"{base_key}/generation_{g.generation}".encode()).hexdigest()
    exp = d.ctx.exp
    answer = {"evaluation_id": key, "generation": g.generation, "carrier": f"generation_{g.generation}",
              "carriers": list(g.carriers), "summary": plain(g.summary), "layers": list(g.layers),
              "served_share_per_station": da.serving_share_per_station(g.layers["serving_station"], exp.outdoor,
                                                                       station_ids)
              if "serving_station" in g.layers else {}}
    labels = {"serving_station": list(station_ids), "serving_carrier": list(g.carriers)}
    return EVALUATIONS.put(Stored(key, f"generation_{g.generation}", exp.area.name, dict(g.layers), labels,
                                  exp.grid.x_centers, exp.grid.y_centers, float(exp.grid.cell_size_m), exp.outdoor,
                                  answer))


def run_classification(d: Design, requested: list[str]) -> tuple[dict | None, dict]:
    """The classification a run of these carriers would record (scripts/run_workspace.py: the network is the selected
    carriers and the requested ones; the simulated carriers are the requested ones a station transmits on;
    bns.app.run_record classifies with both), and that scope."""
    network = [c for c in d.carriers if c.get("selected", True) or c["id"] in requested]
    simulated = [c for c in network if c["id"] in requested and ws.transmitting(d.stations, c["id"])]
    scope = {"carriers": [c["id"] for c in simulated], "network": [c["id"] for c in network]}
    if not simulated or not any(s.enabled for s in d.stations):
        return None, scope
    return classification_out(ws.classify(d.ctx, d.stations, d.radio, simulated, network)).model_dump(), scope


def evaluate(root: Path, config: dict, carrier_id: str, *, generations: bool = True, scope: str = "all") -> dict:
    """The design's results on one carrier (409 traces_missing / no_transmitter when there are none) and, when several
    carriers are selected, ws.by_generation over the selected carriers whose results exist. The classification is the
    one a run would record for `scope`: all selected carriers, or the shown carrier only."""
    t0 = time.perf_counter()
    d = design(root, config)
    carrier = d.carrier(carrier_id)
    if carrier is None:
        raise ApiError(404, "not_found", f"No carrier {carrier_id!r} in the configuration", {"carrier": carrier_id})
    if not any(s.enabled for s in d.stations):
        raise ApiError(409, "no_transmitter", "No enabled station.", {"carrier": carrier_id})
    requested = [carrier_id] if scope == "shown" else [c["id"] for c in d.selected]
    classification, classified = run_classification(d, requested)
    main = _evaluate_carrier(d, carrier, classification, strict=True)
    answer = {**main.answer, "classification": classification, "classification_scope": {"scope": scope, **classified},
              "generations": [], "other_carriers": {},
              "deviation_texts": da.deviation_texts(classification["deviations"]) if classification else []}
    if generations and len(d.selected) > 1:
        evaluated, states = {}, {}
        for c in d.selected:
            r = main if c["id"] == carrier_id else _evaluate_carrier(d, c, classification, strict=False)
            if isinstance(r, Stored):
                evaluated[c["id"]] = r
                states[c["id"]] = {"state": "current", "source": r.answer["source"], "run_id": r.answer["run_id"],
                                   "evaluation_id": r.evaluation_id, "summary": r.answer["summary"],
                                   "layers": r.answer["layers"]}
            else:
                states[c["id"]] = {"state": r["code"], **{k: v for k, v in r.items() if k != "code"}}
        answer["other_carriers"] = states
        evs = {cid: _as_evaluation(r) for cid, r in evaluated.items()}
        gens = ws.by_generation(d.ctx, evs, [c for c in d.selected if c["id"] in evs])
        if len(gens) > 1 or any(len(g.carriers) > 1 for g in gens.values()):
            ids = next(iter(evaluated.values())).answer["station_ids"]
            answer["generations"] = [_store_generation(d, main.evaluation_id, g, ids).answer for g in gens.values()]
    answer["seconds"] = round(time.perf_counter() - t0, 4)
    return answer


def _as_evaluation(s: Stored) -> ws.Evaluation:
    """The layers by_generation reads, under the workspace's names."""
    layers = {("serving_station" if k == "serving_site" else k): v for k, v in s.layers.items()}
    return ws.Evaluation(s.carrier, layers, s.answer["summary"], s.answer["station_ids"],
                         [tuple(x) for x in s.answer["sectors"]], s.answer["trace_seconds"], (), None)


def stored(evaluation_id: str) -> Stored:
    hit = EVALUATIONS.get(evaluation_id)
    if hit is None:
        raise ApiError(404, "evaluation_expired", "No such evaluation in memory (evaluate the design again).",
                       {"evaluation_id": evaluation_id})
    return hit


# ---------------------------------------------------------------- new experiments
def default_area(root: Path) -> str:
    """The approved study area (as the workspace's new_experiment), else the first configured one."""
    areas = study_areas(root)
    approved = [k for k, a in areas.items() if getattr(a, "approved", False)]
    return approved[0] if approved else next(iter(areas))


def default_variant(root: Path, area: str) -> str:
    """The area's primary variant (configs/study_area.yaml), else its first built dataset."""
    primary = area_config(root, area).get("primary_variant")
    scenes = for_root(root).scenes / area
    if primary and (scenes / primary / "scene.xml").is_file():
        return primary
    built = sorted(p.parent.name for p in scenes.glob("*/scene.xml"))
    if not built:
        raise ApiError(422, "variant_unknown", f"No built dataset for {area}.", {"area": area})
    return built[0]


def templates(root: Path, area: str | None = None) -> dict:
    """The templates of a new experiment (A13): the research baseline (its standard profile on the CPU, unlike a plain
    New experiment, which starts on the preview profile), and one sensitivity experiment per recorded case
    (bns.app.design_actions.sensitivity_templates), each with the classification bns gives a new experiment from it on
    the area's primary dataset (ws.classify; no station yet)."""
    area = area or default_area(root)
    if not isinstance(area, str) or not AREA_ID.fullmatch(area) or area not in study_areas(root):
        raise DesignError([Issue("area_unknown", f"Unknown study area {_shown(area)}.", "area",
                                 values={"area": _shown(area)})])
    base = baseline_config(root, "template", area, profile=TEMPLATE_PROFILE)
    ctx = context(root, base)
    carriers = [c for c in base.carriers if c.get("selected", True)]

    def classified(e: xp.Experiment) -> dict:
        return classification_out(ws.classify(ctx, [], ws.RadioSettings(**e.radio), carriers)).model_dump()

    out = [{"kind": "baseline", "id": "research_baseline", "classification": classified(base)}]
    for t in da.sensitivity_templates(root):
        out.append({"kind": "sensitivity", **t, "classification": classified(da.sensitivity_experiment(base, t))})
    return {"area": area, "variant": base.variant, "templates": out}


def from_template(root: Path, name: str, template_id: str, area: str | None = None,
                  variant: str | None = None) -> xp.Experiment:
    """A new experiment from a template: the research baseline (standard profile on the CPU), with a sensitivity
    template's one value (design_actions.sensitivity_experiment)."""
    base = baseline_config(root, name, area, variant, profile=TEMPLATE_PROFILE)
    if template_id == "research_baseline":
        return base
    found = next((t for t in da.sensitivity_templates(root) if t["id"] == template_id), None)
    if found is None:
        raise ApiError(404, "not_found", f"No template {template_id!r}", {"template": template_id})
    return da.sensitivity_experiment(base, found)


TEMPLATE_PROFILE = "standard"          # the research baseline's profile (configs/simulation.yaml: approved)


def baseline_config(root: Path, name: str, area: str | None = None, variant: str | None = None,
                    profile: str = "preview") -> xp.Experiment:
    """A new experiment from the research baseline: the station template and radio values of the baseline
    (StationTemplate.baseline, RadioSettings.baseline), the five preset carriers, the area's primary variant and the
    profile's cell size and ray count."""
    area = area or default_area(root)
    issues = dataset_issues(root, area, variant if variant is not None else "unchecked")
    if issues and issues[0].code == "area_unknown" or (variant is not None and issues):
        raise ApiError(422, issues[0].code, issues[0].message, issues[0].values)
    variant = variant or default_variant(root, area)
    base = ex.baseline_values(root, profile)
    e = xp.Experiment.new(name, area=area, variant=variant, profile=profile, cell_size_m=float(base["cell_size_m"]),
                          rays_per_site=int(base["rays_per_site"]), backend="cpu",
                          rx_height_m=float(base["rx_height_m"]), radio={},
                          carriers=[{**c, "selected": True} for c in ca.presets(root)], stations=[])
    try:
        ctx = context(root, e)
    except ex.ExperimentError as exc:
        raise ApiError(422, "experiment_unavailable", relative(root, str(exc))) from exc
    e.radio = asdict(ws.RadioSettings.baseline(ctx))
    e.template = asdict(ws.StationTemplate.baseline(ctx))
    return e


# -------------------------------------------------------- design actions (bns.app.design_actions, nothing saved)
_RULE_ROOFS = KeyedCache(size=6)


def working(root: Path, config: dict) -> tuple[xp.Experiment, list[ws.Station]]:
    """A working configuration read for an action: its shape and dataset checked as identifiers first (never a path from
    a raw value), its stations read by the core; 422 otherwise."""
    if not isinstance(config, dict):
        raise DesignError([Issue("experiment_invalid", "The configuration is not an object.")])
    try:
        e = xp.Experiment.from_dict(json.loads(json.dumps(config)))
    except (TypeError, ValueError) as exc:
        raise DesignError([Issue("experiment_invalid", f"Not an experiment configuration: {exc}")]) from exc
    issues = dataset_issues(root, e.area, e.variant) + structure_issues(e)
    if issues:
        raise DesignError(issues)
    try:
        return e, xp.stations(e)
    except (TypeError, ValueError, AttributeError) as exc:
        raise DesignError([Issue("stations_invalid", f"Not a station list: {exc}", "stations")]) from exc


def _context(root: Path, e: xp.Experiment) -> ws.Context:
    try:
        return context(root, e)
    except ex.ExperimentError as exc:
        raise ApiError(422, "experiment_unavailable", relative(root, str(exc))) from exc


def _station_dicts(stations: list[ws.Station]) -> list[dict]:
    return json.loads(json.dumps([asdict(s) for s in stations], ensure_ascii=False))


def rule_roofs(ctx: ws.Context) -> int:
    """How many roofs the site rule accepts in the receiver area (ws.rule_candidates, with its spacing)."""
    key = (ctx.exp.area.name, ctx.exp.variant, ctx.scene_fingerprint,
           json.dumps(ctx.exp.candidate_rule, sort_keys=True, default=str))
    return _RULE_ROOFS.get(key, lambda: len(ws.rule_candidates(ctx)))


def dataset_info(ctx: ws.Context) -> dict:
    """The dataset of a design: the share of synthetic heights (its quality report), the roofs the site rule accepts
    and the rule's thresholds."""
    exp = ctx.exp
    return {"area": exp.area.name, "variant": exp.variant, "synthetic_percent": da.synthetic_percent(ctx),
            "rule_roofs": rule_roofs(ctx),
            "site_rule": {**{k: exp.candidate_rule.get(k) for k in ("min_roof_height_m", "min_roof_area_m2",
                                                                     "min_spacing_m")},
                          "antenna_position": exp.site_rule.get("antenna_position")},
            "mechanisms": asdict(exp.config.mechanisms)}


def change_dataset(root: Path, config: dict, area: str | None, variant: str | None) -> dict:
    """Another dataset (variant, or another area) for the working configuration: da.change_dataset (stations re-bound to
    the same buildings, those whose building is missing dropped; another area takes no station). Without a variant the
    area's primary variant (configs/study_area.yaml)."""
    e, _ = working(root, config)
    area = area if area is not None else e.area
    if variant is None:
        issues = dataset_issues(root, area, "unchecked")
        if issues and issues[0].code == "area_unknown":
            raise DesignError(issues)
        variant = default_variant(root, area)
    issues = dataset_issues(root, area, variant)
    if issues:
        raise DesignError(issues)
    try:
        out = da.change_dataset(root, e, area, variant, context=context)
    except ex.ExperimentError as exc:
        raise ApiError(422, "experiment_unavailable", relative(root, str(exc))) from exc
    ctx = _context(root, out.experiment)
    return {"config": json.loads(json.dumps(out.experiment.to_dict(), ensure_ascii=False)), "dropped": out.dropped,
            "cleared": out.cleared, "dataset": dataset_info(ctx)}


def rule_stations(root: Path, config: dict, count: int) -> dict:
    """"Place on N rule roofs": stations S1..SN on the first N roofs of the site rule with the experiment's template
    (da.rule_stations; they replace the stations). count 0: only how many roofs the rule gives."""
    e, stations = working(root, config)
    ctx = _context(root, e)
    total = rule_roofs(ctx)
    if count == 0:
        return {"stations": _station_dicts(stations), "rule_roofs": total, "placed": 0}
    if total == 0:
        raise ApiError(409, "no_rule_roofs", "The site rule accepts no roof in the receiver area.", {"rule_roofs": 0})
    placed = da.rule_stations(ctx, da.template(ctx, e.template), count)
    return {"stations": _station_dicts(placed), "rule_roofs": total, "placed": len(placed)}


def rule_roof_positions(root: Path, config: dict) -> dict:
    """Where the roofs the site rule accepts are (ws.rule_candidates, tallest first, with its spacing): the Studio
    map's candidate roofs."""
    e, _ = working(root, config)
    ctx = _context(root, e)
    found = ws.rule_candidates(ctx)
    try:
        lonlat = to_wgs84(ctx.exp.area, [c.x for c in found], [c.y for c in found])
    except Exception:                                   # noqa: BLE001 - positions are a convenience of the map
        lonlat = [(None, None)] * len(found)
    return {"candidates": [{"building_id": c.building_id, "x": float(c.x), "y": float(c.y), "lon": lon, "lat": lat,
                            "roof_height_m": float(c.roof_height_m), "height_category": c.height_category}
                           for c, (lon, lat) in zip(found, lonlat, strict=True)]}


def apply_template(root: Path, config: dict) -> dict:
    """"Apply to all": the new-station template's values on every station (da.apply_template)."""
    e, stations = working(root, config)
    ctx = _context(root, e)
    return {"stations": _station_dicts(da.apply_template(stations, da.template(ctx, e.template)))}


def reset_to_baseline(root: Path, config: dict) -> dict:
    """The research baseline (da.reset_to_baseline) and whether the configuration files still hold the recorded
    research baseline (bns.analysis.research_baseline: configs/research_baseline.yaml)."""
    from bns.analysis import research_baseline

    e, _ = working(root, config)
    try:
        out = da.reset_to_baseline(root, e, context=context)
    except ex.ExperimentError as exc:
        raise ApiError(422, "experiment_unavailable", relative(root, str(exc))) from exc
    modified = [i.name for i in research_baseline.modified(root)]
    return {"config": json.loads(json.dumps(out.to_dict(), ensure_ascii=False)),
            "configuration_files": {"state": "modified" if modified else "baseline", "modified": modified}}


def station_carriers(root: Path, config: dict, station_id: str | list[str], op: str, carrier_id: str | None = None,
                     field_name: str | None = None, value=None) -> dict:
    """One station's carriers (bns.app.design_actions): set one value of one of its carriers (its carriers become its
    own, as the inspector lists them), give it its own carriers, one set of values on every selected carrier, or its
    antenna on a mast of `value` metres above its roof (da.on_mast; a hypothetical station keeps its height)."""
    e, stations = working(root, config)
    ids = [station_id] if isinstance(station_id, str) else list(station_id)
    if not ids:
        raise ApiError(422, "invalid_request", "Name at least one station.")
    carriers = carriers_of(root, e)
    out, listed = [], []
    for sid in ids:
        s = next((x for x in stations if x.station_id == sid), None)
        if s is None:
            raise ApiError(404, "not_found", f"No station {sid!r} in the configuration", {"station": sid})
        listed, selected = da.listed_carriers(s, carriers)
        try:
            if op == "set":
                out.append(da.edit_station_carrier(s, listed, selected, str(carrier_id), str(field_name), value))
            elif op == "own":
                out.append(da.own_carriers(s, listed, selected))
            elif op == "one_set":
                out.append(da.one_set(s))
            elif op == "mast":
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError("The mast height must be a number.")
                out.append(da.on_mast(s, float(value)))
            else:
                raise ApiError(422, "invalid_request", f"Unknown station operation {op!r}")
        except ValueError as exc:
            raise ApiError(422, "invalid_request", str(exc)) from exc
    done = _station_dicts(out)
    return {"station": done[0], "stations": done, "listed": listed}


def coverage_target(root: Path, e: xp.Experiment) -> float | None:
    """The coverage target a run of the experiment records (da.coverage_target), cached with the configuration files."""
    key = ("target", str(root), xp.base_profile(e), signature((Path(root) / "configs").glob("*.yaml")))
    try:
        return _timed(key, lambda: da.coverage_target(root, e))
    except (KeyError, OSError, ValueError):
        return None
