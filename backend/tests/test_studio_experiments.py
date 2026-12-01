"""Phase 3: writing experiments from the studio (through bns.app.experiments, mirrored into the database), the 409
conflict with its difference, drafts, live validation and the carrier edits.

Every test works in a temporary experiments folder (BNS_EXPERIMENTS_DIR, honoured by bns.app.experiments): the real
outputs/experiments files are only read (copied into it)."""

from __future__ import annotations

import copy
import json
import shutil
import time
from dataclasses import asdict

import pytest
from sqlalchemy import select
from studio_data import EXPERIMENT, SCENE, TOKEN, needs

from bns.app import carriers as ca
from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT
from bns_studio.database import models as m
from bns_studio.migration.importer import experiment_dict
from bns_studio.services import design as dz
from bns_studio.services import experiments as store

REAL = PROJECT_ROOT / "outputs" / "experiments"
H = {"x-csrf-token": TOKEN}
MIXED = "exp-20261127T200551-acceptance-mixed-generation-netw-43a0"
VARIANT_RUN = "exp-20261127T201127-acceptance-variant-bs-02-on-3-55-6662"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A temporary experiments folder holding copies of the real demonstration and acceptance experiments."""
    needs(SCENE, "the study district's scene")
    out = tmp_path / "experiments"
    out.mkdir()
    for name in (EXPERIMENT, MIXED, VARIANT_RUN):
        if (REAL / f"{name}.json").is_file():
            shutil.copy2(REAL / f"{name}.json", out / f"{name}.json")
    monkeypatch.setenv(xp.ENV, str(out))
    return out


def _file(folder, eid: str) -> dict:
    return json.loads((folder / f"{eid}.json").read_text(encoding="utf-8"))


def _db_dict(client, eid: str) -> dict:
    with client.app.state.db.session() as s:
        return experiment_dict(s, eid)


def _events(client, topic="experiment") -> list[m.Event]:
    with client.app.state.db.session() as s:
        return list(s.scalars(select(m.Event).where(m.Event.topic == topic).order_by(m.Event.seq)))


def _audits(client, entity_id: str, action: str | None = None) -> list[m.AuditLog]:
    with client.app.state.db.session() as s:
        q = select(m.AuditLog).where(m.AuditLog.entity_id == entity_id)
        if action:
            q = q.where(m.AuditLog.action == action)
        return list(s.scalars(q.order_by(m.AuditLog.id)))


def _create(client, name="Phase 3 test") -> dict:
    r = client.post("/api/v1/experiments", json={"name": name}, headers=H)
    assert r.status_code == 201, r.text
    return r.json()


def _demo_station() -> dict:
    return copy.deepcopy(json.loads((REAL / f"{EXPERIMENT}.json").read_text(encoding="utf-8"))["stations"][0])


# ---------------------------------------------------------------- create, save, mirror
def test_new_experiment_comes_from_the_research_baseline_and_is_mirrored(client, folder):
    body = _create(client)
    eid = body["experiment_id"]
    stored = _file(folder, eid)
    assert body["config"] == stored and body["mirror"]["outcome"] == "imported"
    e = xp.Experiment.from_dict(stored)
    ctx = xp.context(PROJECT_ROOT, e)
    assert stored["profile"] == "preview" and stored["backend"] == "cpu" and stored["stations"] == []
    assert stored["template"] == asdict(ws.StationTemplate.baseline(ctx))
    assert stored["radio"] == asdict(ws.RadioSettings.baseline(ctx))
    assert stored["carriers"] == [{**c, "selected": True} for c in ca.presets(PROJECT_ROOT)]
    assert stored["variant"] == dz.default_variant(PROJECT_ROOT, stored["area"])
    # the database copy rebuilds the file exactly; an audit row and an event recorded the creation
    assert _db_dict(client, eid) == stored
    row_id = body["mirror"]["id"]
    created = _audits(client, row_id, "create")
    assert created and created[-1].diff["difference"]["fields"]["name"] == [None, "Phase 3 test"]
    ev = [e for e in _events(client) if e.payload.get("experiment_id") == eid]
    assert [e.type for e in ev] == ["experiment.saved"] and ev[0].payload["action"] == "create"


def test_save_writes_the_file_through_the_core_and_the_database_agrees(client, folder):
    body = _create(client)
    eid, base = body["experiment_id"], body["config"]
    config = copy.deepcopy(base)
    config["radio"]["interference_activity"] = 0.5
    config["stations"] = [_demo_station()]
    r = client.put(f"/api/v1/experiments/{eid}", json={"config": config, "base_modified_utc": base["modified_utc"],
                                                       "base_sha256": body["sha256"]}, headers=H)
    assert r.status_code == 200, r.text
    saved = r.json()
    stored = _file(folder, eid)
    assert saved["config"] == stored and stored["radio"]["interference_activity"] == 0.5
    assert [s["station_id"] for s in stored["stations"]] == ["S1"] and stored["created_utc"] == base["created_utc"]
    assert _db_dict(client, eid) == stored                       # experiment_dict round trip
    assert saved["mirror"]["outcome"] == "updated"
    diff = saved["difference"]
    assert diff["fields"] == {"radio.interference_activity": [1.0, 0.5]}
    assert diff["stations"]["added"] == ["S1"] and not diff["stations"]["removed"]
    audit = _audits(client, saved["mirror"]["id"], "update")[-1]
    assert audit.diff["difference"] == diff and audit.actor == "local"
    with client.app.state.db.session() as s:
        row = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == eid))
        assert len(row.stations) == 1 and row.stations[0].carriers_mode == "all" and not row.deleted
    # an unchanged second save from the new version is accepted
    again = client.put(f"/api/v1/experiments/{eid}", headers=H, json={
        "config": stored, "base_modified_utc": stored["modified_utc"], "base_sha256": saved["sha256"]})
    assert again.status_code == 200 and store.is_empty(again.json()["difference"])


def test_a_station_with_explicit_and_empty_carriers_keeps_its_mode(client, folder):
    body = _create(client)
    eid, config = body["experiment_id"], copy.deepcopy(body["config"])
    one, none_ = _demo_station(), _demo_station()
    one["carriers"] = [asdict(ws.StationCarrier.of(ws.Station.from_dict(one), "lte_1800", tx_power_dbm=40.0))]
    none_.update(station_id="S2", carriers=[], x=one["x"] + 0.0, y=one["y"])
    config["stations"] = [one, none_]
    r = client.put(f"/api/v1/experiments/{eid}", headers=H, json={
        "config": config, "base_modified_utc": config["modified_utc"], "base_sha256": body["sha256"]})
    assert r.status_code == 200, r.text
    stored = _file(folder, eid)
    assert stored["stations"][0]["carriers"][0]["tx_power_dbm"] == 40.0 and stored["stations"][1]["carriers"] == []
    assert _db_dict(client, eid) == stored
    with client.app.state.db.session() as s:
        row = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == eid))
        modes = {st.station_key: (st.carriers_mode, len(st.carriers)) for st in row.stations}
    assert modes == {"S1": ("explicit", 1), "S2": ("explicit", 0)}


# ---------------------------------------------------------------- conflicts
def test_a_stale_base_answers_409_with_the_current_configuration_and_the_difference(client, folder):
    body = _create(client)
    eid, base = body["experiment_id"], body["config"]
    time.sleep(1.1)                     # the core's modification time has a resolution of one second
    # another writer (the Streamlit workspace) saves through the core
    other = xp.Experiment.from_dict({**base, "rx_height_m": 2.0, "modified_utc": "2000-01-01T00:00:00+00:00"})
    theirs = xp.save(PROJECT_ROOT, other).to_dict()
    before = (folder / f"{eid}.json").read_bytes()
    mine = copy.deepcopy(base)
    mine["radio"]["noise_figure_db"] = 7.0
    r = client.put(f"/api/v1/experiments/{eid}", headers=H, json={
        "config": mine, "base_modified_utc": base["modified_utc"], "base_sha256": body["sha256"]})
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "experiment_conflict"
    assert err["details"]["current"] == theirs and err["details"]["modified_utc"] == theirs["modified_utc"]
    diff = err["details"]["difference"]
    assert diff["fields"]["rx_height_m"] == [2.0, base["rx_height_m"]]
    assert diff["fields"]["radio.noise_figure_db"] == [theirs["radio"]["noise_figure_db"], 7.0]
    assert (folder / f"{eid}.json").read_bytes() == before        # nothing written
    # keeping mine after confirming: saved over the current version
    over = client.put(f"/api/v1/experiments/{eid}", headers=H, json={
        "config": mine, "base_modified_utc": theirs["modified_utc"], "base_sha256": err["details"]["sha256"]})
    assert over.status_code == 200 and _file(folder, eid)["radio"]["noise_figure_db"] == 7.0


def test_a_change_within_the_same_second_is_caught_by_the_checksum(client, folder):
    body = _create(client)
    eid, base = body["experiment_id"], body["config"]
    path = folder / f"{eid}.json"
    changed = {**base, "notes": "edited elsewhere"}
    path.write_text(json.dumps(changed, indent=1, ensure_ascii=False), encoding="utf-8")   # same modified_utc
    r = client.put(f"/api/v1/experiments/{eid}", json={"config": base, "base_modified_utc": base["modified_utc"],
                                                       "base_sha256": body["sha256"]}, headers=H)
    assert r.status_code == 409 and r.json()["error"]["details"]["difference"]["fields"]["notes"] == \
        ["edited elsewhere", base["notes"]]
    assert client.put(f"/api/v1/experiments/{eid}", json={"config": base}, headers=H).status_code == 428


def test_invalid_configurations_are_refused_with_the_cores_codes(client, folder):
    body = _create(client)
    eid, config = body["experiment_id"], copy.deepcopy(body["config"])
    s = _demo_station()
    s["tx_power_dbm"] = 99.0
    config["stations"] = [s, copy.deepcopy(s)]
    r = client.put(f"/api/v1/experiments/{eid}", headers=H, json={
        "config": config, "base_modified_utc": config["modified_utc"], "base_sha256": body["sha256"]})
    assert r.status_code == 422
    codes = {e["code"] for e in r.json()["error"]["details"]["errors"]}
    assert {"value_range", "station_duplicate"} <= codes
    assert _file(folder, eid) == body["config"]


# ---------------------------------------------------------------- save as, rename, duplicate, delete
def test_save_as_rename_duplicate_and_delete(client, folder):
    body = _create(client)
    eid, config = body["experiment_id"], copy.deepcopy(body["config"])
    config["stations"] = [_demo_station()]
    copy_ = client.post(f"/api/v1/experiments/{eid}/save-as", json={"config": config, "name": "Copy B"}, headers=H)
    assert copy_.status_code == 201, copy_.text
    new = copy_.json()["config"]
    assert new["experiment_id"] != eid and new["origin"] == {"saved_as_from": eid} and len(new["stations"]) == 1
    assert _file(folder, eid)["stations"] == []                   # the original stays as saved
    assert _db_dict(client, new["experiment_id"]) == _file(folder, new["experiment_id"])

    renamed = client.post(f"/api/v1/experiments/{eid}/rename", headers=H, json={
        "name": "Renamed", "base_modified_utc": body["modified_utc"], "base_sha256": body["sha256"]})
    assert renamed.status_code == 200 and _file(folder, eid)["name"] == "Renamed"
    assert renamed.json()["difference"]["fields"]["name"] == ["Phase 3 test", "Renamed"]

    dup = client.post("/api/v1/experiments", json={"name": "Dup", "duplicate_of": eid}, headers=H)
    assert dup.status_code == 201 and dup.json()["config"]["origin"] == {"duplicated_from": eid}

    gone = client.delete(f"/api/v1/experiments/{eid}", headers=H)
    assert gone.status_code == 200, gone.text
    out = gone.json()
    assert not (folder / f"{eid}.json").exists()
    moved = list((folder / ".deleted").glob(f"{eid}.*.json"))
    assert len(moved) == 1 and out["moved_to"] == f".deleted/{moved[0].name}" and out["mirror"]["outcome"] == "updated"
    with client.app.state.db.session() as s:
        assert s.scalar(select(m.Experiment.deleted).where(m.Experiment.legacy_id == eid)) is True
    assert client.get(f"/api/v1/experiments/{eid}").status_code == 404
    assert [e.type for e in _events(client) if e.payload.get("experiment_id") == eid][-1] == "experiment.deleted"


def test_writes_need_the_session_token(client, folder):
    assert client.post("/api/v1/experiments", json={"name": "x"}).status_code == 403


# ---------------------------------------------------------------- drafts
def test_drafts_keep_unsaved_edits_and_a_save_drops_them(client, folder):
    body = _create(client)
    eid, config = body["experiment_id"], copy.deepcopy(body["config"])
    assert client.get(f"/api/v1/experiments/{eid}/draft").json() is None
    config["radio"]["coverage_threshold"] = -5.0
    base = {"base_modified_utc": body["modified_utc"], "base_sha256": body["sha256"]}
    r = client.put(f"/api/v1/experiments/{eid}/draft", json={"config": config, **base}, headers=H)
    assert r.status_code == 200 and r.json()["revision"] == 1
    config["radio"]["coverage_threshold"] = -6.0
    again = client.put(f"/api/v1/experiments/{eid}/draft", json={"config": config, **base}, headers=H)
    assert again.json()["revision"] == 2
    got = client.get(f"/api/v1/experiments/{eid}/draft").json()
    assert got["config"] == config and got["base_modified_utc"] == body["modified_utc"]
    assert _file(folder, eid)["radio"]["coverage_threshold"] != -5.0         # a draft is never the experiment
    saved = client.put(f"/api/v1/experiments/{eid}", json={"config": config, **base}, headers=H)
    assert saved.status_code == 200
    assert client.get(f"/api/v1/experiments/{eid}/draft").json() is None
    now = {"base_modified_utc": saved.json()["modified_utc"], "base_sha256": saved.json()["sha256"]}
    assert client.put(f"/api/v1/experiments/{eid}/draft", json={"config": config, **now}, headers=H).status_code == 200
    assert client.delete(f"/api/v1/experiments/{eid}/draft", headers=H).status_code == 204
    assert client.get(f"/api/v1/experiments/{eid}/draft").json() is None


# ---------------------------------------------------------------- live validation
def _validate(client, config) -> dict:
    r = client.post("/api/v1/experiments/validate", json={"config": config}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def test_validation_errors_are_hard_technical_problems(client, folder):
    base = _create(client)["config"]
    s = _demo_station()
    cases = {
        "variant_unknown": {**base, "variant": "no-such-variant"},
        "profile_unknown": {**base, "profile": "huge"},
        "backend_unknown": {**base, "backend": "tpu"},
        "value_range": {**base, "rx_height_m": 50.0},
        "radio_missing": {**base, "radio": {"coverage_threshold": -10.0}},
        "station_duplicate": {**base, "stations": [s, copy.deepcopy(s)]},
        "station_carrier_unknown": {**base, "stations": [{**s, "carriers": [
            {**asdict(ws.StationCarrier.of(ws.Station.from_dict(s), "lte_1800")), "carrier_id": "lte_9999"}]}]},
        "station_outside_scene": {**base, "stations": [{**s, "x": 5000.0, "mount": "hypothetical",
                                                        "building_id": None, "roof_height_m": None}]},
        "carrier_frequency_range": {**base, "carriers": [*base["carriers"], {
            **base["carriers"][1], "id": "nr_3500.f500000b100", "frequency_hz": 500e9, "custom": True,
            "added": True}]},
        "name_required": {**base, "name": "  "},
    }
    for code, config in cases.items():
        out = _validate(client, config)
        assert not out["valid"], code
        assert code in {e["code"] for e in out["errors"]}, (code, out["errors"])
    ok = _validate(client, {**base, "stations": [s]})
    assert ok["valid"] and not ok["errors"]


def test_numbers_from_a_browser_validate_like_the_stored_floats(client, folder):
    """JSON from a browser writes 1800000000 for 1800000000.0: the carrier rules compare numbers as numbers."""
    base = _create(client)["config"]
    as_ints = json.loads(json.dumps(base).replace(".0,", ",").replace(".0}", "}"))
    f = as_ints["carriers"][0]["frequency_hz"]
    assert f == 1800000000 and isinstance(f, int)
    out = _validate(client, {**as_ints, "stations": [_demo_station()]})
    assert out["valid"], out["errors"]


def test_validation_warnings_and_the_classification_preview(client, folder):
    base = _create(client)["config"]
    ctx = xp.context(PROJECT_ROOT, xp.Experiment.from_dict(base))
    s1 = _demo_station()
    hyp = {**s1, "station_id": "S2", "x": s1["x"] + 10.0, "mount": "hypothetical", "building_id": None,
           "roof_height_m": None, "height_category": None, "meets_site_rule": None, "antenna_height_m": 20.0,
           "origin": "manual"}
    low = next(b for b in ctx.exp.receiver_buildings if not ws.meets_rule(ctx, b)
               and b.height.height_m < ctx.exp.candidate_rule["min_roof_height_m"]
               and not b.tags.get("historic") and b.polygon.area > 200)
    p = low.polygon.representative_point()
    tpl = ws.StationTemplate.baseline(ctx)
    on_low = asdict(ws.place(ctx, p.x, p.y, tpl, [ws.Station.from_dict(s1)]))
    config = {**base, "stations": [s1, hyp, {**on_low, "station_id": "S3"}]}
    out = _validate(client, config)
    assert out["valid"], out["errors"]
    by = {(w["code"], w["station"]) for w in out["warnings"]}
    assert ("hypothetical", "S2") in by and ("spacing", "S1") in by and ("spacing", "S2") in by
    assert ("off_rule_roof", "S3") in by and ("below_rule_height", "S3") in by
    stations = [ws.Station.from_dict(d) for d in config["stations"]]
    carriers = [c for c in base["carriers"] if c.get("selected", True)]
    radio = ws.RadioSettings(**base["radio"])
    c = ws.classify(ctx, stations, radio, carriers=carriers, network=carriers)
    assert out["classification"]["label"] == c.label and out["deviations"] == list(c.deviations)
    assert out["classification"]["placement"] == c.placement == "Hypothetical placement"
    near = {d["station_id"]: d["nearest_station_m"] for d in out["stations"]}
    assert near["S1"] == pytest.approx(ws.nearest_station_m(stations[0], stations))


def test_validation_of_mixed_generation_stations(client, folder):
    base = _create(client)["config"]
    s1 = _demo_station()
    own = asdict(ws.StationCarrier.of(ws.Station.from_dict(s1), "lte_1800"))
    only_lte = {**s1, "carriers": [own]}
    silent = {**s1, "station_id": "S2", "x": s1["x"] + 300.0, "mount": "hypothetical", "building_id": None,
              "roof_height_m": None, "antenna_height_m": 30.0, "carriers": []}
    out = _validate(client, {**base, "stations": [only_lte, silent]})
    assert out["valid"], out["errors"]
    tx = {c["carrier_id"]: c["transmitting_stations"] for c in out["carriers"]}
    assert tx["lte_1800"] == ["S1"] and all(v == [] for k, v in tx.items() if k != "lte_1800")
    assert {w["carrier"] for w in out["warnings"] if w["code"] == "no_transmitter"} == \
        {c["id"] for c in base["carriers"]} - {"lte_1800"}
    modes = {d["station_id"]: d["carriers_mode"] for d in out["stations"]}
    assert modes == {"S1": "explicit", "S2": "explicit"}
    s2 = next(d for d in out["stations"] if d["station_id"] == "S2")
    assert not any(c["transmitting"] for c in s2["on_carriers"])
    assert any(d.startswith("S1 carriers: lte_1800") for d in out["deviations"])
    assert any(d.startswith("S2 carriers: none") for d in out["deviations"])


def test_the_acceptance_experiments_validate_as_saved(client, folder):
    for eid in (MIXED, VARIANT_RUN, EXPERIMENT):
        if not (folder / f"{eid}.json").exists():
            continue
        out = _validate(client, _file(folder, eid))
        assert out["valid"], (eid, out["errors"])


# ---------------------------------------------------------------- carrier edits
def test_carrier_edits_follow_the_cores_rules(client, folder):
    base = _create(client)["config"]
    s1 = _demo_station()
    s1["carriers"] = [asdict(ws.StationCarrier.of(ws.Station.from_dict(s1), "nr_3500"))]
    config = {**base, "stations": [s1]}

    def edit(**body):
        return client.post("/api/v1/experiments/carriers", json={"config": config, **body}, headers=H)

    added = edit(op="add", preset="nr_3500", frequency_hz=3.55e9, bandwidth_hz=100e6)
    assert added.status_code == 200, added.text
    new = added.json()["carriers"][-1]
    assert new["id"] == "nr_3500.f3550b100" and new["added"] and new["custom"]
    scene = PROJECT_ROOT / "data" / "scenes" / base["area"] / base["variant"]
    assert {k: v for k, v in new.items() if k not in ("selected", "added")} == \
        ca.customize(ca.preset(PROJECT_ROOT, "nr_3500"), frequency_hz=3.55e9, bandwidth_hz=100e6, scene_dir=scene)
    refused = edit(op="add", preset="nr_3500", frequency_hz=500e9, bandwidth_hz=100e6)
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "carrier_frequency_range"
    assert edit(op="add", preset="nr_3500", frequency_hz=3.5e9, bandwidth_hz=2e9).json()["error"]["code"] == \
        "carrier_bandwidth_range"
    # editing nr_3500 renames it: the station's own carrier follows
    custom = edit(op="customize", carrier_id="nr_3500", frequency_hz=3.6e9).json()
    assert custom["carriers"][1]["id"] == "nr_3500.f3600b100"
    assert custom["stations"][0]["carriers"][0]["carrier_id"] == "nr_3500.f3600b100"
    same = edit(op="equal_bandwidth", bandwidth_hz=20e6).json()["carriers"]
    assert {c["bandwidth_hz"] for c in same} == {20e6}
    config = {**config, "carriers": added.json()["carriers"]}
    removed = edit(op="remove", carrier_id="nr_3500.f3550b100").json()
    assert [c["id"] for c in removed["carriers"]] == [c["id"] for c in base["carriers"]]
    assert edit(op="remove", carrier_id="lte_1800").json()["error"]["code"] == "carrier_not_added"
    reset = edit(op="reset").json()
    assert [c["id"] for c in reset["carriers"]] == [c["id"] for c in ca.presets(PROJECT_ROOT)]
    # the added carrier is a valid configuration as the core derived it
    assert _validate(client, {**config, "carriers": added.json()["carriers"]})["valid"]



def test_manual_station_duplicate_keeps_carrier_membership_and_persists(client, folder):
    created = _create(client)
    config = copy.deepcopy(created["config"])
    eid = created["experiment_id"]
    # Use a recorded roof location; the ground/roof conversion stays in the core.
    sample = _demo_station()
    ctx = xp.context(PROJECT_ROOT, xp.Experiment.from_dict(config))
    lon, lat = ctx.exp.area.transformer().transform(sample["x"], sample["y"], direction="INVERSE")
    first = config["carriers"][0]["id"]
    url = f"/api/v1/experiments/{eid}/placement"
    r = client.post(url, json={"lon": lon, "lat": lat, "config": config,
                               "mount": "rooftop", "carrier_ids": [first]}, headers=H)
    assert r.status_code == 200, r.text
    station = r.json()["station"]
    assert [c["carrier_id"] for c in station["carriers"]] == [first]
    config["stations"] = [station]
    same = client.post(url, json={"lon": lon, "lat": lat, "config": config,
                                  "duplicate_station_id": station["station_id"]}, headers=H)
    assert same.status_code == 422, same.text
    # Pick another actual roof through the existing site rule, if there is one.
    candidates = ws.rule_candidates(ctx)
    other = next((c for c in candidates if c.building_id != station["building_id"]), None)
    if other is None:
        pytest.skip("fixture has no second candidate roof")
    lon2, lat2 = ctx.exp.area.transformer().transform(other.x, other.y, direction="INVERSE")
    copied = client.post(url, json={"lon": lon2, "lat": lat2, "config": config,
                                    "duplicate_station_id": station["station_id"]}, headers=H)
    assert copied.status_code == 200, copied.text
    second = copied.json()["station"]
    assert second["station_id"] != station["station_id"]
    assert second["carriers"] == station["carriers"]
    config["stations"].append(second)
    r = client.put(f"/api/v1/experiments/{eid}", json={"config": config,
                   "base_modified_utc": created["config"]["modified_utc"],
                   "base_sha256": created["sha256"]}, headers=H)
    assert r.status_code == 200, r.text
    assert _file(folder, eid)["stations"] == _db_dict(client, eid)["stations"]


def test_manual_station_placement_rejects_wrong_mount_and_unknown_carrier(client, folder):
    created = _create(client)
    config = created["config"]
    sample = _demo_station()
    ctx = xp.context(PROJECT_ROOT, xp.Experiment.from_dict(config))
    lon, lat = ctx.exp.area.transformer().transform(sample["x"], sample["y"], direction="INVERSE")
    url = f"/api/v1/experiments/{created['experiment_id']}/placement"
    r = client.post(url, json={"lon": lon, "lat": lat, "config": config,
                               "mount": "hypothetical", "ground_height_m": 5}, headers=H)
    assert r.status_code == 422
    r = client.post(url, json={"lon": lon, "lat": lat, "config": config,
                               "carrier_ids": ["unknown-carrier"]}, headers=H)
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_carrier"
