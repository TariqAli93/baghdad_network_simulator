"""Validation of a drawn study-area outline (planar geometry only; nothing scientific, nothing stored).

Area and perimeter are measured in the UTM zone of the outline's centroid (WGS84 / UTM, EPSG:326zz north
or 327zz south: zone 38N, EPSG:32638, for Baghdad). Circles and centre-and-size rectangles are built in that
UTM zone and returned in WGS84 (a circle as a 64-gon). The area limits are the proposal of the web
specification v2.1 section 3.4: warnings, never errors, and not a scientific approval.
"""

from __future__ import annotations

import math
import threading
from functools import lru_cache
from typing import Literal

import shapely
from fastapi import APIRouter
from pydantic import BaseModel, Field, model_validator
from pyproj import Transformer
from shapely.geometry import Point, Polygon, box
from shapely.validation import explain_validity

from bns_studio.api.common import GeoJsonPolygon
from bns_studio.errors import ApiError

router = APIRouter(prefix="/api/v1/geometry", tags=["geometry"])
MIN_KM2, MAX_KM2 = 0.25, 4.0
LIMITS_STATUS = "proposal (spec v2.1 §3.4), not a scientific approval"
CIRCLE_SEGMENTS = 64
_LOCK = threading.Lock()

LonLat = tuple[float, float]


class PolygonInput(BaseModel):
    """A GeoJSON Polygon in WGS84 (longitude, latitude); the first ring is the outline, the others holes."""

    type: Literal["Polygon"]
    coordinates: list[list[list[float]]] = Field(min_length=1)


class CircleInput(BaseModel):
    kind: Literal["circle"]
    center: LonLat = Field(description="[lon, lat], WGS84")
    radius_m: float = Field(gt=0, le=100_000)


class RectangleInput(BaseModel):
    """Either bounds [west, south, east, north] (WGS84 degrees) or a centre with width and height in metres
    (built axis-aligned in the UTM zone of the centre)."""

    kind: Literal["rectangle"]
    bounds: tuple[float, float, float, float] | None = None
    center: LonLat | None = None
    width_m: float | None = Field(None, gt=0, le=200_000)
    height_m: float | None = Field(None, gt=0, le=200_000)

    @model_validator(mode="after")
    def one_form(self):
        sized = self.center is not None and self.width_m is not None and self.height_m is not None
        if (self.bounds is not None) == sized:
            raise ValueError("give either bounds, or center with width_m and height_m")
        return self


class AreaLimits(BaseModel):
    min_km2: float = MIN_KM2
    max_km2: float = MAX_KM2
    status: str = LIMITS_STATUS


class GeometryValidation(BaseModel):
    valid: bool
    reason: str | None = Field(description="shapely explain_validity when invalid")
    kind: Literal["polygon", "circle", "rectangle"]
    area_m2: float
    area_km2: float
    perimeter_m: float
    measured_in: str = Field(description="EPSG code of the UTM zone the area and perimeter are measured in")
    utm_zone: str
    bounds: list[float] = Field(description="[west, south, east, north], WGS84 degrees")
    centroid: list[float] = Field(description="[lon, lat] of the planar centroid in UTM, WGS84 degrees")
    polygon: GeoJsonPolygon = Field(description="the outline that was measured, WGS84")
    vertices: int
    parameters: dict = Field(description="the request as received")
    warnings: list[str]
    limits: AreaLimits
    limits_status: str = LIMITS_STATUS


def utm_epsg(lon: float, lat: float) -> tuple[int, str]:
    zone = min(60, max(1, int(math.floor((lon + 180.0) / 6.0)) + 1))
    north = lat >= 0
    return (32600 if north else 32700) + zone, f"{zone}{'N' if north else 'S'}"


@lru_cache(maxsize=16)
def _transformers(epsg: int) -> tuple[Transformer, Transformer]:
    return (Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True),
            Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True))


def _project(geom, epsg: int, inverse: bool = False):
    fwd, inv = _transformers(epsg)
    t = inv if inverse else fwd
    with _LOCK:
        return shapely.transform(geom, lambda x, y: t.transform(x, y), interleaved=False)


def _check_lonlat(points) -> None:
    for p in points:
        if len(p) < 2 or not (-180.0 <= p[0] <= 180.0 and -90.0 <= p[1] <= 90.0) \
                or not all(math.isfinite(v) for v in p[:2]):
            raise ApiError(422, "invalid_geometry", "Coordinates must be [longitude, latitude] in WGS84 degrees",
                           {"position": list(p)})


@router.post("/validate", response_model=GeometryValidation)
def validate_geometry(body: PolygonInput | CircleInput | RectangleInput) -> GeometryValidation:
    """Validity, area and perimeter of a study-area outline (GeoJSON Polygon, circle or rectangle)."""
    warnings: list[str] = []
    if isinstance(body, PolygonInput):
        kind = "polygon"
        rings = body.coordinates
        for ring in rings:
            _check_lonlat(ring)
            if len(ring) < 4:
                raise ApiError(422, "invalid_geometry", "A polygon ring needs at least 4 positions (closed)")
            if ring[0][:2] != ring[-1][:2]:
                warnings.append("a ring was not closed (first position != last); it was closed for the measurement")
        wgs = Polygon([tuple(p[:2]) for p in rings[0]], [[tuple(p[:2]) for p in r] for r in rings[1:]])
        c = wgs.centroid if not wgs.is_empty else Point(rings[0][0][:2])
        epsg, zone = utm_epsg(c.x, c.y)
        utm = _project(wgs, epsg)
    elif isinstance(body, CircleInput):
        kind = "circle"
        _check_lonlat([body.center])
        epsg, zone = utm_epsg(*body.center)
        centre = _project(Point(body.center), epsg)
        utm = centre.buffer(body.radius_m, quad_segs=CIRCLE_SEGMENTS // 4)        # 64 segments
        wgs = _project(utm, epsg, inverse=True)
        warnings.append(f"circle approximated by a {CIRCLE_SEGMENTS}-gon built in UTM {zone}; area and perimeter "
                        "are those of the polygon")
    else:
        kind = "rectangle"
        if body.bounds is not None:
            w, s, e, n = body.bounds
            _check_lonlat([(w, s), (e, n)])
            if not (w < e and s < n):
                raise ApiError(422, "invalid_geometry", "bounds must be [west, south, east, north] with west < east "
                               "and south < north")
            wgs = box(w, s, e, n)
            epsg, zone = utm_epsg(wgs.centroid.x, wgs.centroid.y)
            utm = _project(wgs, epsg)
        else:
            _check_lonlat([body.center])
            epsg, zone = utm_epsg(*body.center)
            cx, cy = _project(Point(body.center), epsg).coords[0]
            utm = box(cx - body.width_m / 2, cy - body.height_m / 2, cx + body.width_m / 2, cy + body.height_m / 2)
            wgs = _project(utm, epsg, inverse=True)
            warnings.append(f"rectangle axis-aligned with the UTM {zone} grid")
    valid = bool(wgs.is_valid and utm.is_valid and not wgs.is_empty)
    reason = None if valid else (explain_validity(wgs) if not wgs.is_empty else "empty geometry")
    area = float(utm.area)
    if area < MIN_KM2 * 1e6:
        warnings.append(f"area {area / 1e6:.3f} km² is below the proposed minimum {MIN_KM2:g} km² ({LIMITS_STATUS})")
    if area > MAX_KM2 * 1e6:
        warnings.append(f"area {area / 1e6:.3f} km² is above the proposed maximum {MAX_KM2:g} km² ({LIMITS_STATUS})")
    centroid = _project(utm.centroid, epsg, inverse=True) if not utm.is_empty else Point(0, 0)
    ring = [list(p) for p in wgs.exterior.coords] if not wgs.is_empty else []
    holes = [[list(p) for p in r.coords] for r in wgs.interiors] if not wgs.is_empty else []
    return GeometryValidation(
        valid=valid, reason=reason, kind=kind, area_m2=area, area_km2=area / 1e6, perimeter_m=float(utm.length),
        measured_in=f"EPSG:{epsg}", utm_zone=zone, bounds=[float(v) for v in wgs.bounds],
        centroid=[float(centroid.x), float(centroid.y)], polygon=GeoJsonPolygon(coordinates=[ring, *holes]),
        vertices=max(0, len(ring) - 1), parameters=body.model_dump(), warnings=warnings, limits=AreaLimits())
