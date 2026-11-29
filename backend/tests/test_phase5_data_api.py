"""The data-management API (Phase 5) on a temporary root: storage and cleanup, integrity, backups, archives through
upload, station import preview through the core, and the offline basemap (network mocked: never called in tests)."""

from __future__ import annotations

import json

import pytest
from archive_tree import AREA, DEMO_EXPERIMENT, project_root
from fastapi.testclient import TestClient
from pinned import pinned_demo  # noqa: F401  (fixture)
from studio_data import TOKEN

from bns.geospatial.study_area import load_study_areas
from bns_studio.main import create_app
from bns_studio.services import storage as st
from bns_studio.settings import Settings

pytestmark = pytest.mark.usefixtures("pinned_demo")

H = {"X-CSRF-Token": TOKEN}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "0")
    root, db, _store = project_root(tmp_path / "a")
    db.dispose()
    settings = Settings(root=root, data_dir=tmp_path / "a" / "studio", static_dir=tmp_path / "dist",
                        tiles_dir=tmp_path / "a" / "tiles", session_token=TOKEN)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        yield c, root, tmp_path


def test_storage_cleanup_and_recycle_through_the_api(api):
    c, root, _ = api
    key = "cd" + "e" * 62
    (root / "data" / "cache" / "pathgain" / "cd").mkdir(parents=True, exist_ok=True)
    for s in (".json", ".npz"):
        (root / "data" / "cache" / "pathgain" / "cd" / f"{key}{s}").write_bytes(b"x" * 10)
    u = c.get("/api/v1/data/storage").json()
    assert {x["id"] for x in u["categories"]} >= {"pathgain_referenced", "pathgain_unreferenced", "work_folders",
                                                  "artifacts_exports", "database", "backups", "scenes", "drjit_kernels"}
    offer = u["cleanup"]["pathgain_unreferenced"]
    assert offer["count"] == 1 and c.get("/api/v1/data/cleanup/pathgain_unreferenced").json()["items"][0]["id"] == key
    assert c.post("/api/v1/data/cleanup/pathgain_unreferenced", headers=H,
                  json={"count": 1, "bytes": 1}).status_code == 409
    done = c.post("/api/v1/data/cleanup/pathgain_unreferenced", headers=H,
                  json={"count": offer["count"], "bytes": offer["bytes"]}).json()
    assert done["batch"] and [b["state"] for b in c.get("/api/v1/data/recycle").json()] == ["recycled"]
    assert c.post(f"/api/v1/data/recycle/{done['batch']}/restore", headers=H).status_code == 200
    assert (root / "data" / "cache" / "pathgain" / "cd" / f"{key}.npz").exists()
    assert c.post("/api/v1/data/cleanup/runs", headers=H, json={"count": 0, "bytes": 0}).status_code == 422
    for bad in ("not-a-batch", "..%5C..%5Cx", "20261128T000000Z-exports-zzzzzz"):    # never a path
        r = c.post(f"/api/v1/data/recycle/{bad}/empty", headers=H, json={"count": 0, "bytes": 0})
        assert r.status_code == 404, bad


def test_integrity_backups_and_archives_through_the_api(api):
    c, _root, tmp_path = api
    r = c.post("/api/v1/data/integrity", headers=H)
    assert r.status_code == 200 and r.json()["damaged"] == [] and r.json()["start_up"] is not None
    b = c.post("/api/v1/data/backups", headers=H)
    assert b.status_code == 201 and b.json()["verified"] and "restore" in b.json()["restore"]
    listed = c.get("/api/v1/data/backups").json()
    assert listed["backups"][0]["name"] == b.json()["name"] and "stopped" in listed["restore_procedure"]
    assert c.post(f"/api/v1/data/backups/{b.json()['name']}/verify", headers=H).json()["ok"] is True
    for bad in ("nope", "backup-..%5C..%5Cetc", "backup-20261128T000000Z..x"):
        assert c.post(f"/api/v1/data/backups/{bad}/verify", headers=H).status_code == 404
    e = c.post("/api/v1/data/archives/export", headers=H, json={"area": AREA, "include_cache": False})
    assert e.status_code == 201, e.text
    body = c.get(e.json()["artifact"]["url"]).content
    plan = c.post("/api/v1/data/archives/inspect", headers=H, files={"file": ("p.bnsproj", body)}).json()
    assert plan["area"] == AREA and plan["write"] == 0 and plan["conflicts"] == [] and plan["skip"] > 0
    imp = c.post("/api/v1/data/archives/import", headers=H, files={"file": ("p.bnsproj", body)})
    assert imp.status_code == 200 and imp.json()["written"] == 0 and imp.json()["archive"] == "p.bnsproj"
    bad = c.post("/api/v1/data/archives/inspect", headers=H, files={"file": ("x.bnsproj", b"not a zip")})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "archive_not_zip"
    assert not list((tmp_path / "a" / "studio" / "archives" / "uploads").iterdir())       # uploads removed


def test_station_import_preview_places_through_the_core(api):
    c, root, _ = api
    area = load_study_areas(root / "configs" / "study_area.yaml")[AREA]
    lon, lat = area.transformer().transform(-177.9, -131.2, direction="INVERSE")      # on the tower's roof
    csv = f"name,lon,lat\nroof,{lon},{lat}\nfar,{lon + 1},{lat}\nbad,abc,{lat}\n".encode()
    r = c.post("/api/v1/data/station-import/preview", headers=H, files={"file": ("s.csv", csv)},
               data={"experiment_id": DEMO_EXPERIMENT, "format": "csv"})
    assert r.status_code == 200, r.text
    rows = r.json()["rows"]
    assert [x["code"] for x in rows] == ["duplicate", "outside", "not_a_number"]      # S1 already stands there
    kml = b'<?xml version="1.0"?><!DOCTYPE kml [<!ENTITY x "y">]><kml/>'
    r = c.post("/api/v1/data/station-import/preview", headers=H, files={"file": ("s.kml", kml)},
               data={"experiment_id": DEMO_EXPERIMENT, "format": "kml"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "station_file_declaration"
    cfg = json.loads((root / "outputs" / "experiments" / f"{DEMO_EXPERIMENT}.json").read_text(encoding="utf-8"))
    cfg["stations"] = []
    r = c.post("/api/v1/data/station-import/preview", headers=H, files={"file": ("s.csv", csv)},
               data={"experiment_id": DEMO_EXPERIMENT, "format": "csv", "config": json.dumps(cfg)})
    row = r.json()["rows"][0]
    assert row["code"] is None and row["station"]["building_id"] == "way/919688856" and row["lon"] is not None


def test_the_basemap_is_prepared_only_on_a_confirmed_request_and_never_replaced(api, monkeypatch):
    c, _root, tmp_path = api
    calls = []

    def fake(out, bbox, basis):                                         # the network is never called in tests
        calls.append((out.name, bbox))
        out.write_bytes(b"PMTiles")
        out.with_name(out.name + ".json").write_text(json.dumps({"sha256": "x", "bbox": list(bbox)}),
                                                     encoding="utf-8")
        return {"sha256": "x", "bytes": 7, "bbox": list(bbox)}

    monkeypatch.setattr(st, "fetch_basemap", fake)
    assert c.post("/api/v1/data/basemap", headers=H, json={"area": AREA, "confirm": False}).status_code == 422
    r = c.post("/api/v1/data/basemap", headers=H, json={"area": AREA, "confirm": True})
    assert r.status_code == 202
    for _ in range(100):
        state = c.get("/api/v1/data/basemap").json()
        if state["state"] != "running":
            break
        import time

        time.sleep(0.05)
    assert state["state"] == "completed" and calls[0][0] == f"{AREA}.pmtiles"
    w, s, e, n = calls[0][1]
    assert w < 44.4085 < e and s < 33.328 < n
    assert [a["archive"] for a in state["archives"]] == [f"{AREA}.pmtiles"]
    again = c.post("/api/v1/data/basemap", headers=H, json={"area": AREA, "confirm": True})
    assert again.status_code == 409 and again.json()["error"]["code"] == "basemap_exists"


def test_malformed_uploads_are_422_never_500(api):
    """Overlapped entries, a lying CRC or size, a project given as a list, database.json as a list, observations
    that are not records (archives); GeoJSON properties that are not an object (station import): each is refused
    with a 422 naming its code, never a server error (Phase 5 review)."""
    from test_phase5_archive import malformed_archives

    c, root, tmp_path = api
    for case, body in sorted(malformed_archives().items()):
        for action in ("inspect", "import"):
            r = c.post(f"/api/v1/data/archives/{action}", headers=H, files={"file": (f"{case}.bnsproj", body)})
            assert r.status_code == 422, (case, action, r.text)
            assert r.json()["error"]["code"].startswith("archive_"), (case, r.text)
    doc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [44.4, 33.3]}, "properties": [1]}]}
    r = c.post("/api/v1/data/station-import/preview", headers=H,
               files={"file": ("s.geojson", json.dumps(doc).encode())},
               data={"experiment_id": DEMO_EXPERIMENT, "format": "geojson"})
    assert r.status_code == 200 and r.json()["rows"][0]["code"] == "bad_properties"
    assert not list((tmp_path / "a" / "studio" / "archives" / "uploads").iterdir())
    staging = tmp_path / "a" / "studio" / "archives" / "s"
    assert not staging.exists() or not list(staging.iterdir())
