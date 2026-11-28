from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest

from bns.app import results
from bns.runtime import PROJECT_ROOT
from bns_studio.migration.discover import discover

RUNS = PROJECT_ROOT / "outputs" / "runs"


def _folder(run_id: str):
    return next(p for p in (RUNS / m / run_id for m in ("research", "development")) if p.exists())


def _npz(run_id: str):
    run = results.load_run(_folder(run_id))
    with np.load(run.path / results.ARRAYS[run.kind]) as z:
        return {k: z[k] for k in z.files}


def test_list_runs_reports_every_complete_run_with_its_classification(client, runs):
    expected = results.list_runs(PROJECT_ROOT)
    assert [r["run_id"] for r in runs] == [r.path.name for r in expected]
    for item, run in zip(runs, expected, strict=True):
        assert item["classification"]["label"] == run.classification.label
        assert item["source"] == ("workspace" if run.manifest.get("source") == "workspace" else "script")
        assert item["invalid"] == bool(run.invalid)
    assert {r["manifest_generation"] for r in runs} <= {"workspace-mixed", "workspace", "classified",
                                                         "pre-classification"}


def test_incomplete_run_folders_are_listed_as_found(client):
    body = client.get("/api/v1/runs/incomplete").json()
    found = discover(PROJECT_ROOT).incomplete_runs
    assert [b["path"] for b in body] == [f["path"] for f in found]
    for b in body:
        folder = PROJECT_ROOT / b["path"]
        assert not (folder / "manifest.json").exists()
        assert b["files_present"] == sorted(p.name for p in folder.iterdir() if p.is_file())


def test_every_manifest_generation_and_kind_gives_a_summary(client, runs):
    seen = {}
    for r in runs:
        seen.setdefault((r["kind"], r["manifest_generation"]), r["run_id"])
    for (kind, _), run_id in seen.items():
        body = client.get(f"/api/v1/runs/{run_id}").json()
        assert body["kind"] == kind and body["carriers"], run_id
        assert all(s["lon"] is not None for s in body["stations"])
        manifest = json.loads((_folder(run_id) / "manifest.json").read_text(encoding="utf-8"))
        if not manifest.get("sector_bearings_deg") and not manifest.get("stations"):
            # older runs: bearings are not reinterpreted from their yaw convention
            assert all(s["sector_bearings_deg"] is None for s in body["stations"])
        recorded = manifest.get("sectors_per_site") or (manifest.get("site") or {}).get("sectors")
        if recorded and not manifest.get("stations"):
            assert body["stations"][0]["antennas"] == recorded


def test_a_workspace_run_describes_its_design_and_generations(client, mixed_run):
    run_id = mixed_run["run_id"]
    body = client.get(f"/api/v1/runs/{run_id}").json()
    manifest = json.loads((_folder(run_id) / "manifest.json").read_text(encoding="utf-8"))
    design = manifest["experiment"]["config"]["stations"]
    assert [s["station_id"] for s in body["stations"]] == [d["station_id"] for d in design]
    for s, d in zip(body["stations"], design, strict=True):
        assert s["carriers_mode"] == ("all" if d.get("carriers") is None else "explicit")
        assert abs(s["lon"] - 44.4085) < 0.02 and abs(s["lat"] - 33.328) < 0.02
    assert {g["generation"] for g in body["generations"]} == set(json.loads(
        (_folder(run_id) / "summary.json").read_text(encoding="utf-8"))["generations"])
    first = body["carriers"][0]
    summary = json.loads((_folder(run_id) / "summary.json").read_text(encoding="utf-8"))
    assert first["network"]["coverage_fraction"] == summary["results"][first["id"]]["network"]["coverage_fraction"]
    assert "sinr_db" in first["layers"] and not any(x.startswith("alone") for x in first["layers"])


def test_a_grid_is_the_recorded_array_bit_exact_after_the_float32_cast(client, mixed_run):
    run_id = mixed_run["run_id"]
    cid = mixed_run["carriers"][0]["id"]
    meta = client.get(f"/api/v1/runs/{run_id}/grids/{cid}/sinr_db/meta").json()
    r = client.get(f"/api/v1/runs/{run_id}/grids/{cid}/sinr_db")
    assert r.status_code == 200 and r.headers["content-type"] == "application/octet-stream"
    ny, nx = meta["shape"]
    assert len(r.content) == ny * nx * 4 == meta["bytes"]
    assert hashlib.sha256(r.content).hexdigest() == r.headers["x-grid-sha256"] == meta["sha256"]
    assert r.headers["x-grid-shape"] == f"{ny},{nx}" and "max-age=3600" in r.headers["cache-control"]
    grid = np.frombuffer(r.content, dtype="<f4").reshape(ny, nx)
    arrays = _npz(run_id)
    recorded, outdoor = arrays[f"{cid}_sinr_db"], arrays["outdoor"]
    j, i = np.argwhere(outdoor & np.isfinite(recorded))[0]
    assert grid[j, i].tobytes() == np.float32(recorded[j, i]).tobytes()
    assert np.array_equal(grid[outdoor], recorded[outdoor].astype(np.float32))
    assert np.isnan(grid[~outdoor]).all()                 # masked: indoor cells
    assert not np.isnan(recorded).any()                   # what the meta's nodata text states
    assert meta["x0"] == arrays["x"][0] and meta["y0"] == arrays["y"][0] and arrays["y"][1] > arrays["y"][0]
    finite = recorded[outdoor & np.isfinite(recorded)].astype(np.float32)
    assert meta["value_range"] == {"min": float(finite.min()), "max": float(finite.max())}


def test_unmasked_grids_keep_the_recorded_indoor_values(client, mixed_run):
    run_id, cid = mixed_run["run_id"], mixed_run["carriers"][0]["id"]
    r = client.get(f"/api/v1/runs/{run_id}/grids/{cid}/sinr_db?masked=false")
    arrays = _npz(run_id)
    ny, nx = arrays["outdoor"].shape
    grid = np.frombuffer(r.content, dtype="<f4").reshape(ny, nx)
    assert np.array_equal(grid, arrays[f"{cid}_sinr_db"].astype(np.float32))


def test_integer_and_boolean_layers_become_float32(client, mixed_run):
    run_id, cid = mixed_run["run_id"], mixed_run["carriers"][0]["id"]
    arrays = _npz(run_id)
    outdoor = arrays["outdoor"]
    for layer in ("serving_site", "covered"):
        meta = client.get(f"/api/v1/runs/{run_id}/grids/{cid}/{layer}/meta").json()
        grid = np.frombuffer(client.get(f"/api/v1/runs/{run_id}/grids/{cid}/{layer}").content, "<f4")
        grid = grid.reshape(meta["shape"])
        assert np.array_equal(grid[outdoor], arrays[f"{cid}_{layer}"][outdoor].astype(np.float32))
    assert meta["source_dtype"] == "bool"
    serving = client.get(f"/api/v1/runs/{run_id}/grids/{cid}/serving_site/meta").json()
    assert serving["index_labels"] and "-1 = not served" in serving["nodata"]


def test_generation_layers_are_served_under_their_generation(client, mixed_run):
    run_id = mixed_run["run_id"]
    gen = client.get(f"/api/v1/runs/{run_id}").json()["generations"][0]
    meta = client.get(f"/api/v1/runs/{run_id}/grids/{gen['grid_carrier']}/serving_carrier/meta").json()
    assert meta["key"] == f"{gen['grid_carrier']}_serving_carrier"
    assert meta["index_labels"] == gen["carriers"]
    grid = np.frombuffer(client.get(f"/api/v1/runs/{run_id}/grids/{gen['grid_carrier']}/sinr_db").content, "<f4")
    arrays = _npz(run_id)
    assert np.array_equal(grid.reshape(arrays["outdoor"].shape)[arrays["outdoor"]],
                          arrays[f"{gen['grid_carrier']}_sinr_db"][arrays["outdoor"]].astype(np.float32))


def test_grid_corners_frame_the_area_in_maplibre_order(client, mixed_run):
    run_id, cid = mixed_run["run_id"], mixed_run["carriers"][0]["id"]
    meta = client.get(f"/api/v1/runs/{run_id}/grids/{cid}/sinr_db/meta").json()
    (tl, tr, br, bl) = meta["corners_wgs84"]
    for lon, lat in meta["corners_wgs84"]:
        assert abs(lon - meta["crs"]["center_lon"]) < 0.02 and abs(lat - meta["crs"]["center_lat"]) < 0.02
    assert tl[1] > bl[1] and tr[1] > br[1] and tr[0] > tl[0] and br[0] > bl[0]
    assert meta["crs"]["proj"].startswith("+proj=tmerc") and meta["row_order"] == "south_to_north"


def test_outdoor_mask_is_uint8_in_the_same_row_order(client, mixed_run):
    run_id = mixed_run["run_id"]
    r = client.get(f"/api/v1/runs/{run_id}/grids/outdoor")
    outdoor = _npz(run_id)["outdoor"]
    assert r.headers["x-grid-dtype"] == "uint8"
    assert r.headers["x-grid-shape"] == f"{outdoor.shape[0]},{outdoor.shape[1]}"
    assert hashlib.sha256(r.content).hexdigest() == r.headers["x-grid-sha256"]
    assert np.array_equal(np.frombuffer(r.content, np.uint8).reshape(outdoor.shape), outdoor.astype(np.uint8))


def test_an_unchanged_grid_answers_304(client, mixed_run):
    url = f"/api/v1/runs/{mixed_run['run_id']}/grids/{mixed_run['carriers'][0]['id']}/sinr_db"
    tag = client.get(url).headers["etag"]
    assert client.get(url, headers={"If-None-Match": tag}).status_code == 304


def test_distributions_are_the_comparison_cdf_of_the_outdoor_cells(client, mixed_run):
    # Phase 4 review: the comparison's rule (bns.app.results.comparison_cdf), as Analysis draws it
    run_id, cid = mixed_run["run_id"], mixed_run["carriers"][0]["id"]
    arrays = _npz(run_id)
    for metric in ("sinr_db", "rx_power_dbm", "rate_bps"):
        body = client.get(f"/api/v1/runs/{run_id}/distributions/{cid}/{metric}").json()
        values = arrays[f"{cid}_{metric}"][arrays["outdoor"]]
        ref = results.comparison_cdf(values, metric)
        x, f = ref["x"], ref["f"]
        assert body["finite_cells"] == int(np.isfinite(values).sum())
        assert body["non_finite_cells"] == int((~np.isfinite(values)).sum())
        assert body["finite_cells"] + body["non_finite_cells"] == body["outdoor_cells"] == int(arrays["outdoor"].sum())
        assert (body["points"], body["floored"], body["dropped"]) == (x.size, ref["floored"], ref["dropped"])
        assert len(body["x"]) <= 512 and body["x"][0] == x[0] and body["x"][-1] == x[-1] and body["f"][-1] == f[-1]
        assert all(a <= b for a, b in zip(body["x"], body["x"][1:], strict=False))
        for xv, fv in zip(body["x"], body["f"], strict=True):        # every returned point lies on the full CDF
            k = int(np.searchsorted(f, fv - 1e-12))
            assert x[k] == xv and f[k] == fv
    assert client.get(f"/api/v1/runs/{run_id}/distributions/{cid}/covered").status_code == 404


def test_the_report_is_the_printable_html(client, mixed_run):
    run_id = mixed_run["run_id"]
    en = client.get(f"/api/v1/runs/{run_id}/report?lang=en")
    assert en.status_code == 200 and en.headers["content-type"].startswith("text/html")
    assert run_id in en.text and "dir='ltr'" in en.text
    assert "frame-ancestors 'self'" in en.headers["content-security-policy"]
    ar = client.get(f"/api/v1/runs/{run_id}/report?lang=ar")
    assert "dir='rtl'" in ar.text
    assert client.get(f"/api/v1/runs/{run_id}/report?lang=fr").status_code == 422


@pytest.mark.parametrize("bad", ["..", "%2e%2e", "..%5Cconfigs", "%2e%2e%5cconfigs", "..%2Fconfigs",
                                 "a%5C..%5C..%5Cconfigs", "no-such-run", "%00"])
def test_traversal_and_unknown_runs_answer_404(client, bad):
    for url in (f"/api/v1/runs/{bad}", f"/api/v1/runs/{bad}/grids/outdoor", f"/api/v1/runs/{bad}/report"):
        r = client.get(url)
        assert r.status_code == 404, url
        assert set(r.json()["error"]) == {"code", "message", "details"}


@pytest.mark.parametrize("carrier,layer", [("..", "sinr_db"), ("%2e%2e", "sinr_db"), ("lte_1800", ".."),
                                           ("lte_1800", "%2e%2e"), ("nr", "3500_sinr_db"), ("lte_1800", "outdoor"),
                                           ("lte_1800%5C..", "sinr_db"), ("generation_9g", "sinr_db")])
def test_carrier_and_layer_are_validated(client, mixed_run, carrier, layer):
    r = client.get(f"/api/v1/runs/{mixed_run['run_id']}/grids/{carrier}/{layer}/meta")
    assert r.status_code == 404
