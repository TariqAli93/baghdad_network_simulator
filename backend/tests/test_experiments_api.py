from __future__ import annotations

import json

import pytest
from pinned import pinned_demo  # noqa: F401  (fixture)
from studio_data import EXPERIMENT, SCENE, needs

from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT

pytestmark = pytest.mark.usefixtures("pinned_demo")      # the committed experiments (backend/tests/pinned.py)


def _file():
    return xp.folder(PROJECT_ROOT) / f"{EXPERIMENT}.json"


def test_experiments_are_listed_with_their_runs(client):
    needs(SCENE, "the study district's scene")
    body = {e["experiment_id"]: e for e in client.get("/api/v1/experiments").json()}
    assert set(body) == {e.experiment_id for e in xp.list_all(PROJECT_ROOT)}
    demo = body[EXPERIMENT]
    assert demo["run_ids"] == xp.runs_of(PROJECT_ROOT, EXPERIMENT) and demo["runs"] == len(demo["run_ids"])
    e = xp.load(PROJECT_ROOT, EXPERIMENT)
    assert demo["enabled_stations"] == sum(1 for s in e.stations if s.get("enabled", True))


def test_detail_derives_by_the_workspace_functions(client):
    needs(SCENE, "the study district's scene")
    body = client.get(f"/api/v1/experiments/{EXPERIMENT}").json()
    assert body["config"] == json.loads(_file().read_text(encoding="utf-8"))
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
    needs(SCENE, "the study district's scene")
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


def test_placement_snaps_a_station_to_a_roof_with_the_experiments_template(client, settings, pinned_demo):  # noqa: F811
    """bns.app.workspace.place decides; the response is not saved anywhere (the committed demonstration, pinned)."""
    from studio_data import EXPERIMENT as DEMO_EXPERIMENT
    needs(SCENE, "the study district's scene")
    detail = client.get(f"/api/v1/experiments/{DEMO_EXPERIMENT}").json()
    s1 = next(s for s in detail["stations"] if s["lon"] is not None)
    before = (pinned_demo / f"{DEMO_EXPERIMENT}.json").read_bytes()
    r = client.post(f"/api/v1/experiments/{DEMO_EXPERIMENT}/placement", json={"lon": s1["lon"], "lat": s1["lat"]},
                    headers={"x-csrf-token": settings.session_token})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["station"]["mount"] == "rooftop" and body["station"]["building_id"]
    # the template's values (the demonstration keeps the research baseline)
    assert body["station"]["tx_power_dbm"] == body["template"]["tx_power_dbm"] == 46.0
    assert body["template"]["pattern"] == "tr38901"
    assert body["station"]["antenna_height_m"] > body["station"]["roof_height_m"]
    assert (pinned_demo / f"{DEMO_EXPERIMENT}.json").read_bytes() == before


def test_placement_refusals_come_from_the_core(client, settings, pinned_demo):  # noqa: F811
    from studio_data import EXPERIMENT as DEMO_EXPERIMENT
    needs(SCENE, "the study district's scene")
    # far outside the study area
    r = client.post(f"/api/v1/experiments/{DEMO_EXPERIMENT}/placement", json={"lon": 44.6, "lat": 33.5},
                    headers={"x-csrf-token": settings.session_token})
    assert r.status_code == 422 and r.json()["error"]["code"].startswith("placement_")
