"""Phase 4 exports (Reports & Export, A5, A14): recorded files, ZIP, statistics, station GeoJSON, GeoTIFF read back
independently, figures, and the GlobalBuildingAtlas exclusion. Real runs are read only; artifacts go to the test's
temporary data folder."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile

import numpy as np
import pytest
from export_tree import GBA_RUN, GBA_RUN_BY_PROVENANCE, gba_root
from fastapi.testclient import TestClient
from PIL import Image
from pyproj import CRS
from studio_data import TOKEN

from bns.app import results
from bns.reporting import geotiff as gt
from bns.reporting.export import statistics_rows
from bns.runtime import PROJECT_ROOT
from bns_studio.api.common import study_area, to_wgs84
from bns_studio.artifacts import safe_filename
from bns_studio.main import create_app
from bns_studio.services import exports as svc
from bns_studio.settings import Settings

H = {"X-CSRF-Token": TOKEN}
DEMO = "multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-20261127T162816Z"


@pytest.fixture
def run_id(runs):
    ids = [r["run_id"] for r in runs]
    if DEMO not in ids:
        pytest.skip("the demonstration run is not on this computer")
    return DEMO


def _folder(run_id: str):
    return next(p for p in (PROJECT_ROOT / "outputs" / "runs" / m / run_id for m in ("research", "development"))
                if p.exists())


def _artifact(client, url: str, **params) -> tuple[dict, bytes]:
    r = client.post(url, headers=H, params=params)
    assert r.status_code == 201, r.text
    a = r.json()
    body = client.get(a["url"])
    assert body.status_code == 200 and hashlib.sha256(body.content).hexdigest() == a["sha256"]
    return a, body.content


def test_the_catalog_lists_every_recorded_file_but_the_arrays(client, run_id):
    body = client.get(f"/api/v1/exports/runs/{run_id}").json()
    folder = _folder(run_id)
    assert [f["name"] for f in body["files"]] == sorted(p.name for p in folder.iterdir()
                                                        if p.is_file() and p.suffix != ".npz")
    assert all(f["exportable"] for f in body["files"]) and body["gba_restricted"] is False
    assert {"map-sinr_db", "cdf-sinr_db", "cdf-rate_bps"} <= {f["id"] for f in body["figures"]}
    assert {"carrier": "nr_3500", "layer": "sinr_db"} in body["grids"]
    assert body["classification"]["result"] == results.load_run(folder).classification.result


def test_recorded_files_download_unchanged_and_only_by_listed_name(client, run_id):
    folder = _folder(run_id)
    r = client.get(f"/api/v1/exports/runs/{run_id}/files/summary.json")
    assert r.status_code == 200 and r.content == (folder / "summary.json").read_bytes()
    assert "attachment" in r.headers["content-disposition"]
    for bad in ("network.npz", "..%2Fmanifest.json", "nope.csv"):
        assert client.get(f"/api/v1/exports/runs/{run_id}/files/{bad}").status_code == 404


def test_the_zip_holds_the_run_files_unchanged_and_its_export_record(client, run_id):
    folder = _folder(run_id)
    a, data = _artifact(client, f"/api/v1/exports/runs/{run_id}/zip")
    assert a["kind"] == "export" and a["filename"] == safe_filename(f"{run_id}.zip") and a["meta"]["label"]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = sorted(z.namelist())
        expected = sorted(p.name for p in folder.iterdir() if p.is_file() and p.suffix != ".npz")
        assert names == sorted(expected + ["EXPORT.json"])
        for n in expected:
            assert z.read(n) == (folder / n).read_bytes(), n
        record = json.loads(z.read("EXPORT.json"))
    assert record["label"] == results.load_run(folder).classification.label
    assert {f["name"]: f["sha256"] for f in record["files"]} == {
        n: hashlib.sha256((folder / n).read_bytes()).hexdigest() for n in expected}
    again, _ = _artifact(client, f"/api/v1/exports/runs/{run_id}/zip")
    assert again["id"] == a["id"]                                    # deterministic archive, one artifact


def test_statistics_exports_are_the_recorded_summary_values(client, run_id):
    run = results.load_run(_folder(run_id))
    expected = statistics_rows(run)
    _, data = _artifact(client, f"/api/v1/exports/runs/{run_id}/statistics", format="json")
    body = json.loads(data)
    assert body["label"] == run.classification.label and body["rows"] == expected
    _, data = _artifact(client, f"/api/v1/exports/runs/{run_id}/statistics", format="csv")
    lines = data.decode("utf-8").splitlines()
    assert lines[0] == f"# {run.classification.label}"
    rows = list(csv.DictReader(lines[1:]))
    for row, exp in zip(rows, expected, strict=True):
        for key in ("coverage_fraction", "sinr_db_median", "rate_p5_bps"):
            assert (float(row[key]) if row[key] else None) == exp[key]
    summary = json.loads((_folder(run_id) / "summary.json").read_text(encoding="utf-8"))
    assert expected[1]["coverage_fraction"] == summary["results"]["nr_3500"]["network"]["coverage_fraction"]


def test_station_geojson_is_wgs84_through_the_scene_projection(client, run_id):
    run = results.load_run(_folder(run_id))
    _, data = _artifact(client, f"/api/v1/exports/runs/{run_id}/stations")
    body = json.loads(data)
    area = study_area(PROJECT_ROOT, run.manifest["area"]["name"])
    for f in body["features"]:
        p = f["properties"]
        (lon, lat), = to_wgs84(area, [p["x_m"]], [p["y_m"]])
        assert f["geometry"]["coordinates"] == pytest.approx([lon, lat], abs=1e-12)
    assert body["label"] == run.classification.label and "+proj=tmerc" in body["local_crs"]
    assert body["features"][0]["properties"]["carriers"] == [sc["id"] for sc in run.scenarios]


@pytest.mark.parametrize("masked", [True, False])
def test_geotiff_reads_back_bit_identical_with_the_grid_geometry_and_projection(client, run_id, masked):
    q = {"masked": str(masked).lower()}
    meta = client.get(f"/api/v1/runs/{run_id}/grids/c6g_8000/sinr_db/meta", params=q).json()
    api = client.get(f"/api/v1/runs/{run_id}/grids/c6g_8000/sinr_db", params=q).content
    a, tif = _artifact(client, f"/api/v1/exports/runs/{run_id}/geotiff/c6g_8000/sinr_db", **q)
    assert a["meta"]["api_sha256"] == meta["sha256"] and a["media_type"] == "image/tiff"
    ny, nx = meta["shape"]
    expected = np.frombuffer(api, dtype="<f4").reshape(ny, nx)
    with Image.open(io.BytesIO(tif)) as im:                         # independent reader
        pixels = np.asarray(im, dtype=np.float32)
        tags = dict(im.tag_v2)
    assert pixels[::-1].tobytes() == expected.tobytes()
    i, j, _, x, y, _ = tags[gt.MODEL_TIEPOINT]
    assert (i, j, x, y) == (0.0, ny - 1.0, meta["x0"], meta["y0"])
    assert tuple(tags[gt.MODEL_PIXEL_SCALE])[:2] == (meta["cell_size_m"], meta["cell_size_m"])
    keys = gt.decode_geokeys(tags[gt.GEO_KEY_DIRECTORY], tags[gt.GEO_DOUBLE_PARAMS], tags[gt.GEO_ASCII_PARAMS])
    assert CRS(gt.crs_from_geokeys(keys).proj_string()).equals(CRS(meta["crs"]["proj"]))
    assert keys[gt.PROJ_NAT_ORIGIN_LAT] == meta["crs"]["center_lat"] and keys[gt.PROJ_SCALE_AT_NAT_ORIGIN] == 1.0
    desc = json.loads(tags[gt.IMAGE_DESCRIPTION])
    assert desc["label"] and desc["api_sha256"] == meta["sha256"]


def test_figures_are_svg_and_high_resolution_png(client, run_id):
    a, svg = _artifact(client, f"/api/v1/exports/runs/{run_id}/figures/cdf-sinr_db", format="svg")
    assert svg.startswith(b"<?xml") and a["filename"].endswith(".svg") and a["media_type"] == "image/svg+xml"
    a, png = _artifact(client, f"/api/v1/exports/runs/{run_id}/figures/map-sinr_db", format="png", dpi=300)
    with Image.open(io.BytesIO(png)) as im:
        assert round(im.info["dpi"][0]) == 300
    assert client.post(f"/api/v1/exports/runs/{run_id}/figures/map-nothing", headers=H).status_code == 404
    assert client.post(f"/api/v1/exports/runs/{run_id}/figures/cdf-sinr_db", headers=H,
                       params={"dpi": 72}).status_code == 422


def test_exports_need_the_session_token(client, run_id):
    assert client.post(f"/api/v1/exports/runs/{run_id}/zip").status_code == 403


# ---------------------------------------------------------------- GlobalBuildingAtlas: never in an export
@pytest.fixture(params=[("osm+gba", GBA_RUN), ("osm+external", GBA_RUN_BY_PROVENANCE)],
                ids=["by-name", "by-provenance"])
def gba_client(tmp_path, monkeypatch, request):
    """A GBA run named as such, and one whose variant name says nothing: its dataset's height provenance decides."""
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "0")
    variant, run_id = request.param
    root, planted = gba_root(tmp_path, variant=variant, run_id=run_id)
    settings = Settings(root=root, data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        yield c, root, planted, run_id


def test_the_scan_finds_the_planted_gba_height_in_the_run_folder(gba_client):
    _, root, planted, run_id = gba_client
    ref = svc.gba_reference(root)
    folder = root / "outputs" / "runs" / "development" / run_id
    leaks = {p.name: svc.scan_text(p.read_text(encoding="utf-8"), ref, {})["leaks"]
             for p in folder.iterdir() if p.suffix in (".json", ".geojson", ".md")}
    assert leaks["manifest.json"] and leaks["sites.geojson"] and leaks["summary.md"]   # the positive control
    assert any(abs(float(x["value"]) - planted) < 1e-9 for x in leaks["manifest.json"])


def test_no_export_of_a_gba_run_holds_a_gba_height(gba_client):
    c, root, planted, run_id = gba_client
    ref = svc.gba_reference(root)
    base = f"/api/v1/exports/runs/{run_id}"
    cat = c.get(base).json()
    assert cat["gba_restricted"] and "CC BY-NC 4.0" in cat["gba_licence"]
    left = {f["name"] for f in cat["files"] if not f["exportable"]}
    assert {"manifest.json", "sites.geojson", "summary.md", "footprint_heights.png", "near_site_nr_3500.png"} <= left
    assert {"serving_site.png", "cells_nr_3500.csv"} & left == set()            # result figures and tables stay
    assert c.get(f"{base}/files/manifest.json").status_code == 409
    assert c.get(f"{base}/files/footprint_heights.png").status_code == 409
    texts = {}
    _, data = _artifact(c, f"{base}/zip")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert not left & set(z.namelist()) and "serving_site.png" in z.namelist()
        for n in z.namelist():
            if not n.endswith(".png"):
                texts[f"zip:{n}"] = z.read(n).decode("utf-8")
    for url, params in ((f"{base}/stations", {}), (f"{base}/statistics", {"format": "json"}),
                        (f"{base}/statistics", {"format": "csv"}), (f"{base}/report", {"lang": "en"}),
                        (f"{base}/report", {"lang": "ar"})):
        _, body = _artifact(c, url, **params)
        texts[f"{url}?{params}"] = body.decode("utf-8")
    report = c.get(f"/api/v1/runs/{run_id}/report", params={"lang": "en"}).text
    texts["GET report"] = report
    assert "serving_site.png" in report and "footprint_heights.png" not in report and "near_site" not in report
    for name, text in texts.items():
        assert svc.scan_text(text, ref, {})["leaks"] == [], name
        assert f"roof {planted:g} m" not in text and f'"roof_height_m": {planted!r}' not in text, name
    stations = json.loads(texts[f"{base}/stations?{{}}"])
    assert stations["redacted"]["fields"] == ["antenna_height_m", "roof_height_m"]
    assert all(f["properties"]["roof_height_m"] is None for f in stations["features"])


def test_the_scan_pairs_heights_with_their_own_record_only():
    # FIXTURE: invented ids and heights (no dataset value)
    ref = {"way/7": [11.11], "way/8": [23.45]}
    line = "- Stations: S2 rooftop on way/7 (roof 6 m), antenna 9 m at (1, 2)\n- Profile standard: 11 m cells"
    assert svc.scan_text(line, ref, {})["leaks"] == []                     # 11 m belongs to another record
    assert svc.scan_text("<li>S2 on way/7 (roof 11.1 m)</li>", ref, {})["leaks"][0]["value"] == "11.1"
    assert svc.scan_text("<li>S2 on way/7 (roof 11.1 m)</li>", ref, {"way/7": 11.1})["leaks"] == []  # its own height
    doc = json.dumps({"sites": [{"building_id": "way/8", "roof_height_m": 23.45, "antenna_height_m": 11.11}]})
    assert [x["field"] for x in svc.scan_text(doc, ref, {})["leaks"]] == ["roof_height_m"]
    assert svc.scan_text("GlobalBuildingAtlas (CC BY-NC 4.0)", ref, {})["mentions"] == 1
