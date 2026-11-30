"""Approximate placement preview (bns.analysis.approximate): instant received power / SINR while stations are placed.

NOT A RESULT. Every response is labelled approximate (`approximate: true`, header X-Preview-Approximate); nothing is
written: no run, no database row, no artifact. The model and what it leaves out are in the response's `assumptions`
(docs/assumptions.md section 12, provisional).

Two endpoints take the same body (an experiment id or an unsaved configuration, a carrier, optionally the working
stations being edited or dragged):

    POST /api/v1/preview        JSON: grid metadata (shape, row order, WGS84 corners), labels and assumptions
    POST /api/v1/preview/grid   the layer as raw float32 little-endian bytes, rows south to north (as run grids)

The grid endpoint is the one a drag calls: one round trip, one computation (measured in
docs/web-studio/phase3-preview.md). The metadata only changes with the experiment, carrier and layer, so a client
fetches it once and then only grids. Both share a small LRU keyed by the request content: a metadata request
followed by a grid request for the same body computes once.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import asdict, fields, replace
from pathlib import Path
from typing import Any, Literal

import numpy as np
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from bns.analysis import approximate as ap
from bns.app import carriers as ca
from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.simulation.experiment import ExperimentError
from bns.storage import for_root
from bns_studio.api.catalog import raw_unit
from bns_studio.api.common import (
    CARRIER_ID,
    EXPERIMENT_ID,
    KeyedCache,
    checked,
    not_found,
    proj_string,
    root,
    signature,
    stamp,
    study_area,
    to_wgs84,
)
from bns_studio.errors import ApiError

router = APIRouter(prefix="/api/v1/preview", tags=["preview"])

LABEL = "Approximate preview (TR 38.901 + footprint blockage), not ray-traced"
SUMMARY_NOTE = ("Approximate preview: 3GPP TR 38.901 median path loss with line of sight from the building footprints "
                "and roof heights, the experiment's antennas, powers, losses and SINR rule. No reflections, no "
                "diffraction, no shadow fading. Not ray-traced: never stored as a result, never compared with a run, "
                "never reported. Run the simulation for results.")
LAYERS = ("rx_power_dbm", "sinr_db", "serving_station")
MAX_STATIONS = 64
_CONTEXTS = KeyedCache(size=4)        # (experiment context, footprint raster) per dataset, grid and configuration
_PREVIEWS = KeyedCache(size=16)       # computed previews by request content (float32 layers only)
_STATION_FIELDS = {f.name for f in fields(ws.Station)}
_TEMPLATE_FIELDS = {f.name for f in fields(ws.StationTemplate)}
_CONFIG_DEFAULTS = {"experiment_id": "unsaved", "name": "unsaved configuration", "template": {}, "stations": []}


# ---------------------------------------------------------------- models
class PreviewStation(BaseModel):
    station: dict[str, Any] = Field(description="bns.app.workspace.Station fields, as the experiment stores them "
                                                "(with the working copy's edited values and carriers)")
    lon: float | None = Field(None, ge=-180, le=180, description="a dragged position: the core places the station "
                                                                  "there (roof snapping, antenna = roof + mast)")
    lat: float | None = Field(None, ge=-90, le=90)


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    experiment_id: str | None = Field(None, description="a saved experiment (exactly one of experiment_id, config)")
    config: dict[str, Any] | None = Field(None, description="an unsaved configuration (bns.app.experiments."
                                                            "Experiment fields)")
    carrier_id: str
    stations: list[PreviewStation] | None = Field(
        None, max_length=MAX_STATIONS, description="the working stations, replacing the configuration's; omitted: "
                                                   "the configuration's stations")
    layer: Literal["rx_power_dbm", "sinr_db", "serving_station"] = "sinr_db"
    los_rule: Literal["height_2_5d", "footprint_2d"] = ap.DEFAULT_LOS_RULE


class PreviewCrs(BaseModel):
    kind: Literal["local_transverse_mercator"] = "local_transverse_mercator"
    proj: str
    center_lat: float
    center_lon: float


class PreviewRange(BaseModel):
    min: float
    max: float


class PreviewGridMeta(BaseModel):
    approximate: Literal[True] = True
    carrier: str
    layer: str
    shape: list[int] = Field(description="[ny, nx]")
    dtype: Literal["float32"] = "float32"
    byte_order: Literal["little"] = "little"
    row_order: Literal["south_to_north"] = "south_to_north"
    column_order: Literal["west_to_east"] = "west_to_east"
    crs: PreviewCrs
    x0: float = Field(description="local x of the centre of cell [0, 0] (metres, east)")
    y0: float = Field(description="local y of the centre of cell [0, 0] (metres, north)")
    cell_size_m: float
    unit: str
    corners_wgs84: list[list[float]] = Field(description="[lon, lat]: top-left, top-right, bottom-right, bottom-left")
    value_range: PreviewRange | None = Field(description="finite min/max over the estimated (outdoor) cells")
    nodata: str
    index_labels: list[str] | None = Field(description="serving_station: the station id of each index value")
    outdoor_cells: int
    sha256: str
    bytes: int


class PreviewOut(BaseModel):
    approximate: Literal[True] = True
    ray_traced: Literal[False] = False
    label: str
    summary_note: str
    meta: PreviewGridMeta
    layers: list[str]
    los_rule: str
    station_ids: list[str] = Field(description="serving_station index -> station id")
    transmitting_stations: list[str]
    sectors: list[list[Any]] = Field(description="[station id, sector number from 1] per sector")
    assumptions: dict[str, Any]
    compute_ms: float = Field(description="time of the computation (0 when served from the preview cache)")
    cached: bool


# ---------------------------------------------------------------- inputs
def _experiment(base: Path, body: PreviewRequest) -> tuple[xp.Experiment, tuple]:
    """The configuration and a key part identifying it (file stamp of a saved experiment, content otherwise)."""
    if (body.experiment_id is None) == (body.config is None):
        raise ApiError(422, "invalid_request", "Give exactly one of experiment_id and config")
    if body.experiment_id is not None:
        checked(body.experiment_id, EXPERIMENT_ID, "experiment")
        path = xp.folder(base) / f"{body.experiment_id}.json"
        if not path.is_file() or path.resolve().parent != xp.folder(base).resolve():
            raise not_found("experiment", body.experiment_id)
        try:
            return xp.load(base, body.experiment_id), ("file", stamp(path))
        except (ValueError, TypeError) as exc:
            raise not_found("experiment", body.experiment_id) from exc
    try:
        e = xp.Experiment.from_dict({**_CONFIG_DEFAULTS, **body.config})
    except TypeError as exc:
        raise ApiError(422, "invalid_config", f"Not an experiment configuration: {exc}") from exc
    _identifiers(base, e)
    radio = e.radio if isinstance(e.radio, dict) else {}
    bad = [k for k, v in radio.items() if isinstance(v, bool) or not isinstance(v, (int, float))
           or not math.isfinite(v)]
    if not isinstance(e.radio, dict) or bad:
        raise ApiError(422, "invalid_config", f"Radio values must be numbers: {', '.join(bad) or 'radio'}",
                       {"fields": bad})
    return e, ("config", hashlib.sha256(json.dumps(body.config, sort_keys=True, default=str).encode()).hexdigest())


def _identifiers(base: Path, e: xp.Experiment) -> None:
    """Area and variant checked as identifiers before any path is built from them (a UNC or absolute value would
    otherwise reach the filesystem): bns_studio.services.design.dataset_issues."""
    from bns_studio.services import design as dz

    issues = dz.dataset_issues(base, e.area, e.variant)
    if issues:
        raise dz.DesignError(issues)


def _context(base: Path, e: xp.Experiment, configs: tuple) -> dict:
    """The loaded context, its footprint raster and the research-baseline values it needs (they only change with
    the configuration files, which are part of the key). Keyed by the configuration fields loading depends on.
    The backend is irrelevant to the preview (nothing is traced): the context is loaded for the CPU, so a GPU
    experiment previews on any computer."""
    _identifiers(base, e)
    try:
        custom = (float(e.cell_size_m), int(e.rays_per_site)) if e.profile == "custom" else None
        key = (str(base), e.area, e.variant, xp.base_profile(e), custom, float(e.rx_height_m), configs,
               signature((for_root(base).scenes / e.area / e.variant).glob("*.json")))
    except (TypeError, ValueError, OSError) as exc:
        raise ApiError(422, "invalid_config", f"The configuration cannot be loaded: {exc}") from exc

    def load():
        from bns_studio.services import design as dz

        ctx = dz.context(base, replace(e, backend="cpu"))       # the same loaded context as the design endpoints
        return {"ctx": ctx, "blockage": ap.blockage_for(ctx), "radio": asdict(ws.RadioSettings.baseline(ctx)),
                "template": asdict(ws.StationTemplate.baseline(ctx)), "presets": ca.presets(base)}

    try:
        return _CONTEXTS.get(key, load)
    except ExperimentError as exc:
        from bns_studio.services import design as dz

        raise ApiError(422, "experiment_unavailable", dz.relative(base, str(exc))) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise ApiError(422, "invalid_config", f"The configuration cannot be loaded: {exc}") from exc


def _carriers(e: xp.Experiment, presets: list[dict]) -> list[dict]:
    """The experiment's carriers as the workspace reads them (selected defaults to true; the presets if none)."""
    if e.carriers:
        return [{**c, "selected": bool(c.get("selected", True))} for c in e.carriers]
    return [{**c, "selected": True} for c in presets]


def _finite(s: ws.Station) -> ws.Station:
    """The station, or 422 when a value the preview needs is missing or not a finite number (a working copy shows a
    missing recorded value as NaN, which arrives as null): refused, never filled in."""
    values = {"x": s.x, "y": s.y, "antenna_height_m": s.antenna_height_m, "tx_power_dbm": s.tx_power_dbm,
              "sectors": s.sectors, "azimuth_deg": s.azimuth_deg, "downtilt_deg": s.downtilt_deg}
    for c in s.carriers or ():
        values.update({f"{c.carrier_id}.{k}": getattr(c, k) for k in ("tx_power_dbm", "sectors", "azimuth_deg",
                                                                       "downtilt_deg")})
    bad = [k for k, v in values.items()
           if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)]
    if bad:
        raise ApiError(422, "invalid_station", f"{s.station_id}: no finite value for {', '.join(bad)}",
                       {"station_id": s.station_id, "fields": bad})
    return s


def _stations(base: Path, loaded: dict, e: xp.Experiment, body: PreviewRequest) -> list[ws.Station]:
    if body.stations is None:
        try:
            return [_finite(s) for s in xp.stations(e)]
        except (TypeError, ValueError) as exc:
            raise ApiError(422, "invalid_station", str(exc)) from exc
    ctx = loaded["ctx"]
    own = {k: v for k, v in (e.template or {}).items() if k in _TEMPLATE_FIELDS}
    template = ws.StationTemplate(**{**loaded["template"], **own})
    area = study_area(base, e.area)
    out = []
    for item in body.stations:
        try:
            s = ws.Station.from_dict({k: v for k, v in item.station.items() if k in _STATION_FIELDS})
        except (TypeError, ValueError) as exc:
            raise ApiError(422, "invalid_station", str(exc)) from exc
        if (item.lon is None) != (item.lat is None):
            raise ApiError(422, "invalid_station", "Give both lon and lat for a dragged station, or neither")
        if item.lon is not None:
            x, y = area.transformer().transform(item.lon, item.lat)
            try:
                moved = ws.move(ctx, s, float(x), float(y), template, [])
            except ws.PlacementError as exc:
                raise ApiError(422, f"placement_{exc.code}", str(exc),
                               {"code": exc.code, "station_id": s.station_id, **exc.values}) from exc
            s = replace(moved, carriers=s.carriers)          # the core's move keeps radio values; carriers too
        out.append(_finite(s))
    return out


# ---------------------------------------------------------------- computation
def _request_key(base: Path, body: PreviewRequest, experiment_key: tuple, configs: tuple) -> str:
    content = body.model_dump(exclude={"layer", "experiment_id", "config"})
    return hashlib.sha256(json.dumps([str(base), experiment_key, configs, content], sort_keys=True, default=str)
                          .encode()).hexdigest()


def _compute(base: Path, body: PreviewRequest) -> tuple[dict, bool]:
    """The preview of the request (cached by content): float32 layers plus what the metadata needs."""
    e, experiment_key = _experiment(base, body)
    checked(body.carrier_id, CARRIER_ID, "carrier")
    configs = signature((base / "configs").glob("*.yaml"))
    key = _request_key(base, body, experiment_key, configs)
    fresh = []

    def compute():
        loaded = _context(base, e, configs)
        ctx = loaded["ctx"]
        carriers = _carriers(e, loaded["presets"])
        carrier = next((c for c in carriers if c["id"] == body.carrier_id), None)
        if carrier is None:
            raise not_found("carrier", body.carrier_id)
        stations = _stations(base, loaded, e, body)
        try:
            radio = ws.RadioSettings(**{**loaded["radio"], **(e.radio or {})})
        except TypeError as exc:
            raise ApiError(422, "invalid_config", f"Not radio settings: {exc}") from exc
        t0 = time.perf_counter()
        try:
            p = ap.preview(ctx, stations, carrier, radio, carriers=[c for c in carriers if c["selected"]],
                           los_rule=body.los_rule, blockage=loaded["blockage"])
        except ws.NoTransmitter as exc:
            raise ApiError(422, "no_transmitter", str(exc), {"carrier": body.carrier_id}) from exc
        except ValueError as exc:                 # carrier outside TR 38.901, pattern without a gain model
            raise ApiError(422, "preview_unavailable", str(exc)) from exc
        seconds = time.perf_counter() - t0
        outdoor = np.asarray(ctx.exp.outdoor, dtype=bool)
        layers = {name: np.ascontiguousarray(np.asarray(p.layers[name]).astype("<f4")) for name in LAYERS}
        fresh.append(True)
        return {"ctx": ctx, "area": study_area(base, e.area), "preview": {
            "layers": layers, "outdoor_cells": int(outdoor.sum()), "station_ids": p.station_ids,
            "sectors": [[sid, n] for sid, n in p.sectors], "assumptions": p.assumptions,
            "transmitting": list(p.assumptions["stations"]), "compute_ms": round(1000 * seconds, 2)}}

    return _PREVIEWS.get(key, compute), bool(fresh)


def _meta(entry: dict, carrier: str, layer: str) -> PreviewGridMeta:
    ctx, area, p = entry["ctx"], entry["area"], entry["preview"]
    grid = ctx.exp.grid
    v = p["layers"][layer]
    xs, ys, cell = grid.x_centers, grid.y_centers, float(grid.cell_size_m)
    w, east = float(xs[0]) - cell / 2, float(xs[-1]) + cell / 2
    s, n = float(ys[0]) - cell / 2, float(ys[-1]) + cell / 2
    corners = to_wgs84(area, [w, east, east, w], [n, n, s, s])
    finite = v[np.isfinite(v)]
    if layer == "serving_station":
        finite = finite[finite >= 0]
    payload = v.tobytes()
    index = layer == "serving_station"
    return PreviewGridMeta(
        carrier=carrier, layer=layer, shape=[int(v.shape[0]), int(v.shape[1])],
        crs=PreviewCrs(proj=proj_string(area), center_lat=area.center_lat, center_lon=area.center_lon),
        x0=float(xs[0]), y0=float(ys[0]), cell_size_m=cell, unit=raw_unit(layer),
        corners_wgs84=[[lo, la] for lo, la in corners],
        value_range=PreviewRange(min=float(finite.min()), max=float(finite.max())) if finite.size else None,
        nodata=("NaN = not estimated (outside the outdoor mask)" if not index else
                "NaN = not estimated (outside the outdoor mask); -1 = not served (integer layer cast to float32)"),
        index_labels=list(p["station_ids"]) if index else None, outdoor_cells=p["outdoor_cells"],
        sha256=hashlib.sha256(payload).hexdigest(), bytes=len(payload))


# ---------------------------------------------------------------- endpoints
@router.post("", response_model=PreviewOut)
def post_preview(body: PreviewRequest, request: Request, response: Response) -> PreviewOut:
    """Metadata, labels and assumptions of an approximate preview (nothing is saved). Refusals: no_transmitter,
    placement_<code> for a dragged station the core would not place, preview_unavailable outside TR 38.901."""
    entry, fresh = _compute(root(request), body)
    p = entry["preview"]
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Preview-Approximate"] = "true"
    return PreviewOut(label=LABEL, summary_note=SUMMARY_NOTE, meta=_meta(entry, body.carrier_id, body.layer),
                      layers=list(LAYERS), los_rule=body.los_rule, station_ids=p["station_ids"],
                      transmitting_stations=p["transmitting"], sectors=p["sectors"], assumptions=p["assumptions"],
                      compute_ms=p["compute_ms"] if fresh else 0.0, cached=not fresh)


GRID_HEADERS = ("X-Grid-Shape", "X-Grid-Sha256", "X-Grid-Dtype", "X-Grid-Row-Order", "X-Preview-Approximate",
                "X-Preview-Layer", "X-Preview-Value-Min", "X-Preview-Value-Max", "Server-Timing")


GRID_RESPONSE = {"description": "APPROXIMATE preview layer: raw float32 little-endian, [ny, nx], rows south to north "
                                "(NaN = not estimated); never a result",
                 "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
                 "headers": {h: {"schema": {"type": "string"}} for h in GRID_HEADERS}}


@router.post("/grid", response_class=Response, responses={200: GRID_RESPONSE})
def post_preview_grid(body: PreviewRequest, request: Request) -> Response:
    """The preview layer as raw bytes (the metadata of POST /api/v1/preview describes the same grid)."""
    t0 = time.perf_counter()
    entry, fresh = _compute(root(request), body)
    v = entry["preview"]["layers"][body.layer]
    payload = v.tobytes()
    finite = v[np.isfinite(v)]
    total_ms = 1000 * (time.perf_counter() - t0)
    headers = {"X-Grid-Shape": f"{v.shape[0]},{v.shape[1]}", "X-Grid-Sha256": hashlib.sha256(payload).hexdigest(),
               "X-Grid-Dtype": "float32", "X-Grid-Row-Order": "south_to_north", "X-Preview-Approximate": "true",
               "X-Preview-Layer": body.layer, "Cache-Control": "no-store",
               "Server-Timing": f"preview;dur={entry['preview']['compute_ms'] if fresh else 0.0:.1f}, "
                                f"total;dur={total_ms:.1f}"}
    if body.layer == "serving_station":
        finite = finite[finite >= 0]
    if finite.size:
        headers.update({"X-Preview-Value-Min": repr(float(finite.min())),
                        "X-Preview-Value-Max": repr(float(finite.max()))})
    return Response(content=payload, media_type="application/octet-stream", headers=headers)
