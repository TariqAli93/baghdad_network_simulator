"""Saved experiments (outputs/experiments/*.json): editable configurations, read here only.

The detail adds what the workspace derives from a configuration, by the workspace's own functions:
each station's WGS84 position (the area's transverse Mercator, inverse), whether it transmits on every
selected carrier (carriers null: "all") or on its own list ("explicit"), its effective values per carrier
(bns.app.workspace.on_carrier; null = not transmitting) and the scientific classification of the design
(bns.app.workspace.classify, as app/views/workspace.py and scripts/run_workspace.py call it).
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any, Literal

import numpy as np
from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from bns.app import carriers as ca
from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.simulation import experiment as ex
from bns_studio.api import runs as runs_api
from bns_studio.api.common import (
    CARRIER_ID,
    EXPERIMENT_ID,
    LAYER_ID,
    ClassificationOut,
    KeyedCache,
    checked,
    classification_out,
    etagged,
    not_found,
    read_json,
    root,
    signature,
    stamp,
    study_area,
    to_wgs84,
)
from bns_studio.errors import ApiError
from bns_studio.services import design as dz
from bns_studio.services import experiments as store

router = APIRouter(prefix="/api/v1/experiments", tags=["experiments"])
_CLASSIFIED = KeyedCache(size=32)


class CarrierBrief(BaseModel):
    id: str
    label: str | None = None
    preset: str | None = None
    frequency_hz: float
    bandwidth_hz: float
    selected: bool
    added: bool
    custom: bool


class ExperimentSummary(BaseModel):
    experiment_id: str
    name: str
    area: str
    variant: str
    profile: str
    backend: str
    created_utc: str
    modified_utc: str
    stations: int
    enabled_stations: int
    carriers: list[CarrierBrief]
    runs: int
    run_ids: list[str] = Field(description="runs made from it, newest first (from the runs' own manifests)")


class StationOnCarrier(BaseModel):
    carrier_id: str
    transmitting: bool
    tx_power_dbm: float | None = None
    pattern: str | None = None
    sectors: int | None = None
    azimuth_deg: float | None = None
    downtilt_deg: float | None = None
    bearings_deg: list[float] = Field(default=[], description="compass bearings of the sectors (Station.bearings_deg)")


class StationDerived(BaseModel):
    station_id: str
    lon: float | None
    lat: float | None
    enabled: bool
    carriers_mode: Literal["all", "explicit"]
    on_carriers: list[StationOnCarrier]


class ExperimentDetail(BaseModel):
    experiment_id: str
    config: dict[str, Any] = Field(description="the configuration as stored")
    carriers: list[CarrierBrief] = Field(description="the carriers the derivation used: the stored list, or the "
                                                     "five presets (all selected) when it is empty, as the workspace")
    stations: list[StationDerived]
    classification: ClassificationOut | None
    classification_note: str | None
    classification_seconds: float | None = Field(description="time of the classification when it was computed "
                                                             "(cached by the experiment file and configs/ mtimes)")
    run_ids: list[str]
    sha256: str = Field(description="SHA-256 of the file: with config.modified_utc, the version a write is based on")


def _path(base: Path, experiment_id: str) -> Path:
    checked(experiment_id, EXPERIMENT_ID, "experiment")
    path = xp.folder(base) / f"{experiment_id}.json"
    if not path.is_file() or path.resolve().parent != xp.folder(base).resolve():
        raise not_found("experiment", experiment_id)
    return path


def _carriers(base: Path, e: xp.Experiment) -> list[dict]:
    """The stored carriers (selected defaults to true, as scripts/run_workspace.py reads them); the presets when
    none are stored (the workspace opens such an experiment with every preset selected)."""
    if e.carriers:
        return [{**c, "selected": bool(c.get("selected", True))} for c in e.carriers]
    return [{**c, "selected": True} for c in ca.presets(base)]


def _brief(c: dict) -> CarrierBrief:
    return CarrierBrief(id=c["id"], label=c.get("label"), preset=c.get("preset"), frequency_hz=float(c["frequency_hz"]),
                        bandwidth_hz=float(c["bandwidth_hz"]), selected=bool(c.get("selected", True)),
                        added=bool(c.get("added", False)), custom=bool(c.get("custom", False)))


@router.get("", response_model=list[ExperimentSummary])
def list_experiments(request: Request) -> list[ExperimentSummary]:
    base = root(request)
    out = []
    for e in _settled(xp.list_all, base):
        stations = [s for s in e.stations if isinstance(s, dict)]
        runs = xp.runs_of(base, e.experiment_id)
        out.append(ExperimentSummary(
            experiment_id=e.experiment_id, name=e.name, area=e.area, variant=e.variant, profile=e.profile,
            backend=e.backend, created_utc=e.created_utc, modified_utc=e.modified_utc, stations=len(stations),
            enabled_stations=sum(1 for s in stations if s.get("enabled", True)),
            carriers=[_brief(c) for c in _carriers(base, e)], runs=len(runs), run_ids=runs))
    return out


def _classify(base: Path, e: xp.Experiment, path: Path):
    """(classification or None, note, seconds), cached by the experiment file and the configuration files."""
    key = (str(base), stamp(path), signature((base / "configs").glob("*.yaml")),
           signature((base / "data" / "scenes" / e.area / e.variant).glob("*.json")))

    def compute():
        stations = xp.stations(e)
        carriers = [c for c in _carriers(base, e) if c["selected"]]
        if not any(s.enabled for s in stations) or not carriers:
            return None, "no enabled station or no selected carrier: the workspace shows no classification", None
        t0 = time.perf_counter()
        try:
            ctx = xp.context(base, e)
            # missing radio values take the research baseline, as the workspace's apply_radio does
            radio = ws.RadioSettings(**{**asdict(ws.RadioSettings.baseline(ctx)), **(e.radio or {})})
            c = ws.classify(ctx, stations, radio, carriers=carriers, network=carriers)
        except Exception as exc:        # missing scene, unknown profile: reported, never guessed
            return None, f"not classified: {exc}", None
        return classification_out(c), None, round(time.perf_counter() - t0, 3)

    return _CLASSIFIED.get(key, compute)


def _settled(fn, *args):
    """A read of the experiment files while another request replaces or deletes one: Windows refuses to open a file
    pending deletion (PermissionError) and a listed file may have vanished (FileNotFoundError); both last
    milliseconds, so the read is repeated (at most half a second)."""
    for attempt in range(store.SHARING_RETRIES):
        try:
            return fn(*args)
        except (PermissionError, FileNotFoundError):
            if attempt == store.SHARING_RETRIES - 1:
                raise
            time.sleep(store.SHARING_PAUSE_SECONDS)
    raise AssertionError("unreachable")


@router.get("/{experiment_id}", response_model=ExperimentDetail)
def get_experiment(experiment_id: str, request: Request) -> ExperimentDetail:
    """An experiment and what the workspace derives from it; 404 when it is gone (also when it is deleted while it
    is read)."""
    try:
        return _settled(_detail, experiment_id, request)
    except FileNotFoundError as exc:
        raise not_found("experiment", experiment_id) from exc


def _detail(experiment_id: str, request: Request) -> ExperimentDetail:
    base = root(request)
    path = _path(base, experiment_id)
    try:
        e = xp.load(base, experiment_id)
        stations = xp.stations(e)
    except (ValueError, TypeError) as exc:
        raise not_found("experiment", experiment_id) from exc
    carriers = _carriers(base, e)
    try:
        area = study_area(base, e.area)
        lonlat = to_wgs84(area, [s.x for s in stations], [s.y for s in stations])
    except Exception:              # an area no longer configured: positions cannot be placed on the map
        lonlat = [(None, None)] * len(stations)
    derived = []
    for s, (lon, lat) in zip(stations, lonlat, strict=True):
        on = []
        for c in carriers:
            v = ws.on_carrier(s, c["id"])
            on.append(StationOnCarrier(carrier_id=c["id"], transmitting=False) if v is None else StationOnCarrier(
                carrier_id=c["id"], transmitting=True, tx_power_dbm=v.tx_power_dbm, pattern=v.pattern,
                sectors=v.sectors, azimuth_deg=v.azimuth_deg, downtilt_deg=v.downtilt_deg,
                bearings_deg=list(v.bearings_deg)))
        derived.append(StationDerived(station_id=s.station_id, lon=lon, lat=lat, enabled=s.enabled,
                                      carriers_mode="all" if s.carriers is None else "explicit", on_carriers=on))
    cls, note, seconds = _classify(base, e, path)
    return ExperimentDetail(experiment_id=e.experiment_id, config=read_json(path),
                            carriers=[_brief(c) for c in carriers],
                            stations=derived, classification=cls, classification_note=note,
                            classification_seconds=seconds, run_ids=xp.runs_of(base, e.experiment_id),
                            sha256=_sha256(path))


def _sha256(path: Path) -> str:
    key = stamp(path)
    if key not in _SHAS:
        if len(_SHAS) > 256:
            _SHAS.clear()
        _SHAS[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    return _SHAS[key]


_SHAS: dict[tuple, str] = {}


# ------------------------------------------------------------------ placement (stateless; nothing is saved)

class PlacementRequest(BaseModel):
    lon: float = Field(..., ge=-180, le=180)
    lat: float = Field(..., ge=-90, le=90)
    station: dict[str, Any] | None = Field(
        None, description="the station to move, as the experiment stores it (bns.app.workspace.Station fields); "
                          "omitted: a new station")
    config: dict[str, Any] | None = Field(
        None, description="the working configuration (unsaved edits): its dataset, template and stations are used; "
                          "omitted: the saved experiment's")


class Placement(BaseModel):
    station: dict[str, Any] = Field(description="bns.app.workspace.Station fields, as the experiment would store it")
    lon: float
    lat: float
    template: dict[str, Any] = Field(description="the values a new station takes: the experiment's template, the "
                                                 "research baseline for anything it does not set")


_TEMPLATE_FIELDS = {f.name for f in fields(ws.StationTemplate)}
_STATION_FIELDS = {f.name for f in fields(ws.Station)}


@router.post("/{experiment_id}/placement", response_model=Placement)
def place_station(experiment_id: str, body: PlacementRequest, request: Request) -> Placement:
    """Where bns.app.workspace puts a station at a map point: on a roof at its rooftop point (antenna = roof +
    mast), on open ground a hypothetical station when the template allows it; refusals are the core's own
    (outside, monument, rooftop_only, height_needed). Nothing is saved."""
    base = root(request)
    _path(base, experiment_id)
    e = xp.load(base, experiment_id)
    if body.config is not None:
        if body.config.get("experiment_id") != experiment_id:
            raise ApiError(422, "experiment_id_mismatch", "The configuration names another experiment.")
        try:
            e = xp.Experiment.from_dict(body.config)
        except TypeError as exc:
            raise ApiError(422, "experiment_invalid", f"Not an experiment configuration: {exc}") from exc
        issues = dz.dataset_issues(base, e.area, e.variant) + dz.structure_issues(e)    # before any path
        if issues:
            raise dz.DesignError(issues)
    try:
        ctx = dz.context(base, e)
        stations = xp.stations(e)
    except (ex.ExperimentError, TypeError, ValueError) as exc:
        raise ApiError(422, "experiment_unavailable", dz.relative(base, str(exc))) from exc
    own = {k: v for k, v in (e.template or {}).items() if k in _TEMPLATE_FIELDS}
    template = ws.StationTemplate(**{**asdict(ws.StationTemplate.baseline(ctx)), **own})
    area = study_area(base, e.area)
    x, y = area.transformer().transform(body.lon, body.lat)
    try:
        if body.station is not None:
            moving = ws.Station.from_dict({k: v for k, v in body.station.items() if k in _STATION_FIELDS})
            placed = ws.move(ctx, moving, float(x), float(y), template, stations)
        else:
            placed = ws.place(ctx, float(x), float(y), template, stations)
    except ws.PlacementError as exc:
        raise ApiError(422, f"placement_{exc.code}", str(exc), {"code": exc.code, **exc.values}) from exc
    except (TypeError, ValueError) as exc:
        raise ApiError(422, "invalid_station", str(exc)) from exc
    [(lon, lat)] = to_wgs84(area, [placed.x], [placed.y])
    return Placement(station=asdict(placed), lon=lon, lat=lat, template=asdict(template))


# ------------------------------------------------------------------ writes (through bns.app.experiments, mirrored)
# The experiment file stays the authoritative store until Streamlit is retired: every write goes through the core's
# experiment functions, then that one experiment is mirrored into the database with an audit row and an event
# (bns_studio.services.experiments).

class ExperimentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=300)
    area: str | None = Field(None, description="a configured study area (default: the approved one)")
    variant: str | None = Field(None, description="a built dataset of the area (default: its primary variant)")
    duplicate_of: str | None = Field(None, description="copy this saved experiment instead "
                                                       "(bns.app.experiments.duplicate)")


class ExperimentSave(BaseModel):
    config: dict[str, Any] = Field(description="the full configuration, as bns.app.experiments stores it")
    base_modified_utc: str | None = Field(None, description="config.modified_utc of the version this edit started "
                                                            "from (required; 409 when the file changed since)")
    base_sha256: str | None = Field(None, description="the file's SHA-256 of that version (detail.sha256): catches a "
                                                      "change within the same second")


class ExperimentSaveAs(BaseModel):
    config: dict[str, Any]
    name: str = Field(..., min_length=1, max_length=300)


class ExperimentRename(BaseModel):
    name: str = Field(..., min_length=1, max_length=300)
    base_modified_utc: str | None = None
    base_sha256: str | None = None


class MirrorOut(BaseModel):
    id: str | None = Field(description="the experiment's database id")
    outcome: str = Field(description="imported | updated | skipped | conflict | missing | error")
    path: str | None
    message: str


class ExperimentWritten(BaseModel):
    experiment_id: str
    config: dict[str, Any] = Field(description="the configuration as now stored")
    modified_utc: str | None
    sha256: str
    difference: dict[str, Any] | None = Field(description="field -> [old, new]; stations and carriers by key")
    mirror: MirrorOut


class ExperimentDeleted(BaseModel):
    experiment_id: str
    deleted: bool
    moved_to: str | None = Field(description="the file in outputs/experiments/.deleted/ (recoverable)")
    mirror: MirrorOut


def _db(request: Request):
    return request.app.state.db


@router.post("", status_code=201, response_model=ExperimentWritten)
def create_experiment(body: ExperimentCreate, request: Request) -> ExperimentWritten:
    """A new experiment from the research baseline: StationTemplate.baseline, RadioSettings.baseline, the five preset
    carriers, the area's primary variant and the preview profile; or a copy of a saved one (duplicate_of). Saved at
    once (bns.app.experiments.save / duplicate) and mirrored into the database."""
    base = root(request)
    if body.duplicate_of is not None:
        checked(body.duplicate_of, EXPERIMENT_ID, "experiment")
    return ExperimentWritten(**store.create(base, _db(request), name=body.name, area=body.area, variant=body.variant,
                                            duplicate_of=body.duplicate_of))


@router.put("/{experiment_id}", response_model=ExperimentWritten)
def save_experiment(experiment_id: str, body: ExperimentSave, request: Request) -> ExperimentWritten:
    """Save the full configuration (bns.app.experiments.save) when the file is still the version it was based on:
    409 experiment_conflict otherwise, with the current configuration and the difference (nothing written); 422
    invalid_configuration with the core's error codes. The experiment's draft is dropped."""
    base = root(request)
    return ExperimentWritten(**store.save(base, _db(request), experiment_id, body.config, body.base_modified_utc,
                                          body.base_sha256))


@router.post("/{experiment_id}/save-as", status_code=201, response_model=ExperimentWritten)
def save_experiment_as(experiment_id: str, body: ExperimentSaveAs, request: Request) -> ExperimentWritten:
    """The working configuration as a new experiment (bns.app.experiments.save_as; origin saved_as_from)."""
    return ExperimentWritten(**store.save_as(root(request), _db(request), experiment_id, body.config, body.name))


@router.post("/{experiment_id}/rename", response_model=ExperimentWritten)
def rename_experiment(experiment_id: str, body: ExperimentRename, request: Request) -> ExperimentWritten:
    """bns.app.experiments.rename (the saved file), with the same version check as a save."""
    return ExperimentWritten(**store.rename(root(request), _db(request), experiment_id, body.name,
                                            body.base_modified_utc, body.base_sha256))


@router.delete("/{experiment_id}", response_model=ExperimentDeleted)
def delete_experiment(experiment_id: str, request: Request,
                      base_modified_utc: str | None = Query(None, description="refuse (409) if the file changed"),
                      base_sha256: str | None = Query(None)) -> ExperimentDeleted:
    """Move the file to outputs/experiments/.deleted/ (bns.app.experiments.delete, recoverable); the database row is
    marked deleted; runs made from it stay in the history."""
    return ExperimentDeleted(**store.delete(root(request), _db(request), experiment_id, base_modified_utc,
                                            base_sha256))


# ------------------------------------------------------------------ drafts (A9): unsaved edits, never a result

class DraftIn(BaseModel):
    config: dict[str, Any]
    base_modified_utc: str | None = Field(None, description="the saved version the edits started from (required; 409 "
                                                            "draft_outdated when the saved file is newer)")
    base_sha256: str | None = Field(None, description="that version's file checksum")


class DraftOut(BaseModel):
    experiment_id: str
    base_modified_utc: str | None
    base_sha256: str | None
    config: dict[str, Any]
    updated_at: str
    revision: int


@router.put("/{experiment_id}/draft", response_model=DraftOut)
def put_experiment_draft(experiment_id: str, body: DraftIn, request: Request) -> DraftOut:
    """Keep the unsaved edits (autosave): one draft per experiment, refused (409 draft_outdated) when it starts from an
    older version than the saved file. A draft never affects a run: runs use saved experiments only."""
    return DraftOut(**store.put_draft(root(request), _db(request), experiment_id, body.config,
                                      body.base_modified_utc, body.base_sha256))


@router.get("/{experiment_id}/draft", response_model=DraftOut | None)
def get_experiment_draft(experiment_id: str, request: Request) -> DraftOut | None:
    """The kept unsaved edits, or null when there are none (a normal state, not an error)."""
    found = store.get_draft(_db(request), experiment_id)
    return DraftOut(**found) if found is not None else None


@router.delete("/{experiment_id}/draft", status_code=204, response_class=Response)
def delete_experiment_draft(experiment_id: str, request: Request) -> Response:
    store.delete_draft(_db(request), experiment_id)
    return Response(status_code=204)


# ------------------------------------------------------------------ live design checks (nothing is saved)

class DesignIn(BaseModel):
    config: dict[str, Any] = Field(description="a configuration, saved or not (bns.app.experiments fields)")


class IssueOut(BaseModel):
    code: str = Field(description="the core's code (carrier_frequency_range, value_range, spacing, ...)")
    message: str = Field(description="English diagnostic; the interface words it from code and values")
    field: str | None = Field(description="configuration path (stations[2].tx_power_dbm, radio.noise_figure_db)")
    station: str | None
    carrier: str | None
    values: dict[str, Any]


class DesignStation(BaseModel):
    station_id: str
    x: float
    y: float
    lon: float | None
    lat: float | None
    enabled: bool
    carriers_mode: Literal["all", "explicit"]
    on_carriers: list[StationOnCarrier]
    nearest_station_m: float | None = Field(description="bns.app.workspace.nearest_station_m")
    mast_height_m: float | None


class DesignCarrier(BaseModel):
    carrier_id: str
    transmitting_stations: list[str]
    generation: str


class ProfileValues(BaseModel):
    cell_size_m: float
    rays_per_site: int
    status: str


class ProfileInUse(BaseModel):
    name: str
    cell_size_m: float
    rays_per_site: int
    outdoor_cells: int


class Validation(BaseModel):
    valid: bool = Field(description="no error: the design can be saved and simulated")
    errors: list[IssueOut] = Field(description="hard technical errors (block Save and Simulate)")
    warnings: list[IssueOut] = Field(description="scientific warnings (never blocking)")
    classification: ClassificationOut | None = Field(description="what the design would be (ws.classify)")
    classification_note: str | None
    deviations: list[str] = Field(description="departures from the research baseline (recorded in the classification)")
    stations: list[DesignStation]
    carriers: list[DesignCarrier]
    profiles: dict[str, ProfileValues] = Field(description="preview and standard: cell size, rays and status "
                                                           "(configs/simulation.yaml)")
    profile: ProfileInUse | None = Field(description="the profile the design runs with (custom: its own values)")
    seconds: float


@router.post("/validate", response_model=Validation)
def validate_design(body: DesignIn, request: Request) -> Validation:
    """Live validation (A6) by the core's functions: Experiment.from_dict, Station.from_dict, the core's value
    ranges, bns.app.carriers rules (errors); placement, site rule (meets_rule), spacing (nearest_station_m), deviations
    and the classification (warnings)."""
    return Validation(**dz.validate(root(request), body.config))


class CarrierTraces(BaseModel):
    carrier_id: str
    transmitting: bool
    stations: list[str]
    jobs: int = Field(description="propagation jobs its results need (its own and overlapping carriers')")
    cached: int
    missing: int
    complete: bool
    estimate_seconds: float | None = Field(description="the run's own estimate for these traces at its start")


class TraceTotals(BaseModel):
    jobs: int
    cached: int
    missing: int
    estimate_seconds: float | None


class TraceStatusOut(BaseModel):
    carriers: list[CarrierTraces]
    all: TraceTotals = Field(description="unique jobs over every selected carrier (what simulating all traces)")
    expected_trace_seconds: float | None = Field(description="workspace_runs.expected_trace_seconds")
    basis: str | None = Field(description="scene | profile: which recorded traces the expectation is from")
    batch_size: int | None = Field(description="workspace_runs.batch_size: 1 = one worker per trace")
    worker_start_seconds: float
    retry_rate: float | None = Field(description="share of worker attempts that failed on this computer")
    profile: dict[str, Any]
    seconds: float


@router.post("/trace-status", response_model=TraceStatusOut)
def get_trace_status(body: DesignIn, request: Request) -> TraceStatusOut:
    """Per selected carrier: the propagation jobs a run would trace (ws.jobs, ws.evaluation_jobs), how many are in the
    path-gain cache, and the expected trace time."""
    return TraceStatusOut(**dz.trace_status(root(request), body.config))


class EvaluateIn(BaseModel):
    config: dict[str, Any]
    carrier: str = Field(..., description="the carrier to evaluate (a carrier id of the configuration)")
    generations: bool = Field(True, description="also ws.by_generation over the selected carriers with results")
    scope: Literal["all", "shown"] = Field("all", description="classify as a run of every selected carrier, or of "
                                                              "this carrier only, would record it")


class EvaluationGrid(BaseModel):
    shape: list[int]
    cell_size_m: float
    outdoor_cells: int


class GenerationEvaluation(BaseModel):
    evaluation_id: str
    generation: str
    carrier: str = Field(description="generation_4g | generation_5g | generation_6g")
    carriers: list[str]
    summary: dict[str, Any]
    layers: list[str]


class Evaluation(BaseModel):
    evaluation_id: str = Field(description="SHA-256 of the inputs; grids: /evaluations/{id}/grids/{layer}")
    carrier: str
    source: Literal["cache", "run"] = Field(description="cache: ws.evaluate from cached path gain; run: the recorded "
                                                        "arrays of a saved run of exactly this design")
    run_id: str | None
    label: str
    summary: dict[str, Any] = Field(description="the same keys as a run's network summary")
    layers: list[str] = Field(description="as a run records them (serving_site = serving station index)")
    station_ids: list[str]
    sectors: list[list[Any]]
    trace_seconds: float
    traces: int
    radio: dict[str, Any]
    classification: ClassificationOut | None = Field(description="as a run of the scope would record it "
                                                                 "(bns.app.run_record)")
    classification_scope: dict[str, Any] = Field(description="scope (all | shown), the simulated carriers and the "
                                                             "network the classification is for")
    grid: EvaluationGrid
    generations: list[GenerationEvaluation]
    other_carriers: dict[str, Any] = Field(description="state of the other selected carriers (current, traces_missing, "
                                                       "no_transmitter)")
    seconds: float


@router.post("/evaluate", response_model=Evaluation)
def evaluate_design(body: EvaluateIn, request: Request) -> Evaluation:
    """Results of the design on one carrier without tracing: ws.evaluate from cached path gain when every trace
    exists (network: the selected carriers and this one, as scripts/run_workspace.py), else a saved run of this
    experiment that computed exactly this design (ws.evaluation_from_run). 409 traces_missing (with counts) or
    no_transmitter otherwise. Labelled "evaluated from the cache (not a saved run)"."""
    checked(body.carrier, CARRIER_ID, "carrier")
    return Evaluation(**dz.evaluate(root(request), body.config, body.carrier, generations=body.generations,
                                    scope=body.scope))


EVALUATION_ID = re.compile(r"[0-9a-f]{64}")


def _evaluation_grid(request: Request, evaluation_id: str, layer: str, masked: bool) -> dict:
    checked(evaluation_id, EVALUATION_ID, "evaluation")
    checked(layer, LAYER_ID, "layer")
    item = dz.stored(evaluation_id)
    if layer not in item.layers:
        raise not_found("layer", layer)
    key = (layer, masked)
    if key not in item.encoded:
        item.encoded[key] = runs_api.encode_grid(
            study_area(root(request), item.area), item.layers[layer], item.outdoor, np.asarray(item.x),
            np.asarray(item.y), item.cell_size_m, source_id=f"evaluation:{evaluation_id}", carrier=item.carrier,
            layer=layer, key=layer, masked=masked, index_labels=item.index_labels.get(layer))
    return item.encoded[key]


@router.get("/evaluations/{evaluation_id}/grids/{layer}/meta", response_model=runs_api.GridMeta)
def get_evaluation_grid_meta(evaluation_id: str, layer: str, request: Request,
                             masked: bool = runs_api.MASKED) -> runs_api.GridMeta:
    """How to read an evaluation's grid: the format of run grids (run_id = "evaluation:<id>")."""
    return _evaluation_grid(request, evaluation_id, layer, masked)["meta"]


@router.get("/evaluations/{evaluation_id}/grids/{layer}", response_class=Response,
            responses={200: runs_api._binary("raw float32 little-endian, [ny, nx], rows south to north",
                                             "X-Grid-Dtype", "X-Grid-Row-Order")})
def get_evaluation_grid(evaluation_id: str, layer: str, request: Request, masked: bool = runs_api.MASKED) -> Response:
    """An evaluation's layer in exactly the binary format of run grids; 404 evaluation_expired when it left memory."""
    g = _evaluation_grid(request, evaluation_id, layer, masked)
    meta = g["meta"]
    return etagged(request, g["payload"], media_type="application/octet-stream", cache_control="private, max-age=3600",
                   headers={"X-Grid-Shape": f"{meta.shape[0]},{meta.shape[1]}", "X-Grid-Sha256": meta.sha256,
                            "X-Grid-Dtype": "float32", "X-Grid-Row-Order": "south_to_north"})


# ------------------------------------------------------------------ carrier edits (bns.app.carriers; nothing saved)

class CarrierEditIn(BaseModel):
    config: dict[str, Any]
    op: Literal["customize", "equal_bandwidth", "add", "remove", "reset"]
    carrier_id: str | None = Field(None, description="customize, remove")
    preset: str | None = Field(None, description="add: the preset it derives from")
    frequency_hz: float | None = Field(None, gt=0)
    bandwidth_hz: float | None = Field(None, gt=0)


class CarrierEditOut(BaseModel):
    carriers: list[dict[str, Any]]
    stations: list[dict[str, Any]] = Field(description="stations following renamed or removed carriers")


@router.post("/carriers", response_model=CarrierEditOut)
def edit_carriers(body: CarrierEditIn, request: Request) -> CarrierEditOut:
    """The workspace's carrier actions by the core's rules (refusals 422 carrier_frequency_range,
    carrier_bandwidth_range, carrier_gas_unavailable, carrier_duplicate, carrier_not_added): customize, equal
    bandwidth, add (a second carrier of a generation), remove an added carrier, reset to the presets."""
    return CarrierEditOut(**store.carrier_edit(root(request), body.config, body.op, carrier_id=body.carrier_id,
                                               preset=body.preset, frequency_hz=body.frequency_hz,
                                               bandwidth_hz=body.bandwidth_hz))
