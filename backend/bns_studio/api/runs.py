"""Saved runs: the list, a manifest-derived summary, binary grids, distributions and the printable report.

Runs are immutable folders outputs/runs/{research,development}/<run id>/ (bns.app.results). Four manifest
generations exist and are read as recorded (bns_studio.migration.discover.generation): single-site manifests
have no "kind"; runs before 2026-11-27 recorded sector yaws 0/120/240 (never reinterpreted: their
orientation_rad values are passed as recorded, and bearings only where the run recorded them); workspace runs
describe their design in experiment.config.stations (manifest stations[] carry extra recorded keys).

Arrays are indexed [y, x] with y ascending, i.e. row 0 is the southernmost row. The run arrays hold no NaN:
-Infinity marks cells no propagation path reached (dB layers), cells inside buildings carry recorded values
(often -Infinity) and are hidden with the run's outdoor mask; integer layers use -1 for "not served".
"""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import numpy as np
from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from bns import i18n
from bns.app import evidence, results, run_snapshot, sources
from bns.app import workspace as ws
from bns.reporting.report import build_html
from bns.storage import for_root
from bns_studio.api.catalog import raw_unit
from bns_studio.api.common import (
    CARRIER_ID,
    LAYER_ID,
    RUN_ID,
    ClassificationOut,
    KeyedCache,
    checked,
    classification_out,
    etagged,
    not_found,
    proj_string,
    read_json,
    root,
    signature,
    stamp,
    study_area,
    to_wgs84,
)
from bns_studio.database import models as dbm
from bns_studio.errors import ApiError
from bns_studio.migration.discover import generation, incomplete

router = APIRouter(prefix="/api/v1/runs", tags=["runs"])
MODES = ("research", "development")
CDF_POINTS = 512
CDF_METRICS = ("sinr_db", "rx_power_dbm", "rate_bps", "rate_3gpp_bps", "path_gain_db", "interference_dbm")
INDEX_LAYERS = ("serving_site", "serving_station", "serving_sector", "serving_carrier")
REPORT_CSP = ("default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:; base-uri 'none'; "
              "form-action 'none'; frame-ancestors 'self'")
_GRIDS = KeyedCache(size=64)
_INVALID = KeyedCache(size=4)
_GENERATION_KEY = re.compile(r"(generation_[0-9]g)_")


# ---------------------------------------------------------------- models
class CarrierRef(BaseModel):
    id: str
    label: str | None = None
    frequency_hz: float
    bandwidth_hz: float


class RunListItem(BaseModel):
    run_id: str = Field(description="the run folder's name")
    kind: str
    source: Literal["workspace", "script"]
    manifest_generation: str = Field(description="workspace-mixed | workspace | classified | pre-classification")
    mode_folder: str
    created_utc: str | None
    area: str | None
    variant: str | None
    profile: str | None
    backend: str
    experiment_id: str | None
    experiment_name: str | None
    project_id: str | None = None
    carriers: list[CarrierRef]
    stations: int = Field(description="stations of the design (workspace runs) or the run's sites / candidates")
    sites: int = Field(description="sites recorded in the manifest (a plan: its candidates)")
    classification: ClassificationOut
    recorded_label: str
    invalid: bool
    invalid_reason: str | None


class IncompleteRun(BaseModel):
    run_id: str
    path: str
    files_present: list[str]
    note: str = "no manifest.json: reported, never reconstructed"


class AreaRef(BaseModel):
    name: str
    variant: str | None
    role: str | None
    approved: bool | None
    scene_fingerprint: str | None
    fit_for_research: bool | None
    center_lat: float | None
    center_lon: float | None
    center_source: str


class GridSpec(BaseModel):
    center_xy: list[float]
    size_xy: list[float]
    cell_size_m: float
    height_m: float
    shape: list[int] = Field(description="[ny, nx] of the run's arrays")


class RunStation(BaseModel):
    station_id: str
    x: float
    y: float
    lon: float | None
    lat: float | None
    antenna_height_m: float | None = Field(description="above ground (site z / station antenna_height_m)")
    mount: str | None
    building_id: str | None
    roof_height_m: float | None
    height_category: str | None
    enabled: bool | None = Field(description="workspace design flag; null for script runs")
    in_run: bool = Field(description="the station transmitted in this run (a disabled design station did not)")
    tx_power_dbm: float | None
    carriers_mode: Literal["all", "explicit"] | None = Field(description="workspace runs: carriers null -> all")
    carriers: list[dict[str, Any]] | None = Field(description="the station's own carriers (workspace design)")
    antennas: list[dict[str, Any]] = Field(description="recorded sector antennas (orientation_rad[0] = yaw, "
                                                       "counter-clockwise from east)")
    sector_yaw_rad: list[float]
    sector_bearings_deg: list[float] | None = Field(description="compass bearings, only where the run recorded them")
    carrier_antennas: dict[str, Any] | None = Field(description="per carrier antennas/bearings/power (mixed networks)")
    selected_for: list[str] | None = Field(description="site plans: carriers whose selection includes this candidate")


class NetworkSummary(BaseModel):
    model_config = ConfigDict(extra="ignore")
    coverage_fraction: float | None = None
    coverage_definition: str | None = None
    coverage_threshold: float | None = None
    outdoor_cells: int | None = None
    unreached_fraction: float | None = None
    noise_dbm: float | None = None
    rx_power_dbm_median: float | None = None
    rx_power_dbm_p5: float | None = None
    sinr_db_median: float | None = None
    sinr_db_p5: float | None = None
    rate_median_bps: float | None = None
    rate_p5_bps: float | None = None
    rate_note: str | None = None
    rate_3gpp_median_bps: float | None = None
    rate_3gpp_p5_bps: float | None = None
    rate_3gpp_model: str | None = None
    rate_3gpp_caveat: bool | None = None
    interference_limited_share: float | None = None
    served_share_per_site: list[float] | None = None
    transmitting_stations: list[str] | None = None
    other_carriers: list[Any] | None = None


class RunCarrier(BaseModel):
    id: str
    label: str | None
    frequency_hz: float
    bandwidth_hz: float
    status: str | None
    preset: str | None
    custom: bool
    gas: str | None
    generation: str | None
    layers: list[str]
    alone_layers: list[str] = Field(description="per-site SINR maps (alone<n>_sinr_db)")
    transmitting_sites: list[str]
    network: NetworkSummary | None


class GenerationSummary(BaseModel):
    model_config = ConfigDict(extra="ignore")
    generation: str
    grid_carrier: str = Field(description="carrier path segment of its grids, e.g. generation_5g")
    carriers: list[str]
    coverage_fraction: float | None = None
    sinr_db_median: float | None = None
    sinr_db_p5: float | None = None
    rate_median_bps: float | None = None
    rate_p5_bps: float | None = None
    served_share_per_carrier: dict[str, float] | None = None
    selection: str | None = None
    layers: list[str]


class RunDetail(BaseModel):
    run_id: str
    recorded_run_id: str | None
    kind: str
    source: Literal["workspace", "script"]
    manifest_generation: str
    mode: str | None
    created_utc: str | None
    area: AreaRef
    profile: dict[str, Any]
    grid: GridSpec
    backend: dict[str, Any] | None
    experiment: dict[str, Any] | None = Field(description="{id, name} of the experiment of a workspace run")
    stations: list[RunStation]
    carriers: list[RunCarrier]
    network_carriers: list[dict[str, Any]] | None
    generations: list[GenerationSummary]
    azimuth_convention: str | None
    timing: dict[str, Any] | None
    versions: dict[str, Any] | None
    classification: ClassificationOut
    recorded_label: str
    invalid_reason: str | None


class GridCrs(BaseModel):
    kind: Literal["local_transverse_mercator"] = "local_transverse_mercator"
    proj: str
    center_lat: float
    center_lon: float
    source: str = "configs/study_area.yaml (manifests do not record the centre)"


class ValueRange(BaseModel):
    min: float
    max: float


class GridCounts(BaseModel):
    cells: int
    outdoor: int
    nan: int
    neg_inf: int
    pos_inf: int


class GridMeta(BaseModel):
    run_id: str
    carrier: str
    layer: str
    key: str = Field(description="array name in the run's npz file")
    shape: list[int] = Field(description="[ny, nx]")
    dtype: Literal["float32"] = "float32"
    byte_order: Literal["little"] = "little"
    row_order: Literal["south_to_north"] = "south_to_north"
    column_order: Literal["west_to_east"] = "west_to_east"
    crs: GridCrs
    x0: float = Field(description="local x of the centre of cell [0, 0] (metres, east)")
    y0: float = Field(description="local y of the centre of cell [0, 0] (metres, north)")
    cell_size_m: float
    unit: str = Field(description="unit of the values (SI; display scaling in /presentation)")
    source_dtype: str
    masked: bool
    nodata: str
    corners_wgs84: list[list[float]] = Field(description="[lon, lat] of the grid's outer edge: top-left, top-right, "
                                                         "bottom-right, bottom-left (MapLibre image source order)")
    value_range: ValueRange | None = Field(description="finite min/max over outdoor cells")
    counts: GridCounts = Field(description="of the payload")
    recorded_counts: GridCounts = Field(description="of the recorded array (before masking)")
    index_labels: list[str] | None = Field(description="integer layers: the label of each index value")
    sha256: str
    bytes: int


class Distribution(BaseModel):
    run_id: str
    carrier: str
    metric: str
    unit: str
    x: list[float]
    f: list[float]
    outdoor_cells: int
    finite_cells: int = Field(description="outdoor cells with a recorded finite value")
    non_finite_cells: int = Field(description="outdoor cells without one (no propagation path: -Infinity)")
    subsampled: bool
    method: str
    points: int = Field(0, description="cells on the curve (before subsampling)")
    floored: int = Field(0, description="cells without a value drawn at the floor (SINR)")
    dropped: int = Field(0, description="cells left out of the curve (non-positive rates on the logarithmic axis)")
    denominator: int = Field(0, description="F is the share of this many outdoor cells")
    share_of: Literal["outdoor", "outdoor_with_value"] = Field(
        "outdoor", description="outdoor: F is a share of every outdoor cell; outdoor_with_value: of those with a value")
    rule: str = Field("", description="bns.app.results.comparison_cdf: what was done with cells without a value")


# ---------------------------------------------------------------- loading
def _invalidated(base: Path) -> dict[str, str]:
    path = base / "configs" / "invalidated_runs.yaml"
    return _INVALID.get((str(base), signature([path])), lambda: results.invalidated(base))


def run_folder(base: Path, run_id: str) -> Path:
    checked(run_id, RUN_ID, "run")
    for mode in MODES:
        parent = for_root(base).runs / mode
        folder = parent / run_id
        if (folder / "manifest.json").is_file() and folder.resolve().parent == parent.resolve():
            return folder
    raise not_found("run", run_id)


def load(base: Path, run_id: str) -> results.Run:
    folder = run_folder(base, run_id)
    try:
        run = results.Run(folder, read_json(folder / "manifest.json"), read_json(folder / "summary.json"))
    except (OSError, ValueError) as exc:
        raise ApiError(404, "not_found", f"Run {run_id!r} has no readable summary", {"run_id": run_id}) from exc
    name = results.ARRAYS.get(run.kind)
    if name is None or not (folder / name).is_file():
        raise ApiError(404, "not_found", f"Run {run_id!r} has no result arrays", {"run_id": run_id, "kind": run.kind})
    run.invalid = _invalidated(base).get(run.run_id)
    return run


def arrays_path(run: results.Run) -> Path:
    return run.path / results.ARRAYS[run.kind]


@lru_cache(maxsize=32)
def _npz_files(path: str, mtime_ns: int, size: int) -> tuple[str, ...]:
    with np.load(path) as z:                     # closed again: an open npz locks the file on Windows
        return tuple(z.files)


@lru_cache(maxsize=512)
def _npz_array(path: str, mtime_ns: int, size: int, key: str) -> np.ndarray:
    with np.load(path) as z:
        a = z[key]
    a.setflags(write=False)
    return a


def array_names(run: results.Run) -> tuple[str, ...]:
    return _npz_files(*stamp(arrays_path(run)))


def array(run: results.Run, key: str) -> np.ndarray:
    return _npz_array(*stamp(arrays_path(run)), key)


def carrier_ids(run: results.Run) -> list[str]:
    return [sc["id"] for sc in run.manifest.get("scenarios") or []]


def generation_ids(names) -> list[str]:
    return sorted({m.group(1) for k in names if (m := _GENERATION_KEY.match(k))})


def layers_of(names, prefix: str, prefixes) -> tuple[list[str], list[str]]:
    """(layers, per-site 'alone' layers) whose array key is '<prefix>_<layer>' (and not a longer carrier's)."""
    longer = [p for p in prefixes if p != prefix and p.startswith(prefix)]
    layers, alone = [], []
    for k in names:
        if not k.startswith(prefix + "_") or any(k.startswith(p + "_") for p in longer):
            continue
        rest = k[len(prefix) + 1:]
        if LAYER_ID.fullmatch(rest):
            (alone if rest.startswith("alone") else layers).append(rest)
    return layers, alone


def grid_key(run: results.Run, carrier: str, layer: str) -> str:
    checked(carrier, CARRIER_ID, "carrier")
    checked(layer, LAYER_ID, "layer")
    names = array_names(run)
    known = carrier_ids(run) + generation_ids(names)
    if carrier not in known:
        raise not_found("carrier", carrier)
    key = f"{carrier}_{layer}"
    if key not in names or layer not in sum(layers_of(names, carrier, known), []):
        raise not_found("layer", f"{carrier}/{layer}")
    return key


def _area(base: Path, run: results.Run):
    name = (run.manifest.get("area") or {}).get("name")
    try:
        recorded = run_snapshot.recorded_area(run.manifest)
        return recorded if recorded is not None else study_area(base, name) if name else None
    except ApiError:
        return None


# ---------------------------------------------------------------- list
@router.get("", response_model=list[RunListItem])
def list_runs(request: Request) -> list[RunListItem]:
    """Every complete run (manifest, summary and arrays), newest first, invalidated runs last
    (bns.app.results.list_runs)."""
    base = root(request)
    with request.app.state.db.session() as s:
        owners = dict(s.execute(select(dbm.Run.run_key, dbm.Run.project_id)).all())
        experiments = dict(s.execute(select(dbm.Experiment.legacy_id, dbm.Experiment.project_id)).all())
    out = []
    for run in results.list_runs(base):
        m = run.manifest
        exp = m.get("experiment") if isinstance(m.get("experiment"), dict) else {}
        design = ((exp or {}).get("config") or {}).get("stations")
        area = m.get("area") or {}
        out.append(RunListItem(
            run_id=run.path.name, kind=run.kind, source="workspace" if run.is_workspace else "script",
            manifest_generation=generation(m), mode_folder=run.path.parent.name, created_utc=m.get("created_utc"),
            area=area.get("name"), variant=area.get("variant"), profile=(m.get("profile") or {}).get("name"),
            backend=run.backend, experiment_id=(exp or {}).get("id"), experiment_name=(exp or {}).get("name"),
            project_id=((m.get("execution_snapshot") or {}).get("ownership") or {}).get("project_id")
            or experiments.get((exp or {}).get("id")) or owners.get(run.path.name),
            carriers=[CarrierRef(id=sc["id"], label=sc.get("label"), frequency_hz=float(sc["frequency_hz"]),
                                 bandwidth_hz=float(sc["bandwidth_hz"])) for sc in m.get("scenarios") or []],
            stations=len(design) if run.is_workspace and design else len(run.sites), sites=len(run.sites),
            classification=classification_out(run.classification), recorded_label=run.recorded_label,
            invalid=bool(run.invalid), invalid_reason=run.invalid))
    return out


@router.get("/incomplete", response_model=list[IncompleteRun])
def list_incomplete_runs(request: Request) -> list[IncompleteRun]:
    """Run folders without a manifest (bns_studio.migration.discover): listed as found, nothing inferred."""
    return [IncompleteRun(run_id=Path(r["path"]).name, path=r["path"], files_present=list(r["files_present"]))
            for r in incomplete(root(request))[0]]


# ---------------------------------------------------------------- detail
def _stations(base: Path, run: results.Run) -> list[RunStation]:
    m = run.manifest
    recorded = {s.get("station_id"): s for s in m.get("stations") or [] if isinstance(s, dict)}
    design = (((m.get("experiment") or {}) if isinstance(m.get("experiment"), dict) else {}).get("config")
              or {}).get("stations")
    rows: list[dict] = []
    if run.is_workspace and design:
        for d in design:
            rec = recorded.get(d["station_id"]) or {}
            rows.append({"station_id": d["station_id"], "x": d["x"], "y": d["y"],
                         "antenna_height_m": d.get("antenna_height_m"), "mount": d.get("mount"),
                         "building_id": d.get("building_id"), "roof_height_m": d.get("roof_height_m"),
                         "height_category": d.get("height_category"), "enabled": bool(d.get("enabled", True)),
                         "in_run": d["station_id"] in recorded, "tx_power_dbm": d.get("tx_power_dbm"),
                         "carriers_mode": "all" if d.get("carriers") is None else "explicit",
                         "carriers": d.get("carriers"), "antennas": rec.get("antennas") or [],
                         "sector_bearings_deg": rec.get("sector_bearings_deg"),
                         "carrier_antennas": rec.get("carrier_antennas"), "selected_for": None})
    else:
        sectors = m.get("sectors_per_site") or (m.get("site") or {}).get("sectors") or []
        selected = {}
        if run.kind == "site_plan":
            for cid, r in (run.summary.get("results") or {}).items():
                for sid in r.get("selected") or []:
                    selected.setdefault(sid, []).append(cid)
        for s in run.sites:
            sid = s["candidate_id"]
            rows.append({"station_id": sid, "x": s["x"], "y": s["y"], "antenna_height_m": s.get("z"),
                         "mount": s.get("mount"), "building_id": s.get("building_id"),
                         "roof_height_m": s.get("roof_height_m"), "height_category": s.get("height_category"),
                         "enabled": None, "in_run": run.kind != "site_plan" or sid in selected,
                         "tx_power_dbm": s.get("tx_power_dbm"), "carriers_mode": None, "carriers": s.get("carriers"),
                         "antennas": sectors, "sector_bearings_deg": m.get("sector_bearings_deg"),
                         "carrier_antennas": None,
                         "selected_for": selected.get(sid, []) if run.kind == "site_plan" else None})
    area = _area(base, run)
    lonlat = to_wgs84(area, [r["x"] for r in rows], [r["y"] for r in rows]) if area else [(None, None)] * len(rows)
    out = []
    for r, (lon, lat) in zip(rows, lonlat, strict=True):
        yaws = [float(a["orientation_rad"][0]) for a in r["antennas"] if a.get("pattern") != "iso"]
        out.append(RunStation(**r, lon=lon, lat=lat, sector_yaw_rad=yaws))
    return out


def _carriers(run: results.Run, names) -> list[RunCarrier]:
    known = carrier_ids(run) + generation_ids(names)
    out = []
    for sc in run.manifest.get("scenarios") or []:
        cid = sc["id"]
        try:
            gen = ws.generation(sc)
        except ValueError:
            gen = None
        try:
            net = run.scenario_summary(cid) or None
        except (KeyError, TypeError):
            net = None
        try:
            sending = [s["candidate_id"] for s in run.sites_for(cid)]
        except (KeyError, TypeError):
            sending = []
        if net and net.get("transmitting_stations") is not None:
            sending = list(net["transmitting_stations"])
        layers, alone = layers_of(names, cid, known)
        out.append(RunCarrier(id=cid, label=sc.get("label"), frequency_hz=float(sc["frequency_hz"]),
                              bandwidth_hz=float(sc["bandwidth_hz"]), status=sc.get("status"),
                              preset=sc.get("preset", cid), custom=bool(sc.get("custom", False)), gas=sc.get("gas"),
                              generation=gen, layers=layers, alone_layers=alone, transmitting_sites=sending,
                              network=NetworkSummary(**net) if net else None))
    return out


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: str, request: Request) -> RunDetail:
    base = root(request)
    run = load(base, run_id)
    m = run.manifest
    names = array_names(run)
    a = m.get("area") or {}
    area = _area(base, run)
    g = m["grid"]
    shape = [int(array(run, "y").size), int(array(run, "x").size)] if "x" in names and "y" in names \
        else list(run.grid.shape)
    gens = []
    known = carrier_ids(run) + generation_ids(names)
    for gen, s in (run.summary.get("generations") or {}).items():
        gens.append(GenerationSummary(**s, generation=gen, grid_carrier=f"generation_{gen}",
                                      layers=layers_of(names, f"generation_{gen}", known)[0]))
    exp = m.get("experiment") if isinstance(m.get("experiment"), dict) else None
    return RunDetail(
        run_id=run.path.name, recorded_run_id=m.get("run_id"), kind=run.kind,
        source="workspace" if run.is_workspace else "script", manifest_generation=generation(m), mode=m.get("mode"),
        created_utc=m.get("created_utc"),
        area=AreaRef(name=a.get("name", ""), variant=a.get("variant"), role=a.get("role"), approved=a.get("approved"),
                     scene_fingerprint=a.get("scene_fingerprint"), fit_for_research=a.get("fit_for_research"),
                     center_lat=area.center_lat if area else None, center_lon=area.center_lon if area else None,
                     center_source="recorded execution snapshot" if m.get("execution_snapshot")
                     else "configs/study_area.yaml (legacy run)"),
        profile=m.get("profile") or {},
        grid=GridSpec(center_xy=list(g["center_xy"]), size_xy=list(g["size_xy"]), cell_size_m=float(g["cell_size_m"]),
                      height_m=float(g["height_m"]), shape=shape),
        backend=m.get("backend") if isinstance(m.get("backend"), dict) else ({"name": run.backend}),
        experiment={"id": exp.get("id"), "name": exp.get("name")} if exp else None,
        stations=_stations(base, run), carriers=_carriers(run, names), network_carriers=m.get("network_carriers"),
        generations=gens, azimuth_convention=m.get("azimuth_convention"), timing=m.get("timing"),
        versions=m.get("versions"), classification=classification_out(run.classification),
        recorded_label=run.recorded_label, invalid_reason=run.invalid)


# ---------------------------------------------------------------- grids
def _counts(v: np.ndarray, outdoor: np.ndarray) -> GridCounts:
    f = v.astype(float) if v.dtype.kind == "f" else None
    return GridCounts(cells=int(v.size), outdoor=int(outdoor.sum()),
                      nan=int(np.isnan(f).sum()) if f is not None else 0,
                      neg_inf=int(np.isneginf(f).sum()) if f is not None else 0,
                      pos_inf=int(np.isposinf(f).sum()) if f is not None else 0)


def _index_labels(run: results.Run, carrier: str, layer: str) -> list[str] | None:
    if layer in ("serving_site", "serving_station"):
        if carrier.startswith("generation_"):
            return [s["candidate_id"] for s in run.sites]
        try:
            return [s["candidate_id"] for s in run.sites_for(carrier)]
        except (KeyError, TypeError):
            return None
    if layer == "serving_carrier" and carrier.startswith("generation_"):
        return list(((run.summary.get("generations") or {}).get(carrier.removeprefix("generation_")) or {})
                    .get("carriers") or [])
    return None


def _nodata(masked: bool, layer: str, recorded_nan: int) -> str:
    parts = ["NaN = cell outside the run's outdoor mask (inside a building footprint), set from the outdoor array"
             if masked else "values exactly as recorded (cells inside buildings carry their recorded values, "
             "often -Infinity; hide them with the outdoor mask)"]
    held = "holds no NaN" if not recorded_nan else f"holds {recorded_nan} NaN cells of its own"
    parts.append(f"-Infinity = no propagation path reached the cell (as recorded; the recorded array {held})")
    if layer in INDEX_LAYERS:
        parts.append("-1 = not served (integer layer cast to float32)")
    if layer in ("covered", "uncovered"):
        parts.append("1 = true, 0 = false (boolean layer cast to float32)")
    return "; ".join(parts)


def encode_grid(area, a: np.ndarray, outdoor: np.ndarray, xs: np.ndarray, ys: np.ndarray, cell: float, *,
                source_id: str, carrier: str, layer: str, key: str, masked: bool,
                index_labels: list[str] | None) -> dict:
    """{payload, meta}: one layer as raw float32 little-endian bytes [ny, nx], rows south to north (NaN outside the
    outdoor mask when `masked`), and how to read it. Shared by run grids and evaluations from the cache."""
    outdoor = np.asarray(outdoor, dtype=bool)
    v = np.asarray(a).astype("<f4")              # bool -> 0/1, int -> value (-1 stays -1), float64 -> float32
    if masked:
        v = np.where(outdoor, v, np.float32(np.nan)).astype("<f4")
    v = np.ascontiguousarray(v)
    payload = v.tobytes()
    if v.shape != (ys.size, xs.size):
        raise ApiError(500, "grid_shape", f"{key} has shape {v.shape}, the axes {ys.size} x {xs.size}")
    w, e = float(xs[0]) - cell / 2, float(xs[-1]) + cell / 2
    s, n = float(ys[0]) - cell / 2, float(ys[-1]) + cell / 2
    corners = to_wgs84(area, [w, e, e, w], [n, n, s, s])
    finite = v[outdoor & np.isfinite(v)]
    recorded = _counts(np.asarray(a), outdoor)
    meta = GridMeta(
        run_id=source_id, carrier=carrier, layer=layer, key=key, shape=[int(v.shape[0]), int(v.shape[1])],
        crs=GridCrs(proj=proj_string(area), center_lat=area.center_lat, center_lon=area.center_lon),
        x0=float(xs[0]), y0=float(ys[0]), cell_size_m=cell, unit=raw_unit(layer), source_dtype=str(np.asarray(a).dtype),
        masked=masked, nodata=_nodata(masked, layer, recorded.nan), corners_wgs84=[[lo, la] for lo, la in corners],
        value_range=ValueRange(min=float(finite.min()), max=float(finite.max())) if finite.size else None,
        counts=_counts(v, outdoor), recorded_counts=recorded, index_labels=index_labels,
        sha256=hashlib.sha256(payload).hexdigest(), bytes=len(payload))
    return {"payload": payload, "meta": meta}


def _grid(base: Path, run: results.Run, carrier: str, layer: str, masked: bool) -> dict:
    key = grid_key(run, carrier, layer)

    def compute():
        names = array_names(run)
        xs = np.asarray(array(run, "x")) if "x" in names else run.grid.x_centers
        ys = np.asarray(array(run, "y")) if "y" in names else run.grid.y_centers
        area = _area(base, run)
        if area is None:
            raise ApiError(404, "not_found", f"The run's study area is not configured: {run.manifest.get('area')}")
        return encode_grid(area, array(run, key), array(run, "outdoor"), xs, ys,
                           float(run.manifest["grid"]["cell_size_m"]), source_id=run.path.name, carrier=carrier,
                           layer=layer, key=key, masked=masked, index_labels=_index_labels(run, carrier, layer))

    return _GRIDS.get((stamp(arrays_path(run)), key, masked), compute)


def _binary(description: str, *headers: str) -> dict:
    """OpenAPI of a binary grid response (a Blob in the generated client) and its X-Grid-* headers."""
    names = ("X-Grid-Shape", "X-Grid-Sha256", *headers)
    return {"description": description,
            "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
            "headers": {h: {"schema": {"type": "string"}} for h in names}}


MASKED = Query(True, description="true: cells outside the outdoor mask are NaN; false: the recorded values")


@router.get("/{run_id}/grids/outdoor", response_class=Response,
            responses={200: _binary("uint8 outdoor mask (1 = outdoor), [ny, nx], rows south to north",
                                    "X-Grid-Dtype", "X-Grid-Row-Order", "X-Grid-X0", "X-Grid-Y0", "X-Grid-Cell-Size-M",
                                    "X-Grid-Outdoor-Cells")})
def get_run_outdoor_mask(run_id: str, request: Request) -> Response:
    """The run's outdoor mask as uint8 bytes (1 = outdoor receiver cell), same row order as the grids; its
    geometry in X-Grid-* headers (the meta of any layer of the run describes the same grid)."""
    run = load(root(request), run_id)
    mask = np.ascontiguousarray(np.asarray(array(run, "outdoor"), dtype=bool).astype(np.uint8))
    payload = mask.tobytes()
    names = array_names(run)
    xs = np.asarray(array(run, "x")) if "x" in names else run.grid.x_centers
    ys = np.asarray(array(run, "y")) if "y" in names else run.grid.y_centers
    sha = hashlib.sha256(payload).hexdigest()
    return etagged(request, payload, media_type="application/octet-stream", cache_control="private, max-age=3600",
                   headers={"X-Grid-Shape": f"{mask.shape[0]},{mask.shape[1]}", "X-Grid-Sha256": sha,
                            "X-Grid-Dtype": "uint8", "X-Grid-Row-Order": "south_to_north",
                            "X-Grid-X0": repr(float(xs[0])), "X-Grid-Y0": repr(float(ys[0])),
                            "X-Grid-Cell-Size-M": repr(float(run.manifest["grid"]["cell_size_m"])),
                            "X-Grid-Outdoor-Cells": str(int(mask.sum()))})


@router.get("/{run_id}/grids/{carrier}/{layer}/meta", response_model=GridMeta)
def get_run_grid_meta(run_id: str, carrier: str, layer: str, request: Request, masked: bool = MASKED) -> GridMeta:
    """How to read the binary grid of one layer. carrier: a carrier id of the run or generation_4g/5g/6g."""
    base = root(request)
    return _grid(base, load(base, run_id), carrier, layer, masked)["meta"]


@router.get("/{run_id}/grids/{carrier}/{layer}", response_class=Response,
            responses={200: _binary("raw float32 little-endian, [ny, nx], rows south to north",
                                    "X-Grid-Dtype", "X-Grid-Row-Order")})
def get_run_grid(run_id: str, carrier: str, layer: str, request: Request, masked: bool = MASKED) -> Response:
    """The layer as raw float32 little-endian bytes (ny * nx * 4), rows south to north; runs are immutable."""
    base = root(request)
    g = _grid(base, load(base, run_id), carrier, layer, masked)
    meta: GridMeta = g["meta"]
    return etagged(request, g["payload"], media_type="application/octet-stream", cache_control="private, max-age=3600",
                   headers={"X-Grid-Shape": f"{meta.shape[0]},{meta.shape[1]}", "X-Grid-Sha256": meta.sha256,
                            "X-Grid-Dtype": "float32", "X-Grid-Row-Order": "south_to_north"})


# ---------------------------------------------------------------- distributions
@router.get("/{run_id}/distributions/{carrier}/{metric}", response_model=Distribution)
def get_run_distribution(run_id: str, carrier: str, metric: str, request: Request) -> Distribution:
    """Empirical CDF over the outdoor cells by the comparison's rule (bns.app.results.comparison_cdf, as Analysis
    draws it): SINR with the cells no path reached at the floor (floored), rates positive only for a logarithmic axis
    (dropped), other metrics over the cells with a value; `denominator` and `share_of` say what F is the share of. At
    most 512 points: when more cells are on the curve, points at evenly spaced indices of the sorted values are
    returned (evenly spaced in F, first and last included); x and F of each point are exact."""
    if metric not in CDF_METRICS:
        raise ApiError(404, "not_found", f"No distribution {metric!r}", {"metrics": list(CDF_METRICS)})
    base = root(request)
    run = load(base, run_id)
    key = grid_key(run, carrier, metric)
    return distribution(run.path.name, carrier, metric, array(run, "outdoor"), array(run, key))


def distribution(run_id: str, carrier: str, metric: str, outdoor, layer) -> Distribution:
    """The CDF of one layer over the outdoor cells (bns.app.results.comparison_cdf: one definition for the Studio,
    Analysis and the legacy import's index), with what was done with the cells without a value."""
    outdoor = np.asarray(outdoor, dtype=bool)
    values = np.asarray(layer, dtype=float)[outdoor]
    out = results.comparison_cdf(values, metric)
    x, f = out["x"], out["f"]
    n = int(x.size)
    sub = n > CDF_POINTS
    if sub:
        idx = np.unique(np.round(np.linspace(0, n - 1, CDF_POINTS)).astype(int))
        x, f = x[idx], f[idx]
    finite = int(np.isfinite(values).sum())
    denominator = finite + int(out["floored"])
    return Distribution(run_id=run_id, carrier=carrier, metric=metric, unit=raw_unit(metric),
                        x=[float(v) for v in x], f=[float(v) for v in f], outdoor_cells=int(outdoor.sum()),
                        finite_cells=finite, non_finite_cells=int(out["non_finite"]), subsampled=sub,
                        method="bns.app.results.comparison_cdf over outdoor cells" + (
                            f"; {len(x)} of {n} points at evenly spaced ranks" if sub else ""),
                        points=n, floored=int(out["floored"]), dropped=int(out["dropped"]), denominator=denominator,
                        share_of="outdoor" if denominator == int(outdoor.sum()) else "outdoor_with_value",
                        rule=str(out["rule"]))


# ---------------------------------------------------------------- report
@router.get("/{run_id}/report", response_class=HTMLResponse)
def get_run_report(run_id: str, request: Request, lang: Literal["ar", "en"] = "ar") -> HTMLResponse:
    """The printable report (bns.reporting.report.build_html), with the latest TR 38.901 summary appended as
    app/views/reports.py does and the cited sources named from the registry. Self-contained HTML (inline CSS,
    data: images); may be framed by this origin. POST /exports/runs/{id}/report publishes the same page as a file."""
    base = root(request)
    run = load(base, run_id)
    if run.kind not in ("single_site", "multi_site", "site_plan"):
        raise not_found("report", run_id)
    validation = evidence.validation_summary(base)
    note = validation["folder"] / "summary.md" if validation else None
    extra = ({i18n.translate(lang, "report.validation_extra"): note.read_text(encoding="utf-8")}
             if note is not None and note.is_file() else {})
    html = build_html(run.path, extra_markdown=extra, invalid_reason=run.invalid, lang=lang,
                      references=sources.registry(base))           # cited sources named from docs/references.md
    return HTMLResponse(html, headers={"Cache-Control": "no-cache", "Content-Security-Policy": REPORT_CSP,
                                       "X-Frame-Options": "SAMEORIGIN"})
