"""Phase 4 review (major 4): one CDF definition for a run, whoever draws it. Every distribution endpoint (a run's, an
evaluation's) uses bns.app.results.comparison_cdf: SINR with the cells no path reached at the floor (counted as
floored), rates positive only for the logarithmic axis (counted as dropped), and says what the share is of. The Studio
and Analysis give the same CDF of the same run."""

from __future__ import annotations

import numpy as np
import pytest
from studio_data import TOKEN

from bns.app import results
from bns.runtime import PROJECT_ROOT
from bns_studio.api import runs as runs_api

H = {"x-csrf-token": TOKEN}
DEMO_RUN = ("multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-"
            "20261127T162816Z")
# the measured case of the review: its c6g_15000 leaves 161 of 3,826 outdoor cells unreached
STUDY_RUN = ("multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-"
             "20261127T152310Z")


def _run(name=STUDY_RUN):
    found = [p for p in (PROJECT_ROOT / "outputs" / "runs").glob(f"*/{name}") if (p / "manifest.json").is_file()]
    if not found:
        pytest.skip("the study run is not on this computer")
    return results.load_run(found[0])


def test_unreached_cells_enter_the_sinr_cdf_at_the_floor_and_are_counted():
    outdoor = np.array([[True, True, True], [True, True, False]])
    sinr = np.array([[-np.inf, 3.0, -np.inf], [10.0, 0.0, -np.inf]])
    d = runs_api.distribution("r", "c", "sinr_db", outdoor, sinr)
    assert d.outdoor_cells == 5 and d.finite_cells == 3 and d.non_finite_cells == 2
    assert (d.floored, d.dropped, d.points, d.denominator, d.share_of) == (2, 0, 5, 5, "outdoor")
    assert d.x == [results.SINR_CDF_FLOOR_DB, results.SINR_CDF_FLOOR_DB, 0.0, 3.0, 10.0]
    assert d.f == [0.2, 0.4, 0.6, 0.8, 1.0]
    assert "dB" in d.rule and "comparison_cdf" in d.method
    rate = runs_api.distribution("r", "c", "rate_bps", outdoor, np.array([[0.0, 5e6, 1.0], [2e6, 0.0, 9e9]]))
    # positive rates only, each keeping its share of every cell with a value (the curve starts at 2 of 5 cells)
    assert (rate.floored, rate.dropped, rate.points, rate.denominator) == (0, 2, 3, 5)
    assert rate.x == [1.0, 2e6, 5e6] and rate.f == [0.6, 0.8, 1.0]


def test_the_studio_and_analysis_draw_the_same_cdf_of_a_run(client):
    run = _run()
    outdoor = run.outdoor
    for carrier in [sc["id"] for sc in run.scenarios]:
        for metric in ("sinr_db", "rate_bps"):
            studio = client.get(f"/api/v1/runs/{STUDY_RUN}/distributions/{carrier}/{metric}").json()
            analysis = client.get(f"/api/v1/analysis/runs/{STUDY_RUN}/cdf/{carrier}/{metric}").json()
            assert (studio["x"], studio["f"]) == (analysis["x"], analysis["f"]), (carrier, metric)
            assert (studio["floored"], studio["dropped"]) == (analysis["floored"], analysis["dropped"])
            values = np.asarray(run.layer(carrier, metric), dtype=float)[outdoor]
            ref = results.comparison_cdf(values, metric)
            assert studio["points"] == int(ref["x"].size) and studio["rule"] == ref["rule"]
    # the measured case: c6g_15000 leaves outdoor cells unreached; they are floored, not left out
    d = client.get(f"/api/v1/runs/{STUDY_RUN}/distributions/c6g_15000/sinr_db").json()
    unreached = int((~np.isfinite(np.asarray(run.layer("c6g_15000", "sinr_db"), float)[outdoor])).sum())
    assert (unreached, d["outdoor_cells"]) == (161, 3826)
    assert d["floored"] == unreached and d["outdoor_cells"] == int(outdoor.sum())
    assert d["denominator"] == d["outdoor_cells"] and d["share_of"] == "outdoor"
    v = np.asarray(run.layer("c6g_15000", "sinr_db"), float)[outdoor]
    assert d["x"][0] == min(float(v[np.isfinite(v)].min()), results.SINR_CDF_FLOOR_DB) and d["f"][-1] == 1.0
    assert results.SINR_CDF_FLOOR_DB in d["x"]                         # the floored cells are on the curve


def test_an_evaluations_cdf_is_the_same_function(client, tmp_path, monkeypatch):
    import json
    import shutil

    from bns.app import experiments as xp

    real = PROJECT_ROOT / "outputs" / "experiments" / "demo-research-baseline-network.json"
    if not real.is_file():
        pytest.skip("the demonstration experiment is not on this computer")
    folder = tmp_path / "experiments"
    folder.mkdir()
    shutil.copy2(real, folder / real.name)
    monkeypatch.setenv(xp.ENV, str(folder))
    config = json.loads(real.read_text(encoding="utf-8"))
    r = client.post("/api/v1/experiments/evaluate", json={"config": config, "carrier": "c6g_15000"}, headers=H)
    if r.status_code == 409:
        pytest.skip("the demonstration traces are not cached here")
    ev = r.json()
    d = client.get(f"/api/v1/experiments/evaluations/{ev['evaluation_id']}/distributions/sinr_db").json()
    run = _run(DEMO_RUN)
    if (run.manifest.get("experiment") or {}).get("config", {}).get("stations") == config["stations"]:
        ref = client.get(f"/api/v1/runs/{DEMO_RUN}/distributions/c6g_15000/sinr_db").json()
        assert (d["x"], d["f"], d["floored"]) == (ref["x"], ref["f"], ref["floored"])     # bit-identical evaluation
    assert d["floored"] == d["non_finite_cells"] and d["share_of"] == "outdoor"
