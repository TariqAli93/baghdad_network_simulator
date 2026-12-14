"""Phase 5 Network Planning API: the genetic algorithm against the greedy on cached stacks, the hexagonal station
distribution, the Poisson-disk candidate pool and the line-of-sight profile. Read-only on the real data, nothing traced.
"""

from __future__ import annotations

import math

import pytest
from plan_design import design_of_plan
from studio_data import SCENE, STUDY_AREA, TOKEN, VARIANT, needs

from bns.app import distribution as dist
from bns.app import planning
from bns.geospatial import profile as pf
from bns.runtime import PROJECT_ROOT
from bns_studio.services import design as dz
from bns_studio.services import planning as pl

H = {"x-csrf-token": TOKEN}


@pytest.fixture
def plan(client):
    plans = client.get("/api/v1/planning/plans").json()["plans"]
    if not plans:
        pytest.skip("no saved site plan on this computer")
    return plans[0]


def not_worse(a: dict, target: float) -> bool:
    """The genetic selection is never worse than its greedy seed by the lexicographic ranking (target met, then fewer
    sites, then coverage; bns.optimization.genetic), and `better` is that comparison, not the penalised fitness."""
    from bns.optimization import genetic as gen

    g, r = a["greedy"], a["genetic"]
    assert a["better"] == gen.better(g["sites"], g["coverage"], r["sites"], r["coverage"], target)
    return gen.selection_order(r["sites"], r["coverage"], target) <= gen.selection_order(g["sites"], g["coverage"],
                                                                                         target)


# ---------------------------------------------------------------- the genetic algorithm on a saved plan
def test_the_ga_is_reported_against_the_greedy_on_the_same_candidates(client, plan):
    body = {"run_id": plan["run_id"], "scenario": "nr_28000", "target": 1.0, "seed": 42}
    r = client.post("/api/v1/planning/genetic", json=body, headers=H)
    assert r.status_code == 200, r.text
    a = r.json()
    assert not_worse(a, 1.0) and a["candidates"] == plan["candidates"]
    assert a["genetic"]["params"]["seed"] == 42 and "no optimality guarantee" in a["genetic"]["method"]
    assert "not a minimum" in a["greedy"]["method"]
    assert a["classification"]["configuration"] in ("Custom Experiment", "Configuration not recorded")
    assert any("genetic algorithm" in x for x in a["classification"]["deviations"])
    assert a["overrides"] == {"coverage_target": 1.0}                      # target 1.0 is not the recorded one
    again = client.post("/api/v1/planning/genetic", json=body, headers=H).json()
    assert again["genetic"]["selected"] == a["genetic"]["selected"] and again["genetic"]["history"] == \
        a["genetic"]["history"]                                            # deterministic with the seed


def test_the_ga_seeded_with_the_recorded_greedy_keeps_the_recorded_selection_when_it_finds_nothing_better(client,
                                                                                                          plan):
    band = next(b for b in plan["bands"] if b["scenario_id"] == "nr_3500")
    a = client.post("/api/v1/planning/genetic", json={"run_id": plan["run_id"], "scenario": "nr_3500"},
                    headers=H).json()
    assert a["greedy"]["selected"] == band["selected"] and a["overrides"] == {}
    if not a["better"]:
        assert sorted(a["genetic"]["selected"]) == sorted(band["selected"])


def test_the_ga_refuses_missing_traces_and_settings_outside_their_range(client, plan, monkeypatch):
    r = client.post("/api/v1/planning/genetic", json={"run_id": plan["run_id"], "scenario": "nr_3500",
                                                       "population": 1}, headers=H)
    assert r.status_code == 422 and r.json()["error"]["code"] == "value_range"
    pl._STACKS.items.clear()
    monkeypatch.setattr(planning.PathGainCache, "get", lambda self, key: None)
    r = client.post("/api/v1/planning/genetic", json={"run_id": plan["run_id"], "scenario": "nr_3500"}, headers=H)
    assert r.status_code == 409 and "no longer in the cache" in r.json()["error"]["message"]
    pl._STACKS.items.clear()


def test_the_ga_of_a_design_returns_the_patch_that_keeps_it(client, plan):
    config, _ = design_of_plan(PROJECT_ROOT, plan["run_id"], "nr_28000")
    r = client.post("/api/v1/planning/auto/genetic", json={"config": config, "carrier": "nr_28000", "target": 1.0,
                                                            "seed": 7, "generations": 20}, headers=H)
    assert r.status_code == 200, r.text
    a = r.json()
    assert not_worse(a, 1.0) and a["genetic"]["params"]["seed"] == 7
    assert {k for k, v in a["patch"].items() if v["nr_28000"]} == set(a["genetic"]["selected"])
    assert a["classification"]["configuration"] in ("Custom Experiment", "Configuration not recorded")
    moved = {**config, "stations": [{**config["stations"][0], "mount": "hypothetical", "building_id": None,
                                     "roof_height_m": None, "height_category": None, "meets_site_rule": None,
                                     "x": config["stations"][0]["x"] + 2.3}, *config["stations"][1:]]}
    r = client.post("/api/v1/planning/auto/genetic", json={"config": moved, "carrier": "nr_28000", "target": 1.0},
                    headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "traces_missing"


# ---------------------------------------------------------------- distribution and candidates
@pytest.fixture
def design():
    needs(SCENE, "the study district's scene")
    return dz.baseline_config(PROJECT_ROOT, "phase5 test", STUDY_AREA, VARIANT).to_dict()


def test_distribute_places_stations_on_eligible_roofs_of_a_hexagonal_grid(client, design):
    r = client.post("/api/v1/planning/distribute", json={"config": design, "carrier": "nr_3500", "model": "UMa",
                                                         "los": False}, headers=H)
    assert r.status_code == 200, r.text
    a = r.json()
    d = dz.design(PROJECT_ROOT, design)
    core = dist.radius_for(d.ctx, d.carrier("nr_3500"), model="UMa", los=False)
    assert a["radius_m"] == core.radius_m and a["spacing_m"] == pytest.approx(math.sqrt(3) * core.radius_m)
    assert a["radius"]["model"] == "UMa" and a["radius"]["los"] is False and a["radius"]["h_bs_m"] == 25.0
    eligible = {c.building_id for c in dist.eligible_roofs(d.ctx)}
    assert a["added"] == len(a["stations"]) > 0 and a["added"] + a["unplaced"] == len(a["points"])
    assert all(s["building_id"] in eligible and s["meets_site_rule"] and s["origin"] == "plan" for s in a["stations"])
    assert "not an optimised or minimal set" in a["note"]
    assert design["stations"] == []                                       # nothing saved, the design is unchanged
    with_one = {**design, "stations": [a["stations"][0]]}
    again = client.post("/api/v1/planning/distribute", json={"config": with_one, "carrier": "nr_3500",
                                                             "model": "UMa", "los": False}, headers=H).json()
    assert a["stations"][0]["building_id"] not in {s["building_id"] for s in again["stations"]}
    assert "S1" not in {s["station_id"] for s in again["stations"]}


def test_the_candidate_pool_is_the_cores_poisson_disk_thinning(client, design):
    a = client.post("/api/v1/planning/candidates", json={"config": design}, headers=H).json()
    d = dz.design(PROJECT_ROOT, design)
    pool = dist.candidate_pool(dist.eligible_roofs(d.ctx), d.ctx.exp.candidate_rule["min_spacing_m"])
    assert a["count"] == pool["count"] and a["in_range"] == pool["in_range"] and a["target_range"] == [20, 40]
    assert [c["building_id"] for c in a["candidates"]] == [c.building_id for c in pool["candidates"]]
    wider = client.post("/api/v1/planning/candidates", json={"config": design, "min_spacing_m": 250}, headers=H).json()
    assert wider["count"] <= a["count"]
    assert client.post("/api/v1/planning/candidates", json={"config": design, "min_spacing_m": 0},
                       headers=H).status_code == 422


# ---------------------------------------------------------------- the profile
def test_the_profile_is_the_cores_on_the_datasets_buildings(client, design):
    d = dz.design(PROJECT_ROOT, design)
    roof = dist.eligible_roofs(d.ctx)[0]
    station = {"station_id": "S1", "x": roof.x, "y": roof.y, "antenna_height_m": roof.z}
    body = {"area": STUDY_AREA, "variant": VARIANT, "station": station, "point": {"x": roof.x + 250.0, "y": roof.y},
            "frequency_hz": 3.5e9}
    r = client.post("/api/v1/planning/profile", json=body, headers=H)
    assert r.status_code == 200, r.text
    a = r.json()
    core = pf.los_profile(pl.scene_buildings(PROJECT_ROOT, STUDY_AREA, VARIANT), (roof.x, roof.y, roof.z),
                          (roof.x + 250.0, roof.y, 1.5), 3.5e9)
    assert a["los"] == core.los and a["min_clearance_m"] == core.min_clearance_m
    assert [o["building_id"] for o in a["obstructions"]] == [o["building_id"] for o in core.obstructions]
    assert a["station_inside"] == roof.building_id and a["rx_height_m"] == 1.5
    lon, lat = d.ctx.exp.area.transformer().transform(roof.x + 250.0, roof.y, direction="INVERSE")
    by_lonlat = client.post("/api/v1/planning/profile", json={**body, "point": {"lon": lon, "lat": lat}},
                            headers=H).json()
    assert by_lonlat["distance_m"] == pytest.approx(a["distance_m"], abs=1e-6)
    s_lon, s_lat = d.ctx.exp.area.transformer().transform(roof.x, roof.y, direction="INVERSE")
    station_ll = {"lon": s_lon, "lat": s_lat, "antenna_height_m": roof.z}
    by_station_ll = client.post("/api/v1/planning/profile", json={**body, "station": station_ll}, headers=H).json()
    assert by_station_ll["distance_m"] == pytest.approx(a["distance_m"], abs=1e-6) and by_station_ll["los"] == a["los"]
    no_station = client.post("/api/v1/planning/profile", json={**body, "station": {"antenna_height_m": 20}}, headers=H)
    assert no_station.status_code == 422 and no_station.json()["error"]["code"] == "point_invalid"
    assert client.post("/api/v1/planning/profile", json={**body, "area": "nope"}, headers=H).status_code == 404
    assert client.post("/api/v1/planning/profile", json={**body, "point": {}}, headers=H).status_code == 422


# ---------------------------------------------------------------- settings: the core's own constraints, answered 422
@pytest.mark.parametrize(("field", "value", "words"), [
    ("population", 2, "at least 3"),                      # the tournament (3) and the elite (2) need 3
    ("penalty_per_point", 0, "greater than 0"),           # no coverage term: removing every site would win
    ("penalty_per_point", -1, "greater than 0"),
    ("patience", 0, "at least 1"),
    ("seed", -1, "non-negative"),
    ("generations", 1001, "outside"),                     # the API's own cap on the work of one request
])
def test_settings_outside_the_cores_constraints_are_refused_with_its_message(client, plan, field, value, words):
    r = client.post("/api/v1/planning/genetic", json={"run_id": plan["run_id"], "scenario": "nr_3500",
                                                       field: value}, headers=H)
    assert r.status_code == 422, r.text
    e = r.json()["error"]
    assert e["code"] == "value_range" and words in e["message"] and e["details"]["field"] == field


def test_the_smallest_population_the_core_accepts_runs(client, plan):
    from bns.optimization import genetic as gen

    r = client.post("/api/v1/planning/genetic", json={"run_id": plan["run_id"], "scenario": "nr_3500",
                                                       "population": gen.min_population(), "generations": 3},
                    headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["genetic"]["params"]["population"] == gen.min_population()


def test_a_design_refuses_a_penalty_of_zero_before_planning(client, plan):
    config, _ = design_of_plan(PROJECT_ROOT, plan["run_id"], "nr_28000")
    r = client.post("/api/v1/planning/auto/genetic", json={"config": config, "carrier": "nr_28000", "target": 1.0,
                                                            "penalty_per_point": 0}, headers=H)
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "penalty_per_point"
