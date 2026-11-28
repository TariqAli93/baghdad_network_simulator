"""Approximate placement preview (docs/assumptions.md section 12): 3GPP TR 38.901 median path loss with a building-
blockage line-of-sight rule, the core's antennas, powers, losses and SINR. Instant feedback while stations are
placed; never a result.

The analytical cases compare against bns.validation.tr38901, bns.validation.analytic, bns.core.units and
bns.propagation.atmosphere directly, never against the module's own intermediate values.
"""

import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import yaml
from shapely.geometry import Point, box

from bns.analysis import approximate as ap
from bns.analysis import classification as cl
from bns.analysis.radio_system import RadioSystem
from bns.app import workspace as ws
from bns.core.units import dbm_to_watt, linear_to_db, noise_power_dbm
from bns.geospatial.grid import outdoor_mask
from bns.geospatial.heights import Building, HeightRecord
from bns.geospatial.study_area import StudyArea
from bns.propagation import atmosphere as atm
from bns.simulation import experiment as ex
from bns.simulation.setup import SimulationConfig, sector_antennas
from bns.validation import analytic
from bns.validation import tr38901 as tr

ROOT = Path(__file__).resolve().parents[2]
SYSTEM = RadioSystem.load(ROOT / "configs" / "radio_system.yaml")
RX_GAIN = SYSTEM.require("rx_antenna_gain_dbi", mode="development")
T_NOISE = SYSTEM.require("noise_temperature_k", mode="development")


def building(bid, polygon, height, tags=None):
    return Building(bid, polygon, dict(tags or {}), HeightRecord(height, "observed", "manual:test", "measured", bid))


def make_ctx(tmp_path, buildings, size_m=200.0, profile="standard", margin_m=50.0):
    scene = tmp_path / "scene"
    (scene / "meshes").mkdir(parents=True, exist_ok=True)
    (scene / "scene.xml").write_text("<scene version='2.1.0'/>", encoding="utf-8")
    area = StudyArea("toy", "development fixture", False, 33.34, 44.42, (size_m, size_m), margin_m)
    config = SimulationConfig.load(ROOT / "configs" / "simulation.yaml")
    prof = config.profile(profile)
    grid = area.receiver_grid(prof.cell_size_m, SYSTEM.require("rx_height_m", mode="development"))
    site_rule = yaml.safe_load((ROOT / "configs" / "site_rule.yaml").read_text(encoding="utf-8"))
    baseline, _ = atm.load_conditions(ROOT / "configs" / "atmosphere.yaml")
    e = ex.Experiment(ROOT, area, "osm", "development", prof, SYSTEM, config, ex.load_scenarios(ROOT), baseline,
                      "test", scene, {}, buildings, grid, outdoor_mask(grid, [b.polygon for b in buildings]),
                      sector_antennas(SYSTEM, mode="development", polarization=config.polarization),
                      SYSTEM.require("antenna_height_above_roof_m", mode="development"), site_rule=site_rule,
                      classification=cl.Classification(cl.BASELINE, cl.INCOMPLETE, cl.PENDING))
    return ws.Context.from_experiment(e)


def iso(sid, x, y, h, power=46.0, **kw):
    return ws.Station(sid, x, y, h, ws.HYPOTHETICAL, power, "iso", 1, 0.0, 0.0, **kw)


def panel(sid, x, y, h, bearing, tilt=0.0, sectors=1, power=46.0):
    return ws.Station(sid, x, y, h, ws.HYPOTHETICAL, power, "tr38901", sectors, bearing, tilt)


def carrier(ctx, cid="lte_1800"):
    return next(c for c in ws.preset_carriers(ctx) if c["id"] == cid)


def radio(ctx, **changes):
    return replace(ws.RadioSettings.baseline(ctx), **changes)


def cell(ctx, x, y):
    g = ctx.exp.grid
    return int(np.flatnonzero(np.isclose(g.y_centers, y))[0]), int(np.flatnonzero(np.isclose(g.x_centers, x))[0])


def expected_dbm(ctx, station, x, y, c, *, los, gain_dbi=0.0):
    """P + G_tx + G_rx - PL(TR 38.901) - gas, from the reference functions (clear sky)."""
    h_ut = ctx.exp.grid.height_m
    d2d = float(np.hypot(x - station.x, y - station.y))
    scenario = "UMa" if station.antenna_height_m >= 25.0 else "UMi"
    f = c["frequency_hz"]
    pl = (tr.pathloss_los if los else tr.pathloss_nlos)(scenario, max(d2d, 10.0), f, station.antenna_height_m, h_ut)
    d3d = np.hypot(d2d, station.antenna_height_m - h_ut)
    gas = atm.GAS_DB_PER_KM[f] * d3d / 1000.0
    return station.tx_power_dbm + gain_dbi + RX_GAIN - float(pl) - gas


# ---------------------------------------------------------------- path loss: the TR 38.901 functions
@pytest.mark.parametrize("height, scenario", [(10.0, "UMi"), (30.0, "UMa")])
def test_path_loss_is_the_tr38901_function_in_an_open_scene(tmp_path, height, scenario):
    ctx = make_ctx(tmp_path, [])
    s = iso("S1", -5.0, -5.0, height)
    c = carrier(ctx)
    p = ap.preview(ctx, [s], c, radio(ctx))
    for x, y in [(15.0, -5.0), (-95.0, 95.0), (95.0, -95.0), (45.0, 35.0)]:
        i, j = cell(ctx, x, y)
        d2d = np.hypot(x - s.x, y - s.y)
        assert p.los[0, i, j]
        assert p.path_loss_db[0, i, j] == pytest.approx(
            float(tr.pathloss_los(scenario, d2d, c["frequency_hz"], height, ctx.exp.grid.height_m)), abs=1e-9)
        assert p.layers["rx_power_dbm"][i, j] == pytest.approx(expected_dbm(ctx, s, x, y, c, los=True), abs=1e-9)
    assert p.assumptions["stations"]["S1"]["scenario"] == scenario


def test_the_carrier_frequency_enters_the_path_loss(tmp_path):
    ctx = make_ctx(tmp_path, [])
    s = iso("S1", -5.0, -5.0, 10.0)
    low, high = (ap.preview(ctx, [s], carrier(ctx, cid), radio(ctx)) for cid in ("lte_1800", "nr_28000"))
    i, j = cell(ctx, 45.0, 35.0)
    d2d = np.hypot(50.0, 40.0)
    assert high.path_loss_db[0, i, j] == pytest.approx(float(tr.pathloss_los("UMi", d2d, 28e9, 10.0, 1.5)))
    assert high.path_loss_db[0, i, j] - low.path_loss_db[0, i, j] == pytest.approx(20 * np.log10(28 / 1.8))


# ---------------------------------------------------------------- line of sight from the footprints
WALL = building("way/wall", box(-40, -20, -30, 30), 6.0)


def test_cells_behind_a_footprint_are_nlos_and_the_others_los(tmp_path):
    ctx = make_ctx(tmp_path, [WALL])
    s = iso("S1", -85.0, 5.0, 10.0)
    c = carrier(ctx)
    p = ap.preview(ctx, [s], c, radio(ctx), los_rule="footprint_2d")
    for x, y, los in [(-75.0, 5.0, True), (-55.0, 5.0, True), (-15.0, -95.0, True),     # segment misses the wall
                      (-15.0, 5.0, False), (45.0, 5.0, False), (95.0, 15.0, False)]:   # segment crosses it
        i, j = cell(ctx, x, y)
        assert ctx.exp.outdoor[i, j]
        assert bool(p.los[0, i, j]) is los, (x, y)
        assert p.layers["rx_power_dbm"][i, j] == pytest.approx(expected_dbm(ctx, s, x, y, c, los=los), abs=1e-9)
    i, j = cell(ctx, 45.0, 5.0)
    d2d = 130.0
    assert p.path_loss_db[0, i, j] == pytest.approx(float(tr.pathloss_nlos("UMi", d2d, 1.8e9, 10.0, 1.5)))
    assert p.path_loss_db[0, i, j] > float(tr.pathloss_los("UMi", d2d, 1.8e9, 10.0, 1.5))


def test_the_height_rule_sees_over_a_low_building_but_not_over_a_tall_one(tmp_path):
    s = iso("S1", -85.0, 5.0, 30.0)
    # cell (-15, 5): the ray crosses the wall 45-55 m from the antenna, 70 m long: 11.7-7.5 m above ground there
    for height, los in [(6.0, True), (20.0, False)]:
        ctx = make_ctx(tmp_path, [replace(WALL, height=replace(WALL.height, height_m=height))])
        p = ap.preview(ctx, [s], carrier(ctx), radio(ctx), los_rule="height_2_5d")
        i, j = cell(ctx, -15.0, 5.0)
        assert bool(p.los[0, i, j]) is los
        assert ap.preview(ctx, [s], carrier(ctx), radio(ctx), los_rule="footprint_2d").los[0, i, j] == False  # noqa: E712


def test_a_rooftop_antenna_is_not_blocked_by_its_own_building(tmp_path):
    roof = building("way/roof", box(-60, -60, -20, -20), 30.0)
    ctx = make_ctx(tmp_path, [roof])
    s = ws.place(ctx, -40, -40, ws.StationTemplate.baseline(ctx), [])
    assert s.mount == ws.ROOFTOP and s.building_id == "way/roof" and s.antenna_height_m == 33.0
    i, j = cell(ctx, 55.0, 85.0)                   # north-east, open ground: no other footprint in between
    flat = ap.preview(ctx, [s], carrier(ctx), radio(ctx), los_rule="footprint_2d")
    assert flat.los[:, i, j].all()                 # the host footprint never blocks its own antennas
    tall = ap.preview(ctx, [s], carrier(ctx), radio(ctx), los_rule="height_2_5d")
    # sector 1 (bearing 0) stands at the north roof edge and looks over it; sector 3 (240) stands at the
    # south-west edge, and its line to the cell crosses its own roof below the roof height
    assert tall.los[0, i, j] and not tall.los[2, i, j]


def test_an_unknown_los_rule_is_refused(tmp_path):
    ctx = make_ctx(tmp_path, [])
    with pytest.raises(ValueError, match="los_rule"):
        ap.preview(ctx, [iso("S1", 0.0, 0.0, 10.0)], carrier(ctx), radio(ctx), los_rule="probabilistic")


def test_the_blockage_map_marks_footprints_heights_and_open_ground():
    b = ap.BlockageMap.from_buildings([WALL, building("way/tower", box(10, 10, 20, 20), 40.0)], resolution_m=1.0)
    label, height = b.at(np.array([-35.0, 15.0, 0.0, 500.0]), np.array([0.0, 15.0, 0.0, 500.0]))
    assert [b.building_ids[k - 1] if k else None for k in label] == ["way/wall", "way/tower", None, None]
    assert height[:2] == pytest.approx([6.0, 40.0]) and np.isneginf(height[2:]).all()


# ---------------------------------------------------------------- power, antenna gain, distance
def test_power_decreases_with_distance_along_a_ray(tmp_path):
    ctx = make_ctx(tmp_path, [])
    for s in (iso("S1", -95.0, 5.0, 10.0), panel("S1", -95.0, 5.0, 10.0, bearing=90.0)):   # panel faces east
        p = ap.preview(ctx, [s], carrier(ctx), radio(ctx))
        i, _ = cell(ctx, -95.0, 5.0)
        row = p.layers["rx_power_dbm"][i, 4:]          # from 40 m east of the station to the edge
        assert np.all(np.diff(row) < 0), s.pattern


def test_the_sector_gain_is_the_tr38901_element_towards_each_cell(tmp_path):
    ctx = make_ctx(tmp_path, [])
    s = panel("S1", -5.0, -5.0, 20.0, bearing=60.0, tilt=8.0)
    c = carrier(ctx)
    p = ap.preview(ctx, [s], c, radio(ctx))
    [antenna] = ws.antennas(s, ctx.exp.config.polarization)
    for x, y in [(45.0, 25.0), (-95.0, -95.0), (5.0, 95.0), (95.0, -45.0)]:
        i, j = cell(ctx, x, y)
        g = analytic.tr38901_element_gain_dbi((x - s.x, y - s.y, ctx.exp.grid.height_m - s.antenna_height_m),
                                              antenna.orientation_rad)
        assert p.gain_dbi[0, i, j] == pytest.approx(g, abs=1e-9)
        assert p.layers["rx_power_dbm"][i, j] == pytest.approx(expected_dbm(ctx, s, x, y, c, los=True, gain_dbi=g))
    assert p.gain_dbi.max() <= 8.0 + 1e-12            # the element's peak gain; nothing added on top
    assert np.all(ap.preview(ctx, [iso("S1", -5.0, -5.0, 20.0)], c, radio(ctx)).gain_dbi == 0.0)


def test_cells_closer_than_10_m_are_evaluated_at_10_m_and_flagged(tmp_path):
    ctx = make_ctx(tmp_path, [])
    s = iso("S1", 5.0, 5.0, 10.0)                       # exactly on a cell centre
    p = ap.preview(ctx, [s], carrier(ctx), radio(ctx))
    i, j = cell(ctx, 5.0, 5.0)
    assert p.clamped[0, i, j] and p.clamped.sum() == 1   # neighbours are 10 m away: inside the range
    assert p.path_loss_db[0, i, j] == pytest.approx(float(tr.pathloss_los("UMi", 10.0, 1.8e9, 10.0, 1.5)))
    assert p.assumptions["stations"]["S1"]["cells_below_min_distance"] == 1
    assert np.isfinite(p.layers["rx_power_dbm"][i, j])


def test_rain_and_gas_are_the_losses_the_core_applies(tmp_path):
    ctx = make_ctx(tmp_path, [])
    s = iso("S1", -5.0, -5.0, 10.0)
    c = carrier(ctx, "nr_28000")
    clear, rain = (ap.preview(ctx, [s], c, radio(ctx, rain_rate_mm_h=r)) for r in (0.0, 50.0))
    gamma = atm.rain_specific_attenuation_db_per_km(28e9, 50.0, ctx.exp.config.polarization)
    extra = atm.attenuation_map_db((s.x, s.y, s.antenna_height_m), ctx.exp.grid, gamma)
    assert clear.layers["rx_power_dbm"] - rain.layers["rx_power_dbm"] == pytest.approx(extra)


# ---------------------------------------------------------------- SINR: the core's formula
def test_a_single_station_sinr_is_its_snr(tmp_path):
    ctx = make_ctx(tmp_path, [WALL])
    c = carrier(ctx)
    r = radio(ctx, noise_figure_db=7.0)
    p = ap.preview(ctx, [iso("S1", -85.0, 5.0, 10.0)], c, r)
    noise = float(noise_power_dbm(c["bandwidth_hz"], 7.0, T_NOISE))
    assert p.noise_dbm == pytest.approx(noise)
    out = ctx.exp.outdoor
    assert p.layers["sinr_db"][out] == pytest.approx(p.layers["rx_power_dbm"][out] - noise)
    assert np.isneginf(p.layers["interference_dbm"][out]).all()


def test_two_co_channel_stations_give_the_analytical_sinr_on_their_bisector(tmp_path):
    ctx = make_ctx(tmp_path, [])
    c = carrier(ctx)
    a, b = iso("S1", -45.0, 5.0, 10.0), iso("S2", 55.0, 5.0, 10.0)         # bisector x = 5
    activity = 0.5
    p = ap.preview(ctx, [a, b], c, radio(ctx, interference_activity=activity))
    noise_w = dbm_to_watt(noise_power_dbm(c["bandwidth_hz"], radio(ctx).noise_figure_db, T_NOISE))
    for y in (-95.0, -35.0, 5.0, 65.0):
        i, j = cell(ctx, 5.0, y)
        signal_w = dbm_to_watt(expected_dbm(ctx, a, 5.0, y, c, los=True))
        assert signal_w == pytest.approx(dbm_to_watt(expected_dbm(ctx, b, 5.0, y, c, los=True)))
        assert p.layers["sinr_db"][i, j] == pytest.approx(
            float(linear_to_db(signal_w / (activity * signal_w + noise_w))), abs=1e-9)
        assert p.layers["interference_dbm"][i, j] == pytest.approx(float(linear_to_db(activity * signal_w)) + 30.0)
    i, j = cell(ctx, -45.0 + 10.0, 5.0)                     # nearer to S1: S1 serves
    assert p.layers["serving_station"][i, j] == 0 and p.station_ids == ["S1", "S2"]
    i, j = cell(ctx, 55.0 + 10.0, 5.0)
    assert p.layers["serving_station"][i, j] == 1


def test_co_located_sectors_interfere_as_in_the_network_model(tmp_path):
    ctx = make_ctx(tmp_path, [])
    s = panel("S1", -5.0, -5.0, 20.0, bearing=0.0, tilt=6.0, sectors=3)
    alone = ap.preview(ctx, [s], carrier(ctx), radio(ctx, interference_activity=0.0))
    loaded = ap.preview(ctx, [s], carrier(ctx), radio(ctx, interference_activity=1.0))
    out = ctx.exp.outdoor
    assert alone.layers["sinr_db"][out] == pytest.approx(alone.layers["rx_power_dbm"][out] - alone.noise_dbm)
    assert np.all(loaded.layers["sinr_db"][out] < alone.layers["sinr_db"][out])
    assert alone.sectors == [("S1", 1), ("S1", 2), ("S1", 3)]


# ---------------------------------------------------------------- who transmits
def test_disabled_stations_and_carriers_do_not_transmit(tmp_path):
    ctx = make_ctx(tmp_path, [])
    c, r = carrier(ctx), radio(ctx)
    a, b = iso("S1", -45.0, 5.0, 10.0), iso("S2", 55.0, 5.0, 10.0)
    only_a = ap.preview(ctx, [a], c, r)
    off = replace(b, enabled=False)
    no_carrier = replace(b, carriers=(ws.StationCarrier.of(b, c["id"], enabled=False),))
    for other in (off, no_carrier):
        p = ap.preview(ctx, [a, other], c, r)
        assert p.layers["rx_power_dbm"] == pytest.approx(only_a.layers["rx_power_dbm"], nan_ok=True)
        assert p.layers["sinr_db"] == pytest.approx(only_a.layers["sinr_db"], nan_ok=True)
    with pytest.raises(ws.NoTransmitter):
        ap.preview(ctx, [replace(a, enabled=False), off], c, r)


def test_a_station_not_on_the_carrier_contributes_nothing(tmp_path):
    ctx = make_ctx(tmp_path, [])
    c, r = carrier(ctx, "lte_1800"), radio(ctx)
    a = iso("S1", -45.0, 5.0, 10.0)
    a = replace(a, carriers=(ws.StationCarrier.of(a, "lte_1800"),))        # a 4G-only station
    b = iso("S2", 55.0, 5.0, 10.0)
    b5g = replace(b, carriers=(ws.StationCarrier.of(b, "nr_3500"),))       # a 5G-only station
    presets = ws.preset_carriers(ctx)
    p = ap.preview(ctx, [a, b5g], c, r, carriers=presets)
    alone = ap.preview(ctx, [a], c, r)
    assert p.layers["rx_power_dbm"] == pytest.approx(alone.layers["rx_power_dbm"], nan_ok=True)
    assert p.layers["sinr_db"] == pytest.approx(alone.layers["sinr_db"], nan_ok=True)
    assert p.station_ids == ["S1", "S2"] and set(np.unique(p.layers["serving_station"])) <= {-1, 0}
    assert p.assumptions["other_carriers"] == []
    on_5g = ap.preview(ctx, [a, b5g], carrier(ctx, "nr_3500"), r, carriers=presets)
    assert set(np.unique(on_5g.layers["serving_station"])) <= {-1, 1}        # numbered over the enabled stations


def test_an_overlapping_carrier_interferes_with_its_overlap_share(tmp_path):
    ctx = make_ctx(tmp_path, [])
    lte = carrier(ctx, "lte_1800")
    shifted = {**lte, "id": "lte_1800.shifted", "frequency_hz": lte["frequency_hz"] + lte["bandwidth_hz"] / 4,
               "custom": True, "gas": "p676", "gas_db_per_km": 0.0068, "preset_frequency_hz": lte["frequency_hz"],
               "preset_bandwidth_hz": lte["bandwidth_hz"]}
    a = iso("S1", -45.0, 5.0, 10.0, carriers=None)
    a = replace(a, carriers=(ws.StationCarrier.of(a, lte["id"]),))
    b = iso("S2", 55.0, 5.0, 10.0)
    b = replace(b, carriers=(ws.StationCarrier.of(b, shifted["id"]),))
    activity = 1.0
    p = ap.preview(ctx, [a, b], lte, radio(ctx, interference_activity=activity), carriers=[lte, shifted])
    other = ap.preview(ctx, [b], shifted, radio(ctx))
    share = 0.75                                              # a quarter of the bandwidth apart
    out = ctx.exp.outdoor
    expected_w = activity * share * dbm_to_watt(other.layers["rx_power_dbm"][out])
    assert dbm_to_watt(p.layers["interference_dbm"][out]) == pytest.approx(expected_w)
    assert set(np.unique(p.layers["serving_station"])) <= {-1, 0}               # never serves
    assert p.assumptions["other_carriers"][0]["carrier"] == shifted["id"]


# ---------------------------------------------------------------- what the preview is and is not
def test_indoor_cells_are_not_estimated(tmp_path):
    ctx = make_ctx(tmp_path, [WALL])
    p = ap.preview(ctx, [iso("S1", -85.0, 5.0, 10.0)], carrier(ctx), radio(ctx))
    indoor = ~ctx.exp.outdoor
    assert indoor.any()
    for name in ("rx_power_dbm", "sinr_db", "interference_dbm"):
        assert np.isnan(p.layers[name][indoor]).all() and not np.isnan(p.layers[name][~indoor]).any()
    assert (p.layers["serving_station"][indoor] == -1).all() and (p.layers["serving_sector"][indoor] == -1).all()
    assert not p.los[:, indoor].any()


def test_the_assumptions_say_what_is_left_out_and_that_it_is_not_a_result(tmp_path):
    ctx = make_ctx(tmp_path, [WALL])
    s = iso("S1", -85.0, 5.0, 30.0)
    p = ap.preview(ctx, [s], carrier(ctx), radio(ctx))
    a = p.assumptions
    assert p.approximate is True and a["approximate"] is True and a["ray_traced"] is False
    assert a["status"] == "provisional" and "docs/assumptions.md" in a["documented_in"]
    assert "TR 38.901" in a["path_loss"]["model"] and a["los_rule"]["name"] == ap.DEFAULT_LOS_RULE
    text = " ".join(a["omitted"]).lower()
    for word in ("reflection", "diffraction", "shadow fading"):
        assert word in text
    assert "never" in a["use"].lower() and "result" in a["use"].lower()
    station = a["stations"]["S1"]
    assert station["scenario"] == "UMa" and station["applicability"]       # 30 m: not the nominal 25 m
    assert a["receiver_height_m"] == ctx.exp.grid.height_m


def test_frequencies_outside_tr38901_are_refused(tmp_path):
    ctx = make_ctx(tmp_path, [])
    c = {**carrier(ctx), "frequency_hz": 0.4e9}
    with pytest.raises(ValueError, match="0.5-100 GHz"):
        ap.preview(ctx, [iso("S1", 0.0, 0.0, 10.0)], c, radio(ctx))


# ---------------------------------------------------------------- speed (measured on this PC)
def synthetic_city(rng, extent_m=1300.0, pitch_m=26.0, open_share=0.45):
    """City blocks on a jittered lattice; some lots left open, heights 3-30 m (a test scene, not Baghdad)."""
    out = []
    n = int(extent_m / pitch_m)
    for i in range(n):
        for j in range(n):
            if rng.random() < open_share:
                continue
            x0 = -extent_m / 2 + i * pitch_m + rng.uniform(0, 3)
            y0 = -extent_m / 2 + j * pitch_m + rng.uniform(0, 3)
            w, h = rng.uniform(10, 20), rng.uniform(10, 20)
            out.append(building(f"way/{i}_{j}", box(x0, y0, x0 + w, y0 + h), float(rng.uniform(3, 30))))
    return out


@pytest.mark.perf
@pytest.mark.parametrize("profile, shape, budget_s", [("preview", (40, 40), 0.3), ("standard", (100, 100), 1.0)])
def test_four_three_sector_stations_are_previewed_within_the_budget(tmp_path, profile, shape, budget_s):
    rng = np.random.default_rng(42)
    buildings = synthetic_city(rng)
    ctx = make_ctx(tmp_path, buildings, size_m=1000.0, profile=profile, margin_m=150.0)
    assert ctx.exp.grid.shape == shape
    template = ws.StationTemplate.baseline(ctx)
    stations = []
    for x, y in [(-250, -250), (250, -250), (-250, 250), (250, 250)]:
        stations.append(ws.place(ctx, *ws_point_on_a_roof(ctx, x, y), template, stations))
    assert all(s.mount == ws.ROOFTOP and s.sectors == 3 for s in stations)
    blockage = ap.BlockageMap.from_buildings(ctx.exp.buildings)
    c, r = carrier(ctx), radio(ctx)
    times = []
    for _ in range(3):
        t0 = time.perf_counter()
        p = ap.preview(ctx, stations, c, r, blockage=blockage)
        times.append(time.perf_counter() - t0)
    assert p.layers["sinr_db"].shape == shape and len(p.sectors) == 12
    assert min(times) < budget_s, times


def ws_point_on_a_roof(ctx, x, y):
    """The centre of the building nearest to (x, y)."""
    b = min(ctx.exp.buildings, key=lambda b: b.polygon.centroid.distance(Point(x, y)))
    return b.polygon.centroid.x, b.polygon.centroid.y
