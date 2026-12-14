"""Recorded coverage criteria, site density and run limitations in the comparison, evidence tables and the report.

Older runs lack the new summary keys: they read "not recorded", never a computed value."""

import json

import numpy as np

from bns.analysis import classification as cl
from bns.app import evidence, results
from bns.reporting import figures
from bns.reporting.report import build_html, run_limitations

ANT = [{"pattern": "tr38901", "polarization": "V", "orientation_rad": [1.5708, 0.1745, 0.0]}]
NR = {"id": "nr_3500", "label": "5G NR mid-band", "frequency_hz": 3.5e9, "bandwidth_hz": 1e8, "status": "assumed"}
C8 = {"id": "c6g_8000", "label": "Candidate 6G upper mid-band", "frequency_hz": 8e9, "bandwidth_hz": 4e8,
      "status": "candidate"}
NEW = {"coverage_fraction": 1.0, "coverage_definition": "snr_db", "coverage_threshold": -10.0,
       "sinr_threshold_db": -10.0, "rx_power_threshold_dbm": None, "coverage_sinr_fraction": 1.0,
       "coverage_rx_power_fraction": None, "coverage_combined_fraction": None, "sinr_interference_floor_db": -7.8,
       "sinr_threshold_below_interference_floor": True, "rx_power_dbm_max": -21.5, "sites": 4,
       "interference_limited_share": 0.9, "interference_over_noise_db_median": 12.0,
       "sites_per_km2": 4.0, "sites_per_km2_definition": results.SITE_DENSITY_DEFINITION,
       "receiver_area_km2": 1.0, "outdoor_area_km2": 0.68, "sinr_db_p5": -3.0, "rate_p5_bps": 1e7}
OLD = {"coverage_fraction": 0.9, "coverage_definition": "snr_db", "coverage_threshold": -10.0, "sites": 2,
       "sinr_db_p5": -1.0, "rate_p5_bps": 2e7}


def manifest(**extra):
    c = cl.Classification(cl.BASELINE, cl.ESTIMATED, cl.PENDING)
    m = {"run_id": "r", "kind": "multi_site", "mode": "development", "classification": c.as_dict(), "label": c.label,
         "area": {"name": "a", "variant": "synthetic_urban-seed42",
                  "height_categories_percent": {"observed": 1.0, "estimated": 2.0, "placeholder": 97.0},
                  "height_model": {"name": "synthetic_urban", "kind": "synthetic_urban", "seed": 42,
                                   "synthetic": 90.0}},
         "grid": {"center_xy": [0, 0], "size_xy": [1000, 500], "cell_size_m": 10, "height_m": 1.5},
         "profile": {"name": "standard", "cell_size_m": 10, "rays_per_site": 1e9}, "mechanisms": {}, "overrides": {},
         "scenarios": [NR, C8], "sites": [{"candidate_id": "S1", "x": 0.0, "y": 0.0, "z": 30.0}]}
    m.update(extra)
    return m


def write_run(folder, m, summary, arrays=True):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    if arrays:
        rng = np.random.default_rng(3)
        a = {"x": np.array([-5.0, 5.0]), "y": np.array([-5.0, 5.0]), "outdoor": np.ones((2, 2), dtype=bool)}
        for sc in m["scenarios"]:
            a[f"{sc['id']}_sinr_db"] = rng.normal(5, 3, (2, 2))
            a[f"{sc['id']}_rate_bps"] = rng.uniform(1e7, 1e8, (2, 2))
        np.savez(folder / results.ARRAYS[m["kind"]], **a)
    return results.load_run(folder)


# ---------------------------------------------------------------- B1: antennas compared as distinct configurations
def test_runs_with_more_stations_of_the_same_antennas_are_the_same_experiment(tmp_path):
    two = [{"station_id": f"S{i}", "antennas": ANT} for i in range(2)]
    five = [{"station_id": f"S{i}", "antennas": ANT} for i in range(5)]
    a = write_run(tmp_path / "a", manifest(stations=two), {"results": {}}, arrays=False)
    b = write_run(tmp_path / "b", manifest(stations=five), {"results": {}}, arrays=False)
    assert "antennas" not in results.differences(a, b)
    tilted = [{**ANT[0], "orientation_rad": [1.5708, 0.2, 0.0]}]
    b.manifest["stations"] = [*five, {"station_id": "S9", "antennas": tilted}]
    assert "antennas" in results.differences(a, b)                        # a new configuration is a difference


# ---------------------------------------------------------------- site density: recorded, derived, never invented
def test_site_density_is_read_as_recorded_or_derived_from_the_recorded_receiver_box(tmp_path):
    assert results.site_density(4, (1000, 500))["sites_per_km2"] == 8.0
    d = results.site_density(3, (1000, 1000), np.ones((2, 2), dtype=bool), 10.0)
    assert d["outdoor_area_km2"] == 4e-4 and d["sites_per_km2_definition"] == results.SITE_DENSITY_DEFINITION
    run = write_run(tmp_path / "r", manifest(), {"results": {"nr_3500": {"network": NEW},
                                                             "c6g_8000": {"network": OLD}}}, arrays=False)
    assert run.site_density("nr_3500")["recorded"] is True and run.site_density("nr_3500")["sites_per_km2"] == 4.0
    old = run.site_density("c6g_8000")                                   # 2 recorded sites over 1000 m x 500 m
    assert old["recorded"] is False and old["sites_per_km2"] == 4.0 and old["outdoor_area_km2"] is None
    run.manifest["grid"] = {}
    assert run.site_density("c6g_8000") is None                          # no recorded receiver box: nothing


def test_the_band_table_carries_the_new_fields_and_leaves_old_runs_empty(tmp_path):
    run = write_run(tmp_path / "r", manifest(), {"results": {"nr_3500": {"network": NEW},
                                                             "c6g_8000": {"network": OLD}}}, arrays=False)
    new, old = evidence.band_table(run)
    assert (new["stations"], new["interference_limited_share"], new["interference_over_noise_db_median"]) == (4, .9, 12)
    assert (new["coverage_sinr"], new["coverage_rx_power"], new["coverage_combined"]) == (1.0, None, None)
    assert new["sinr_threshold_db"] == -10.0 and new["sites_per_km2"] == 4.0 and new["sites_per_km2_recorded"]
    assert old["coverage_sinr"] is None and old["interference_limited_share"] is None
    assert old["sites_per_km2_recorded"] is False and old["sites_per_km2_definition"] == results.SITE_DENSITY_FROM_GRID


# ---------------------------------------------------------------- figures
def test_site_colours_give_every_site_its_own_colour():
    for n in (1, 6, 12, 25):
        cmap = figures.site_colours(n)
        assert cmap.N == n and len({tuple(np.round(cmap(k), 4)) for k in range(n)}) == n


def test_coverage_growth_comes_from_the_recorded_steps_only(tmp_path):
    grown = [{"sites": [1], "coverage_fraction": 0.5}, {"sites": [1, 2], "coverage_fraction": 0.8}]
    run = write_run(tmp_path / "r", manifest(), {"results": {"nr_3500": {"network": OLD, "grown_in_given_order": grown},
                                                             "c6g_8000": {"network": OLD}}}, arrays=False)
    [s] = figures.growth_series(run)
    assert s["stations"] == [1, 2] and s["coverage"] == [0.5, 0.8]
    assert figures.render_growth(run).startswith(b"\x89PNG")
    run.summary["results"]["nr_3500"].pop("grown_in_given_order")
    assert figures.render_growth(run) is None


# ---------------------------------------------------------------- report
def test_report_shows_the_criteria_with_thresholds_and_not_recorded_for_old_runs(tmp_path):
    grown = [{"sites": [1], "coverage_fraction": 0.5}, {"sites": [1, 2], "coverage_fraction": 0.8}]
    write_run(tmp_path, manifest(), {"results": {"nr_3500": {"network": NEW, "grown_in_given_order": grown},
                                                 "c6g_8000": {"network": OLD}}})
    page = build_html(tmp_path)
    assert "data-key='coverage_sinr_fraction' data-value='1.0'>100.0 % (≥ -10 dB)" in page
    assert "data-key='coverage_rx_power_fraction' data-value=''>not set" in page
    assert "data-key='coverage_sinr_fraction' data-value=''>not recorded" in page        # the old carrier
    assert "data-key='rx_power_dbm_max' data-value='-21.5'>-21.5 dBm" in page
    assert "data-key='interference_limited_share' data-value='0.9'>90.0 %" in page
    assert "<tr data-density='nr_3500'>" in page and "data-key='sites_per_km2' data-value='4.0'>4.0 /km²" in page
    assert "Not recorded by this older run" in page                                       # c6g: derived, labelled
    # figures drawn from the recorded arrays and steps when the run saved none
    for name in ("cdf-sinr_db.png", "cdf-rate_bps.png", "coverage_vs_stations.png"):
        assert f"alt='{name}' data-drawn='1'" in page
    assert page.rindex("<h2>") == page.index("<h2>Scientific limitations</h2>")          # limitations stay last


def test_run_limitations_name_height_classes_validation_and_the_interference_floor(tmp_path):
    m = manifest()
    summary = {"results": {"nr_3500": {"network": NEW}, "c6g_8000": {"network": OLD}}}
    en = run_limitations(m, summary, "en")
    assert "observed 1.0 %, estimated 2.0 %, synthetic 90.0 %, placeholder 7.0 %" in en[0]
    assert "Simulation Results, not validated findings" in en[1]
    assert en[2] == f"Validation status of this run: {cl.PENDING}."
    assert "5G NR mid-band (threshold -10 dB, floor -7.8 dB)" in en[3] and "Candidate 6G" not in en[3]
    ar = run_limitations(m, summary, "ar")
    assert len(ar) == 4 and "قيد الانتظار" in ar[2]
    m["area"] = {}
    assert run_limitations(m, {"results": {}}, "en")[0] == "Building-height shares were not recorded by this run."
    page = build_html(write_run(tmp_path, manifest(), summary, arrays=False).path, lang="ar")
    assert "class='run-limitations'" in page and "حالة التحقق العلمي" in page
