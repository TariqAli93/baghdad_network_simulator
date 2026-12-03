from __future__ import annotations

import json
import math

import pytest
from shapely.geometry import Polygon
from studio_data import SCENE, STUDY_AREA, VARIANT, needs

from bns.geospatial.study_area import load_area_configs, load_study_areas
from bns.runtime import PROJECT_ROOT

BASE = f"/api/v1/study-areas/{STUDY_AREA}/variants/{VARIANT}"


def _geojson():
    needs(SCENE / "buildings.geojson", "the study district's scene")
    return json.loads((SCENE / "buildings.geojson").read_text(encoding="utf-8"))


def test_study_areas_come_from_the_configuration(client):
    """The research configuration and the workspace's user areas (bns.storage: both are read together)."""
    body = {a["name"]: a for a in client.get("/api/v1/study-areas").json()}
    areas = load_area_configs(PROJECT_ROOT)
    assert set(load_study_areas(PROJECT_ROOT / "configs" / "study_area.yaml")) <= set(body)
    assert set(body) == set(areas)
    a = body[STUDY_AREA]
    assert a["role"] == "study district" and a["approved"] is True
    assert a["primary_variant"] == VARIANT and VARIANT in a["variants"]
    assert (a["center_lat"], a["center_lon"]) == (areas[STUDY_AREA].center_lat, areas[STUDY_AREA].center_lon)


def test_area_outlines_are_densified_wgs84_polygons(client):
    a = next(x for x in client.get("/api/v1/study-areas").json() if x["name"] == STUDY_AREA)
    for key in ("receiver_box", "clip_box"):
        ring = a[key]["coordinates"][0]
        assert ring[0] == ring[-1] and len(ring) - 1 >= 4 * 8
        for lon, lat in ring:
            assert abs(lon - a["center_lon"]) < 0.02 and abs(lat - a["center_lat"]) < 0.02
    receiver, clip = Polygon(a["receiver_box"]["coordinates"][0]), Polygon(a["clip_box"]["coordinates"][0])
    assert clip.contains(receiver) and receiver.exterior.is_ccw
    # 1000 m east-west at the centre latitude
    lons = [p[0] for p in a["receiver_box"]["coordinates"][0]]
    width_deg = max(lons) - min(lons)
    assert width_deg * 111_320 * math.cos(math.radians(a["center_lat"])) == pytest.approx(1000, rel=0.01)


def test_buildings_carry_slim_provenance(client):
    data = _geojson()
    r = client.get(f"{BASE}/buildings")
    body = r.json()
    assert r.status_code == 200 and body["type"] == "FeatureCollection"
    assert len(body["features"]) == len(data["features"])
    for f, g in zip(body["features"], data["features"], strict=True):
        p, q = f["properties"], g["properties"]
        assert p["id"] == q["building_id"] and p["src"] == q["height_source"]
        assert p["h"] == (None if q["height_m"] is None else round(q["height_m"], 1))
        synthetic = q["height_category"] == "placeholder" and str(q["height_source"]).startswith("model:")
        assert p["cat"] == ("synthetic" if synthetic else q["height_category"])
        assert f["geometry"] == g["geometry"]
    assert client.get(f"{BASE}/buildings", headers={"If-None-Match": r.headers["etag"]}).status_code == 304


def test_one_building_with_slashes_in_its_id(client):
    data = _geojson()
    rec = next(f for f in data["features"] if "/" in f["properties"]["building_id"])
    bid = rec["properties"]["building_id"]
    body = client.get(f"{BASE}/buildings/{bid}").json()
    assert body["id"] == bid and body["properties"] == rec["properties"] and body["geometry"] == rec["geometry"]
    encoded = bid.replace("/", "%2F")                     # as a generated client encodes the path parameter
    assert client.get(f"{BASE}/buildings/{encoded}").json()["id"] == bid
    assert client.get(f"{BASE}/buildings/way/0").status_code == 404


def test_quality_report_as_stored_with_display_counts(client):
    data = _geojson()
    stored = json.loads((SCENE / "quality_report.json").read_text(encoding="utf-8"))
    body = client.get(f"{BASE}/quality").json()
    assert body["report"]["buildings"] == stored["buildings"] == body["buildings"] == len(data["features"])
    assert body["report"]["height_categories"] == stored["height_categories"]
    assert sum(body["display_category_counts"].values()) == body["buildings"]
    for entry in body["non_finite_replaced"]:             # stored Infinity (not JSON) is reported, not hidden
        assert entry.startswith("$.")


@pytest.mark.parametrize("url", [
    "/api/v1/study-areas/%2e%2e/variants/x/buildings",
    f"/api/v1/study-areas/{STUDY_AREA}/variants/%2e%2e/buildings",
    f"/api/v1/study-areas/{STUDY_AREA}/variants/..%5C..%5Cconfigs/quality",
    f"/api/v1/study-areas/{STUDY_AREA}/variants/{VARIANT}%5C..%5C../quality",
    f"/api/v1/study-areas/{STUDY_AREA}/variants/{VARIANT}/buildings/..%2F..%2Fconfigs",
    "/api/v1/study-areas/poc_block/variants/x/buildings",               # a scene folder that is no study area
    f"/api/v1/study-areas/{STUDY_AREA}/variants/no_such_variant/quality",
])
def test_traversal_and_unknown_datasets_answer_404(client, url):
    r = client.get(url)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
