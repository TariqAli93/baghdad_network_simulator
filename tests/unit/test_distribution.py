"""Station distribution (bns.app.distribution, specification v2.1 §5.1 steps 2-3): eligible roofs by the site rule,
Poisson-disk thinning over a grid hash, the cell radius R from the TR 38.901 path loss and the configured radio
values, a hexagonal grid at sqrt(3) R and snapping to the nearest eligible roof (R-tree). Nothing is traced."""

import math
from pathlib import Path

import numpy as np
import pytest
import yaml
from shapely.geometry import box

from bns.analysis import classification as cl
from bns.analysis.radio_system import RadioSystem
from bns.app import distribution as dist
from bns.app import workspace as ws
from bns.core.units import noise_power_dbm
from bns.geospatial import sites
from bns.geospatial.grid import outdoor_mask
from bns.geospatial.heights import Building, HeightRecord
from bns.geospatial.study_area import StudyArea
from bns.propagation import atmosphere as atm
from bns.simulation import experiment as ex
from bns.simulation.setup import SimulationConfig, sector_antennas
from bns.validation import tr38901

ROOT = Path(__file__).resolve().parents[2]


def building(bid, x, y, height, size=12.0, category="observed", tags=None):
    return Building(bid, box(x - size / 2, y - size / 2, x + size / 2, y + size / 2), dict(tags or {}),
                    HeightRecord(height, category, "manual:test", "measured", bid))


def experiment(tmp_path, buildings, quality=None):
    scene = tmp_path / "scene"
    (scene / "meshes").mkdir(parents=True, exist_ok=True)
    (scene / "scene.xml").write_text("<scene version='2.1.0'/>", encoding="utf-8")
    area = StudyArea("toy", "development fixture", False, 33.34, 44.42, (400.0, 400.0), 50.0)
    system = RadioSystem.load(ROOT / "configs" / "radio_system.yaml")
    config = SimulationConfig.load(ROOT / "configs" / "simulation.yaml")
    profile = config.profile("standard")
    grid = area.receiver_grid(profile.cell_size_m, system.require("rx_height_m", mode="development"))
    site_rule = yaml.safe_load((ROOT / "configs" / "site_rule.yaml").read_text(encoding="utf-8"))
    baseline, _ = atm.load_conditions(ROOT / "configs" / "atmosphere.yaml")
    return ex.Experiment(ROOT, area, "osm", "development", profile, system, config, ex.load_scenarios(ROOT), baseline,
                         "test", scene, quality or {}, buildings, grid,
                         outdoor_mask(grid, [b.polygon for b in buildings]),
                         sector_antennas(system, mode="development", polarization=config.polarization),
                         system.require("antenna_height_above_roof_m", mode="development"), site_rule=site_rule,
                         classification=cl.Classification(cl.BASELINE, cl.INCOMPLETE, cl.PENDING))


# ---------------------------------------------------------------- step 2: eligible roofs and Poisson-disk thinning
def test_eligible_roofs_follow_the_site_rule(tmp_path):
    bs = [building("way/1", 0, 0, 30), building("way/2", 60, 0, 8),                        # too low
          building("way/3", -60, 0, 30, size=6),                                          # too small
          building("way/4", 0, 60, 30, tags={"historic": "monument"}),                    # monument
          building("way/5", 0, -60, 30, category="placeholder"),                          # placeholder height
          building("way/6", 90, 90, 20, category="estimated")]
    ctx = ws.Context.from_experiment(experiment(tmp_path, bs))
    assert [r.building_id for r in dist.eligible_roofs(ctx)] == ["way/1", "way/6"]


def test_synthetic_heights_are_eligible_only_on_a_synthetic_dataset(tmp_path):
    bs = [building("way/1", 0, 0, 30, category="placeholder")]
    plain = ws.Context.from_experiment(experiment(tmp_path / "a", bs))
    synthetic = ws.Context.from_experiment(experiment(tmp_path / "b", bs,
                                                      {"height_model": {"kind": "synthetic_urban"}}))
    assert dist.eligible_roofs(plain) == [] and [r.building_id for r in dist.eligible_roofs(synthetic)] == ["way/1"]


def roofs(n, seed=0, extent=400.0):
    rng = np.random.default_rng(seed)
    xs, ys = rng.uniform(-extent / 2, extent / 2, n), rng.uniform(-extent / 2, extent / 2, n)
    hs = rng.uniform(12, 60, n)
    out = [sites.Candidate(f"r{i}", float(x), float(y), float(h + 3), f"way/{i}", float(h), 200.0, "observed")
           for i, (x, y, h) in enumerate(zip(xs, ys, hs, strict=True))]
    return sorted(out, key=lambda c: (-c.roof_height_m, -c.footprint_area_m2, c.building_id))


def test_poisson_disk_thinning_keeps_points_at_least_the_spacing_apart_and_is_maximal():
    pool = roofs(300)
    kept = dist.poisson_disk(pool, 40.0)
    xy = np.array([(c.x, c.y) for c in kept])
    d = np.hypot(*(xy[:, None, :] - xy[None, :, :]).transpose(2, 0, 1))
    assert (d[np.triu_indices(len(kept), 1)] >= 40.0).all()
    for c in pool:                                                         # every rejected roof is near a kept one
        assert any(math.hypot(c.x - k.x, c.y - k.y) < 40.0 for k in kept) or c in kept


def test_poisson_disk_over_a_grid_hash_equals_the_site_rules_spacing_pass():
    pool = roofs(200, seed=3)
    bs = [Building(c.building_id, box(c.x - 7.5, c.y - 7.5, c.x + 7.5, c.y + 7.5), {},
                   HeightRecord(c.roof_height_m, "observed", "manual:test", "measured", c.building_id)) for c in pool]
    reference = sites.rooftop_candidates(bs, mast_height_m=3.0, min_height_m=0.0, min_area_m2=0.0, min_spacing_m=55.0)
    grid_hash = dist.poisson_disk(sites.rooftop_candidates(bs, mast_height_m=3.0, min_height_m=0.0, min_area_m2=0.0,
                                                           min_spacing_m=0.0), 55.0)
    assert [c.building_id for c in grid_hash] == [c.building_id for c in reference]


def test_the_candidate_pool_reports_whether_it_is_within_the_target_range(tmp_path):
    pool = dist.candidate_pool(roofs(400, extent=800.0), 125.0, (20, 40))
    assert pool["count"] == len(pool["candidates"]) and pool["min_spacing_m"] == 125.0
    assert pool["in_range"] == (20 <= pool["count"] <= 40)
    with pytest.raises(ValueError):
        dist.poisson_disk(roofs(5), 0.0)


# ---------------------------------------------------------------- step 3: the cell radius from TR 38.901
def test_the_radius_is_where_the_tr38901_path_loss_meets_the_link_budget():
    f, bw, nf, temp, rx = 3.5e9, 100e6, 7.0, 290.0, 0.0
    noise = float(noise_power_dbm(bw, nf, temp))
    pl_300 = float(tr38901.pathloss_nlos("UMa", 300.0, f, 25.0, 1.5))
    eirp = 54.0
    threshold = eirp + rx - noise - pl_300                                   # the edge SNR at exactly 300 m
    r = dist.cell_radius(frequency_hz=f, bandwidth_hz=bw, eirp_dbm=eirp, rx_gain_dbi=rx, noise_figure_db=nf,
                         noise_temperature_k=temp, threshold_db=threshold, model="UMa", los=False, rx_height_m=1.5)
    assert r.radius_m == pytest.approx(300.0, abs=1e-3) and r.limited is None
    assert r.h_bs_m == tr38901.BS_HEIGHT_M["UMa"] and r.noise_dbm == pytest.approx(noise)
    los = dist.cell_radius(frequency_hz=f, bandwidth_hz=bw, eirp_dbm=eirp, rx_gain_dbi=rx, noise_figure_db=nf,
                           noise_temperature_k=temp, threshold_db=threshold, model="UMa", los=True, rx_height_m=1.5)
    assert los.radius_m > r.radius_m                                       # LOS reaches further


def test_a_radius_outside_the_models_range_is_marked_not_extrapolated():
    kw = dict(bandwidth_hz=20e6, rx_gain_dbi=0.0, noise_figure_db=7.0, noise_temperature_k=290.0, model="UMi",
              los=False, rx_height_m=1.5)
    near = dist.cell_radius(frequency_hz=28e9, eirp_dbm=-40.0, threshold_db=30.0, **kw)
    far = dist.cell_radius(frequency_hz=1.8e9, eirp_dbm=80.0, threshold_db=-20.0, **kw)
    assert (near.radius_m, near.limited) == (10.0, "below the model's 10 m")
    assert (far.radius_m, far.limited) == (5000.0, "beyond the model's 5 km")
    with pytest.raises(ValueError):
        dist.cell_radius(frequency_hz=3.5e9, eirp_dbm=50.0, threshold_db=0.0, **{**kw, "model": "RMa"})


def test_the_radius_of_a_carrier_uses_the_configured_radio_values(tmp_path):
    ctx = ws.Context.from_experiment(experiment(tmp_path, [building("way/1", 0, 0, 30)]))
    carrier = ws.preset_carriers(ctx)[1]
    r = dist.radius_for(ctx, carrier, model="UMa", los=False)
    sysm, mode, sid = ctx.exp.system, ctx.exp.mode, carrier["id"]
    assert r.eirp_dbm == sysm.peak_eirp_dbm(sid, mode=mode)
    assert r.threshold_db == sysm.require("coverage_threshold", sid, mode=mode)
    assert r.noise_dbm == pytest.approx(float(noise_power_dbm(carrier["bandwidth_hz"],
                                                             sysm.require("noise_figure_db", sid, mode=mode),
                                                             sysm.require("noise_temperature_k", sid, mode=mode))))
    higher = dist.radius_for(ctx, ws.preset_carriers(ctx)[-1], model="UMa", los=False)
    assert higher.radius_m < r.radius_m                                    # 28 GHz reaches less far


# ---------------------------------------------------------------- the hexagonal grid and snapping
def test_the_hexagonal_grid_has_neighbours_at_sqrt3_r_and_stays_in_the_area():
    pts = dist.hexagonal_points(100.0, (300.0, 300.0))
    xy = np.array(pts)
    assert (0.0, 0.0) in pts and (np.abs(xy) <= 300.0 + 1e-9).all()
    d = np.hypot(*(xy[:, None, :] - xy[None, :, :]).transpose(2, 0, 1))
    np.fill_diagonal(d, np.inf)
    assert d.min(axis=1).max() == pytest.approx(math.sqrt(3) * 100.0)
    assert dist.hexagonal_points(100.0, (300.0, 300.0)) == pts             # deterministic



@pytest.mark.parametrize("radius", [90.0, 371.0, 1537.0])
def test_the_cells_of_the_area_points_cover_the_whole_area(radius):
    # every location in the area lies within R of a lattice point (the hexagonal cells cover it), also when R is
    # large against the area; no point lies farther than R outside the area
    half = (500.0, 400.0)
    pts = np.array(dist.area_points(radius, half))
    gx, gy = np.meshgrid(np.linspace(-half[0], half[0], 81), np.linspace(-half[1], half[1], 65))
    d = np.hypot(gx.ravel()[:, None] - pts[None, :, 0], gy.ravel()[:, None] - pts[None, :, 1]).min(axis=1)
    assert d.max() <= radius + 1e-6
    assert (np.abs(pts[:, 0]) <= half[0] + radius + 1e-9).all() and (np.abs(pts[:, 1]) <= half[1] + radius + 1e-9).all()
    assert dist.hexagonal_points(radius, half)[0] in [tuple(p) for p in pts]

def test_snapping_takes_the_nearest_free_eligible_roof_within_reach():
    pool = [sites.Candidate("a", 10.0, 0.0, 33.0, "way/a", 30.0, 200.0, "observed"),
            sites.Candidate("b", 14.0, 0.0, 33.0, "way/b", 30.0, 200.0, "observed"),
            sites.Candidate("c", 400.0, 0.0, 33.0, "way/c", 30.0, 200.0, "observed")]
    snapped = dist.snap([(0.0, 0.0), (20.0, 0.0), (200.0, 0.0)], pool, max_distance_m=50.0, min_spacing_m=0.0)
    assert [s["roof"] and s["roof"].building_id for s in snapped] == ["way/a", "way/b", None]
    assert snapped[0]["distance_m"] == pytest.approx(10.0) and snapped[2]["reason"] == "no eligible roof within reach"
    spaced = dist.snap([(0.0, 0.0), (20.0, 0.0)], pool, max_distance_m=50.0, min_spacing_m=10.0)
    # the closest pair goes first (20 m point to b, 6 m); a is then 4 m from b: within the spacing
    assert spaced[1]["roof"].building_id == "way/b" and spaced[0]["roof"] is None
    assert spaced[0]["reason"] == "the nearest free roofs are closer than the spacing"


def test_distribute_places_stations_on_eligible_roofs_and_never_traces(tmp_path):
    bs = [building(f"way/{i}", x, y, 30) for i, (x, y) in enumerate([(0, 0), (150, 0), (-150, 0), (75, 130),
                                                                     (-75, -130), (0, 160)])]
    bs.append(building("way/m", 10, 140, 40, tags={"memorial": "yes"}))
    ctx = ws.Context.from_experiment(experiment(tmp_path, bs))
    carrier = ws.preset_carriers(ctx)[1]
    existing = [ws.place(ctx, 150, 0, ws.StationTemplate.baseline(ctx), [])]
    out = dist.distribute(ctx, carrier, ws.StationTemplate.baseline(ctx), existing, model="UMa", los=False,
                          radius_m=90.0)
    ids = [s.station_id for s in out.stations]
    assert ids and "S1" not in ids and len(set(ids)) == len(ids)            # new ids after the existing ones
    assert all(s.mount == ws.ROOFTOP and s.building_id != "way/m" and s.meets_site_rule for s in out.stations)
    assert "way/1" not in {s.building_id for s in out.stations}             # an existing station's roof stays its own
    assert all(s.origin == ws.PLAN for s in out.stations)
    assert out.spacing_m == pytest.approx(math.sqrt(3) * 90.0) and out.points
    hx, hy = ctx.exp.area.receiver_size_m[0] / 2, ctx.exp.area.receiver_size_m[1] / 2
    assert all(e["inside_area"] == (abs(e["point"][0]) <= hx and abs(e["point"][1]) <= hy) for e in out.points)
    assert [e["point"] for e in out.points] == dist.area_points(90.0, (ctx.exp.area.receiver_size_m[0] / 2,
                                                                       ctx.exp.area.receiver_size_m[1] / 2))
