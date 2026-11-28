"""Study-area outlines drawn by a user, turned into the core's rectangle.

The core's study area (bns.geospatial.study_area.StudyArea) is a rectangle of receivers: a centre, an
east-west and a north-south size in the local transverse Mercator frame centred on the area (x east, y north,
scale 1 at the centre), plus a margin of surrounding buildings. A drawn polygon, rectangle or circle becomes
its *enclosing local rectangle*: the smallest such rectangle, centred on its own centre, that contains the
outline. The outline itself is kept for display only and never masks results: the whole rectangle is
simulated (docs/assumptions.md, section 13).

The rectangle is found in the frame of the outline's centroid, then re-centred on the rectangle's own centre
until the frame of that centre (the frame the core will use) holds the outline symmetrically. An outline's edges
are straight lines in longitude and latitude (as GeoJSON describes them); they curve in the local frame, so the
outline is densified (points at most DENSIFY_MAX_SEGMENT_M apart along every edge) before its extent is taken: the
rectangle then contains the edges, not only the vertices, to 0.1 mm (the chord between two such points departs
from the edge by about 1e-5 m on a 4 km side). Positions are WGS84 [longitude, latitude] in degrees; rings are
closed or open lists of positions, the first ring the outline and the others holes (holes never change the
rectangle).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from shapely.geometry import Polygon

from bns.geospatial.study_area import local_transformer

RECENTRE_TOLERANCE_M = 1e-4     # the rectangle's centre is the frame's origin to 0.1 mm
MAX_RECENTRE_STEPS = 12
CONFIG_DECIMALS = 7             # centre in configs/study_area.yaml: 1e-7 degrees (about 1 cm)
CONFIG_STEP_M = 0.1             # sizes in configs/study_area.yaml, rounded up
CONFIG_SLACK_M = 1e-4           # numerical noise below 0.1 mm is not rounded up to the next step
DENSIFY_MAX_SEGMENT_M = 25.0    # edge points for the extent: a 4 km parallel bows 0.2 m, a 25 m chord 1e-5 m
_M_PER_DEG_LAT = 111_320.0      # only to choose how many points an edge gets (never a measurement)


@dataclass(frozen=True)
class LocalRectangle:
    """A study-area rectangle as configs/study_area.yaml stores it: centre and receiver size (metres)."""

    center_lat: float
    center_lon: float
    width_m: float               # east-west
    height_m: float              # north-south

    @property
    def area_m2(self) -> float:
        return self.width_m * self.height_m


def _positions(rings) -> list[list[tuple[float, float]]]:
    """Validated rings as (lon, lat) tuples without the closing repetition."""
    if not rings or not isinstance(rings, (list, tuple)):
        raise ValueError("An outline needs at least one ring of positions.")
    out = []
    for ring in rings:
        pts = []
        for p in ring:
            if len(p) < 2:
                raise ValueError("A position needs a longitude and a latitude.")
            lon, lat = float(p[0]), float(p[1])
            if not (math.isfinite(lon) and math.isfinite(lat)):
                raise ValueError("Positions must be finite numbers.")
            if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
                raise ValueError("Positions must be WGS84 longitude and latitude in degrees.")
            pts.append((lon, lat))
        if len(pts) > 1 and pts[0] == pts[-1]:
            pts = pts[:-1]
        if len(set(pts)) < 3:
            raise ValueError("A ring needs at least three distinct positions.")
        out.append(pts)
    lons = [p[0] for p in out[0]]
    if max(lons) - min(lons) > 180.0:
        raise ValueError("The outline crosses the antimeridian; a local frame cannot hold it.")
    return out


def _local(points, lat0: float, lon0: float) -> tuple[list[float], list[float]]:
    t = local_transformer(lat0, lon0)
    xs, ys = t.transform([p[0] for p in points], [p[1] for p in points])
    return list(map(float, xs)), list(map(float, ys))


def _to_wgs84(xs, ys, lat0: float, lon0: float) -> list[list[float]]:
    t = local_transformer(lat0, lon0)
    lon, lat = t.transform(list(xs), list(ys), direction="INVERSE")
    lon = [lon] if isinstance(lon, float) else lon
    lat = [lat] if isinstance(lat, float) else lat
    return [[float(a), float(b)] for a, b in zip(lon, lat, strict=True)]


def densify(ring, max_segment_m: float = DENSIFY_MAX_SEGMENT_M) -> list[list[float]]:
    """The ring with points added along every edge (linear in longitude and latitude, the edge itself) so that no
    two consecutive points are more than about `max_segment_m` apart; the original vertices are kept."""
    pts = [(float(p[0]), float(p[1])) for p in ring]
    if len(pts) > 1 and pts[0] != pts[-1]:
        pts.append(pts[0])
    out: list[list[float]] = []
    for (a, b), (c, d) in zip(pts, pts[1:], strict=False):
        dx = (c - a) * _M_PER_DEG_LAT * math.cos(math.radians((b + d) / 2.0))
        dy = (d - b) * _M_PER_DEG_LAT
        n = max(1, math.ceil(math.hypot(dx, dy) / max_segment_m))
        out += [[a + (c - a) * k / n, b + (d - b) * k / n] for k in range(n)]
    out.append(list(pts[-1]))
    return out


def outline_centroid(rings) -> tuple[float, float]:
    """(lon, lat) of the outline's planar centroid, measured in the frame of its vertices' mean position."""
    pts = _positions(rings)
    lon0 = sum(p[0] for p in pts[0]) / len(pts[0])
    lat0 = sum(p[1] for p in pts[0]) / len(pts[0])
    shell = list(zip(*_local(pts[0], lat0, lon0), strict=True))
    holes = [list(zip(*_local(r, lat0, lon0), strict=True)) for r in pts[1:]]
    c = Polygon(shell, holes).centroid
    if c.is_empty:
        return lon0, lat0
    (lon, lat), = _to_wgs84([c.x], [c.y], lat0, lon0)
    return lon, lat


def enclosing_rectangle(rings) -> LocalRectangle:
    """The smallest rectangle of the core's frame (centred on itself) that contains the outline, edges included."""
    outer = [tuple(p) for p in densify(_positions(rings)[0])]
    lon0, lat0 = outline_centroid(rings)
    for _ in range(MAX_RECENTRE_STEPS):
        xs, ys = _local(outer, lat0, lon0)
        cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
        if math.hypot(cx, cy) <= RECENTRE_TOLERANCE_M:
            break
        (lon0, lat0), = _to_wgs84([cx], [cy], lat0, lon0)
    else:
        raise ValueError("The rectangle's centre did not settle; the outline is outside the local frame's range.")
    return LocalRectangle(lat0, lon0, max(xs) - min(xs), max(ys) - min(ys))


def circle_rectangle(center_lon: float, center_lat: float, radius_m: float) -> LocalRectangle:
    """A circle of radius r (metres in the frame of its centre) needs the rectangle 2r x 2r around its centre."""
    lon, lat = float(center_lon), float(center_lat)
    if not (math.isfinite(lon) and math.isfinite(lat) and -180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
        raise ValueError("The centre must be a WGS84 longitude and latitude in degrees.")
    if not (math.isfinite(radius_m) and radius_m > 0):
        raise ValueError("A circle needs a positive radius in metres.")
    return LocalRectangle(float(center_lat), float(center_lon), 2.0 * radius_m, 2.0 * radius_m)


def config_rectangle(rect: LocalRectangle) -> LocalRectangle:
    """The rectangle as written to configs/study_area.yaml: the centre rounded to 1e-7 degrees and the sizes
    enlarged by twice the shift that rounding caused, then rounded up to 0.1 m, so it still contains the outline,
    edges included (to 0.1 mm)."""
    lat, lon = round(rect.center_lat, CONFIG_DECIMALS), round(rect.center_lon, CONFIG_DECIMALS)
    (dx,), (dy,) = _local([(lon, lat)], rect.center_lat, rect.center_lon)

    def up(v: float) -> float:
        steps = math.ceil(v / CONFIG_STEP_M - CONFIG_SLACK_M / CONFIG_STEP_M)
        return round(steps * CONFIG_STEP_M, 1)

    return LocalRectangle(lat, lon, up(rect.width_m + 2 * abs(dx)), up(rect.height_m + 2 * abs(dy)))


def local_area_m2(rings) -> float:
    """Area of the outline (holes subtracted) in the local frame of its centroid, square metres."""
    pts = _positions(rings)
    lon0, lat0 = outline_centroid(rings)
    shell = list(zip(*_local(pts[0], lat0, lon0), strict=True))
    holes = [list(zip(*_local(r, lat0, lon0), strict=True)) for r in pts[1:]]
    return float(Polygon(shell, holes).area)


def rectangle_ring(rect: LocalRectangle, per_side: int = 16, margin_m: float = 0.0) -> list[list[float]]:
    """Closed WGS84 ring of the rectangle (plus a margin), counter-clockwise from the south-west corner,
    `per_side` points a side (the sides are straight lines in the local frame, not in degrees)."""
    hx, hy = rect.width_m / 2.0 + margin_m, rect.height_m / 2.0 + margin_m
    xs, ys = [], []
    for k in range(per_side):
        xs.append(-hx + 2 * hx * k / per_side)
        ys.append(-hy)
    for k in range(per_side):
        xs.append(hx)
        ys.append(-hy + 2 * hy * k / per_side)
    for k in range(per_side):
        xs.append(hx - 2 * hx * k / per_side)
        ys.append(hy)
    for k in range(per_side):
        xs.append(-hx)
        ys.append(hy - 2 * hy * k / per_side)
    ring = _to_wgs84(xs, ys, rect.center_lat, rect.center_lon)
    return ring + [list(ring[0])]


def circle_ring(center_lon: float, center_lat: float, radius_m: float, segments: int = 64) -> list[list[float]]:
    """Closed WGS84 ring of a circle of radius r around its centre, built in the centre's local frame."""
    angles = [2.0 * math.pi * k / segments for k in range(segments)]
    ring = _to_wgs84([radius_m * math.cos(a) for a in angles], [radius_m * math.sin(a) for a in angles],
                     center_lat, center_lon)
    return ring + [list(ring[0])]
