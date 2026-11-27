from __future__ import annotations

import math

import pytest
from studio_data import TOKEN

URL = "/api/v1/geometry/validate"
H = {"x-csrf-token": TOKEN}
CENTRE = [44.4085, 33.328]


def post(client, body):
    return client.post(URL, json=body, headers=H)


def test_a_circle_is_a_regular_64_gon_measured_in_utm_38n(client):
    r = 500.0
    body = post(client, {"kind": "circle", "center": CENTRE, "radius_m": r}).json()
    assert body["valid"] and body["measured_in"] == "EPSG:32638" and body["utm_zone"] == "38N"
    assert body["vertices"] == 64
    n = 64                                     # inscribed regular polygon: (n/2) r^2 sin(2 pi / n), 2 n r sin(pi / n)
    assert body["area_m2"] == pytest.approx(n / 2 * r * r * math.sin(2 * math.pi / n), rel=1e-9)
    assert body["perimeter_m"] == pytest.approx(2 * n * r * math.sin(math.pi / n), rel=1e-9)
    assert body["centroid"] == pytest.approx(CENTRE, abs=1e-9)
    assert body["parameters"] == {"kind": "circle", "center": CENTRE, "radius_m": r}
    assert body["limits_status"] == "proposal (spec v2.1 §3.4), not a scientific approval"


def test_a_centre_and_size_rectangle_has_its_exact_area(client):
    body = post(client, {"kind": "rectangle", "center": CENTRE, "width_m": 1000, "height_m": 800}).json()
    assert body["area_m2"] == pytest.approx(800_000, rel=1e-9) and body["perimeter_m"] == pytest.approx(3600, rel=1e-9)
    assert not any("below" in w or "above" in w for w in body["warnings"])


def test_the_study_area_receiver_box_measures_about_one_square_kilometre(client):
    area = next(a for a in client.get("/api/v1/study-areas").json() if a["name"] == "tahrir_bab_al_sharqi_study")
    body = post(client, area["receiver_box"]).json()
    # built in the area's transverse Mercator (scale 1), measured in UTM (scale ~0.9996): equal within 0.2 %
    assert body["valid"] and body["kind"] == "polygon" and body["area_km2"] == pytest.approx(1.0, rel=2e-3)


def test_limits_are_warnings_never_errors(client):
    small = post(client, {"kind": "circle", "center": CENTRE, "radius_m": 100}).json()
    large = post(client, {"kind": "rectangle", "bounds": [44.30, 33.25, 44.50, 33.40]}).json()
    assert small["valid"] and any("below the proposed minimum" in w for w in small["warnings"])
    assert large["valid"] and any("above the proposed maximum" in w for w in large["warnings"])
    assert small["limits"] == {"min_km2": 0.25, "max_km2": 4.0, "status": small["limits_status"]}


def test_a_self_intersecting_outline_is_invalid_with_a_reason(client):
    bowtie = {"type": "Polygon", "coordinates": [[[44.40, 33.32], [44.41, 33.33], [44.41, 33.32], [44.40, 33.33],
                                                  [44.40, 33.32]]]}
    body = post(client, bowtie).json()
    assert body["valid"] is False and "Self-intersection" in body["reason"]


def test_the_utm_zone_follows_the_centroid(client):
    def zone(lon, lat):
        return post(client, {"kind": "circle", "center": [lon, lat], "radius_m": 400}).json()["measured_in"]

    assert zone(3.0, 50.0) == "EPSG:32631" and zone(151.2, -33.9) == "EPSG:32756"


@pytest.mark.parametrize("body", [
    {"kind": "circle", "center": [200.0, 33.0], "radius_m": 300},
    {"kind": "circle", "center": CENTRE, "radius_m": -1},
    {"kind": "rectangle", "center": CENTRE},
    {"kind": "rectangle", "bounds": [44.5, 33.3, 44.4, 33.4]},
    {"type": "Polygon", "coordinates": [[[44.4, 33.3], [44.41, 33.3], [44.4, 33.3]]]},
    {"kind": "hexagon"},
])
def test_unusable_requests_are_refused(client, body):
    assert post(client, body).status_code == 422


def test_the_request_needs_the_session_token(client):
    assert client.post(URL, json={"kind": "circle", "center": CENTRE, "radius_m": 500}).status_code == 403
