"""Phase 4 Network Planning API: saved site plans, re-evaluation from the cache, automatic planning of a design.

Evidence (a): every saved plan re-evaluated from the cache with its recorded values reproduces the recorded final
network exactly, or is refused with the reason. Evidence (b): the automatic planning of a design made of a plan's
candidates selects exactly what scripts/plan_sites.py recorded in selection_history.csv. Read-only on the real data.
"""

from __future__ import annotations

import csv
import json

import numpy as np
import pytest
from plan_design import design_of_plan, plan_folder
from studio_data import TOKEN

from bns.app import evidence, planning
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT
from bns_studio.services import planning as pl

H = {"x-csrf-token": TOKEN}


@pytest.fixture
def plans(client):
    body = client.get("/api/v1/planning/plans").json()
    if not body["plans"]:
        pytest.skip("no saved site plan on this computer")
    return body["plans"]


def recorded(run_id: str):
    folder = plan_folder(PROJECT_ROOT, run_id)
    return folder, json.loads((folder / "manifest.json").read_text(encoding="utf-8")), \
        json.loads((folder / "summary.json").read_text(encoding="utf-8"))


def selected_history(folder, scenario):
    with open(folder / "selection_history.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(ln for ln in f if not ln.startswith("#")))
    return [r for r in rows if r["scenario"] == scenario and r["selected"] == "1"]


# ---------------------------------------------------------------- saved plans
def test_a_plan_carries_its_rule_objective_overrides_and_recorded_summaries(client, plans):
    body = client.get("/api/v1/planning/plans").json()
    assert body["rows"] == evidence.site_plans(PROJECT_ROOT) and "never a minimum" in body["note"]
    for plan in plans:
        _, m, s = recorded(plan["run_id"])
        assert plan["candidate_rule"] == m["candidate_rule"] and plan["objective"] == m["objective"]
        assert plan["overrides_for_sensitivity"] == (m.get("overrides_for_sensitivity") or {})
        assert plan["classification"]["result"]
        for band in plan["bands"]:
            r = s["results"][band["scenario_id"]]
            assert band["uncovered_outdoor_cells"] == r["uncovered_outdoor_cells"]
            assert band["final"]["coverage_fraction"] == r["final"]["coverage_fraction"]


def test_the_selection_history_is_served_row_for_row_and_as_the_recorded_file(client, plans):
    run_id = plans[0]["run_id"]
    folder, _, _ = recorded(run_id)
    body = client.get(f"/api/v1/planning/plans/{run_id}/history").json()
    with open(folder / "selection_history.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(ln for ln in f if not ln.startswith("#")))
    assert len(body["rows"]) == len(rows)
    assert sum(r["selected"] for r in body["rows"]) == sum(r["selected"] == "1" for r in rows)
    raw = client.get(f"/api/v1/planning/plans/{run_id}/history.csv")
    assert raw.status_code == 200 and raw.content == (folder / "selection_history.csv").read_bytes()
    assert "attachment" in raw.headers["content-disposition"]
    assert client.get("/api/v1/planning/plans/not-a-plan/history").status_code == 404


def test_sites_vs_frequency_is_the_recorded_greedy_never_a_minimum(client, plans):
    body = client.get("/api/v1/planning/sites-vs-frequency").json()
    assert "not a minimum" in body["method"]
    rows = evidence.site_plans(PROJECT_ROOT)
    for s in body["series"]:
        mine = sorted((r for r in rows if r["run"] == s["run"]), key=lambda r: r["frequency_ghz"])
        assert [p["sites"] for p in s["points"]] == [r["sites"] for r in mine]
        assert s["sensitivity"] == mine[0]["overrides"] and s["threshold_db"] == mine[0]["threshold_db"]


def test_a_plans_uncovered_map_is_the_recorded_uncovered_mask(client, plans):
    run_id = plans[0]["run_id"]
    folder, _, _ = recorded(run_id)
    meta = client.get(f"/api/v1/planning/plans/{run_id}/final/nr_3500/uncovered/meta").json()
    grid = client.get(f"/api/v1/planning/plans/{run_id}/final/nr_3500/uncovered").content
    values = np.frombuffer(grid, dtype="<f4").reshape(meta["shape"])
    with np.load(folder / "plan.npz") as z:
        expected = np.where(z["outdoor"], z["nr_3500_uncovered"].astype(np.float32), np.nan)
    np.testing.assert_array_equal(values, expected)
    assert client.get(f"/api/v1/planning/plans/{run_id}/final/nr_3500/rate_bps/meta").status_code == 404


# ---------------------------------------------------------------- evidence (a): re-evaluation reproduces every plan
def test_every_saved_plan_reproduces_its_recorded_final_network_from_the_cache_or_is_refused(client, plans):
    checked = 0
    for plan in plans:
        for band in plan["bands"]:
            r = client.get(f"/api/v1/planning/runs/{plan['run_id']}/reevaluation/{band['scenario_id']}")
            if r.status_code == 409:                           # refused with the reason (a trace left the cache)
                assert r.json()["error"]["code"] == "not_reevaluable" and r.json()["error"]["message"]
                continue
            assert r.status_code == 200
            d = r.json()
            assert d["reproduction"]["exact"], (plan["run_id"], band["scenario_id"], d["reproduction"])
            assert {"coverage_fraction", "sinr_db_median"} <= set(d["reproduction"]["compared"])
            assert d["selected"] == band["selected"]
            checked += 1
    assert checked, "no plan could be re-evaluated from this computer's cache"


def test_reevaluating_with_the_recorded_values_is_the_recorded_network_and_no_sensitivity_case(client, plans):
    plan = plans[0]
    _, _, s = recorded(plan["run_id"])
    d = client.get(f"/api/v1/planning/runs/{plan['run_id']}/reevaluation/nr_28000").json()
    body = {"run_id": plan["run_id"], "scenario": "nr_28000", "sites": d["selected"], "target": d["target"],
            "interference_activity": d["interference_activity"], "coverage_threshold": d["coverage_threshold"]}
    r = client.post("/api/v1/planning/reevaluate", json=body, headers=H).json()
    final = s["results"]["nr_28000"]["final"]
    assert r["network"]["coverage_fraction"] == final["coverage_fraction"]
    assert r["network"]["sinr_db_median"] == final["sinr_db_median"]
    assert r["overrides"] == {} and not r["sensitivity"] and r["label"] == pl.CACHE_LABEL
    assert r["greedy"]["selected"] == d["selected"] and r["greedy"]["coverage_after"] == d["coverage_after"]
    meta = client.get(f"/api/v1/planning/reevaluations/{r['evaluation_id']}/grids/sinr_db/meta").json()
    assert meta["run_id"].startswith("reevaluation:") and meta["shape"]


def test_a_changed_load_threshold_or_target_is_a_labelled_sensitivity_case(client, plans):
    plan = plans[0]
    d = client.get(f"/api/v1/planning/runs/{plan['run_id']}/reevaluation/nr_3500").json()
    body = {"run_id": plan["run_id"], "scenario": "nr_3500", "sites": d["selected"][:1], "target": 0.9,
            "interference_activity": 0.5, "coverage_threshold": d["coverage_threshold"]}
    r = client.post("/api/v1/planning/reevaluate", json=body, headers=H).json()
    assert r["sensitivity"] and r["overrides"] == {"interference_activity": 0.5, "coverage_target": 0.9}
    c = r["classification"]
    assert c["configuration"] in ("Sensitivity Analysis", "Custom Experiment", "Configuration not recorded")
    assert "interference_activity = 0.5" in c["deviations"] and c["validation"] == plan["classification"]["validation"]
    if len(d["selected"]) > 1:
        assert c["placement"] == "Manual placement"           # a hand-picked subset of the candidates
    assert "not a minimum" in r["greedy"]["method"]


@pytest.mark.parametrize("change, code", [({"sites": ["site-999"]}, "unknown_site"), ({"sites": []}, "no_site"),
                                          ({"interference_activity": 1.5}, "value_range"),
                                          ({"target": 0.2}, "value_range")])
def test_reevaluation_refuses_what_the_core_refuses(client, plans, change, code):
    plan = plans[0]
    d = client.get(f"/api/v1/planning/runs/{plan['run_id']}/reevaluation/nr_3500").json()
    body = {"run_id": plan["run_id"], "scenario": "nr_3500", "sites": d["selected"], "target": d["target"],
            "interference_activity": d["interference_activity"], "coverage_threshold": d["coverage_threshold"],
            **change}
    r = client.post("/api/v1/planning/reevaluate", json=body, headers=H)
    assert r.status_code == 422 and r.json()["error"]["code"] == code


def test_a_missing_trace_refuses_the_reevaluation_with_the_reason_and_never_traces(client, plans, monkeypatch):
    pl._STACKS.items.clear()
    monkeypatch.setattr(planning.PathGainCache, "get", lambda self, key: None)
    r = client.get(f"/api/v1/planning/runs/{plans[0]['run_id']}/reevaluation/nr_3500")
    assert r.status_code == 409 and "no longer in the cache" in r.json()["error"]["message"]
    pl._STACKS.items.clear()


# ---------------------------------------------------------------- evidence (b): automatic planning = plan_sites.py
def test_automatic_planning_of_a_plans_candidates_selects_what_plan_sites_recorded(client, plans):
    compared = 0
    for plan in plans[:3]:
        for carrier in ("nr_3500", "nr_28000"):
            config, check = design_of_plan(PROJECT_ROOT, plan["run_id"], carrier)
            assert check["exact"], check                       # the stations rebuild the plan's recorded jobs
            status = client.post("/api/v1/planning/auto/status", json={"config": config, "carrier": carrier},
                                 headers=H).json()
            if not status["complete"]:
                continue
            assert status["available"] and status["missing"] == 0
            folder, _, s = recorded(plan["run_id"])
            target = s["results"][carrier]["target"]
            r = client.post("/api/v1/planning/auto", json={"config": config, "carrier": carrier, "target": target},
                            headers=H)
            assert r.status_code == 200, r.text
            p = r.json()
            ids = {st["station_id"]: st for st in config["stations"]}
            sites = [s_["candidate_id"] for s_ in json.loads((folder / "manifest.json").read_text())["sites"]]
            chosen = [sites[int(sid[1:]) - 1] for sid in p["selected"]]      # station S<n> is candidate n
            rec = s["results"][carrier]
            history = selected_history(folder, carrier)                        # the recorded additions, in order
            # the additions of the automatic planning, from its steps (best coverage; ties: the lowest site index)
            path = [min(e["coverage_with"], key=lambda sid, cw=e["coverage_with"]: (-cw[sid],
                                                                                     p["candidates"].index(sid)))
                    for e in p["steps"]]
            path = [sites[int(sid[1:]) - 1] for sid in path]
            # the same additions as plan_sites.py recorded; older plans stopped at a local stall where the greedy
            # now continues, and the backward elimination may then drop sites (bns.optimization.greedy)
            assert path[:len(history)] == [h["candidate"] for h in history]
            assert [round(e["before"], 5) for e in p["steps"][1:len(history)]] == \
                [float(h["coverage_before"]) for h in history[1:]]
            assert set(chosen) <= set(path)
            if rec["stopped_because"] == "target reached":
                assert path == [h["candidate"] for h in history] and p["target_reached"]
                assert set(chosen) <= set(rec["selected"])
            if "greedy_path" in rec:                                           # recorded with the same algorithm
                assert chosen == rec["selected"] and p["coverage_after"] == rec["coverage_after"]
                assert p["stopped_because"] == rec["stopped_because"]
            assert p["patch"] == {sid: {carrier: sid in p["selected"]} for sid in ids}
            kept = [ws.Station.from_dict(k) for k in p["kept_stations"]]
            assert [v.station_id for _, v in ws.transmitting(kept, carrier)] == sorted(p["selected"],
                                                                                        key=list(ids).index)
            compared += 1
    assert compared, "no plan's traces are in this computer's cache"


def test_automatic_planning_refuses_missing_traces_with_the_count(client, plans):
    config, _ = design_of_plan(PROJECT_ROOT, plans[0]["run_id"], "nr_3500")
    moved = config["stations"][0]
    moved.update(mount="hypothetical", building_id=None, roof_height_m=None, height_category=None,
                 meets_site_rule=None, antenna_height_m=moved["antenna_height_m"] + 1.37, x=moved["x"] + 3.1)
    status = client.post("/api/v1/planning/auto/status", json={"config": config, "carrier": "nr_3500"},
                         headers=H).json()
    assert status["missing"] >= 3 and not status["complete"]
    r = client.post("/api/v1/planning/auto", json={"config": config, "carrier": "nr_3500", "target": 0.95}, headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "traces_missing"
    assert r.json()["error"]["details"]["missing"] == status["missing"]


def test_a_kept_plan_is_applied_to_the_design_as_it_is_now(client, plans):
    config, _ = design_of_plan(PROJECT_ROOT, plans[0]["run_id"], "nr_3500")
    status = client.post("/api/v1/planning/auto/status", json={"config": config, "carrier": "nr_3500"},
                         headers=H).json()
    if not status["complete"]:
        pytest.skip("traces not cached")
    p = client.post("/api/v1/planning/auto", json={"config": config, "carrier": "nr_3500", "target": 0.95},
                    headers=H).json()
    edited = {**config, "stations": [{**s, "tx_power_dbm": 40.0} if s["station_id"] == "S2" else s
                                     for s in config["stations"]]}                  # an edit made after the plan
    r = client.post("/api/v1/planning/auto/apply", json={"config": edited, "patch": p["patch"]}, headers=H)
    assert r.status_code == 200
    kept = {s["station_id"]: ws.Station.from_dict(s) for s in r.json()["stations"]}
    assert kept["S2"].tx_power_dbm == 40.0
    assert {v.station_id for _, v in ws.transmitting(list(kept.values()), "nr_3500")} == set(p["selected"])
    # every other carrier of every station transmits exactly as before
    before = [ws.Station.from_dict(s) for s in edited["stations"]]
    for c in ("lte_1800", "c6g_8000", "c6g_15000", "nr_28000"):
        assert [(v.station_id, v.tx_power_dbm) for _, v in ws.transmitting(list(kept.values()), c)] == \
            [(v.station_id, v.tx_power_dbm) for _, v in ws.transmitting(before, c)]
    gone = client.post("/api/v1/planning/auto/apply", json={"config": edited, "patch": {"S999": {"nr_3500": True}}},
                       headers=H)
    assert gone.status_code == 409 and gone.json()["error"]["code"] == "plan_not_applicable"


def test_todays_radio_values_are_named_and_classify_the_reevaluation(client, plans, monkeypatch):
    plan = plans[0]
    d = client.get(f"/api/v1/planning/runs/{plan['run_id']}/reevaluation/nr_3500").json()
    assert d["todays_values"] == {}                     # the saved plans' values are today's (states changed only)
    monkeypatch.setattr(planning, "todays_values",
                        lambda recorded, now: {"noise_figure_db": {"recorded": 7.0, "today": 9.0}})
    body = {"run_id": plan["run_id"], "scenario": "nr_3500", "sites": d["selected"], "target": d["target"],
            "interference_activity": d["interference_activity"], "coverage_threshold": d["coverage_threshold"]}
    r = client.post("/api/v1/planning/reevaluate", json=body, headers=H).json()
    assert "today's values of noise_figure_db" in r["label"] and r["todays_values"]
    assert r["classification"]["configuration"] in ("Custom Experiment", "Configuration not recorded")
    assert any("noise_figure_db" in x for x in r["classification"]["deviations"])


def test_automatic_planning_needs_more_than_one_transmitter_and_a_target_in_range(client, plans):
    config, _ = design_of_plan(PROJECT_ROOT, plans[0]["run_id"], "nr_3500")
    one = {**config, "stations": config["stations"][:1]}
    status = client.post("/api/v1/planning/auto/status", json={"config": one, "carrier": "nr_3500"}, headers=H).json()
    assert not status["available"] and status["baseline_target"] is not None
    r = client.post("/api/v1/planning/auto", json={"config": one, "carrier": "nr_3500", "target": 0.95}, headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "plan_unavailable"
    r = client.post("/api/v1/planning/auto", json={"config": config, "carrier": "nr_3500", "target": 1.5}, headers=H)
    assert r.status_code == 422
    r = client.post("/api/v1/planning/auto", json={"config": config, "carrier": "xx_1", "target": 0.95}, headers=H)
    assert r.status_code == 404
