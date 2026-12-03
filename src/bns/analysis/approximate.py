"""Approximate placement preview: received power and SINR in a fraction of a second while stations are placed.

NEVER A RESULT (docs/assumptions.md section 12, provisional). Nothing here traces rays. The preview is not stored,
compared with runs or reported; results come only from ray-traced path gain (bns.app.workspace.evaluate).

For every sector a station transmits on the carrier (exactly the propagation jobs bns.app.workspace.jobs would trace:
antenna position, pattern, bearing, downtilt, frequency, receiver grid) the path gain the ray tracer would supply is
replaced by

    G_tx(direction) - PL(d2D, LOS or NLOS)                               [dB]

  PL     3GPP TR 38.901 Table 7.4.1-1 median path loss (bns.validation.tr38901), shadow fading not included. UMa for
         an antenna at least UMA_MIN_ANTENNA_HEIGHT_M above ground, UMi street canyon below; evaluated with the
         actual antenna and receiver heights (the TR states hBS = 25 m / 10 m: other heights are flagged, not
         changed). A cell closer than 10 m (the TR's lower d2D bound) is evaluated at 10 m and flagged.
  LOS    deterministic from the building footprints, in place of the TR's LOS probability (LOS_RULES):
           height_2_5d   (default) LOS if the straight line antenna -> cell stays above every roof it passes over
                         (flat-roof prisms with the recorded heights, the station's own roof included)
           footprint_2d  LOS if the 2D segment antenna -> cell centre crosses no footprint; the station's own
                         building does not block (the antenna stands on it)
         Both are evaluated on a raster of the footprints (RASTER_M), sampled every STEP_M along the segment:
         a vectorised march over all cells at once. (A Shapely STRtree segment query was measured first: 0.2 s per
         antenna position at 40 x 40 cells and 1.0 s at 100 x 100, because long diagonal segments have large
         bounding boxes; docs/web-studio/phase3-preview.md.)
  G_tx   the TR 38.901 Table 7.3-1 element the ray tracer applies for the "tr38901" pattern
         (bns.validation.analytic.tr38901_element_gains_dbi), 0 dBi for "iso". TR path loss is between isotropic
         antennas, so the pattern gain is added once here, where a trace carries it inside its path gain.

Everything after that is the core's own evaluation, called, not re-implemented: transmit power per sector
(bns.app.workspace.radio_inputs), gas and rain (bns.app.workspace.loss_db -> bns.propagation.atmosphere), the
strongest sector serving and every other sector of the carrier interfering at the interference activity, thermal
noise k T B plus the noise figure (bns.simulation.network.network -> bns.analysis.link_budget). Other carriers
overlapping in frequency interfere with their spectral-overlap share, as in bns.app.workspace.other_carriers.
"""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np
import shapely

from bns.analysis import link_budget as lb
from bns.app import workspace as ws
from bns.core.units import dbm_to_watt
from bns.simulation.network import network
from bns.validation import analytic
from bns.validation import tr38901 as tr

LOS_RULES = ("height_2_5d", "footprint_2d")
# Measured against the ray-traced demonstration run (docs/web-studio/phase3-preview.md): with a rooftop antenna far
# above its surroundings the 2D rule calls 74 % of the outdoor cells NLOS (traced received power underestimated by a
# median 25.7 dB); the height rule agrees within 6 dB in 70 % of the cells. Provisional (docs/assumptions.md 12.3).
DEFAULT_LOS_RULE = "height_2_5d"
UMA_MIN_ANTENNA_HEIGHT_M = tr.BS_HEIGHT_M["UMa"]   # 25 m: UMa at or above, UMi street canyon below
MIN_DISTANCE_M = 10.0                               # TR 38.901 lower bound of d2D
RASTER_M = 1.0                                      # footprint raster of the blockage test
STEP_M = 1.0                                        # sample spacing along a segment
_CHUNK_SAMPLES = 1_000_000                          # samples per vectorised block (~20 MB of temporaries)
WORKERS = min(4, os.cpu_count() or 1)               # threads marching distinct antennas (measured: 4 ~ 2.2x)

ASSUMPTION_TEXT = "docs/assumptions.md section 12"
USE = ("Instant feedback while placing stations. Never stored as a result, never compared with a run and never "
       "reported; results come only from ray tracing.")
OMITTED = (
    "specular reflections (the ray tracer follows up to two per path)",
    "diffraction at building edges and over roofs (the ray tracer's first-order diffraction); NLOS cells take the "
    "TR 38.901 statistical NLOS median instead",
    "shadow fading (TR 38.901 sigma: UMa 4 / 6 dB, UMi 4 / 7.82 dB for LOS / NLOS); the median is shown",
    "the TR 38.901 LOS probability: line of sight is decided from the footprints",
    "building materials and the scene's 3D meshes (only footprints and recorded roof heights are used)",
    "cells inside the outdoor mask's excluded area (inside or touching a footprint): not estimated",
)
LOS_DESCRIPTION = {
    "footprint_2d": "LOS if the 2D segment from the sector antenna to the cell centre crosses no building footprint "
                    "(the station's own building excluded); any footprint blocks whatever its height",
    "height_2_5d": "LOS if the straight line from the sector antenna to the cell (receiver height) stays above every "
                   "roof it passes over, with the recorded heights (flat-roof prisms; the station's own roof "
                   "included)",
}


# ---------------------------------------------------------------- building blockage
@dataclass(frozen=True)
class BlockageMap:
    """Building footprints on a square raster: the building covering each square (0 = open ground) and its roof
    height. A square belongs to a building when its centre lies inside the footprint; where footprints overlap the
    taller one is kept. Outside the raster is open ground."""

    x0: float                     # west edge, scene metres
    y0: float                     # south edge
    resolution_m: float
    label: np.ndarray             # int32 [ny, nx]: 0 open ground, k = building_ids[k - 1]
    height: np.ndarray            # float32 [ny, nx]: roof height above ground, -inf on open ground
    building_ids: tuple[str, ...]
    _index: dict = field(default_factory=dict, repr=False, compare=False)
    _blocking: dict = field(default_factory=dict, repr=False, compare=False)     # host label -> uint8 table

    @classmethod
    def from_buildings(cls, buildings, resolution_m: float = RASTER_M, extent=None) -> BlockageMap:
        """`extent` (minx, miny, maxx, maxy): ground the raster must cover besides the footprints (the scene), so
        that segments between points inside it need no bounds checks."""
        if resolution_m <= 0:
            raise ValueError("resolution_m must be positive.")
        buildings = list(buildings)
        ids = tuple(b.building_id for b in buildings)
        if not buildings:
            return cls(0.0, 0.0, resolution_m, np.zeros((1, 1), np.int32), np.full((1, 1), -np.inf, np.float32),
                       ids, {})
        polys = [b.polygon for b in buildings]
        minx, miny, maxx, maxy = shapely.total_bounds(polys)
        if extent is not None:
            minx, miny = min(minx, extent[0]), min(miny, extent[1])
            maxx, maxy = max(maxx, extent[2]), max(maxy, extent[3])
        x0, y0 = np.floor(minx / resolution_m) * resolution_m, np.floor(miny / resolution_m) * resolution_m
        nx = int(np.ceil((maxx - x0) / resolution_m)) + 1
        ny = int(np.ceil((maxy - y0) / resolution_m)) + 1
        label = np.zeros((ny, nx), np.int32)
        height = np.full((ny, nx), -np.inf, np.float32)
        for k, (b, poly) in enumerate(zip(buildings, polys, strict=True), start=1):
            bx0, by0, bx1, by1 = poly.bounds
            c0, c1 = max(int(np.floor((bx0 - x0) / resolution_m)), 0), min(int(np.ceil((bx1 - x0) / resolution_m)), nx)
            r0, r1 = max(int(np.floor((by0 - y0) / resolution_m)), 0), min(int(np.ceil((by1 - y0) / resolution_m)), ny)
            if c1 <= c0 or r1 <= r0:
                continue
            xs = x0 + (np.arange(c0, c1) + 0.5) * resolution_m
            ys = y0 + (np.arange(r0, r1) + 0.5) * resolution_m
            gx, gy = np.meshgrid(xs, ys)
            inside = shapely.contains_xy(poly, gx, gy)
            h = float(b.height.height_m)
            sub_h, sub_l = height[r0:r1, c0:c1], label[r0:r1, c0:c1]
            take = inside & (h >= sub_h)
            sub_h[take], sub_l[take] = h, k
        return cls(float(x0), float(y0), float(resolution_m), label, height, ids,
                   {bid: k for k, bid in enumerate(ids, start=1)})

    def label_of(self, building_id: str | None) -> int:
        """The raster label of a building (0 when it is not in the map or None)."""
        return self._index.get(building_id, 0) if building_id is not None else 0

    def _flat_index(self, x, y) -> tuple[np.ndarray, np.ndarray]:
        ny, nx = self.label.shape
        col = np.floor((x - self.x0) / self.resolution_m).astype(np.int64)
        row = np.floor((y - self.y0) / self.resolution_m).astype(np.int64)
        inside = (col >= 0) & (col < nx) & (row >= 0) & (row < ny)
        return np.where(inside, row * nx + col, 0), inside

    def at(self, x, y) -> tuple[np.ndarray, np.ndarray]:
        """(label, roof height) at points; open ground (0, -inf) outside the raster."""
        idx, inside = self._flat_index(np.asarray(x, dtype=float), np.asarray(y, dtype=float))
        return (np.where(inside, self.label.ravel()[idx], 0),
                np.where(inside, self.height.ravel()[idx], -np.inf))

    def blocking(self, host: int = 0) -> np.ndarray:
        """Flat uint8 table, 1 where a footprint other than `host` covers the square (footprint_2d)."""
        if host not in self._blocking:
            self._blocking[host] = ((self.label != 0) & (self.label != host)).astype(np.uint8).ravel()
        return self._blocking[host]

    def line_of_sight(self, tx_xyz, rx_x, rx_y, rx_z: float, *, rule: str, host: int = 0,
                      step_m: float = STEP_M) -> np.ndarray:
        """True for every receiver point the segment from the antenna reaches unblocked under `rule` (LOS_RULES).
        `host`: label of the station's own building, which never blocks under footprint_2d.

        Each segment is sampled at n piece midpoints with spacing at most `step_m`; segments are sorted by length
        and processed in blocks that share n (the longest of the block), so a block is a plain [segments, n]
        broadcast: no per-sample bookkeeping."""
        if rule not in LOS_RULES:
            raise ValueError(f"los_rule must be one of {LOS_RULES}, not {rule!r}.")
        rx_x, rx_y = np.asarray(rx_x, dtype=float).ravel(), np.asarray(rx_y, dtype=float).ravel()
        out = np.ones(rx_x.size, dtype=bool)
        if rx_x.size == 0 or not self.building_ids:
            return out
        px, py, pz = (float(v) for v in tx_xyz)
        ny, nx = self.label.shape
        res = self.resolution_m
        # raster units: column / row from the south-west corner
        pc, pr = (px - self.x0) / res, (py - self.y0) / res
        qc, qr = (rx_x - self.x0) / res, (rx_y - self.y0) / res
        # the raster is convex: when both ends of every segment lie inside, so does every sample
        checked = not (0 <= pc < nx and 0 <= pr < ny and qc.min() >= 0 and qc.max() < nx
                       and qr.min() >= 0 and qr.max() < ny)
        count = np.maximum(np.ceil(np.hypot(rx_x - px, rx_y - py) / step_m).astype(np.int64), 1)
        order = np.argsort(count, kind="stable")
        ordered = count[order]
        table = self.blocking(host) if rule == "footprint_2d" else self.height.ravel()
        dc = (qc - pc).astype(np.float32)
        dr = (qr - pr).astype(np.float32)
        a, m = 0, rx_x.size
        while a < m:
            fits = np.searchsorted(np.arange(1, m - a + 1) * ordered[a:], _CHUNK_SAMPLES, side="right")
            b = a + max(int(fits), 1)
            rows = order[a:b]
            n = int(ordered[b - 1])
            u = (np.arange(n, dtype=np.float32) + np.float32(0.5)) / np.float32(n)    # 0 antenna, 1 receiver
            cf = np.float32(pc) + dc[rows, None] * u
            rf = np.float32(pr) + dr[rows, None] * u
            if checked:
                cf, rf = np.floor(cf), np.floor(rf)
                ok = (cf >= 0) & (cf < nx) & (rf >= 0) & (rf < ny)
                idx = np.where(ok, rf.astype(np.int64) * nx + cf.astype(np.int64), 0)
            else:
                idx = rf.astype(np.int32) * np.int32(nx) + cf.astype(np.int32)     # truncation = floor (>= 0)
            v = table[idx]
            hit = v.astype(bool) if rule == "footprint_2d" else v > np.float32(pz) + np.float32(rx_z - pz) * u
            if checked:
                hit &= ok
            out[rows] = ~hit.any(axis=1)
            a = b
        return out


def blockage_for(ctx: ws.Context, resolution_m: float = RASTER_M) -> BlockageMap:
    """The footprint raster of an experiment, covering its whole scene (build once per experiment and reuse)."""
    hx, hy = ctx.exp.area.half_extent_m
    return BlockageMap.from_buildings(ctx.exp.buildings, resolution_m, extent=(-hx, -hy, hx, hy))


# ---------------------------------------------------------------- path loss and antenna gain
def scenario_for(antenna_height_m: float) -> str:
    """TR 38.901 scenario of an antenna: UMa at or above 25 m (the UMa height), UMi street canyon below."""
    return "UMa" if antenna_height_m >= UMA_MIN_ANTENNA_HEIGHT_M else "UMi"


def path_loss_db(scenario: str, d2d, frequency_hz: float, h_bs: float, h_ut: float,
                 los) -> tuple[np.ndarray, np.ndarray]:
    """TR 38.901 median path loss, LOS or NLOS per cell, and where d2D < 10 m was evaluated at 10 m."""
    d2d = np.asarray(d2d, dtype=float)
    clamped = d2d < MIN_DISTANCE_M
    d = np.maximum(d2d, MIN_DISTANCE_M)
    pl = np.where(los, tr.pathloss_los(scenario, d, frequency_hz, h_bs, h_ut),
                  tr.pathloss_nlos(scenario, d, frequency_hz, h_bs, h_ut))
    return pl, clamped


def antenna_gain_dbi(antenna, dx, dy, dz) -> np.ndarray:
    """Gain of a traced antenna (bns.simulation.jobs.Antenna) towards (dx, dy, dz), scene frame (x east, y north,
    z up): the TR 38.901 element for "tr38901", 0 dBi for "iso"; other patterns are refused."""
    if antenna.pattern == "iso":
        return np.zeros(np.broadcast_shapes(np.shape(dx), np.shape(dy), np.shape(dz)))
    if antenna.pattern == "tr38901":
        d = np.stack(np.broadcast_arrays(np.asarray(dx, float), np.asarray(dy, float), np.asarray(dz, float)), axis=-1)
        return analytic.tr38901_element_gains_dbi(d, antenna.orientation_rad)
    raise ValueError(f"No approximate gain for the '{antenna.pattern}' pattern (iso and tr38901 only).")


def check_frequency(carrier: dict) -> None:
    """Refuse a carrier outside the TR 38.901 frequency range (never adjust or extrapolate)."""
    f = float(carrier["frequency_hz"])
    _, reasons = tr.applicable("UMi", np.array([MIN_DISTANCE_M]), f, tr.BS_HEIGHT_M["UMi"], 1.5)
    if reasons:
        raise ValueError(f"No approximate preview for carrier {carrier.get('id')}: {reasons[0]} (3GPP TR 38.901).")


# ---------------------------------------------------------------- the preview
@dataclass
class Preview:
    carrier_id: str
    layers: dict                  # [y, x]: rx_power_dbm, sinr_db, interference_dbm (NaN outside the outdoor mask);
    #                               serving_station, serving_sector (-1 where not served or not estimated)
    path_loss_db: np.ndarray      # [sector, y, x] TR 38.901 median path loss used
    gain_dbi: np.ndarray          # [sector, y, x] transmit antenna gain towards each cell
    los: np.ndarray               # [sector, y, x] line of sight (outdoor cells only; False elsewhere)
    clamped: np.ndarray           # [sector, y, x] d2D below 10 m, evaluated at 10 m
    station_ids: list[str]        # serving_station index -> station id (the enabled stations, as evaluate())
    sectors: list[tuple[str, int]]    # serving_sector index -> (station id, sector number from 1)
    noise_dbm: float
    assumptions: dict
    seconds: float = 0.0
    approximate: bool = True


@dataclass
class _Carrier:
    jobs: list
    view: dict                    # index among the enabled stations -> station as configured on the carrier
    stack: np.ndarray             # [sector, y, x] linear G_tx - PL (the place of the traced path gain)
    sector_site: np.ndarray
    loss: np.ndarray
    inputs: object                # bns.simulation.radio.RadioInputs
    site_station: list[int]
    path_loss_db: np.ndarray
    gain_dbi: np.ndarray
    los: np.ndarray
    clamped: np.ndarray
    notes: dict


_POOL: ThreadPoolExecutor | None = None
_POOL_LOCK = threading.Lock()


def _sight_lines(blockage: BlockageMap, keys: list[tuple], rx_x, rx_y, rx_z: float, rule: str) -> dict:
    """Line of sight from every distinct antenna (x, y, z, host) to the receiver points. NumPy releases the GIL in
    the march, so distinct antennas run on a few threads (measured: docs/web-studio/phase3-preview.md)."""
    global _POOL
    if rule == "footprint_2d":
        for *_, host in keys:
            blockage.blocking(host)           # build shared tables before the threads read them

    def one(key):
        return blockage.line_of_sight(key[:3], rx_x, rx_y, rx_z, rule=rule, host=key[3])

    if len(keys) < 2 or WORKERS < 2:
        return {k: one(k) for k in keys}
    with _POOL_LOCK:
        if _POOL is None:
            _POOL = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="bns-preview")
    return dict(zip(keys, _POOL.map(one, keys), strict=True))


def _carrier(ctx: ws.Context, stations: list[ws.Station], carrier: dict, radio: ws.RadioSettings, los_rule: str,
             blockage: BlockageMap) -> _Carrier:
    """The approximate counterpart of bns.app.workspace._network_inputs for one carrier."""
    exp, cid = ctx.exp, carrier["id"]
    check_frequency(carrier)
    tx = ws.transmitting(stations, cid)
    if not tx:
        raise ws.NoTransmitter(f"No station transmits on {cid}.")
    js = ws.jobs(ctx, stations, [carrier])[cid]
    view = dict(tx)
    grid, outdoor = exp.grid, np.asarray(exp.outdoor, dtype=bool)
    gx, gy = np.meshgrid(grid.x_centers, grid.y_centers)
    h_ut, f = float(grid.height_m), float(carrier["frequency_hz"])
    shape = (len(js), *grid.shape)
    pl, gain = np.empty(shape), np.empty(shape)
    los, clamped = np.zeros(shape, dtype=bool), np.zeros(shape, dtype=bool)
    keys = []
    for sj in js:
        s = view[sj.station]
        host = blockage.label_of(s.building_id) if los_rule == "footprint_2d" and s.mount == ws.ROOFTOP else 0
        keys.append((*(float(v) for v in sj.job.tx_position_m), host))
    sight = _sight_lines(blockage, list(dict.fromkeys(keys)), gx[outdoor], gy[outdoor], h_ut, los_rule)
    notes: dict[str, dict] = {}
    for k, sj in enumerate(js):
        s = view[sj.station]
        x, y, z, _ = keys[k]
        los[k][outdoor] = sight[keys[k]]
        scenario = scenario_for(z)
        d2d = np.hypot(gx - x, gy - y)
        pl[k], clamped[k] = path_loss_db(scenario, d2d, f, z, h_ut, los[k])
        gain[k] = antenna_gain_dbi(sj.job.antenna, gx - x, gy - y, h_ut - z)
        note = notes.setdefault(s.station_id, {"scenario": scenario, "antenna_height_m": z, "mount": s.mount,
                                               "pattern": s.pattern, "sectors": 0, "cells_below_min_distance": 0,
                                               "applicability": tr.applicable(scenario, d2d[outdoor], f, z, h_ut)[1]})
        note["sectors"] += 1
        note.setdefault("_sectors", []).append(k)
    for note in notes.values():     # outdoor cells below 10 m from any sector antenna of the station
        note["cells_below_min_distance"] = int((clamped[note.pop("_sectors")].any(axis=0) & outdoor).sum())
    stack = 10.0 ** ((gain - pl) / 10.0)
    site_of = {i: n for n, (i, _) in enumerate(tx)}
    losses = {i: ws.loss_db(ctx, carrier, v, radio) for i, v in tx}
    return _Carrier(js, view, stack, np.array([site_of[sj.station] for sj in js]),
                    np.stack([losses[sj.station] for sj in js]),
                    ws.radio_inputs(ctx, [v for _, v in tx], carrier, radio), [i for i, _ in tx],
                    pl, gain, los, clamped, notes)


def _other_carriers(ctx, stations, carrier, carriers, radio, los_rule,
                    blockage) -> tuple[list[dict], np.ndarray | None]:
    """Interference [y, x] in watts from transmitting carriers overlapping this one, with their overlap share (the
    approximate counterpart of bns.app.workspace.other_carriers)."""
    found, total = [], None
    for c in carriers or []:
        if c["id"] == carrier["id"] or (share := ws.overlap(carrier, c)) <= 0:
            continue
        tx = ws.transmitting(stations, c["id"])
        if not tx:
            continue
        o = _carrier(ctx, stations, c, radio, los_rule, blockage)
        dbm = lb.received_power_dbm(o.inputs.tx_power_dbm, o.stack, rx_gain_dbi=o.inputs.rx_gain_dbi,
                                    extra_loss_db=o.loss)
        finite = np.isfinite(dbm)
        w = share * np.where(finite, dbm_to_watt(np.where(finite, dbm, 0.0)), 0.0).sum(axis=0)
        total = w if total is None else total + w
        found.append({"carrier": c["id"], "overlap": share, "stations": [v.station_id for _, v in tx]})
    return found, total


def preview(ctx: ws.Context, stations: list[ws.Station], carrier: dict, radio: ws.RadioSettings, *,
            carriers: list[dict] | None = None, los_rule: str = DEFAULT_LOS_RULE,
            blockage: BlockageMap | None = None) -> Preview:
    """Approximate received power and SINR on one carrier for the stations that transmit on it (module docstring).

    `carriers`: the experiment's carriers (those overlapping this one interfere, as in the core); `blockage`: the
    experiment's footprint raster (BlockageMap.from_buildings(ctx.exp.buildings)), built here when not given.
    Raises bns.app.workspace.NoTransmitter when no enabled station transmits on the carrier, ValueError for a
    carrier outside TR 38.901 or an unknown LOS rule."""
    t0 = time.perf_counter()
    if los_rule not in LOS_RULES:
        raise ValueError(f"los_rule must be one of {LOS_RULES}, not {los_rule!r}.")
    check_frequency(carrier)
    exp = ctx.exp
    enabled = [s for s in stations if s.enabled]
    if not enabled:
        raise ws.NoTransmitter("No enabled station.")
    blockage = blockage if blockage is not None else blockage_for(ctx)
    own = _carrier(ctx, stations, carrier, radio, los_rule, blockage)
    found, external = _other_carriers(ctx, stations, carrier, carriers, radio, los_rule, blockage)
    outdoor = np.asarray(exp.outdoor, dtype=bool)
    net = network(own.stack, own.sector_site, outdoor, own.inputs, own.loss, external)
    station_of = np.asarray(own.site_station)
    serving = np.where(net.serving_site >= 0, station_of[np.maximum(net.serving_site, 0)], -1)
    layers = {"rx_power_dbm": np.where(outdoor, net.radio.rx_power_dbm, np.nan),
              "sinr_db": np.where(outdoor, net.radio.sinr_db, np.nan),
              "interference_dbm": np.where(outdoor, net.interference_dbm, np.nan),
              "serving_station": np.where(outdoor, serving, -1),
              "serving_sector": np.where(outdoor, net.serving_sector, -1)}
    inputs = own.inputs
    assumptions = {
        "approximate": True,
        "ray_traced": False,
        "status": "provisional",
        "documented_in": ASSUMPTION_TEXT,
        "use": USE,
        "carrier": {"id": carrier["id"], "frequency_hz": float(carrier["frequency_hz"]),
                    "bandwidth_hz": float(inputs.bandwidth_hz)},
        "path_loss": {"model": "3GPP TR 38.901 V19.5.0 Table 7.4.1-1 median path loss, UMa / UMi street canyon "
                               "(bns.validation.tr38901)",
                      "scenario_rule": f"UMa for an antenna at least {UMA_MIN_ANTENNA_HEIGHT_M:g} m above ground, "
                                       "UMi street canyon below; evaluated with the actual antenna height",
                      "min_distance_m": MIN_DISTANCE_M,
                      "below_min_distance": f"evaluated at {MIN_DISTANCE_M:g} m (counted per station)",
                      "shadow_fading": "not included (median path loss)"},
        "los_rule": {"name": los_rule, "description": LOS_DESCRIPTION[los_rule],
                     "raster_m": blockage.resolution_m, "step_m": STEP_M},
        "antenna": "TR 38.901 Table 7.3-1 element (8 dBi, 65 degrees) of the 'tr38901' pattern towards each cell, "
                   "bns.validation.analytic, added once (TR path loss is between isotropic antennas; a trace "
                   "carries the pattern in its path gain); 'iso': 0 dBi",
        "transmit_power": "per sector as bns.app.workspace.radio_inputs (the station's power on the carrier)",
        "receiver_height_m": float(exp.grid.height_m),
        "receiver_gain_dbi": float(inputs.rx_gain_dbi),
        "noise": {"noise_dbm": float(net.radio.noise_dbm), "bandwidth_hz": float(inputs.bandwidth_hz),
                  "noise_figure_db": float(inputs.noise_figure_db),
                  "noise_temperature_k": float(inputs.noise_temperature_k)},
        "interference": {"activity": float(inputs.interference_activity),
                         "rule": "strongest sector serves; every other sector on the carrier interferes, co-located "
                                 "sectors included (reuse 1), bns.simulation.network"},
        "atmosphere": {"rain_rate_mm_h": float(radio.rain_rate_mm_h),
                       "rule": "gas (and rain when set) as bns.app.workspace.loss_db: specific attenuation times the "
                               "straight-line distance from the station point"},
        "other_carriers": found,
        "omitted": list(OMITTED),
        "stations": own.notes,
        "grid": {"shape": list(exp.grid.shape), "cell_size_m": float(exp.grid.cell_size_m),
                 "outdoor_cells": int(outdoor.sum())},
    }
    return Preview(carrier["id"], layers, own.path_loss_db, own.gain_dbi, own.los, own.clamped,
                   [s.station_id for s in enabled],
                   [(own.view[sj.station].station_id, sj.sector + 1) for sj in own.jobs],
                   float(net.radio.noise_dbm), assumptions, time.perf_counter() - t0)
