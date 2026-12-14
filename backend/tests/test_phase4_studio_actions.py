"""Phase 4, Simulation Studio parity: the design actions through the API (bns.app.design_actions; nothing saved),
the dataset and candidate-6G fields of the validation, traced k/n per station, the coverage target of a run, the
distributions of an evaluation and "duplicate as candidate 6G".

Every test works in a temporary experiments folder (BNS_EXPERIMENTS_DIR) holding the committed demonstration and
acceptance experiments (backend/tests/pinned.py). Nothing is traced and no job is created."""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict

import numpy as np
import pinned
import pytest
from pinned import MIXED
from studio_data import EXPERIMENT, SCENE, STUDY_AREA, TOKEN, needs

from bns.app import carriers as ca
from bns.app import design_actions as da
from bns.app import experiments as xp
from bns.app import results
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT
from bns.simulation import experiment as ex
from bns.simulation.cache import PathGainCache
from bns_studio.api import runs as runs_api

H = {"x-csrf-token": TOKEN}
CACHE = PathGainCache(PROJECT_ROOT / "data" / "cache" / "pathgain")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    needs(SCENE, "the study district's scene")
    out = tmp_path / "experiments"
    out.mkdir()
    for name in (EXPERIMENT, MIXED):
        shutil.copy2(pinned.experiment_file(name), out / f"{name}.json")
    monkeypatch.setenv(xp.ENV, str(out))
    return out


def _config(eid=EXPERIMENT) -> dict:
    return json.loads(pinned.experiment_file(eid).read_text(encoding="utf-8"))


def _ctx(config):
    return xp.context(PROJECT_ROOT, xp.Experiment.from_dict(config))


# ---------------------------------------------------------------- validation: dataset, candidate 6G
def test_validation_reports_the_synthetic_share_rule_roofs_and_candidate_6g(client, folder):
    config = _config()
    v = client.post("/api/v1/experiments/validate", json={"config": config}, headers=H).json()
    ctx = _ctx(config)
    assert v["dataset"]["synthetic_percent"] == da.synthetic_percent(ctx)
    assert v["dataset"]["synthetic_percent"] is not None                 # the study district's synthetic variant
    assert v["dataset"]["rule_roofs"] == len(ws.rule_candidates(ctx))
    assert v["dataset"]["site_rule"]["min_spacing_m"] == ctx.exp.candidate_rule["min_spacing_m"]
    assert {c["carrier_id"]: c["candidate_6g"] for c in v["carriers"]} == \
        {c["id"]: c["id"].startswith("c6g") for c in config["carriers"] if c.get("selected", True)}


# ---------------------------------------------------------------- dataset change
def test_a_dataset_change_rebinds_the_stations_through_the_core(client, folder):
    config = _config()
    variants = sorted(p.parent.name for p in (PROJECT_ROOT / "data" / "scenes" / STUDY_AREA).glob("*/scene.xml")
                      if p.parent.name != config["variant"])
    if not variants:
        pytest.skip("only one dataset of the study district on this computer")
    target = variants[0]
    r = client.post("/api/v1/experiments/dataset", json={"config": config, "variant": target}, headers=H)
    assert r.status_code == 200, r.text
    out = r.json()
    expected = da.change_dataset(PROJECT_ROOT, xp.Experiment.from_dict(config), STUDY_AREA, target)
    assert out["config"]["variant"] == target and out["config"]["stations"] == json.loads(
        json.dumps(expected.experiment.stations))
    assert out["dropped"] == expected.dropped and out["cleared"] == []
    assert out["dataset"]["variant"] == target
    assert client.post("/api/v1/experiments/dataset", json={"config": config, "variant": "../x"},
                       headers=H).status_code == 422
    assert client.post("/api/v1/experiments/dataset", json={"config": config, "area": "nowhere"},
                       headers=H).status_code == 422


def test_without_a_variant_the_area_takes_its_primary_dataset(client, folder):
    config = _config()
    out = client.post("/api/v1/experiments/dataset", json={"config": config}, headers=H).json()
    from bns_studio.services import design as dz
    assert out["config"]["variant"] == dz.default_variant(PROJECT_ROOT, STUDY_AREA)


# ---------------------------------------------------------------- rule roofs, template
def test_place_on_n_rule_roofs_uses_the_site_rule_and_the_template(client, folder):
    config = _config()
    ctx = _ctx(config)
    total = len(ws.rule_candidates(ctx))
    if total < 2:
        pytest.skip("fewer than two rule roofs")
    r = client.post("/api/v1/experiments/rule-stations", json={"config": config, "count": 2}, headers=H)
    assert r.status_code == 200, r.text
    out = r.json()
    tp = da.template(ctx, config["template"])
    assert out["rule_roofs"] == total and out["placed"] == 2
    assert out["stations"] == json.loads(json.dumps([asdict(s) for s in da.rule_stations(ctx, tp, 2)]))
    assert [s["origin"] for s in out["stations"]] == [ws.SITE_RULE, ws.SITE_RULE]
    count = client.post("/api/v1/experiments/rule-stations", json={"config": config, "count": 0}, headers=H).json()
    assert count["placed"] == 0 and count["stations"] == [asdict(ws.Station.from_dict(d)) for d in config["stations"]]


def test_apply_to_all_is_the_cores(client, folder):
    config = _config(MIXED)
    config["template"] = {**config.get("template", {}), "tx_power_dbm": 40.0, "downtilt_deg": 8.0}
    out = client.post("/api/v1/experiments/template", json={"config": config, "op": "apply_all"}, headers=H).json()
    ctx = _ctx(config)
    e = xp.Experiment.from_dict(config)
    expected = da.apply_template(xp.stations(e), da.template(ctx, e.template))
    assert out["stations"] == json.loads(json.dumps([asdict(s) for s in expected]))
    own = [s for s in out["stations"] if s["carriers"] is not None]
    assert own and all(c["tx_power_dbm"] == 40.0 for s in own for c in s["carriers"])     # explicit kept explicit


# ---------------------------------------------------------------- resets
def test_reset_to_the_research_baseline(client, folder):
    config = _config(MIXED)
    config.update(profile="preview", backend="gpu", radio={**config["radio"], "noise_figure_db": 9.0})
    r = client.post("/api/v1/experiments/reset", json={"config": config}, headers=H)
    assert r.status_code == 200, r.text
    out = r.json()
    base = ex.baseline_values(PROJECT_ROOT, "standard")
    c = out["config"]
    assert (c["profile"], c["backend"], c["cell_size_m"], c["rays_per_site"]) == \
        ("standard", "cpu", base["cell_size_m"], base["rays_per_site"])
    assert c["radio"]["noise_figure_db"] == base["noise_figure_db"]
    assert [x["id"] for x in c["carriers"]] == [p["id"] for p in ca.presets(PROJECT_ROOT)]
    before = {s["station_id"]: s["carriers"] for s in config["stations"]}
    for s in c["stations"]:
        assert (s["carriers"] is None) == (before[s["station_id"]] is None)     # explicit stays explicit
    from bns.analysis import research_baseline
    assert out["configuration_files"]["modified"] == [i.name for i in research_baseline.modified(PROJECT_ROOT)]
    # the reset design is a valid configuration of the research baseline's profile
    v = client.post("/api/v1/experiments/validate", json={"config": c}, headers=H).json()
    assert v["valid"], v["errors"]


def test_reset_carriers_goes_through_the_core(client, folder):
    config = _config(MIXED)
    out = client.post("/api/v1/experiments/carriers", json={"config": config, "op": "reset"}, headers=H).json()
    rows, stations = da.reset_carriers(PROJECT_ROOT, config["carriers"], xp.stations(xp.Experiment.from_dict(config)))
    assert out["carriers"] == json.loads(json.dumps(rows))
    assert out["stations"] == json.loads(json.dumps([asdict(s) for s in stations]))


# ---------------------------------------------------------------- one station's carriers
def test_one_carrier_of_a_station_is_edited_by_the_core(client, folder):
    config = _config()
    sid = config["stations"][0]["station_id"]
    body = {"config": config, "station_id": sid, "op": "set", "carrier_id": "nr_3500", "field": "tx_power_dbm",
            "value": 40}
    r = client.post("/api/v1/experiments/station-carriers", json=body, headers=H)
    assert r.status_code == 200, r.text
    out = r.json()
    s = xp.stations(xp.Experiment.from_dict(config))[0]
    listed, selected = da.listed_carriers(s, config["carriers"])
    assert out["listed"] == listed
    assert out["station"] == json.loads(json.dumps(asdict(da.edit_station_carrier(s, listed, selected, "nr_3500",
                                                                                     "tx_power_dbm", 40.0))))
    assert [c["carrier_id"] for c in out["station"]["carriers"]] == listed          # every listed one, as it was
    one = client.post("/api/v1/experiments/station-carriers", json={
        "config": {**config, "stations": [out["station"]]}, "station_id": sid, "op": "one_set"}, headers=H).json()
    assert one["station"]["carriers"] is None
    bad = client.post("/api/v1/experiments/station-carriers", json={**body, "field": "sectors", "value": 2.5},
                      headers=H)
    assert bad.status_code == 422
    missing = client.post("/api/v1/experiments/station-carriers", json={**body, "station_id": "S99"}, headers=H)
    assert missing.status_code == 404


# ---------------------------------------------------------------- trace status: k/n per station, target, allowance
def test_trace_status_gives_the_traced_k_of_n_of_every_station(client, folder):
    config = _config(MIXED)
    out = client.post("/api/v1/experiments/trace-status", json={"config": config}, headers=H).json()
    e = xp.Experiment.from_dict(config)
    ctx = _ctx(config)
    selected = [c for c in e.carriers if c.get("selected", True)]
    expected = da.traced_per_station(ctx, xp.stations(e), selected, CACHE)
    for c in out["carriers"]:
        assert {p["station_id"]: (p["cached"], p["jobs"]) for p in c["per_station"]} == expected[c["carrier_id"]]
    assert out["coverage_target"] == da.coverage_target(PROJECT_ROOT, e)
    assert out["max_retry_rate"] == 0.5


def test_the_experiment_list_carries_the_coverage_target_run_again_passes(client, folder):
    listed = {e["experiment_id"]: e for e in client.get("/api/v1/experiments").json()}
    e = xp.load(PROJECT_ROOT, EXPERIMENT)
    assert listed[EXPERIMENT]["coverage_target"] == da.coverage_target(PROJECT_ROOT, e)


# ---------------------------------------------------------------- distributions of an evaluation
def test_an_evaluations_distribution_is_the_runs_function(client, folder):
    config = _config()
    carrier = next(c["id"] for c in config["carriers"] if c.get("selected", True))
    r = client.post("/api/v1/experiments/evaluate", json={"config": config, "carrier": carrier}, headers=H)
    if r.status_code == 409:
        pytest.skip("the demonstration traces are not cached on this computer")
    ev = r.json()
    for metric in ("sinr_db", "rate_bps"):
        d = client.get(f"/api/v1/experiments/evaluations/{ev['evaluation_id']}/distributions/{metric}").json()
        meta = client.get(f"/api/v1/experiments/evaluations/{ev['evaluation_id']}/grids/{metric}/meta",
                          params={"masked": False}).json()
        assert d["run_id"] == f"evaluation:{ev['evaluation_id']}" and d["carrier"] == carrier
        raw = np.frombuffer(client.get(f"/api/v1/experiments/evaluations/{ev['evaluation_id']}/grids/{metric}",
                                       params={"masked": False}).content, dtype="<f4").reshape(meta["shape"])
        assert d["outdoor_cells"] == meta["counts"]["outdoor"]
        # the evaluation of the demonstration design is its saved run's (bit for bit): the same CDF as the run's
        run = next((x for x in xp.runs_of(PROJECT_ROOT, EXPERIMENT)), None)
        if run and ev["source"] in ("cache", "run"):
            folder_ = next((PROJECT_ROOT / "outputs" / "runs").glob(f"*/{run}"))
            loaded = results.load_run(folder_)
            same = loaded.manifest.get("experiment", {}).get("config", {}).get("stations") == config["stations"]
            if same and loaded.layer(carrier, metric) is not None:
                ref = runs_api.distribution(run, carrier, metric, loaded.outdoor, loaded.layer(carrier, metric))
                assert (d["x"], d["f"]) == (ref.x, ref.f)
        assert raw.shape == tuple(meta["shape"])
    assert client.get(f"/api/v1/experiments/evaluations/{ev['evaluation_id']}/distributions/covered").status_code == 404
    assert client.get(f"/api/v1/experiments/evaluations/{'0' * 64}/distributions/sinr_db").status_code == 404


# ---------------------------------------------------------------- duplicate as candidate 6G
def test_duplicate_as_candidate_6g(client, folder):
    r = client.post("/api/v1/experiments", json={"name": "6G copy", "duplicate_of": MIXED, "as_candidate_6g": True},
                    headers=H)
    if r.status_code == 404:
        pytest.skip("the mixed acceptance experiment is not on this computer")
    assert r.status_code == 201, r.text
    out = r.json()["config"]
    original = xp.load(PROJECT_ROOT, MIXED)
    assert out["origin"] == {"duplicated_from": MIXED} and out["name"] == "6G copy"
    assert [(c["id"], c["selected"]) for c in out["carriers"]] == \
        [(c["id"], c["id"].startswith("c6g") or c["id"] == "nr_3500") for c in ca.presets(PROJECT_ROOT)]
    # beside the two candidate 6G presets: the 5G mid-band reference of the site-reuse indicator (no spectral overlap)
    for s, o in zip(out["stations"], original.stations, strict=True):
        assert (s["carriers"] is None) == (o["carriers"] is None)
        if s["carriers"] is not None:
            assert [c["carrier_id"] for c in s["carriers"]] == ["nr_3500", "c6g_8000", "c6g_15000"]
    assert (folder / f"{out['experiment_id']}.json").is_file()
    assert client.post("/api/v1/experiments", json={"name": "x", "as_candidate_6g": True},
                       headers=H).status_code == 422


def test_a_carrier_switched_off_on_several_stations_and_the_mast_of_a_roof(client, folder):
    config = _config(MIXED)
    ids = [s["station_id"] for s in config["stations"]][:2]
    carrier = next(c["id"] for c in config["carriers"] if c.get("selected", True))
    r = client.post("/api/v1/experiments/station-carriers", json={
        "config": config, "station_id": ids[0], "station_ids": ids, "op": "set", "carrier_id": carrier,
        "field": "enabled", "value": False}, headers=H)
    assert r.status_code == 200, r.text
    out = r.json()
    e = xp.Experiment.from_dict(config)
    for got, s in zip(out["stations"], [x for x in xp.stations(e) if x.station_id in ids], strict=True):
        listed, selected = da.listed_carriers(s, config["carriers"])
        assert got == json.loads(json.dumps(asdict(da.edit_station_carrier(s, listed, selected, carrier, "enabled",
                                                                           False))))
    roof = next(s for s in xp.stations(e) if s.mount == ws.ROOFTOP)
    mast = client.post("/api/v1/experiments/station-carriers", json={
        "config": config, "station_id": roof.station_id, "op": "mast", "value": 7.5}, headers=H).json()
    assert mast["station"]["antenna_height_m"] == roof.roof_height_m + 7.5
    bad = client.post("/api/v1/experiments/station-carriers", json={
        "config": config, "station_id": roof.station_id, "op": "mast", "value": True}, headers=H)
    assert bad.status_code == 422


# ---------------------------------------------------------------- Phase 4 review
def test_validation_gives_the_limitations_deviations_bearings_and_display_category(client, folder):
    config = _config(MIXED)
    v = client.post("/api/v1/experiments/validate", json={"config": config}, headers=H).json()
    ctx = _ctx(config)
    assert v["limitations"] == json.loads(json.dumps(da.limitation_texts(ctx.exp)))
    assert v["limitations"] and all(x["ar"] and x["en"] for x in v["limitations"])
    assert [x["text"] for x in v["deviation_texts"]] == v["classification"]["deviations"]   # every one, none cut
    assert v["candidate_6g"] == [c["id"] for c in config["carriers"] if c["preset"].startswith("c6g")]
    assert v["dataset"]["mechanisms"] == asdict(ctx.exp.config.mechanisms)
    assert v["dataset"]["site_rule"]["antenna_position"] == ctx.exp.site_rule.get("antenna_position")
    stations = xp.stations(xp.Experiment.from_dict(config))
    for got, s in zip(v["stations"], stations, strict=True):
        assert got["bearings_deg"] == list(s.bearings_deg)
        b = ctx.building(s.building_id) if s.mount == ws.ROOFTOP else None
        assert got["height_display"] == (da.height_display(b) if b is not None else None)


def test_a_synthetic_roof_is_shown_as_synthetic(client, folder):
    config = _config()
    placed = client.post("/api/v1/experiments/rule-stations", json={"config": config, "count": 10}, headers=H).json()
    v = client.post("/api/v1/experiments/validate", json={"config": {**config, "stations": placed["stations"]}},
                    headers=H).json()
    ctx = _ctx(config)
    shown = {s["station_id"]: s["height_display"] for s in v["stations"]}
    for s in placed["stations"]:
        b = ctx.building(s["building_id"])
        assert shown[s["station_id"]] == da.height_display(b)
        if b.height.category == "placeholder" and b.height.source.startswith("model:"):
            assert shown[s["station_id"]] == "synthetic"                      # never "placeholder"


def test_the_rule_roofs_of_the_map_are_the_cores(client, folder):
    config = _config()
    out = client.post("/api/v1/experiments/rule-roofs", json={"config": config}, headers=H).json()
    cands = ws.rule_candidates(_ctx(config))
    assert [(c["building_id"], c["x"], c["y"]) for c in out["candidates"]] == \
        [(c.building_id, float(c.x), float(c.y)) for c in cands]
    assert all(c["lon"] is not None for c in out["candidates"])


def test_generations_carry_the_serving_share_of_each_station(client, folder):
    config = _config(MIXED)
    carrier = next(c["id"] for c in config["carriers"] if c.get("selected", True))
    r = client.post("/api/v1/experiments/evaluate", json={"config": config, "carrier": carrier}, headers=H)
    if r.status_code == 409:
        pytest.skip("the acceptance traces are not cached here")
    ev = r.json()
    assert [x["text"] for x in ev["deviation_texts"]] == (ev["classification"] or {}).get("deviations", [])
    from bns_studio.services import design as dz
    for g in ev["generations"]:
        stored = dz.stored(g["evaluation_id"])
        expected = da.serving_share_per_station(stored.layers["serving_station"], stored.outdoor, ev["station_ids"])
        assert g["served_share_per_station"] == pytest.approx(expected)
        assert set(g["served_share_per_station"]) <= set(ev["station_ids"])


def test_new_experiments_are_created_exclusively(client, folder, monkeypatch):
    ids = iter(["exp-fixed-a", "exp-fixed-a", "exp-fixed-b"])
    monkeypatch.setattr(xp, "new_id", lambda name: next(ids))
    first = client.post("/api/v1/experiments", json={"name": "same"}, headers=H).json()
    second = client.post("/api/v1/experiments", json={"name": "same"}, headers=H).json()
    assert (first["experiment_id"], second["experiment_id"]) == ("exp-fixed-a", "exp-fixed-b")
    assert json.loads((folder / "exp-fixed-a.json").read_text(encoding="utf-8"))["created_utc"] == \
        first["config"]["created_utc"]                                     # the first one was not replaced
