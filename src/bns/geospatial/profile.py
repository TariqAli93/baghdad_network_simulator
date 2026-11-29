"""Elevation and line-of-sight profile between a station and a point (A11).

Along the straight line from the antenna to the point: the ground (flat, 0 m: the scene's ground plane) and the
buildings the line crosses, each with its own height and provenance, entry and exit computed exactly from the
footprints (an R-tree, shapely STRtree, finds them); the line itself; the first Fresnel zone; the clearance of the
line over the surface; and, at the worst point, the knife-edge parameter nu.

    first Fresnel radius   r1(d) = sqrt(lambda d1 d2 / (d1 + d2))                    (d1 + d2 = path length)
    knife-edge parameter   nu = h sqrt(2 (d1 + d2) / (lambda d1 d2))            (h > 0: the obstacle above the line)
                           the small-angle form of bns.validation.analytic.fresnel_nu (2 sqrt(excess path / lambda))
    "Fresnel clear"        the surface stays at least 0.6 r1 below the line everywhere (the usual 60 % criterion)

Distances along the path are horizontal (2D); heights in metres above ground. This is geometry: it tells which
buildings stand in the way with their current heights, not how much power arrives (the ray tracer computes that; the
single knife-edge loss given at the worst point, ITU-R P.526 J(nu), is indicative only).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from bns.core.units import wavelength
from bns.validation import analytic

FRESNEL_CLEAR_RATIO = 0.6


def fresnel_radius_m(d1_m: float, d2_m: float, frequency_hz: float, n: int = 1) -> float:
    """Radius of the n-th Fresnel zone at distances d1 and d2 from the two ends (0 at an end)."""
    if d1_m <= 0 or d2_m <= 0:
        return 0.0
    return math.sqrt(n * float(wavelength(frequency_hz)) * d1_m * d2_m / (d1_m + d2_m))


def knife_edge_nu(h_m: float, d1_m: float, d2_m: float, frequency_hz: float) -> float:
    """Fresnel-Kirchhoff parameter of an edge h above (h > 0) or below the line, d1 and d2 from the ends."""
    return float(h_m) * math.sqrt(2.0 * (d1_m + d2_m) / (float(wavelength(frequency_hz)) * d1_m * d2_m))


@dataclass
class Profile:
    distance_m: float
    frequency_hz: float
    wavelength_m: float
    tx: tuple[float, float, float]
    rx: tuple[float, float, float]
    los: bool                       # no building rises above the line
    fresnel_clear: bool             # the surface stays 0.6 r1 below the line everywhere
    min_clearance_m: float
    obstructions: list[dict]        # every building the line crosses, in order
    samples: list[dict]             # {d_m, surface_m, line_m, fresnel_m, building_id}
    worst: dict | None              # the point with the smallest clearance in Fresnel radii
    point_inside: str | None        # building that contains the point (a receiver indoors)
    station_inside: str | None      # building under the antenna (its own roof)
    assumptions: list[str] = field(default_factory=lambda: [
        "flat ground at 0 m (the scene's ground plane); buildings as flat-roofed prisms of their current heights",
        "horizontal distances along the path; first Fresnel zone; 60 % clearance criterion",
        "geometry only: the received power comes from ray tracing; the knife-edge loss is indicative"])


def _intervals(buildings, seg, length: float):
    from shapely.strtree import STRtree

    if not buildings:
        return []
    tree = STRtree([b.polygon for b in buildings])
    out = []
    for i in tree.query(seg):
        b = buildings[int(i)]
        inter = seg.intersection(b.polygon)
        parts = getattr(inter, "geoms", [inter])
        for g in parts:
            if g.is_empty:
                continue
            ds = sorted(seg.project(_point(c)) for c in g.coords)
            a, z = max(0.0, ds[0]), min(length, ds[-1])
            if z - a > 1e-9 or g.geom_type == "Point":
                out.append((a, z, b))
    return sorted(out, key=lambda t: (t[0], t[1], t[2].building_id))


def _point(c):
    from shapely.geometry import Point

    return Point(c[0], c[1])


def los_profile(buildings, tx_xyz, rx_xyz, frequency_hz: float, *, samples: int = 200) -> Profile:
    """The profile from the antenna `tx_xyz` to the point `rx_xyz` (scene metres, heights above ground)."""
    from shapely.geometry import LineString, Point

    tx = tuple(float(v) for v in tx_xyz)
    rx = tuple(float(v) for v in rx_xyz)
    length = math.hypot(rx[0] - tx[0], rx[1] - tx[1])
    if length <= 0:
        raise ValueError("The station and the point are at the same place.")
    if samples < 2:
        raise ValueError("At least two samples.")
    seg = LineString([(tx[0], tx[1]), (rx[0], rx[1])])
    spans = _intervals(list(buildings), seg, length)

    def line(d):
        return tx[2] + (rx[2] - tx[2]) * d / length

    def surface(d, side: str = "closed"):
        hs = [b.height.height_m for a, z, b in spans
              if (a <= d <= z if side == "closed" else a < d <= z if side == "left" else a <= d < z)]
        top = max(hs, default=0.0)
        owner = next((b.building_id for a, z, b in spans if b.height.height_m == top
                      and (a <= d <= z if side == "closed" else a < d <= z if side == "left" else a <= d < z)), None)
        return max(top, 0.0), owner

    lam = float(wavelength(frequency_hz))
    points = [(float(d), "closed") for d in np.linspace(0.0, length, samples)]
    edges = sorted({a for a, _, _ in spans} | {z for _, z, _ in spans})
    for e in edges:
        points += ([(e, "left")] if e > 0.0 else []) + ([(e, "right")] if e < length else [])
    points.sort(key=lambda p: (p[0], {"left": 0, "closed": 1, "right": 2}[p[1]]))
    out = []
    for d, side in points:
        s, owner = surface(d, side)
        out.append({"d_m": d, "surface_m": s, "line_m": line(d), "fresnel_m": fresnel_radius_m(d, length - d,
                                                                                                 frequency_hz),
                    "building_id": owner})

    inside_tx = next((b.building_id for b in buildings if b.polygon.covers(Point(tx[0], tx[1]))), None)
    obstructions = []
    for a, z, b in spans:
        h = b.height.height_m
        lowest = min(line(a), line(z))
        ratios = [(line(d) - h) / r for d in (a, z) if (r := fresnel_radius_m(d, length - d, frequency_hz)) > 0]
        obstructions.append({"building_id": b.building_id, "start_m": a, "end_m": z, "height_m": h,
                             "height_category": b.height.category, "height_source": b.height.source,
                             "min_clearance_m": lowest - h, "blocks": lowest - h < 0,
                             "station_roof": b.building_id == inside_tx,       # the own-roof shadow near a site
                             "fresnel_ratio_min": min(ratios) if ratios else None})

    # the worst point: smallest clearance in Fresnel radii, over the samples and every building edge
    candidates = [(p["d_m"], p["line_m"] - p["surface_m"], p["fresnel_m"], p["building_id"]) for p in out]
    candidates += [(d, line(d) - b.height.height_m, fresnel_radius_m(d, length - d, frequency_hz), b.building_id)
                   for a, z, b in spans for d in (a, z)]
    rated = [(c / r, d, c, r, bid) for d, c, r, bid in candidates if r > 0]
    worst = None
    if rated:
        ratio, d, c, r, bid = min(rated, key=lambda t: (t[0], t[1]))
        nu = knife_edge_nu(-c, d, length - d, frequency_hz)
        worst = {"d_m": d, "clearance_m": c, "fresnel_radius_m": r, "fresnel_ratio": ratio, "building_id": bid,
                 "nu": nu, "knife_edge_loss_db_indicative": float(analytic.knife_edge_loss_db_p526(nu))}
    ground = min(line(0.0), line(length))
    min_clearance = min([ground] + [o["min_clearance_m"] for o in obstructions])
    inside_rx = next((b.building_id for b in buildings if b.polygon.covers(Point(rx[0], rx[1]))), None)
    return Profile(length, float(frequency_hz), lam, tx, rx, not any(o["blocks"] for o in obstructions),
                   bool(rated) and all(t[0] >= FRESNEL_CLEAR_RATIO for t in rated), min_clearance, obstructions, out,
                   worst, inside_rx, inside_tx)
