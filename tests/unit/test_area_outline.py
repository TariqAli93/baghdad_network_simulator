"""Drawn study-area outlines -> the core's rectangle (bns.geospatial.area_outline).

Analytical cases: the enclosing local rectangle of a circle of radius r is 2r x 2r, of an axis-aligned
rectangle the rectangle itself, of a square of side a rotated by 45 degrees a*sqrt(2) on each side; the area
of an outline in the local frame agrees with the geodesic area on the WGS84 ellipsoid.
"""

import math

import pytest
from pyproj import Geod

from bns.geospatial import area_outline as ao
from bns.geospatial.study_area import StudyArea, local_transformer

LAT, LON = 33.3280, 44.4085                 # the study district's centre (configs/study_area.yaml)


def ring_from_local(points, lat0=LAT, lon0=LON, close=True):
    """WGS84 [lon, lat] ring of local-metre points of the transverse Mercator frame at (lat0, lon0)."""
    t = local_transformer(lat0, lon0)
    pts = list(points) + ([points[0]] if close else [])
    lon, lat = t.transform([p[0] for p in pts], [p[1] for p in pts], direction="INVERSE")
    return [[float(a), float(b)] for a, b in zip(lon, lat, strict=True)]


def local_extent(ring, rect):
    """max |x| and max |y| of a ring in the rectangle's own frame (the core's frame of the area)."""
    t = local_transformer(rect.center_lat, rect.center_lon)
    xs, ys = t.transform([p[0] for p in ring], [p[1] for p in ring])
    return max(abs(v) for v in xs), max(abs(v) for v in ys)


def box_points(cx, cy, w, h):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


# --- analytical cases ------------------------------------------------------------------


@pytest.mark.parametrize("radius", [50.0, 500.0, 1000.0])
def test_the_rectangle_of_a_circle_of_radius_r_is_2r_by_2r_around_its_centre(radius):
    rect = ao.circle_rectangle(LON, LAT, radius)
    assert (rect.center_lat, rect.center_lon) == (LAT, LON)
    assert (rect.width_m, rect.height_m) == (2 * radius, 2 * radius)


def test_a_circle_drawn_as_a_polygon_gives_the_same_rectangle_to_a_millimetre():
    r = 500.0
    n = 256                                     # vertices on the axes: the extremes are exactly r
    points = [(r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    rect = ao.enclosing_rectangle([ring_from_local(points)])
    assert rect.width_m == pytest.approx(2 * r, abs=1e-3) and rect.height_m == pytest.approx(2 * r, abs=1e-3)
    assert rect.center_lat == pytest.approx(LAT, abs=1e-8) and rect.center_lon == pytest.approx(LON, abs=1e-8)


@pytest.mark.parametrize(("w", "h"), [(1000.0, 1000.0), (1200.0, 600.0), (150.0, 2500.0)])
def test_the_rectangle_of_an_axis_aligned_rectangle_is_the_rectangle_itself(w, h):
    rect = ao.enclosing_rectangle([ring_from_local(box_points(0.0, 0.0, w, h))])
    assert rect.width_m == pytest.approx(w, abs=1e-3) and rect.height_m == pytest.approx(h, abs=1e-3)
    assert rect.center_lat == pytest.approx(LAT, abs=1e-8) and rect.center_lon == pytest.approx(LON, abs=1e-8)


def test_an_off_centre_outline_is_recentred_on_its_rectangle():
    # a rectangle 300 m east and 200 m north of (LAT, LON), drawn in that point's frame: the rectangle is centred on
    # the shape (not on the first frame) and has the shape's size in its own frame
    ring = ring_from_local(box_points(300.0, 200.0, 800.0, 400.0))
    rect = ao.enclosing_rectangle([ring])
    t = local_transformer(LAT, LON)
    cx, cy = t.transform(rect.center_lon, rect.center_lat)
    assert cx == pytest.approx(300.0, abs=0.05) and cy == pytest.approx(200.0, abs=0.05)
    assert rect.width_m == pytest.approx(800.0, abs=0.05) and rect.height_m == pytest.approx(400.0, abs=0.05)
    x, y = local_extent(ring, rect)
    assert x == pytest.approx(rect.width_m / 2, abs=1e-3) and y == pytest.approx(rect.height_m / 2, abs=1e-3)


@pytest.mark.parametrize("side", [100.0, 707.1])
def test_a_square_rotated_by_45_degrees_needs_a_rectangle_of_side_a_sqrt2(side):
    half = side / math.sqrt(2)                  # the vertices of the rotated square lie on the axes
    ring = ring_from_local([(half, 0.0), (0.0, half), (-half, 0.0), (0.0, -half)])
    rect = ao.enclosing_rectangle([ring])
    assert rect.width_m == pytest.approx(side * math.sqrt(2), abs=1e-3)
    assert rect.height_m == pytest.approx(side * math.sqrt(2), abs=1e-3)


def test_holes_do_not_change_the_rectangle():
    outer = ring_from_local(box_points(0.0, 0.0, 600.0, 400.0))
    hole = ring_from_local(box_points(0.0, 0.0, 100.0, 100.0))
    assert ao.enclosing_rectangle([outer, hole]) == ao.enclosing_rectangle([outer])


@pytest.mark.parametrize(("w", "h"), [(1000.0, 1000.0), (2000.0, 500.0)])
def test_the_local_area_agrees_with_the_geodesic_area(w, h):
    ring = ring_from_local(box_points(0.0, 0.0, w, h))
    geodesic, _ = Geod(ellps="WGS84").polygon_area_perimeter([p[0] for p in ring], [p[1] for p in ring])
    local = ao.local_area_m2([ring])
    assert local == pytest.approx(w * h, rel=1e-6)
    assert local == pytest.approx(abs(geodesic), rel=1e-4)


def test_the_local_area_subtracts_holes():
    outer = ring_from_local(box_points(0.0, 0.0, 600.0, 400.0))
    hole = ring_from_local(box_points(0.0, 0.0, 100.0, 100.0))
    assert ao.local_area_m2([outer, hole]) == pytest.approx(600 * 400 - 100 * 100, rel=1e-6)


# --- values for configs/study_area.yaml -----------------------------------------------------


def test_config_values_round_the_centre_and_still_enclose_the_outline():
    ring = ring_from_local(box_points(123.456, -78.9, 777.77, 333.33))
    exact = ao.enclosing_rectangle([ring])
    cfg = ao.config_rectangle(exact)
    assert cfg.center_lat == round(cfg.center_lat, 7) and cfg.center_lon == round(cfg.center_lon, 7)
    assert round(cfg.width_m * 10) == pytest.approx(cfg.width_m * 10, abs=1e-9)      # 0.1 m steps
    assert round(cfg.height_m * 10) == pytest.approx(cfg.height_m * 10, abs=1e-9)
    assert exact.width_m <= cfg.width_m <= exact.width_m + 0.2
    assert exact.height_m <= cfg.height_m <= exact.height_m + 0.2
    x, y = local_extent(ring, cfg)
    assert x <= cfg.width_m / 2 and y <= cfg.height_m / 2


def test_config_values_of_whole_metres_stay_whole_metres():
    cfg = ao.config_rectangle(ao.circle_rectangle(LON, LAT, 500.0))
    assert (cfg.center_lat, cfg.center_lon, cfg.width_m, cfg.height_m) == (LAT, LON, 1000.0, 1000.0)


def test_the_core_study_area_built_from_the_rectangle_has_the_same_receiver_box():
    ring = ring_from_local(box_points(0.0, 0.0, 1000.0, 1000.0))
    cfg = ao.config_rectangle(ao.enclosing_rectangle([ring]))
    area = StudyArea(name="drawn", role="provisional study area", approved=False, center_lat=cfg.center_lat,
                     center_lon=cfg.center_lon, receiver_size_m=(cfg.width_m, cfg.height_m), margin_m=150.0)
    minx, miny, maxx, maxy = area.receiver_box().bounds
    assert (maxx - minx, maxy - miny) == (cfg.width_m, cfg.height_m)
    assert area.half_extent_m == (cfg.width_m / 2 + 150.0, cfg.height_m / 2 + 150.0)


def test_outline_rings_for_display_are_closed_wgs84_rings():
    rect = ao.circle_rectangle(LON, LAT, 400.0)
    ring = ao.rectangle_ring(rect, per_side=4)
    assert ring[0] == ring[-1] and len(ring) == 17
    x, y = local_extent(ring, rect)
    assert x == pytest.approx(400.0, abs=1e-6) and y == pytest.approx(400.0, abs=1e-6)
    circle = ao.circle_ring(LON, LAT, 400.0, segments=64)
    assert circle[0] == circle[-1] and len(circle) == 65
    t = local_transformer(LAT, LON)
    xs, ys = t.transform([p[0] for p in circle], [p[1] for p in circle])
    assert all(math.hypot(a, b) == pytest.approx(400.0, abs=1e-6) for a, b in zip(xs, ys, strict=True))
    margin = ao.rectangle_ring(rect, per_side=4, margin_m=150.0)
    x, y = local_extent(margin, rect)
    assert x == pytest.approx(550.0, abs=1e-6) and y == pytest.approx(550.0, abs=1e-6)


@pytest.mark.parametrize("bad", [[], [[[44.0, 33.0], [44.1, 33.0], [44.0, 33.0]]],
                                 [[[44.0, 33.0], [float("nan"), 33.0], [44.1, 33.1], [44.0, 33.0]]],
                                 [[[44.0, 95.0], [44.1, 95.0], [44.1, 95.1], [44.0, 95.0]]]])
def test_unusable_outlines_are_refused(bad):
    with pytest.raises(ValueError):
        ao.enclosing_rectangle(bad)


def test_a_circle_needs_a_positive_radius():
    with pytest.raises(ValueError):
        ao.circle_rectangle(LON, LAT, 0.0)
