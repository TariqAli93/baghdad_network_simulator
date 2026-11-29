"""Elevation and line-of-sight profile between a station and a point (bns.geospatial.profile, A11): the buildings the
straight line crosses (exact entry and exit), the first Fresnel zone, the clearance and the knife-edge parameter of
the worst obstruction. Flat ground at 0 m (the scene's ground plane). Analytical cases only."""

import math

import numpy as np
import pytest
from shapely.geometry import box

from bns.core.units import wavelength
from bns.geospatial import profile as pf
from bns.geospatial.heights import Building, HeightRecord
from bns.validation import analytic


def block(bid, x0, x1, height, y0=-20.0, y1=20.0, category="observed", tags=None):
    return Building(bid, box(x0, y0, x1, y1), dict(tags or {}), HeightRecord(height, category, "manual:test",
                                                                             "measured", bid))


def test_the_first_fresnel_radius_is_the_textbook_formula():
    f = 3.5e9
    lam = wavelength(f)
    assert pf.fresnel_radius_m(100.0, 300.0, f) == pytest.approx(math.sqrt(lam * 100 * 300 / 400))
    assert pf.fresnel_radius_m(200.0, 200.0, f) == pytest.approx(0.5 * math.sqrt(lam * 400))   # mid-path: sqrt(lam D)/2
    assert pf.fresnel_radius_m(0.0, 400.0, f) == 0.0


def test_open_ground_is_line_of_sight_with_the_line_as_clearance():
    p = pf.los_profile([], (0.0, 0.0, 30.0), (400.0, 0.0, 1.5), 3.5e9)
    assert p.los and p.obstructions == [] and p.min_clearance_m == pytest.approx(1.5, abs=1e-6)
    assert p.distance_m == pytest.approx(400.0) and p.samples[0]["surface_m"] == 0.0
    mid = min(p.samples, key=lambda s: abs(s["d_m"] - 200.0))
    assert mid["line_m"] == pytest.approx(30.0 + (1.5 - 30.0) * mid["d_m"] / 400.0)


def test_a_building_across_the_path_blocks_it_between_its_exact_edges():
    b = block("way/9", 150.0, 170.0, 40.0)
    p = pf.los_profile([b], (0.0, 0.0, 30.0), (400.0, 0.0, 1.5), 3.5e9)
    assert not p.los
    [o] = p.obstructions
    assert o["building_id"] == "way/9" and o["start_m"] == pytest.approx(150.0) and o["end_m"] == pytest.approx(170.0)
    assert o["height_m"] == 40.0 and o["height_category"] == "observed" and o["blocks"]
    # the line descends: it is lowest under the roof at the building's far edge
    line_at = lambda d: 30.0 + (1.5 - 30.0) * d / 400.0          # noqa: E731
    assert p.min_clearance_m == pytest.approx(line_at(170.0) - 40.0) and o["min_clearance_m"] == p.min_clearance_m


def test_the_knife_edge_parameter_agrees_with_the_analytic_reference():
    f = 3.5e9
    b = block("way/1", 199.5, 200.5, 25.0, y0=-500.0, y1=500.0)          # a thin wall across the path
    tx, rx = (0.0, 0.0, 20.0), (400.0, 0.0, 20.0)
    p = pf.los_profile([b], tx, rx, f)
    diffracted, direct = analytic.edge_path_lengths(tx, rx, 200.0, 25.0)
    # the analytic edge is at 200 m; the wall's worst point is 0.5 m nearer: compare at the same edge
    nu = pf.knife_edge_nu(h_m=5.0, d1_m=200.0, d2_m=200.0, frequency_hz=f)
    assert nu == pytest.approx(float(analytic.fresnel_nu(diffracted, direct, f)), rel=2e-3)
    assert p.worst["nu"] == pytest.approx(pf.knife_edge_nu(5.0, 199.5, 200.5, f), rel=1e-9)
    assert p.worst["fresnel_ratio"] < 0


def test_a_clear_path_below_sixty_percent_of_the_first_zone_is_flagged():
    f = 3.5e9
    r1 = pf.fresnel_radius_m(200.0, 200.0, f)
    low = block("way/2", 199.0, 201.0, 20.0 - 0.3 * r1, y0=-500.0, y1=500.0)    # clears the line, not 0.6 r1
    p = pf.los_profile([low], (0.0, 0.0, 20.0), (400.0, 0.0, 20.0), f)
    assert p.los and not p.fresnel_clear and p.worst["fresnel_ratio"] == pytest.approx(0.3, abs=0.02)


def test_the_stations_own_roof_is_part_of_the_profile():
    roof = block("way/own", -10.0, 10.0, 30.0)
    p = pf.los_profile([roof], (0.0, 0.0, 33.0), (300.0, 0.0, 1.5), 28e9)
    own = [o for o in p.obstructions if o["building_id"] == "way/own"]
    assert own and own[0]["start_m"] == 0.0 and own[0]["end_m"] == pytest.approx(10.0)
    assert own[0]["blocks"] is False                                     # 3 m mast: the line clears the near roof
    assert own[0]["station_roof"] is True and p.station_inside == "way/own"
    # the surface starts on the roof under the antenna: no ground sample before the path begins
    assert [s["surface_m"] for s in p.samples if s["d_m"] == 0.0] and all(
        s["surface_m"] == 30.0 for s in p.samples if s["d_m"] == 0.0)


def test_a_close_point_across_the_stations_own_roof_is_in_its_shadow():
    # a 3 m mast at the roof edge, the point 70 m away across 40 m of the same roof: the line falls below the roof
    # (the own-roof shadow); the obstruction says it is the station's own roof
    roof = block("way/own", -40.0, 0.0, 30.0)
    other = block("way/far", 200.0, 210.0, 50.0)
    p = pf.los_profile([roof, other], (0.0, 0.0, 33.0), (-70.0, 0.0, 1.5), 3.5e9)
    assert p.los is False and [o["building_id"] for o in p.obstructions] == ["way/own"]
    o = p.obstructions[0]
    assert o["blocks"] is True and o["station_roof"] is True
    assert o["min_clearance_m"] == pytest.approx(33.0 + (1.5 - 33.0) * 40.0 / 70.0 - 30.0)
    q = pf.los_profile([roof, other], (-35.0, 0.0, 33.0), (300.0, 0.0, 1.5), 3.5e9)
    assert {o["building_id"]: o["station_roof"] for o in q.obstructions} == {"way/own": True, "way/far": False}


def test_a_point_inside_a_building_and_degenerate_paths_are_reported():
    b = block("way/3", 90.0, 110.0, 12.0)
    p = pf.los_profile([b], (0.0, 0.0, 30.0), (100.0, 0.0, 1.5), 3.5e9)
    assert p.point_inside == "way/3"
    with pytest.raises(ValueError):
        pf.los_profile([], (0.0, 0.0, 30.0), (0.0, 0.0, 1.5), 3.5e9)
    assert len(pf.los_profile([], (0, 0, 30), (100, 0, 1.5), 3.5e9, samples=50).samples) == 50


def test_samples_are_exact_on_building_edges_and_cover_the_whole_path():
    b = block("way/4", 120.0, 130.0, 50.0)
    p = pf.los_profile([b], (0.0, 0.0, 30.0), (400.0, 0.0, 1.5), 3.5e9, samples=101)
    ds = np.array([s["d_m"] for s in p.samples])
    assert ds[0] == 0.0 and ds[-1] == pytest.approx(400.0) and (np.diff(ds) >= 0).all()
    assert any(abs(d - 120.0) < 1e-6 for d in ds) and any(abs(d - 130.0) < 1e-6 for d in ds)
    inside = [s for s in p.samples if 120.0 < s["d_m"] < 130.0]
    assert inside and all(s["surface_m"] == 50.0 for s in inside)
