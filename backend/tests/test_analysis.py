from __future__ import annotations

import json

import pytest
import yaml

from bns.app import evidence, results
from bns.runtime import PROJECT_ROOT


def test_site_plans_are_the_saved_greedy_selections(client):
    body = client.get("/api/v1/planning/plans").json()
    assert body["rows"] == [{k: v for k, v in r.items()} for r in evidence.site_plans(PROJECT_ROOT)]
    if not body["plans"]:
        pytest.skip("no saved site plan on this computer")
    for plan in body["plans"]:
        folder = next(p for p in (PROJECT_ROOT / "outputs" / "runs" / m / plan["run_id"]
                                  for m in ("research", "development")) if p.exists())
        summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        for band in plan["bands"]:
            r = summary["results"][band["scenario_id"]]
            assert band["selected"] == r["selected"] and band["stopped_because"] == r["stopped_because"]
            if band["steps"]:                                # the history's selected rows, in selection order
                assert [s["candidate"] for s in band["steps"]] == r["selected"]
                assert band["steps"][-1]["coverage_after"] == pytest.approx(r["coverage_after"][-1], abs=1e-5)
        if (folder / "candidates.geojson").exists():
            assert plan["candidate_roofs"]["type"] == "FeatureCollection"


def test_validation_reports_tr38901_matlab_and_b1_separately(client):
    body = client.get("/api/v1/validation").json()
    approvals = yaml.safe_load((PROJECT_ROOT / "configs" / "approvals.yaml").read_text(encoding="utf-8"))
    b1 = approvals["decisions"]["B1_validation"]
    assert body["b1"]["los_median_abs_tolerance_db"] == b1["los_median_abs_tolerance_db"]
    assert body["field_measurements"] == "none"
    folders = results.list_validations(PROJECT_ROOT)
    assert [t["folder"] for t in body["tr38901"]] == [f.name for f in folders]
    for t, folder in zip(body["tr38901"], folders, strict=True):
        # cells.csv is git-ignored: the interface asks for the figure's data only when it is on this computer
        assert t["cells_available"] == (folder / "cells.csv").is_file()
        summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        for row in t["bands"]:
            stored = summary[row["model"]]["bands"][row["band"]]
            assert row["los"]["rmse_db"] == stored["LOS"]["rmse_db"]
            assert row["nlos"]["mean_db"] == stored["NLOS"]["mean_db"] and row["all"]["n"] == stored["all"]["n"]
    for case in body["matlab"]:
        compared = (PROJECT_ROOT / case["folder"] / "comparison.json").exists()
        assert case["status"] == ("compared" if compared else "prepared, not executed")
        if not compared:
            assert case["meets_b1"] is None and case["comparison"] is None
