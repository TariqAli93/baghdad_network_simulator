"""Comparison and recorded-evidence helpers the Analysis screen takes from the core (bns.app.results, evidence).

Moved out of the legacy pages (app/views/comparison.py:57-60, 127-130, 252; app/views/workspace.py:1128-1134): the
CDF floor and log filter, site-position equality, the difference map and its range, and the reference threshold of
a recorded sensitivity analysis (from the record, never a hard-coded -10 dB).
"""

import json

import numpy as np
import pytest

from bns.app import evidence, results


def run_at(tmp_path, name, sites, grid=None, kind="multi_site", **manifest):
    folder = tmp_path / "outputs" / "runs" / "development" / name
    folder.mkdir(parents=True)
    m = {"run_id": name, "kind": kind, "created_utc": manifest.pop("created_utc", "2026-11-27T00:00:00+00:00"),
         "sites": sites, "grid": grid or {"center_xy": [0, 0], "size_xy": [100, 100], "cell_size_m": 25.0,
                                          "height_m": 1.5},
         "scenarios": [{"id": "nr_3500", "label": "5G", "frequency_hz": 3.5e9, "bandwidth_hz": 1e8}], **manifest}
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps({"results": {"nr_3500": {"network": {}}}}), encoding="utf-8")
    np.savez(folder / results.ARRAYS[kind], outdoor=np.ones((2, 2), bool))
    return results.load_run(folder)


def site(i, x, y, z=20.0):
    return {"candidate_id": f"site-{i}", "x": x, "y": y, "z": z}


# ---------------------------------------------------------------- CDFs (comparison.py:57-60)
def test_the_sinr_cdf_puts_unreached_cells_at_the_recorded_floor():
    values = np.array([-np.inf, 3.0, -5.0, np.nan])
    out = results.comparison_cdf(values, "sinr_db")
    assert results.SINR_CDF_FLOOR_DB == -40.0
    np.testing.assert_array_equal(out["x"], [-40.0, -40.0, -5.0, 3.0])
    np.testing.assert_allclose(out["f"], [0.25, 0.5, 0.75, 1.0])
    assert out["floored"] == 2 and out["dropped"] == 0


def test_the_rate_cdf_keeps_positive_rates_for_a_log_axis_and_counts_the_rest():
    values = np.array([0.0, 0.0, 2e6, 1e7, np.nan])
    out = results.comparison_cdf(values, "rate_bps")
    np.testing.assert_array_equal(out["x"], [2e6, 1e7])
    # shares stay those of all finite cells: the curve starts at the share of zero-rate cells
    np.testing.assert_allclose(out["f"], [0.75, 1.0])
    assert out["dropped"] == 2 and out["non_finite"] == 1 and out["floored"] == 0


def test_other_metrics_have_a_plain_cdf():
    out = results.comparison_cdf(np.array([2.0, 1.0, np.inf]), "rx_power_dbm")
    np.testing.assert_array_equal(out["x"], [1.0, 2.0])
    assert out["non_finite"] == 1 and out["rule"]


# ---------------------------------------------------------------- sites and grids (comparison.py:127-130, 144)
def test_two_runs_use_the_same_sites_only_when_every_position_agrees_to_10_cm(tmp_path):
    a = run_at(tmp_path, "a", [site(1, 10.0, 20.0), site(2, -5.0, 3.0)])
    b = run_at(tmp_path, "b", [site(2, -5.04, 3.0), site(1, 10.0, 20.0)])          # order and 4 cm do not matter
    c = run_at(tmp_path, "c", [site(1, 10.0, 20.0), site(2, -5.2, 3.0)])
    assert results.site_positions(a) == [(-5.0, 3.0, 20.0), (10.0, 20.0, 20.0)]
    assert results.same_sites(a, b) and not results.same_sites(a, c)


def test_grids_are_comparable_cell_by_cell_only_when_recorded_identically(tmp_path):
    a = run_at(tmp_path, "a", [site(1, 0, 0)])
    b = run_at(tmp_path, "b", [site(1, 0, 0)])
    c = run_at(tmp_path, "c", [site(1, 0, 0)], grid={"center_xy": [0, 0], "size_xy": [100, 100], "cell_size_m": 10.0,
                                                     "height_m": 1.5})
    assert results.grids_comparable(a, b) and not results.grids_comparable(a, c)


def test_cells_are_compared_only_in_one_area_on_one_grid(tmp_path):
    a = run_at(tmp_path, "a", [site(1, 0, 0)], area={"name": "x", "variant": "v1"})
    b = run_at(tmp_path, "b", [site(1, 0, 0)], area={"name": "x", "variant": "v2"})       # other heights, same cells
    c = run_at(tmp_path, "c", [site(1, 0, 0)], area={"name": "y", "variant": "v1"})       # same grid text, elsewhere
    assert results.grids_comparable(a, c)
    assert results.cells_comparable(a, b) and not results.cells_comparable(a, c)
    assert not results.cells_comparable(a, run_at(tmp_path, "d", [site(1, 0, 0)]))       # area not recorded


# ---------------------------------------------------------------- difference map (workspace.py:1128-1134)
def test_the_difference_map_is_b_minus_a_on_outdoor_cells_with_values_in_both():
    a = np.array([[1.0, 2.0], [-np.inf, 4.0]])
    b = np.array([[3.0, 1.0], [5.0, 4.0]])
    outdoor = np.array([[True, True], [True, False]])
    out = results.difference_map(a, b, outdoor)
    np.testing.assert_array_equal(out["values"], [[2.0, -1.0], [np.nan, np.nan]])
    assert out["finite"] == 2 and out["no_path"] == 1
    assert out["limit"] == pytest.approx(np.percentile([2.0, 1.0], 99))


def test_the_difference_range_is_symmetric_with_a_floor_and_a_default_without_values():
    flat = results.difference_map(np.zeros((2, 2)), np.zeros((2, 2)), np.ones((2, 2), bool))
    assert flat["limit"] == results.DIFF_MIN_LIMIT
    empty = results.difference_map(np.full((1, 1), -np.inf), np.zeros((1, 1)), np.ones((1, 1), bool))
    assert empty["limit"] == 1.0 and empty["finite"] == 0
    assert results.DIFF_PERCENTILE == 99 and set(results.DIFFERENCE_LAYERS) == {"rx_power_dbm", "sinr_db",
                                                                                "interference_dbm", "path_gain_db"}


# ---------------------------------------------------------------- recorded evidence
def write_plan(tmp_path, name, overrides, sites_by_band, variant="v"):
    run = run_at(tmp_path, name, [site(1, 0, 0)], kind="site_plan", area={"name": "a", "variant": variant},
                 profile={"name": "preview"}, overrides_for_sensitivity=overrides,
                 radio_parameters={"coverage_threshold": {"value": -10.0}, "interference_activity": {"value": 1.0}},
                 scenarios=[{"id": b, "label": b, "frequency_hz": f, "bandwidth_hz": 1e8} for b, f, _ in sites_by_band])
    summary = {"results": {b: {"sites": n, "site_density_per_km2": n / 1.0, "coverage_after": [0.9] * n,
                               "target": 0.95, "stopped_because": "target reached"} for b, _, n in sites_by_band}}
    (run.path / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    return run


def test_sites_vs_frequency_is_one_greedy_series_per_plan_with_its_threshold_and_load(tmp_path):
    write_plan(tmp_path, "p1", {}, [("nr_28000", 28e9, 4), ("nr_3500", 3.5e9, 2)])
    write_plan(tmp_path, "p2", {"coverage_threshold": 0.0}, [("nr_3500", 3.5e9, 3)], variant="w")
    rows = evidence.site_plans(tmp_path)
    assert {r["variant"] for r in rows} == {"v", "w"} and all(r["area"] == "a" for r in rows)
    series = evidence.sites_vs_frequency(rows)
    by_run = {s["run"]: s for s in series}
    assert [p["frequency_ghz"] for p in by_run["p1"]["points"]] == [3.5, 28.0]
    assert [p["sites"] for p in by_run["p1"]["points"]] == [2, 4]
    assert (by_run["p1"]["threshold_db"], by_run["p1"]["load"], by_run["p1"]["sensitivity"]) == (-10.0, 1.0, False)
    assert (by_run["p2"]["threshold_db"], by_run["p2"]["sensitivity"]) == (0.0, True)
    assert all(s["method"] == evidence.GREEDY_NOTE for s in series)


def test_a_sensitivity_record_gives_its_curves_and_its_own_reference_threshold(tmp_path):
    run = run_at(tmp_path, "s", [site(1, 0, 0)])
    data = {"label": "Sensitivity Analysis", "run": "s", "thresholds_db": [-10.0, 0.0], "loads": [1.0, 0.5],
            "sourced": {"threshold": [-8.0], "load": [1.0]},
            "results": {"nr_3500": [{"load": load, "threshold_db": thr, "sourced": False,
                                     "all_sites": {"coverage": 0.9 - load / 10 - thr / 100},
                                     "site_1_alone": {"coverage": 0.5}, "greedy": {"sites": 1}}
                                    for load in (1.0, 0.5) for thr in (-10.0, 0.0)]}}
    (run.path / "sensitivity.json").write_text(json.dumps(data), encoding="utf-8")
    found = evidence.sensitivity_analyses(tmp_path)
    assert [f["run"] for f in found] == ["s"]
    curves = evidence.sensitivity_curves(found[0]["data"], 0.5)
    assert curves["reference_thresholds_db"] == [-8.0]          # from the record: no hard-coded -10 dB line
    c = curves["scenarios"][0]
    assert c["scenario"] == "nr_3500" and c["thresholds_db"] == [-10.0, 0.0]
    assert c["all_sites"] == pytest.approx([0.95, 0.85]) and c["site_1_alone"] == [0.5, 0.5]
    with pytest.raises(ValueError):
        evidence.sensitivity_curves(found[0]["data"], 0.2)


def test_engine_experiments_are_read_from_their_phase0_records_and_absent_ones_say_so(tmp_path):
    folder = tmp_path / "outputs" / "runs" / "phase0" / "e2"
    folder.mkdir(parents=True)
    (folder / "result.json").write_text(json.dumps({"experiment": "E2 ground", "passed": True, "warning": "w  x"}),
                                        encoding="utf-8")
    rows = evidence.engine_experiments(tmp_path)
    assert [r["id"] for r in rows] == ["e1", "e2", "e3", "e4", "e5"]
    assert rows[1] == {"id": "e2", "experiment": "E2 ground", "recorded": True, "passed": True, "note": "w x",
                       "path": "outputs/runs/phase0/e2/result.json"}
    assert rows[0]["recorded"] is False and rows[0]["passed"] is None


def test_tr38901_cells_are_grouped_by_model_band_and_class(tmp_path):
    (tmp_path / "cells.csv").write_text("# label\nscenario,band,d2d_m,class,traced_pl_db,tr38901_pl_db\n"
                                        "UMa,nr_3500,10.0,LOS,80.0,82.0\nUMa,nr_3500,20.0,NLOS,95.5,\n"
                                        "UMi,nr_3500,5.0,LOS,70.0,71.0\n", encoding="utf-8")
    groups = evidence.tr38901_cells(tmp_path)
    key = {(g["model"], g["band"], g["class"]): g for g in groups}
    assert key[("UMa", "nr_3500", "LOS")]["d2d_m"] == [10.0] and key[("UMa", "nr_3500", "LOS")]["model_db"] == [82.0]
    assert key[("UMa", "nr_3500", "NLOS")]["model_db"] == [None]
    assert len(groups) == 3
