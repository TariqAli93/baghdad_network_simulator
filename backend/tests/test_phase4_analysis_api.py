"""Phase 4 Analysis API: comparison of runs (evidence (c): the metrics are the recorded run summaries) and the
scientific-validation records (categories apart; a MATLAB import never marks anything validated by itself).

Read-only on the real data; the MATLAB import that records a comparison runs on a copy of a case in a temporary
root.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import sys
import threading
import time
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns.analysis import readiness
from bns.analysis import validation_scope as vs
from bns.app import evidence, results
from bns.runtime import PROJECT_ROOT
from bns.validation import matlab_case as mc
from bns_studio.errors import ApiError
from bns_studio.main import create_app
from bns_studio.services import analysis as an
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
        key = json.dumps([r["area"], load(r["run_id"]).manifest["grid"]], sort_keys=True)     # one area, one grid
        by_grid.setdefault(key, []).append(r)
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
    # two grids of one area (runs of different areas are refused earlier, as areas_differ: the next test)
    pair = next(((g1, g2) for i, g1 in enumerate(by_grid.values()) for g2 in list(by_grid.values())[i + 1:]
                 if g1[0]["area"] == g2[0]["area"]), None)
    if pair:
        g1, g2 = pair
        q = {"a": g1[0]["run_id"], "b": g2[0]["run_id"], "carrier_a": g1[0]["carriers"][0]["id"],
             "carrier_b": g2[0]["carriers"][0]["id"], "layer": "sinr_db"}
        r = client.get("/api/v1/analysis/difference/meta", params=q)
        assert r.status_code == 409 and r.json()["error"]["code"] == "grids_differ"
    if not same and not pair:
        pytest.skip("no pair of runs to compare cell by cell or with differing grids in one area")


def test_two_areas_with_an_identical_grid_description_are_never_differenced(tmp_path):
    root = tmp_path / "root"
    (root / "configs").mkdir(parents=True)
    grid = {"center_xy": [0, 0], "size_xy": [50, 50], "cell_size_m": 25.0, "height_m": 1.5}
    for name, area in (("multi_site-a", "x"), ("multi_site-b", "y")):
        folder = root / "outputs" / "runs" / "development" / name
        folder.mkdir(parents=True)
        m = {"run_id": name, "kind": "multi_site", "sites": [], "grid": grid, "area": {"name": area, "variant": "v"},
             "scenarios": [{"id": "nr_3500", "label": "5G", "frequency_hz": 3.5e9, "bandwidth_hz": 1e8}]}
        (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        (folder / "summary.json").write_text(json.dumps({"results": {}}), encoding="utf-8")
        np.savez(folder / "network.npz", outdoor=np.ones((2, 2), bool), nr_3500_sinr_db=np.zeros((2, 2)))
    with tmp_client(tmp_path, root) as c:
        r = c.get("/api/v1/analysis/difference/meta", params={"a": "multi_site-a", "b": "multi_site-b",
                                                               "carrier_a": "nr_3500", "carrier_b": "nr_3500"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "areas_differ"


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


def test_the_matlab_package_is_built_in_a_temporary_folder_and_names_its_checksum(client):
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
    name = f"{CASE}-20261126t130157z-100pc"                       # source comparison and size in the name
    assert sorted(z.namelist()) == sorted(f"{name}/{n}" for n in ("README.md", "case.json", "receivers.csv",
                                                                   "run_case.m", "scene.stl"))
    stl = z.read(f"{name}/scene.stl")
    assert stl[80:] == (committed / "scene.stl").read_bytes()[80:] and stl[:80].rstrip() == name.encode()  # header
    new = z.read(f"{name}/receivers.csv").decode("utf-8").splitlines()
    old = (committed / "receivers.csv").read_text(encoding="utf-8").splitlines()
    assert new[1:] == old[1:]                                  # only the label line names today's classification
    assert "NOT APPROVED" not in new[0]
    checksum = hashlib.sha256(z.read(f"{name}/receivers.csv") + z.read(f"{name}/case.json")).hexdigest()
    script = z.read(f"{name}/run_case.m").decode("utf-8")
    assert f'pkg = "{checksum}";' in script and "'package_sha256'" in script
    assert sorted((p.name, p.stat().st_mtime_ns) for p in committed.iterdir()) == before
    assert client.post("/api/v1/validation/matlab/export", json={"folder": "tr38901-none"}, headers=H).status_code \
        == 404


def matlab_results(case_dir, offset_db=0.5, package=None, value=None, repeat=1):
    """Results as run_case.m writes them: the case's Sionna values + offset (or `value` everywhere)."""
    rx = [ln.split(",") for ln in (case_dir / "receivers.csv").read_text(encoding="utf-8").splitlines()[2:] if ln]
    spec = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    lines = ["id,frequency_hz,matlab_pathloss_db,matlab_rays" + (",package_sha256" if package else "")]
    for k, (_band, f) in enumerate(zip(spec["bands"], spec["frequencies_hz"], strict=True)):
        for r in rx:
            pl = value if value is not None else f"{float(r[6 + k]) + offset_db:.2f}"
            lines += [f"{r[0]},{f},{pl},4" + (f",{package}" if package else "")] * repeat
    return "\n".join(lines) + "\n"


def post(c, case, text, record):
    return c.post(f"/api/v1/validation/matlab/{case}/compare", files={"file": ("matlab_results.csv", text)},
                  data={"record": "true" if record else "false"}, headers=H)


def test_results_of_the_old_package_are_compared_but_never_recorded(client, tmp_path):
    committed = PROJECT_ROOT / "validation" / "matlab" / CASE
    if not committed.exists():
        pytest.skip("no MATLAB case on this computer")
    text = matlab_results(committed)
    r = post(client, CASE, text, False)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["b1"]["passes"] and not body["recorded"] and not body["package_verified"]
    assert "marks nothing validated" in body["statement"] and body["source_run"].startswith("outputs/validation/")
    assert body["comparison"]["nr_3500_LOS"]["median_db"] == pytest.approx(0.5, abs=0.006)
    assert not (committed / "comparison.json").exists()        # nothing written without record=true
    refused = post(client, CASE, text, True)                   # no package checksum: never recorded
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "package_unverified"
    assert not (committed / "comparison.json").exists() and not (committed / "matlab_results.csv").exists()
    for name in ("no-such-case", "a..b", "UPPER"):
        assert post(client, name, text, False).status_code == 404


@pytest.mark.parametrize("value, status", [("NAN", 200), ("-nan", 422), ("inf", 422), ("Infinity", 422)])
def test_non_finite_matlab_values_never_pass_b1(client, value, status):
    committed = PROJECT_ROOT / "validation" / "matlab" / CASE
    if not committed.exists():
        pytest.skip("no MATLAB case on this computer")
    r = post(client, CASE, matlab_results(committed, value=value), False)
    assert r.status_code == status, r.text
    if status == 200:                                          # NaN is "not reached": no data, B1 fails
        body = r.json()
        assert not body["b1"]["passes"] and set(body["b1"]["failing"]) == {"nr_3500_LOS", "nr_28000_LOS"}
        json.dumps(body["comparison"], allow_nan=False)
    else:
        assert r.json()["error"]["code"] == "results_invalid"


@pytest.mark.parametrize("text_of, reason", [
    (lambda case: "", "empty"),
    (lambda case: matlab_results(case, repeat=2), "more than once"),
    (lambda case: "\n".join(matlab_results(case).splitlines()[:-1]) + "\n", "missing"),
])
def test_empty_duplicated_or_partial_results_are_refused(client, text_of, reason):
    committed = PROJECT_ROOT / "validation" / "matlab" / CASE
    if not committed.exists():
        pytest.skip("no MATLAB case on this computer")
    r = post(client, CASE, text_of(committed), False)
    assert r.status_code == 422 and reason in r.json()["error"]["message"]


@pytest.fixture
def new_package(tmp_path):
    """A package exported by the core into a temporary root (5 receivers per class), with the B1 tolerance."""
    folder = PROJECT_ROOT / "outputs" / "validation" / TR
    if not folder.exists():
        pytest.skip("no TR 38.901 comparison on this computer")
    root = tmp_path / "root"
    (root / "configs").mkdir(parents=True)
    shutil.copy(PROJECT_ROOT / "configs" / "approvals.yaml", root / "configs" / "approvals.yaml")
    try:
        case = mc.export_case(PROJECT_ROOT, folder, root / "validation" / "matlab", "UMa", 5)
    except FileNotFoundError:
        pytest.skip("the comparison's traces are not in this computer's cache")
    return root, case


def test_verified_results_are_recorded_once_and_never_overwritten(tmp_path, new_package):
    root, case = new_package
    text = matlab_results(case, package=mc.package_checksum(case))
    with tmp_client(tmp_path, root) as c:
        other = post(c, case.name, matlab_results(case, package="0" * 64), True)
        assert other.status_code == 422 and "another package" in other.json()["error"]["message"]
        rec = post(c, case.name, text, True)
        assert rec.status_code == 200 and rec.json()["recorded"] and rec.json()["package_verified"]
        assert json.loads((case / "comparison.json").read_text(encoding="utf-8")) == rec.json()["comparison"]
        assert (case / "matlab_results.csv").read_text(encoding="utf-8") == text
        again = post(c, case.name, text, True)
        assert again.status_code == 409 and again.json()["error"]["code"] == "comparison_exists"
        listed = next(m for m in c.get("/api/v1/validation").json()["matlab"] if m["case"] == case.name)
        assert listed["status"] == "compared" and listed["meets_b1"] is True


def test_an_existing_results_file_alone_refuses_recording(tmp_path, new_package):
    root, case = new_package
    (case / "matlab_results.csv").write_text("kept", encoding="utf-8")
    text = matlab_results(case, package=mc.package_checksum(case))
    with tmp_client(tmp_path, root) as c:
        r = post(c, case.name, text, True)
    assert r.status_code == 409 and r.json()["error"]["details"]["files"] == ["matlab_results.csv"]
    assert (case / "matlab_results.csv").read_text(encoding="utf-8") == "kept"
    assert not (case / "comparison.json").exists()


def test_recorded_nan_results_leave_the_matlab_indicator_pending(tmp_path, new_package):
    root, case = new_package
    an.matlab_compare(root, case.name, matlab_results(case, package=mc.package_checksum(case), value="NAN"), True)
    found = [e for e in readiness.matlab_evidence(root) if e["case"] == case.name]
    assert found and not found[0]["passes"]


def test_concurrent_recordings_write_one_comparison(new_package):
    root, case = new_package
    text = matlab_results(case, package=mc.package_checksum(case))
    barrier, outcomes = threading.Barrier(4), []

    def save():
        barrier.wait()
        try:
            outcomes.append(an.matlab_compare(root, case.name, text, True)["recorded"])
        except ApiError as exc:
            outcomes.append(exc.code)

    threads = [threading.Thread(target=save) for _ in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert outcomes.count(True) == 1 and all(o in (True, "comparison_exists", "busy") for o in outcomes)
    assert not list(case.glob("*.part"))


def test_another_process_holding_the_case_lock_refuses_recording(new_package, monkeypatch):
    root, case = new_package
    ready = root / "holding"
    code = ("import sys, time; from pathlib import Path; from bns_studio.migration.lock import import_lock\n"
            "with import_lock(Path(sys.argv[1])):\n    Path(sys.argv[2]).write_text('x')\n    time.sleep(20)\n")
    holder = subprocess.Popen([sys.executable, "-c", code, str(an.lock_base(root, case.name)), str(ready)])
    try:
        deadline = time.monotonic() + 20
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert ready.exists()
        monkeypatch.setattr(an, "LOCK_WAIT_SECONDS", 0.3)
        with pytest.raises(ApiError) as err:
            an.matlab_compare(root, case.name, matlab_results(case, package=mc.package_checksum(case)), True)
        assert err.value.code == "busy" and not (case / "comparison.json").exists()
    finally:
        holder.kill()
        holder.wait()
