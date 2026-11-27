from __future__ import annotations

import json

import pytest
from studio_data import EXPERIMENT, needs

from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT

FILE = xp.folder(PROJECT_ROOT) / f"{EXPERIMENT}.json"


def test_experiments_are_listed_with_their_runs(client):
    needs(FILE, "the demonstration experiment")
    body = {e["experiment_id"]: e for e in client.get("/api/v1/experiments").json()}
    assert set(body) == {e.experiment_id for e in xp.list_all(PROJECT_ROOT)}
    demo = body[EXPERIMENT]
    assert demo["run_ids"] == xp.runs_of(PROJECT_ROOT, EXPERIMENT) and demo["runs"] == len(demo["run_ids"])
    e = xp.load(PROJECT_ROOT, EXPERIMENT)
    assert demo["enabled_stations"] == sum(1 for s in e.stations if s.get("enabled", True))


def test_detail_derives_by_the_workspace_functions(client):
    needs(FILE, "the demonstration experiment")
    body = client.get(f"/api/v1/experiments/{EXPERIMENT}").json()
    assert body["config"] == json.loads(FILE.read_text(encoding="utf-8"))
    e = xp.load(PROJECT_ROOT, EXPERIMENT)
    stations = xp.stations(e)
    for s, d in zip(stations, body["stations"], strict=True):
        assert d["carriers_mode"] == ("all" if s.carriers is None else "explicit")
        assert abs(d["lon"] - 44.4085) < 0.02 and abs(d["lat"] - 33.328) < 0.02
        for on in d["on_carriers"]:
            v = ws.on_carrier(s, on["carrier_id"])
            assert on["transmitting"] == (v is not None)
            if v is not None:
                assert on["bearings_deg"] == list(v.bearings_deg) and on["tx_power_dbm"] == v.tx_power_dbm


def test_classification_is_the_workspace_classification(client):
    needs(FILE, "the demonstration experiment")
    body = client.get(f"/api/v1/experiments/{EXPERIMENT}").json()
    e = xp.load(PROJECT_ROOT, EXPERIMENT)
    carriers = [c for c in e.carriers if c.get("selected", True)]
    c = ws.classify(xp.context(PROJECT_ROOT, e), xp.stations(e), xp.radio(e), carriers=carriers, network=carriers)
    got = body["classification"]
    assert got["label"] == c.label and got["result"] == c.result and got["deviations"] == list(c.deviations)
    assert got["placement"] == c.placement and got["validation_scope"] == c.validation_scope
    assert client.get(f"/api/v1/experiments/{EXPERIMENT}").json()["classification"] == got      # cached: same


def test_explicit_station_carriers_are_derived_per_carrier(client):
    explicit = [e for e in xp.list_all(PROJECT_ROOT) if any(s.get("carriers") is not None for s in e.stations)]
    if not explicit:
        pytest.skip("no experiment with station-specific carriers on this computer")
    e = explicit[0]
    body = client.get(f"/api/v1/experiments/{e.experiment_id}").json()
    for s, d in zip(xp.stations(e), body["stations"], strict=True):
        if s.carriers is not None:
            assert d["carriers_mode"] == "explicit"
            own = {c.carrier_id for c in s.carriers if c.enabled}
            for on in d["on_carriers"]:
                assert on["transmitting"] == (s.enabled and on["carrier_id"] in own)


@pytest.mark.parametrize("bad", ["..", "%2e%2e", "..%5C..%5Cconfigs%5Capprovals", "no-such-experiment", ".deleted"])
def test_unknown_or_traversing_experiment_ids_answer_404(client, bad):
    assert client.get(f"/api/v1/experiments/{bad}").status_code == 404
