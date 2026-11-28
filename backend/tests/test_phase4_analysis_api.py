"""Phase 4 Analysis API: comparison of runs (evidence (c): the metrics are the recorded run summaries) and the
scientific-validation records (categories apart; a MATLAB import never marks anything validated by itself).

Read-only on the real data; the MATLAB import that records a comparison runs on a copy of a case in a temporary
root.
"""

from __future__ import annotations

import io
import json
import shutil
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns.analysis import validation_scope as vs
from bns.app import evidence, results
from bns.runtime import PROJECT_ROOT
from bns_studio.main import create_app
from bns_studio.settings import Settings

H = {"x-csrf-token": TOKEN}
TR = "tr38901-tahrir_bab_al_sharqi_v2-osm-preview-20261126T130157Z"
CASE = "uma-tahrir_bab_al_sharqi_v2-osm"


def network_runs(runs, n=1, **like):
    out = [r for r in runs if r["kind"] == "multi_site" and not r["invalid"]
           and all(r.get(k) == v for k, v in like.items())]
    if len(out) < n:
        pytest.skip("not enough multi-site runs on this computer")
    return out


def load(run_id):
    return results.load_run(next((PROJECT_ROOT / "outputs" / "runs").glob(f"*/{run_id}")))


# ---------------------------------------------------------------- per run: evidence (c)
def test_the_band_table_is_the_recorded_run_summary(client, runs):
    for item in [r for r in runs if not r["invalid"]][:12]:
        body = client.get(f"/api/v1/analysis/runs/{item['run_id']}/bands").json()
        run = load(item["run_id"])
        assert [r["scenario_id"] for r in body["rows"]] == [sc["id"] for sc in run.scenarios]
        for row, sc in zip(body["rows"], run.scenarios, strict=True):
            s = run.scenario_summary(sc["id"])
            assert row["coverage"] == s.get("coverage_fraction")
            assert row["sinr_median_db"] == s.get("sinr_db_median")
            assert row["rate_p5_mbps"] == (None if s.get("rate_p5_bps") is None else s["rate_p5_bps"] / 1e6)
            assert row["candidate_6g"] == (row["generation"] == "6g")
        assert body["classification"]["result"] == run.classification.result


def test_the_sinr_cdf_floors_unreached_cells_and_the_rate_cdf_keeps_positive_rates(client, runs):
    item = network_runs(runs)[0]
    carrier = item["carriers"][0]["id"]
    run = load(item["run_id"])
    outdoor = run.outdoor.astype(bool)
    sinr = client.get(f"/api/v1/analysis/runs/{item['run_id']}/cdf/{carrier}/sinr_db").json()
    values = run.layer(carrier, "sinr_db")[outdoor]
    assert sinr["floored"] == int((~np.isfinite(values)).sum()) and sinr["f"][-1] == 1.0
    assert sinr["points"] == int(outdoor.sum()) and min(sinr["x"]) >= results.SINR_CDF_FLOOR_DB
    rate = client.get(f"/api/v1/analysis/runs/{item['run_id']}/cdf/{carrier}/rate_bps").json()
    zero = int((run.layer(carrier, "rate_bps")[outdoor] <= 0).sum())
    assert all(x > 0 for x in rate["x"]) and rate["dropped"] == zero
    assert client.get(f"/api/v1/analysis/runs/{item['run_id']}/cdf/{carrier}/path_gain_db").status_code == 404


def test_network_vs_each_site_alone_is_what_the_run_recorded(client, runs):
    found = [r for r in network_runs(runs) if r["sites"] > 1]
    if not found:
        pytest.skip("no multi-site run with more than one site")
    item = found[0]
    body = client.get(f"/api/v1/analysis/runs/{item['run_id']}/network").json()
    run = load(item["run_id"])
    assert body["available"] and body["sites"] == [s["candidate_id"] for s in run.sites]
    for c in body["carriers"]:
        r = run.summary["results"][c["carrier"]]
        assert c["network_coverage"] == r["network"]["coverage_fraction"]
        assert [a["coverage"] for a in c["sites_alone"]] == [None if a is None else a["coverage_fraction"]
                                                             for a in r["sites_alone"]]
        assert [g["coverage"] for g in c["growth"]] == [g["coverage_fraction"] for g in r["grown_in_given_order"]]
        assert c["additions_that_lowered_coverage"] == r["additions_that_lowered_coverage"]


# ---------------------------------------------------------------- across runs
def test_the_comparability_check_is_the_cores_and_names_every_difference(client, runs):
    items = network_runs(runs, 2)
    a, b = items[0]["run_id"], items[1]["run_id"]
    body = client.get("/api/v1/analysis/compare", params={"runs": f"{a},{b}"}).json()
    assert body["fields"] == list(results.COMPARABLE)
    pair = body["pairs"][0]
    assert pair["differences"] == results.differences(load(a), load(b))
    assert pair["comparable"] == (not pair["differences"]) and body["comparable"] == pair["comparable"]
    assert pair["same_sites"] == results.same_sites(load(a), load(b))
    for r in body["runs"]:
        assert [x["coverage"] for x in r["bands"]] == [x["coverage"] for x in evidence.band_table(load(r["run_id"]))]
    assert client.get("/api/v1/analysis/compare", params={"runs": a}).status_code == 422
    assert client.get("/api/v1/analysis/compare", params={"runs": f"{a},{a}"}).status_code == 422


def test_the_difference_layer_is_the_cores_and_refused_when_the_grids_differ(client, runs):
    items = network_runs(runs, 2)
    by_grid = {}
    for r in items:
        by_grid.setdefault(json.dumps(load(r["run_id"]).manifest["grid"], sort_keys=True), []).append(r)
    same = next((g for g in by_grid.values() if len(g) > 1 and
                 {c["id"] for c in g[0]["carriers"]} & {c["id"] for c in g[1]["carriers"]}), None)
    if same:
        a, b = same[0], same[1]
        carrier = sorted({c["id"] for c in a["carriers"]} & {c["id"] for c in b["carriers"]})[0]
        q = {"a": a["run_id"], "b": b["run_id"], "carrier_a": carrier, "carrier_b": carrier, "layer": "sinr_db"}
        meta = client.get("/api/v1/analysis/difference/meta", params=q).json()
        grid = np.frombuffer(client.get("/api/v1/analysis/difference", params=q).content, dtype="<f4")
        ra, rb = load(a["run_id"]), load(b["run_id"])
        expected = results.difference_map(ra.layer(carrier, "sinr_db"), rb.layer(carrier, "sinr_db"),
                                          ra.outdoor.astype(bool) & rb.outdoor.astype(bool))
        np.testing.assert_allclose(grid.reshape(meta["meta"]["shape"]), expected["values"].astype(np.float32))
        assert meta["info"]["limit"] == expected["limit"] and meta["info"]["finite"] == expected["finite"]
        bad = client.get("/api/v1/analysis/difference/meta", params={**q, "layer": "rate_bps"})
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "layer_not_comparable"
    if len(by_grid) > 1:
        g1, g2 = list(by_grid.values())[:2]
        q = {"a": g1[0]["run_id"], "b": g2[0]["run_id"], "carrier_a": g1[0]["carriers"][0]["id"],
             "carrier_b": g2[0]["carriers"][0]["id"], "layer": "sinr_db"}
        r = client.get("/api/v1/analysis/difference/meta", params=q)
        assert r.status_code == 409 and r.json()["error"]["code"] == "grids_differ"
    if not same and len(by_grid) < 2:
        pytest.skip("no pair of runs to compare cell by cell or with differing grids")


# ---------------------------------------------------------------- recorded analyses
def test_height_sensitivity_keeps_its_own_path_loss_criterion_and_note(client):
    body = client.get("/api/v1/analysis/height-sensitivity").json()
    found = evidence.height_sensitivity(PROJECT_ROOT)
    assert len(body["analyses"]) == len(found)
    for a, f in zip(body["analyses"], found, strict=True):
        assert "not the radio system's SINR coverage" in a["criterion"] and a["note"] == f["data"].get("note")
        assert [v["model"] for v in a["variants"]] == [v["model"]["name"] for v in f["data"]["variants"]]


def test_limitations_come_from_the_cores_catalogue_in_both_languages(client):
    items = client.get("/api/v1/analysis/limitations").json()["items"]
    assert len(items) == 7 and all(i["ar"] and i["en"] and i["ar"] != i["en"] for i in items)


def tmp_client(tmp_path, root):
    s = Settings(root=root, data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)
    return TestClient(create_app(s), base_url=f"http://127.0.0.1:{s.port}")


def test_a_recorded_sensitivity_analysis_gives_curves_with_its_own_reference_threshold(tmp_path):
    root = tmp_path / "root"
    folder = root / "outputs" / "runs" / "development" / "multi_site-x"
    folder.mkdir(parents=True)
    (root / "configs").mkdir()
    m = {"run_id": "multi_site-x", "kind": "multi_site", "created_utc": "2026-11-27T00:00:00+00:00", "sites": [],
         "grid": {}, "scenarios": [{"id": "nr_3500", "label": "5G", "frequency_hz": 3.5e9, "bandwidth_hz": 1e8}]}
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps({"results": {}}), encoding="utf-8")
    np.savez(folder / "network.npz", outdoor=np.ones((1, 1), bool))
    data = {"label": "Sensitivity Analysis", "loads": [1.0], "thresholds_db": [-10.0, 0.0],
            "sourced": {"threshold": [-10.0], "load": [1.0]},
            "results": {"nr_3500": [{"load": 1.0, "threshold_db": t, "all_sites": {"coverage": 0.9},
                                     "site_1_alone": {"coverage": 0.4}} for t in (-10.0, 0.0)]}}
    (folder / "sensitivity.json").write_text(json.dumps(data), encoding="utf-8")
    md = "# Sensitivity Analysis\n\n| a | b |\n|---|---|\n| 1 | 2 |\n"
    (folder / "sensitivity.md").write_text(md, encoding="utf-8")
    with tmp_client(tmp_path, root) as c:
        body = c.get("/api/v1/analysis/sensitivity").json()
    a = body["analyses"][0]
    assert a["run_id"] == "multi_site-x" and a["curves"][0]["reference_thresholds_db"] == [-10.0]
    assert a["markdown"][1] == {"kind": "table", "header": ["a", "b"], "rows": [["1", "2"]]}


# ---------------------------------------------------------------- validation
def test_the_engine_experiments_are_the_phase0_records(client):
    rows = client.get("/api/v1/validation/engine").json()["experiments"]
    assert rows == evidence.engine_experiments(PROJECT_ROOT) and [r["id"] for r in rows] == ["e1", "e2", "e3", "e4",
                                                                                              "e5"]


def test_recorded_notes_never_show_the_historical_approval_label(client):
    body = client.get("/api/v1/validation/records").json()
    text = json.dumps(body, ensure_ascii=False)
    assert "NOT APPROVED FOR RESEARCH" not in text
    if (PROJECT_ROOT / "outputs" / "runs" / "convergence").exists():
        assert body["convergence"] and body["convergence"][0]["blocks"][0]["kind"] == "heading"


def test_tr38901_figure_data_is_the_recorded_cells(client):
    folder = PROJECT_ROOT / "outputs" / "validation" / TR
    if not folder.exists():
        pytest.skip("no TR 38.901 comparison on this computer")
    body = client.get(f"/api/v1/validation/tr38901/{TR}/cells").json()
    lines = [ln for ln in (folder / "cells.csv").read_text(encoding="utf-8").splitlines()[2:] if ln]
    assert sum(len(g["d2d_m"]) for g in body["groups"]) == len(lines)
    assert client.get("/api/v1/validation/tr38901/tr38901-none/cells").status_code == 404


def test_every_run_has_its_scope_and_none_is_validated_without_its_own_evidence(client, runs):
    body = client.get("/api/v1/validation/scopes").json()
    assert {r["run_id"] for r in body["runs"]} == {r.path.name for r in results.list_runs(PROJECT_ROOT)}
    for row in body["runs"][:10]:
        run = load(row["run_id"])
        assert row["key"] == vs.key(vs.from_manifest(run.manifest))
        assert row["recorded_validation"] == run.classification.validation
        if row["validated"]:                                   # only with evidence for exactly this scope
            assert row["matlab_same_scope"] and row["convergence_same_scope"]
    one = client.get(f"/api/v1/validation/scopes/{body['runs'][0]['run_id']}").json()
    assert one["key"] == body["runs"][0]["key"]


def test_the_matlab_package_is_built_in_a_temporary_folder_and_matches_the_committed_case(client):
    folder = PROJECT_ROOT / "outputs" / "validation" / TR
    committed = PROJECT_ROOT / "validation" / "matlab" / CASE
    if not folder.exists() or not committed.exists():
        pytest.skip("no TR 38.901 comparison or MATLAB case on this computer")
    before = sorted((p.name, p.stat().st_mtime_ns) for p in committed.iterdir())
    r = client.post("/api/v1/validation/matlab/export", json={"folder": TR}, headers=H)
    if r.status_code == 409:
        pytest.skip("the comparison's traces are not in this computer's cache")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(z.namelist()) == sorted(f"{CASE}/{n}" for n in ("README.md", "case.json", "receivers.csv",
                                                                   "run_case.m", "scene.stl"))
    assert z.read(f"{CASE}/scene.stl") == (committed / "scene.stl").read_bytes()
    new = z.read(f"{CASE}/receivers.csv").decode("utf-8").splitlines()
    old = (committed / "receivers.csv").read_text(encoding="utf-8").splitlines()
    assert new[1:] == old[1:]                                  # only the label line names today's classification
    assert "NOT APPROVED" not in new[0]
    assert sorted((p.name, p.stat().st_mtime_ns) for p in committed.iterdir()) == before
    assert client.post("/api/v1/validation/matlab/export", json={"folder": "tr38901-none"}, headers=H).status_code \
        == 404


def matlab_results(case_dir, offset_db=0.5):
    rx = [ln.split(",") for ln in (case_dir / "receivers.csv").read_text(encoding="utf-8").splitlines()[2:] if ln]
    spec = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    lines = ["id,frequency_hz,matlab_pathloss_db,matlab_rays"]
    for k, (_band, f) in enumerate(zip(spec["bands"], spec["frequencies_hz"], strict=True)):
        lines += [f"{r[0]},{f},{float(r[6 + k]) + offset_db:.2f},4" for r in rx]
    return "\n".join(lines) + "\n"


def test_imported_matlab_results_are_compared_by_the_core_and_mark_nothing_validated(client, tmp_path):
    committed = PROJECT_ROOT / "validation" / "matlab" / CASE
    if not committed.exists():
        pytest.skip("no MATLAB case on this computer")
    text = matlab_results(committed)
    r = client.post(f"/api/v1/validation/matlab/{CASE}/compare", files={"file": ("matlab_results.csv", text)},
                    data={"record": "false"}, headers=H)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["b1"]["passes"] and not body["recorded"] and "marks nothing validated" in body["statement"]
    assert body["comparison"]["nr_3500_LOS"]["median_db"] == pytest.approx(0.5, abs=0.006)
    assert not (committed / "comparison.json").exists()        # nothing written without record=true
    bad = client.post(f"/api/v1/validation/matlab/{CASE}/compare", files={"file": ("x.csv", "id,frequency_hz\n")},
                      headers=H)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "results_invalid"
    for name in ("no-such-case", "a..b", "UPPER"):
        assert client.post(f"/api/v1/validation/matlab/{name}/compare", files={"file": ("x.csv", text)},
                           headers=H).status_code == 404

    # recording: on a copy of the case in a temporary root, never in the repository
    root = tmp_path / "root"
    shutil.copytree(committed, root / "validation" / "matlab" / CASE)
    (root / "configs").mkdir(parents=True)
    shutil.copy(PROJECT_ROOT / "configs" / "approvals.yaml", root / "configs" / "approvals.yaml")
    with tmp_client(tmp_path, root) as c:
        rec = c.post(f"/api/v1/validation/matlab/{CASE}/compare", files={"file": ("matlab_results.csv", text)},
                     data={"record": "true"}, headers=H)
        assert rec.status_code == 200 and rec.json()["recorded"]
        case = root / "validation" / "matlab" / CASE
        assert json.loads((case / "comparison.json").read_text(encoding="utf-8")) == rec.json()["comparison"]
        assert (case / "matlab_results.csv").read_text(encoding="utf-8") == text
        again = c.post(f"/api/v1/validation/matlab/{CASE}/compare", files={"file": ("m.csv", text)},
                       data={"record": "true"}, headers=H)
        assert again.status_code == 409 and again.json()["error"]["code"] == "comparison_exists"
        listed = c.get("/api/v1/validation").json()["matlab"][0]
        assert listed["status"] == "compared" and listed["meets_b1"] is True
