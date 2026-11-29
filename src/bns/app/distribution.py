"""Station distribution: a one-click suggestion of stations the user edits (specification v2.1 §5.1 steps 2-3).

    eligible roofs   receiver-area roofs that satisfy the site rule (configs/site_rule.yaml through the experiment's
                     candidate rule): minimum roof height and area, observed or storey-based heights (synthetic heights
                     only on a Synthetic Urban Model dataset), never a monument, memorial or artwork
    Poisson-disk     dart throwing in the site rule's order (tallest roof first) over a grid hash of cell r/sqrt(2):
                     every kept roof is at least r from the others and every dropped roof is closer than r to a kept
                     one; the count is reported against the 20-40 target, the spacing is the user's to adjust
    cell radius R    per carrier, the distance at which the TR 38.901 path loss (bns.validation.tr38901, UMa or UMi,
                     LOS or NLOS as chosen; the model's own base-station height) plus gas loss uses up the link budget
                     of the configured radio values: peak EIRP + receive gain - noise (kTB + NF) - coverage threshold.
                     Noise-limited (no interference), shadow fading not included; outside 10 m - 5 km it is marked,
                     never extrapolated
    hexagonal grid   points sqrt(3) R apart (rows 1.5 R apart, alternate rows offset), centred on the area: every
                     point whose cell reaches into the receiver area (the box grown by R), so the cells cover it all;
                     only roofs inside the receiver area are used
    snapping         each point to the nearest free eligible roof (R-tree query) within sqrt(3)/2 R, closest pairs
                     first, no two stations closer than the site rule's spacing; a point without one is reported

Nothing here traces or evaluates a network: the stations are a proposal (origin "plan", automatic placement).
The rules are provisional (docs/assumptions.md section 15).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

from bns.app import carriers as ca
from bns.app import workspace as ws
from bns.core.units import noise_power_dbm
from bns.geospatial import sites
from bns.validation import tr38901

TARGET_RANGE = (20, 40)          # candidates the site rule aims at (configs/site_rule.yaml candidate_count_target)
MODEL_MIN_M, MODEL_MAX_M = 10.0, 5000.0


# ---------------------------------------------------------------- step 2: candidates
def eligible_roofs(ctx) -> list[sites.Candidate]:
    """Every receiver-area roof the site rule accepts, tallest first, before any spacing (one point per roof)."""
    r = ctx.exp.candidate_rule
    return sites.rooftop_candidates(ctx.exp.receiver_buildings, mast_height_m=ctx.exp.mast_height_m,
                                    min_height_m=r["min_roof_height_m"], min_area_m2=r["min_roof_area_m2"],
                                    min_spacing_m=0.0, categories=tuple(r["categories"]))


def poisson_disk(candidates: list[sites.Candidate], min_spacing_m: float) -> list[sites.Candidate]:
    """Poisson-disk thinning in the given order over a grid hash: a candidate is kept when no kept one lies closer
    than `min_spacing_m` (only the 5 x 5 neighbouring hash cells are searched). Renumbered site-001, ..."""
    r = float(min_spacing_m)
    if not r > 0:
        raise ValueError("The minimum spacing must be positive.")
    cell = r / math.sqrt(2.0)
    grid: dict[tuple[int, int], sites.Candidate] = {}
    kept = []
    for c in candidates:
        i, j = math.floor(c.x / cell), math.floor(c.y / cell)
        near = (grid.get((i + di, j + dj)) for di in range(-2, 3) for dj in range(-2, 3))
        if any(o is not None and (o.x - c.x) ** 2 + (o.y - c.y) ** 2 < r * r for o in near):
            continue
        grid[(i, j)] = c
        kept.append(c)
    return [replace(c, candidate_id=f"site-{k + 1:03d}") for k, c in enumerate(kept)]


def candidate_pool(roofs: list[sites.Candidate], min_spacing_m: float, target=TARGET_RANGE) -> dict:
    kept = poisson_disk(roofs, min_spacing_m)
    return {"candidates": kept, "count": len(kept), "eligible": len(roofs), "min_spacing_m": float(min_spacing_m),
            "target_range": list(target), "in_range": target[0] <= len(kept) <= target[1]}


# ---------------------------------------------------------------- step 3: the cell radius
@dataclass(frozen=True)
class CellRadius:
    radius_m: float
    model: str                      # UMa | UMi
    los: bool
    h_bs_m: float                   # the model's base-station height (inside its applicability)
    h_ut_m: float
    frequency_hz: float
    bandwidth_hz: float
    eirp_dbm: float
    rx_gain_dbi: float
    noise_dbm: float
    threshold_db: float
    gas_db_per_km: float
    max_path_loss_db: float         # the link budget: EIRP + Grx - noise - threshold
    limited: str | None             # None, or where the model's distance range stopped the search
    method: str = ("TR 38.901 path loss = link budget (peak EIRP + receive gain - noise - coverage threshold), "
                   "noise-limited, no shadow fading")


def _loss(model: str, los: bool, d, f, h_bs, h_ut, gas):
    pl = tr38901.pathloss_los(model, d, f, h_bs, h_ut) if los else tr38901.pathloss_nlos(model, d, f, h_bs, h_ut)
    return pl + gas * np.asarray(d, dtype=float) / 1000.0


def cell_radius(*, frequency_hz: float, bandwidth_hz: float, eirp_dbm: float, rx_gain_dbi: float,
                noise_figure_db: float, noise_temperature_k: float, threshold_db: float, model: str, los: bool,
                rx_height_m: float, gas_db_per_km: float = 0.0) -> CellRadius:
    """The distance at which path loss + gas loss equals the link budget (bisection; path loss grows with distance)."""
    if model not in tr38901.BS_HEIGHT_M:
        raise ValueError("model must be 'UMa' or 'UMi'.")
    h_bs = tr38901.BS_HEIGHT_M[model]
    noise = float(noise_power_dbm(bandwidth_hz, noise_figure_db, noise_temperature_k))
    budget = float(eirp_dbm) + float(rx_gain_dbi) - noise - float(threshold_db)

    def excess(d):
        return float(_loss(model, los, d, frequency_hz, h_bs, rx_height_m, gas_db_per_km)) - budget

    if excess(MODEL_MIN_M) > 0:
        radius, limited = MODEL_MIN_M, "below the model's 10 m"
    elif excess(MODEL_MAX_M) < 0:
        radius, limited = MODEL_MAX_M, "beyond the model's 5 km"
    else:
        lo, hi = MODEL_MIN_M, MODEL_MAX_M
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if excess(mid) < 0 else (lo, mid)
        radius, limited = 0.5 * (lo + hi), None
    return CellRadius(float(radius), model, bool(los), h_bs, float(rx_height_m), float(frequency_hz),
                      float(bandwidth_hz), float(eirp_dbm), float(rx_gain_dbi), noise, float(threshold_db),
                      float(gas_db_per_km), budget, limited)


def radius_for(ctx, carrier: dict, *, model: str, los: bool) -> CellRadius:
    """R of a carrier with the configured radio values (configs/radio_system.yaml through the experiment's radio
    system, its preset's values for a custom carrier): peak EIRP, receive gain, noise figure and temperature, the
    coverage threshold, the receiver height and the carrier's gas loss; its own bandwidth."""
    exp = ctx.exp
    sc = ws.radio_scenario(ctx, carrier)
    sid, sysm, mode = sc["id"], exp.system, exp.mode
    return cell_radius(frequency_hz=float(carrier["frequency_hz"]), bandwidth_hz=float(carrier["bandwidth_hz"]),
                       eirp_dbm=sysm.peak_eirp_dbm(sid, mode=mode),
                       rx_gain_dbi=sysm.require("rx_antenna_gain_dbi", sid, mode=mode),
                       noise_figure_db=sysm.require("noise_figure_db", sid, mode=mode),
                       noise_temperature_k=sysm.require("noise_temperature_k", sid, mode=mode),
                       threshold_db=sysm.require("coverage_threshold", sid, mode=mode), model=model, los=los,
                       rx_height_m=float(exp.grid.height_m),
                       gas_db_per_km=ca.gas_db_per_km({"gas": ca.TABULATED, **carrier}))


# ---------------------------------------------------------------- the hexagonal grid and snapping
def hexagonal_points(radius_m: float, half_extent_xy: tuple[float, float],
                     origin: tuple[float, float] = (0.0, 0.0)) -> list[tuple[float, float]]:
    """Points of a hexagonal lattice with neighbours sqrt(3) R apart (rows 1.5 R apart, odd rows shifted by half the
    spacing), through `origin`, inside the box +-half_extent around it; ordered by row, then x."""
    if not radius_m > 0:
        raise ValueError("The radius must be positive.")
    s, dy = math.sqrt(3.0) * radius_m, 1.5 * radius_m
    hx, hy = half_extent_xy
    ox, oy = origin
    out = []
    rows = int(math.floor(hy / dy))
    for k in range(-rows, rows + 1):
        y = oy + k * dy
        shift = 0.5 * s if k % 2 else 0.0
        cols = int(math.floor((hx + abs(shift)) / s)) + 1
        for m in range(-cols, cols + 1):
            x = ox + m * s + shift
            if abs(x - ox) <= hx + 1e-9 and abs(y - oy) <= hy + 1e-9:
                out.append((round(x, 9), round(y, 9)))
    return out


def area_points(radius_m: float, half_extent_xy: tuple[float, float],
                origin: tuple[float, float] = (0.0, 0.0)) -> list[tuple[float, float]]:
    """The lattice points whose hexagonal cells reach into the area: every point of the box (+-half_extent) lies
    within R of its nearest lattice point, and that point lies within R of the box, so the points inside the box grown
    by R in each direction cover the whole area (also when R is large against it)."""
    hx, hy = half_extent_xy
    return hexagonal_points(radius_m, (hx + radius_m, hy + radius_m), origin)


def snap(points, roofs: list[sites.Candidate], *, max_distance_m: float, min_spacing_m: float,
         taken: list[tuple[float, float]] = ()) -> list[dict]:
    """Each point to its nearest free eligible roof within `max_distance_m` (R-tree, shapely STRtree), the closest
    point-roof pairs first; a roof serves one point, and no two chosen roofs (nor a chosen roof and a point in
    `taken`) are closer than `min_spacing_m`. One entry per point: {point, roof or None, distance_m, reason}."""
    from shapely.geometry import Point
    from shapely.strtree import STRtree

    tree = STRtree([Point(r.x, r.y) for r in roofs]) if roofs else None
    pairs = []
    for i, (x, y) in enumerate(points):
        if tree is None:
            continue
        for j in tree.query(Point(x, y).buffer(max_distance_m)):
            d = math.hypot(roofs[j].x - x, roofs[j].y - y)
            if d <= max_distance_m:
                pairs.append((d, i, int(j)))
    pairs.sort()
    chosen: dict[int, tuple[int, float]] = {}
    used, placed = set(), [tuple(p) for p in taken]
    reach = {i for _, i, _ in pairs}
    spacing_blocked = set()
    for d, i, j in pairs:
        if i in chosen or j in used:
            continue
        r = roofs[j]
        if any((r.x - px) ** 2 + (r.y - py) ** 2 < min_spacing_m ** 2 for px, py in placed):
            spacing_blocked.add(i)
            continue
        chosen[i] = (j, d)
        used.add(j)
        placed.append((r.x, r.y))
    out = []
    for i, p in enumerate(points):
        if i in chosen:
            j, d = chosen[i]
            out.append({"point": tuple(p), "roof": roofs[j], "distance_m": float(d), "reason": None})
        else:
            reason = ("the nearest free roofs are closer than the spacing" if i in spacing_blocked or i in reach
                      else "no eligible roof within reach")
            out.append({"point": tuple(p), "roof": None, "distance_m": None, "reason": reason})
    return out


@dataclass
class Distribution:
    stations: list                  # ws.Station, new ones only (origin "plan")
    radius: CellRadius | None
    radius_m: float
    spacing_m: float
    max_snap_m: float
    points: list[dict] = field(default_factory=list)


def distribute(ctx, carrier: dict, template, stations, *, model: str, los: bool,
               radius_m: float | None = None) -> Distribution:
    """New stations on the eligible roofs nearest the hexagonal grid of the carrier's cell radius (radius_for, or
    `radius_m` when given), keeping clear of the existing stations' roofs by the site rule's spacing. The existing
    stations are not changed; ids follow theirs."""
    radius = None if radius_m is not None else radius_for(ctx, carrier, model=model, los=los)
    r = float(radius_m if radius_m is not None else radius.radius_m)
    spacing = math.sqrt(3.0) * r
    half = (ctx.exp.area.receiver_size_m[0] / 2.0, ctx.exp.area.receiver_size_m[1] / 2.0)
    points = area_points(r, half)
    existing = [s for s in stations if s.mount == ws.ROOFTOP]
    taken_buildings = {s.building_id for s in existing}
    roofs = [c for c in eligible_roofs(ctx) if c.building_id not in taken_buildings]
    snapped = snap(points, roofs, max_distance_m=spacing / 2.0, min_spacing_m=float(ctx.exp.candidate_rule
                                                                                   ["min_spacing_m"]),
                   taken=[(s.x, s.y) for s in existing])
    new, out = [], []
    for e in snapped:
        x, y = e["point"]
        e = {**e, "inside_area": abs(x) <= half[0] + 1e-9 and abs(y) <= half[1] + 1e-9}
        if e["roof"] is None:
            out.append({**e, "station_id": None})
            continue
        s = ws.place(ctx, e["roof"].x, e["roof"].y, template, list(stations) + new, origin=ws.PLAN)
        new.append(s)
        out.append({**e, "station_id": s.station_id})
    return Distribution(new, radius, r, spacing, spacing / 2.0, out)
