"""Saved experiments (outputs/experiments/*.json): editable configurations, read here only.

The detail adds what the workspace derives from a configuration, by the workspace's own functions:
each station's WGS84 position (the area's transverse Mercator, inverse), whether it transmits on every
selected carrier (carriers null: "all") or on its own list ("explicit"), its effective values per carrier
(bns.app.workspace.on_carrier; null = not transmitting) and the scientific classification of the design
(bns.app.workspace.classify, as app/views/workspace.py and scripts/run_workspace.py call it).
"""

from __future__ import annotations

import time
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from bns.app import carriers as ca
from bns.app import experiments as xp
from bns.app import workspace as ws
from bns_studio.api.common import (
    EXPERIMENT_ID,
    ClassificationOut,
    KeyedCache,
    checked,
    classification_out,
    not_found,
    read_json,
    root,
    signature,
    stamp,
    study_area,
    to_wgs84,
)
from bns_studio.errors import ApiError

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
    for e in xp.list_all(base):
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


@router.get("/{experiment_id}", response_model=ExperimentDetail)
def get_experiment(experiment_id: str, request: Request) -> ExperimentDetail:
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
                            classification_seconds=seconds, run_ids=xp.runs_of(base, e.experiment_id))


# ------------------------------------------------------------------ placement (stateless; nothing is saved)

class PlacementRequest(BaseModel):
    lon: float = Field(..., ge=-180, le=180)
    lat: float = Field(..., ge=-90, le=90)
    station: dict[str, Any] | None = Field(
        None, description="the station to move, as the experiment stores it (bns.app.workspace.Station fields); "
                          "omitted: a new station")


class Placement(BaseModel):
    station: dict[str, Any] = Field(description="bns.app.workspace.Station fields, as the experiment would store it")
    lon: float
    lat: float
    template: dict[str, Any] = Field(description="the values a new station takes: the experiment's template, the "
                                                 "research baseline for anything it does not set")


_CONTEXTS: dict[tuple, Any] = {}
_TEMPLATE_FIELDS = {f.name for f in fields(ws.StationTemplate)}
_STATION_FIELDS = {f.name for f in fields(ws.Station)}


def _context(base: Path, e: xp.Experiment, path: Path):
    key = (str(base), stamp(path), signature((base / "configs").glob("*.yaml")))
    if key not in _CONTEXTS:
        if len(_CONTEXTS) >= 4:
            _CONTEXTS.clear()
        _CONTEXTS[key] = xp.context(base, e)
    return _CONTEXTS[key]


@router.post("/{experiment_id}/placement", response_model=Placement)
def place_station(experiment_id: str, body: PlacementRequest, request: Request) -> Placement:
    """Where bns.app.workspace puts a station at a map point: on a roof at its rooftop point (antenna = roof +
    mast), on open ground a hypothetical station when the template allows it; refusals are the core's own
    (outside, monument, rooftop_only, height_needed). Nothing is saved."""
    base = root(request)
    path = _path(base, experiment_id)
    e = xp.load(base, experiment_id)
    ctx = _context(base, e, path)
    own = {k: v for k, v in (e.template or {}).items() if k in _TEMPLATE_FIELDS}
    template = ws.StationTemplate(**{**asdict(ws.StationTemplate.baseline(ctx)), **own})
    area = study_area(base, e.area)
    x, y = area.transformer().transform(body.lon, body.lat)
    stations = xp.stations(e)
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
