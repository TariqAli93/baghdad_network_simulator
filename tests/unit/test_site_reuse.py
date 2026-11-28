"""5G site reuse at the upper mid-band (docs/assumptions.md §14, provisional): read from recorded runs only."""

import json

import numpy as np

from bns.analysis import classification as cl
from bns.app import evidence

NR = {"id": "nr_3500", "label": "5G NR mid-band", "frequency_hz": 3.5e9, "bandwidth_hz": 1e8, "status": "assumed"}
C8 = {"id": "c6g_8000", "label": "Candidate 6G upper mid-band", "frequency_hz": 8e9, "bandwidth_hz": 4e8,
      "status": "candidate"}
C15 = {"id": "c6g_15000", "label": "Candidate 6G 15 GHz", "frequency_hz": 15e9, "bandwidth_hz": 4e8,
       "status": "candidate"}
LTE = {"id": "lte_1800", "label": "4G LTE", "frequency_hz": 1.8e9, "bandwidth_hz": 2e7, "status": "deployed"}


def net(cov, p5, tx=None, mapped=None, threshold=-10.0):
    s = {"coverage_fraction": cov, "rate_p5_bps": p5, "coverage_threshold": threshold, "coverage_definition": "snr_db",
         "outdoor_cells": 405, "rate_3gpp_p5_bps": mapped}
    if tx is not None:
        s["transmitting_stations"] = tx
    return s


def make_run(root, name, scenarios, results, *, kind="multi_site", created="2026-11-27T10:00:00Z", sites=("S1", "S2"),
             classification=None, stations=None, source=None):
    folder = root / "outputs" / "runs" / "development" / name
    folder.mkdir(parents=True)
    c = classification or cl.Classification(cl.CUSTOM, cl.ESTIMATED, cl.PENDING)
    m = {"run_id": name, "kind": kind, "created_utc": created, "classification": c.as_dict(), "label": c.label,
         "area": {"name": "a", "variant": "v"}, "scenarios": scenarios,
         "sites": [{"candidate_id": s, "x": 0.0, "y": 0.0} for s in sites]}
    if source:
        m["source"] = source
    if stations is not None:
        m["stations"] = stations
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps({"results": results}), encoding="utf-8")
    arrays = {"multi_site": "network.npz", "single_site": "bands.npz", "site_plan": "plan.npz"}[kind]
    np.savez(folder / arrays, outdoor=np.ones((2, 2), dtype=bool))
    return folder


def test_no_run_with_both_carriers_on_the_same_sites_gives_no_row(tmp_path):
    make_run(tmp_path, "r-lte", [LTE, NR], {"lte_1800": {"network": net(1.0, 1e7)},
                                            "nr_3500": {"network": net(.9, 1e8)}})
    make_run(tmp_path, "r-ws", [NR, C8], {"nr_3500": {"network": net(1.0, 1e8, tx=["S1", "S2"])},
                                          "c6g_8000": {"network": net(.8, 3e8, tx=["S2"])}}, source="workspace")
    assert evidence.site_reuse(tmp_path) == []


def test_script_runs_carry_every_carrier_on_every_site(tmp_path):
    make_run(tmp_path, "r1", [LTE, NR, C8, C15],
             {"lte_1800": {"network": net(1.0, 1e7)}, "nr_3500": {"network": net(1.0, 1.35e8, mapped=8e7)},
              "c6g_8000": {"network": net(0.99, 4.36e8, mapped=2.6e8)}, "c6g_15000": {"network": net(0.978, 2.7e8)}})
    rows = evidence.site_reuse(tmp_path)
    assert [(r["carrier_5g"]["id"], r["carrier_6g"]["id"]) for r in rows] == [("nr_3500", "c6g_8000"),
                                                                              ("nr_3500", "c6g_15000")]
    r = rows[0]
    assert r["run"] == "r1" and r["sites"] == ["S1", "S2"] and r["site_count"] == 2
    assert (r["coverage_5g"], r["coverage_6g"]) == (1.0, 0.99)
    assert (r["rate_p5_5g_bps"], r["rate_p5_6g_bps"], r["rate_3gpp_p5_6g_bps"]) == (1.35e8, 4.36e8, 2.6e8)
    assert abs(r["coverage_change"] - (0.99 - 1.0)) < 1e-15
    assert r["same_threshold"] is True and r["coverage_threshold_db"] == -10.0
    assert r["same_antenna_settings"] is True
    assert r["classification"] == cl.CUSTOM
    assert r["label"] == cl.Classification(cl.CUSTOM, cl.ESTIMATED, cl.PENDING).label


def test_workspace_runs_qualify_only_when_the_same_stations_transmit_both(tmp_path):
    ants = [{"pattern": "tr38901", "orientation_rad": [1.57, 0.17, 0.0]}]
    other = [{"pattern": "tr38901", "orientation_rad": [0.52, 0.21, 0.0]}]
    stations = [{"station_id": "BS-02", "carrier_antennas": {"nr_3500": {"antennas": ants, "tx_power_dbm": 46.0},
                                                             "c6g_8000": {"antennas": other, "tx_power_dbm": 44.0}}},
                {"station_id": "BS-03", "carrier_antennas": None}]
    make_run(tmp_path, "ws", [NR, C8], {"nr_3500": {"network": net(1.0, 1e8, tx=["BS-03", "BS-02"])},
                                        "c6g_8000": {"network": net(0.995, 2.9e8, tx=["BS-02", "BS-03"])}},
             source="workspace", stations=stations, sites=("BS-02", "BS-03"))
    (row,) = evidence.site_reuse(tmp_path)
    assert row["sites"] == ["BS-02", "BS-03"] and row["coverage_6g"] == 0.995
    assert row["same_antenna_settings"] is False          # the 6G carrier ran other bearings, tilt and power


def test_custom_carriers_of_the_presets_count_and_are_flagged(tmp_path):
    custom = {**C8, "id": "c6g_8000.f8000b100", "bandwidth_hz": 1e8, "preset": "c6g_8000", "custom": True}
    make_run(tmp_path, "c", [NR, custom], {"nr_3500": {"network": net(1.0, 1e8)},
                                           "c6g_8000.f8000b100": {"network": net(1.0, 1e8)}})
    (row,) = evidence.site_reuse(tmp_path)
    assert row["carrier_6g"] == {"id": "c6g_8000.f8000b100", "preset": "c6g_8000", "label": custom["label"],
                                 "frequency_hz": 8e9, "bandwidth_hz": 1e8, "custom": True}
    assert row["carrier_5g"]["custom"] is False


def test_invalidated_runs_and_missing_values_are_never_filled(tmp_path):
    make_run(tmp_path, "bad", [NR, C8], {"nr_3500": {"network": net(1.0, 1e8)}, "c6g_8000": {"network": net(.9, 2e8)}})
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "invalidated_runs.yaml").write_text("runs:\n  bad: monument sites\n", encoding="utf-8")
    make_run(tmp_path, "gap", [NR, C8], {"nr_3500": {"network": net(None, 1e8)},
                                         "c6g_8000": {"network": net(0.5, None, threshold=-6.0)}})
    (row,) = evidence.site_reuse(tmp_path)
    assert row["run"] == "gap"
    assert row["coverage_5g"] is None and row["coverage_change"] is None and row["rate_p5_6g_bps"] is None
    assert row["same_threshold"] is False


def test_site_plans_qualify_only_when_both_selections_are_the_same(tmp_path):
    def plan(sel5, sel6):
        return {"nr_3500": {"selected": sel5, "final": net(0.97, 1e8)},
                "c6g_8000": {"selected": sel6, "final": net(0.96, 3e8)}}
    make_run(tmp_path, "p-diff", [NR, C8], plan(["S1"], ["S1", "S2"]), kind="site_plan")
    make_run(tmp_path, "p-same", [NR, C8], plan(["S2", "S1"], ["S1", "S2"]), kind="site_plan")
    (row,) = evidence.site_reuse(tmp_path)
    assert row["run"] == "p-same" and row["kind"] == "site_plan" and row["coverage_6g"] == 0.96


def test_rows_are_ordered_by_scientific_class_then_newest(tmp_path):
    res = {"nr_3500": {"network": net(1.0, 1e8)}, "c6g_8000": {"network": net(1.0, 3e8)}}
    pre = cl.Classification(cl.NOT_RECORDED, cl.INCOMPLETE, cl.PENDING)
    sim = cl.Classification(cl.BASELINE, cl.ESTIMATED, cl.PENDING)
    make_run(tmp_path, "old-pre", [NR, C8], res, classification=pre, created="2026-11-26T00:00:00Z")
    make_run(tmp_path, "new-custom", [NR, C8], res, created="2026-11-28T00:00:00Z")
    make_run(tmp_path, "sim", [NR, C8], res, classification=sim, created="2026-11-27T00:00:00Z")
    make_run(tmp_path, "sim-newer", [NR, C8], res, classification=sim, created="2026-11-27T12:00:00Z")
    assert [r["run"] for r in evidence.site_reuse(tmp_path)] == ["sim-newer", "sim", "new-custom", "old-pre"]


def test_single_site_runs_use_their_band_summaries(tmp_path):
    folder = make_run(tmp_path, "single", [NR, C8], {"nr_3500": net(0.99, 1e8), "c6g_8000": net(0.98, 3e8)},
                      kind="single_site")
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    m.pop("sites")
    m["site"] = {"candidate": {"candidate_id": "site-001", "x": 0, "y": 0}}
    m.pop("kind")                                           # single-site manifests have no kind
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    (row,) = evidence.site_reuse(tmp_path)
    assert row["kind"] == "single_site" and row["sites"] == ["site-001"] and row["coverage_6g"] == 0.98


def test_study_district_runs_come_first_and_development_datasets_are_marked(tmp_path):
    res = {"nr_3500": {"network": net(1.0, 1e8)}, "c6g_8000": {"network": net(1.0, 3e8)}}
    sim = cl.Classification(cl.BASELINE, cl.ESTIMATED, cl.PENDING)
    pre = cl.Classification(cl.NOT_RECORDED, cl.INCOMPLETE, cl.PENDING)
    dev = make_run(tmp_path, "v2-sim", [NR, C8], res, classification=sim, created="2026-11-28T00:00:00Z")
    study = make_run(tmp_path, "study-pre", [NR, C8], res, classification=pre, created="2026-11-26T00:00:00Z")
    for folder, area in ((dev, {"name": "v2", "variant": "osm", "role": "provisional study area", "approved": False}),
                         (study, {"name": "s", "variant": "osm", "role": "study district", "approved": True})):
        m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        m["area"] = area
        (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    rows = evidence.site_reuse(tmp_path)
    assert [r["run"] for r in rows] == ["study-pre", "v2-sim"]
    assert (rows[0]["study_district"], rows[0]["area_role"], rows[0]["dataset_class"]) == (
        True, "study district", cl.INCOMPLETE)
    assert (rows[1]["study_district"], rows[1]["area_role"], rows[1]["dataset_class"]) == (
        False, "provisional study area", cl.ESTIMATED)
