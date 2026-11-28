"""CSV and GeoJSON exports keep coordinates, labels and missing values honest."""

import csv
import json

import numpy as np

from bns.geospatial.grid import Grid
from bns.geospatial.sites import Candidate
from bns.geospatial.study_area import local_transformer
from bns.reporting.export import cells_csv, sites_geojson

T = local_transformer(33.328, 44.4085)
GRID = Grid((0.0, 0.0), (20.0, 10.0), 10.0, 1.5)       # 2 x 1 cells


def test_cells_csv_round_trips_values_and_leaves_missing_values_empty(tmp_path):
    out = tmp_path / "cells.csv"
    sinr = np.array([[12.5, -np.inf]])
    cells_csv(out, GRID, T, np.array([[True, False]]),
              {"sinr_db": sinr, "covered": np.array([[True, False]]), "serving_site": np.array([[0, -1]])},
              "Preliminary Simulation · Research Baseline · Incomplete data · Validation Pending")
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "# Preliminary Simulation · Research Baseline · Incomplete data · Validation Pending"
    rows = list(csv.DictReader(lines[1:]))
    assert rows[0]["sinr_db"] == "12.5000" and rows[1]["sinr_db"] == ""
    assert rows[0]["covered"] == "1" and rows[1]["serving_site"] == "-1" and rows[1]["outdoor"] == "0"
    assert float(rows[0]["x_m"]) == -5.0 and abs(float(rows[0]["lat"]) - 33.328) < 1e-3


def test_sites_geojson_puts_the_site_at_its_geographic_position(tmp_path):
    out = tmp_path / "sites.geojson"
    sites_geojson(out, T, [Candidate("site-001", 0.0, 0.0, 58.0, "way/1", 55.0, 900.0, "observed")], "LABEL")
    data = json.loads(out.read_text(encoding="utf-8"))
    lon, lat = data["features"][0]["geometry"]["coordinates"]
    assert abs(lon - 44.4085) < 1e-9 and abs(lat - 33.328) < 1e-9
    assert data["label"] == "LABEL" and data["features"][0]["properties"]["roof_height_category"] == "observed"


def _run(tmp_path, manifest, summary):
    from bns.app import results

    return results.Run(tmp_path, manifest, summary)


def test_stations_geojson_of_a_workspace_run_keeps_the_design_and_what_each_station_sent(tmp_path):
    from bns.analysis import classification as cl
    from bns.reporting.export import stations_geojson

    c = cl.Classification(cl.CUSTOM, cl.ESTIMATED, cl.PENDING)
    design = [{"station_id": "BS-1", "x": 0.0, "y": 0.0, "antenna_height_m": 23.0, "roof_height_m": 18.0,
               "mount": "rooftop", "building_id": "way/9", "height_category": "placeholder", "enabled": True,
               "tx_power_dbm": 46.0},
              {"station_id": "BS-2", "x": 100.0, "y": 0.0, "antenna_height_m": 10.0, "mount": "mast",
               "enabled": False}]
    run = _run(tmp_path, {"run_id": "w", "source": "workspace", "kind": "multi_site", "classification": c.as_dict(),
                          "experiment": {"config": {"stations": design}},
                          "stations": [{"station_id": "BS-1", "sector_bearings_deg": [0.0, 120.0, 240.0]}],
                          "sites": [{"candidate_id": "BS-1", "x": 0.0, "y": 0.0}],
                          "scenarios": [{"id": "nr_3500"}, {"id": "c6g_8000"}]},
               {"results": {"nr_3500": {"network": {"transmitting_stations": ["BS-1"]}},
                            "c6g_8000": {"network": {"transmitting_stations": []}}}})
    out = stations_geojson(run, T, proj="+proj=tmerc +lat_0=33.328 +lon_0=44.4085")
    assert out["type"] == "FeatureCollection" and out["label"] == c.label
    assert out["classification"]["result"] == cl.CUSTOM and out["crs_note"].startswith("WGS 84")
    f1, f2 = out["features"]
    assert f1["properties"] == {"station_id": "BS-1", "kind": "station", "building_id": "way/9", "mount": "rooftop",
                                "x_m": 0.0, "y_m": 0.0, "antenna_height_m": 23.0, "roof_height_m": 18.0,
                                "roof_height_category": "placeholder", "tx_power_dbm": 46.0, "in_run": True,
                                "carriers": ["nr_3500"], "sector_bearings_deg": [0.0, 120.0, 240.0],
                                "selected_for": None}
    lon, lat = f1["geometry"]["coordinates"]
    assert abs(lon - 44.4085) < 1e-9 and abs(lat - 33.328) < 1e-9
    assert f2["properties"]["in_run"] is False and f2["properties"]["carriers"] == []


def test_stations_geojson_of_a_plan_marks_the_selection_and_can_redact_heights(tmp_path):
    from bns.reporting.export import stations_geojson

    run = _run(tmp_path, {"run_id": "p", "kind": "site_plan",
                          "sites": [{"candidate_id": "site-001", "x": 0.0, "y": 0.0, "z": 58.0, "roof_height_m": 55.0,
                                     "building_id": "way/1", "height_category": "observed"},
                                    {"candidate_id": "site-002", "x": 10.0, "y": 0.0, "z": 20.0, "roof_height_m": 17.0,
                                     "building_id": "way/2", "height_category": "estimated"}],
                          "scenarios": [{"id": "nr_3500"}]},
               {"results": {"nr_3500": {"selected": ["site-002"]}}})
    out = stations_geojson(run, T, proj="p", redact_heights="CC BY-NC 4.0")
    a, b = (f["properties"] for f in out["features"])
    assert (a["kind"], a["in_run"], a["selected_for"], b["selected_for"]) == ("candidate", False, [], ["nr_3500"])
    assert a["roof_height_m"] is None and a["antenna_height_m"] is None and b["roof_height_m"] is None
    assert out["redacted"] == {"fields": ["antenna_height_m", "roof_height_m"], "reason": "CC BY-NC 4.0"}
    assert "55.0" not in json.dumps(out) and "58.0" not in json.dumps(out)


def test_statistics_rows_are_the_recorded_summary_values(tmp_path):
    from bns.reporting.export import STATISTICS_FIELDS, statistics_rows

    net = {"coverage_fraction": 0.5, "sinr_db_p5": -1.25, "rate_p5_bps": 1.5e8, "outdoor_cells": 405}
    run = _run(tmp_path, {"run_id": "s", "kind": "multi_site", "scenarios": [
        {"id": "nr_3500", "label": "5G NR mid-band", "frequency_hz": 3.5e9, "bandwidth_hz": 1e8, "status": "assumed"}]},
        {"results": {"nr_3500": {"network": net}},
         "generations": {"5g": {"carriers": ["nr_3500"], "coverage_fraction": 0.5}}})
    rows = statistics_rows(run)
    assert [r["carrier"] for r in rows] == ["nr_3500", "generation_5g"]
    assert rows[0]["coverage_fraction"] == 0.5 and rows[0]["rate_p5_bps"] == 1.5e8 and rows[0]["sinr_db_median"] is None
    assert rows[0]["frequency_hz"] == 3.5e9 and rows[0]["status"] == "assumed" and rows[0]["outdoor_cells"] == 405
    assert rows[1]["carriers"] == "nr_3500" and rows[1]["coverage_fraction"] == 0.5
    assert set(rows[0]) == set(STATISTICS_FIELDS)
