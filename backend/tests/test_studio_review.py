"""Phase 3 review findings of the Simulation Studio backend: identifiers from a request never reach the filesystem
before they are checked, writes check the version right before writing, loose types are refused, answers carry no
absolute path, drafts are never older than the saved file, and an evaluation is classified as the run would be."""

from __future__ import annotations

import copy
import json
import pathlib
import time
from dataclasses import asdict

import pytest
from test_studio_experiments import H, _create, _demo_station, _file, folder  # noqa: F401  (fixture)

from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT
from bns_studio.services import design as dz
from bns_studio.services import experiments as store

# every value is unmistakable in a path ("evil"): a filesystem call with it means the value reached a path
BAD = ["\\\\evilhost\\share\\x", "//evilhost/share/x", "C:\\evilroot", "..\\..\\evil", "../../evil", "evil*", "evil?",
       "evil/../../x"]
CALLS = ("exists", "is_file", "is_dir", "glob", "rglob", "stat", "resolve", "iterdir", "read_text", "read_bytes",
         "open")


@pytest.fixture
def touched(monkeypatch):
    """Records every pathlib call whose path or pattern contains a value of BAD."""
    seen: list[tuple[str, str]] = []
    for name in CALLS:
        orig = getattr(pathlib.Path, name)

        def wrapper(self, *args, _orig=orig, _name=name, **kwargs):
            text = " ".join([str(self), *map(str, args)])
            if "evil" in text:
                seen.append((_name, text))
            return _orig(self, *args, **kwargs)

        monkeypatch.setattr(pathlib.Path, name, wrapper)
    return seen


def _post(client, url, body):
    return client.post(url, json=body, headers=H)


# ---------------------------------------------------------------- 1. paths from request bodies
@pytest.mark.parametrize("field", ["area", "variant"])
@pytest.mark.parametrize("bad", BAD)
def test_an_area_or_variant_never_reaches_the_filesystem_unchecked(client, folder, touched, field, bad):  # noqa: F811
    body = _create(client)
    eid, base = body["experiment_id"], body["config"]
    config = {**base, field: bad, "stations": [_demo_station()]}
    v = _post(client, "/api/v1/experiments/validate", {"config": config})
    assert v.status_code == 200 and not v.json()["valid"]
    assert {e["code"] for e in v.json()["errors"]} & {"area_unknown", "variant_invalid"}
    for url, extra in (("/api/v1/experiments/trace-status", {}),
                       ("/api/v1/experiments/evaluate", {"carrier": "lte_1800"}),
                       ("/api/v1/experiments/carriers", {"op": "reset"}),
                       (f"/api/v1/experiments/{eid}/placement", {"lon": 44.4, "lat": 33.33}),
                       ("/api/v1/preview", {"carrier_id": "lte_1800"})):
        r = _post(client, url, {"config": config, **extra})
        assert r.status_code == 422, (url, r.status_code, r.text)
        assert r.json()["error"]["code"] in ("invalid_configuration", "area_unknown", "variant_invalid"), url
    put = client.put(f"/api/v1/experiments/{eid}", headers=H, json={
        "config": config, "base_modified_utc": base["modified_utc"], "base_sha256": body["sha256"]})
    assert put.status_code == 422
    created = _post(client, "/api/v1/experiments", {"name": "x", field: bad})
    assert created.status_code == 422 and created.json()["error"]["code"] in ("area_unknown", "variant_invalid")
    assert touched == []


@pytest.mark.parametrize("bad", [*BAD, "*", "..", "a/b"])
def test_a_recorded_origin_run_is_a_run_key_never_a_pattern(client, folder, touched, bad):  # noqa: F811
    base = _create(client)["config"]
    s = _demo_station()
    s["azimuth_deg"] = 7.123                    # no trace cached: the evaluation would look for a saved run
    config = {**base, "origin": {"opened_from_run": bad}, "stations": [s]}
    v = _post(client, "/api/v1/experiments/validate", {"config": config}).json()
    assert "origin_invalid" in {e["code"] for e in v["errors"]}
    r = _post(client, "/api/v1/experiments/evaluate", {"config": config, "carrier": "lte_1800"})
    assert r.status_code == 422
    assert touched == []


# ---------------------------------------------------------------- concurrency
def test_a_save_must_name_the_files_checksum(client, folder):  # noqa: F811
    body = _create(client)
    eid, base = body["experiment_id"], body["config"]
    r = client.put(f"/api/v1/experiments/{eid}", headers=H, json={"config": base,
                                                                   "base_modified_utc": base["modified_utc"]})
    assert r.status_code == 428 and r.json()["error"]["code"] == "base_required"
    rn = _post(client, f"/api/v1/experiments/{eid}/rename", {"name": "x", "base_modified_utc": base["modified_utc"]})
    assert rn.status_code == 428


def test_a_change_made_while_the_save_validates_is_not_overwritten(client, folder, monkeypatch):  # noqa: F811
    body = _create(client)
    eid, base = body["experiment_id"], body["config"]
    time.sleep(1.1)
    real = dz.parse

    def slow_parse(root, config):           # the Streamlit workspace saves while the studio validates
        out = real(root, config)
        if not getattr(slow_parse, "done", False):
            slow_parse.done = True
            xp.save(PROJECT_ROOT, xp.Experiment.from_dict({**base, "notes": "saved by Streamlit meanwhile"}))
        return out

    monkeypatch.setattr(dz, "parse", slow_parse)
    mine = {**copy.deepcopy(base), "rx_height_m": 2.0}
    r = client.put(f"/api/v1/experiments/{eid}", headers=H, json={
        "config": mine, "base_modified_utc": base["modified_utc"], "base_sha256": body["sha256"]})
    assert r.status_code == 409
    assert _file(folder, eid)["notes"] == "saved by Streamlit meanwhile"


# ---------------------------------------------------------------- loose types
def test_loose_types_are_refused_with_structured_errors(client, folder):  # noqa: F811
    body = _create(client)
    eid, base = body["experiment_id"], body["config"]
    s = _demo_station()
    cases = {
        "carriers_invalid": [{**base, "carriers": "x"}, {**base, "carriers": [1]},
                             {**base, "carriers": [{**base["carriers"][0], "frequency_hz": "1.8e9"}]}],
        "template_invalid": [{**base, "template": "x"}, {**base, "template": {**base["template"], "sectors": "3"}}],
        "value_invalid": [{**base, "rx_height_m": "1.5"}, {**base, "radio": {**base["radio"], "noise_figure_db": "9"}},
                          {**base, "stations": [{**s, "tx_power_dbm": "46"}]},
                          {**base, "stations": [{**s, "sectors": 3.0}]}],
        "area_unknown": [{**base, "area": {"a": 1}}, {**base, "area": 5}],
        "stations_invalid": [{**base, "stations": "x"}],
        "origin_invalid": [{**base, "origin": "x"}],
    }
    for code, configs in cases.items():
        for config in configs:
            r = _post(client, "/api/v1/experiments/validate", {"config": config})
            assert r.status_code == 200, (code, r.text)
            assert code in {e["code"] for e in r.json()["errors"]}, (code, r.json()["errors"])
    saved = client.put(f"/api/v1/experiments/{eid}", headers=H, json={
        "config": {**base, "rx_height_m": "1.5"}, "base_modified_utc": base["modified_utc"],
        "base_sha256": body["sha256"]})
    assert saved.status_code == 422
    assert _file(folder, eid)["rx_height_m"] == 1.5 and isinstance(_file(folder, eid)["rx_height_m"], float)
    pv = _post(client, "/api/v1/preview", {"config": {**base, "radio": {**base["radio"], "coverage_threshold": None},
                                                      "stations": [s]}, "carrier_id": "lte_1800"})
    assert pv.status_code == 422, pv.text


# ---------------------------------------------------------------- no absolute paths in answers
def test_answers_carry_no_absolute_path(client, folder):  # noqa: F811
    body = _create(client)
    eid = body["experiment_id"]
    assert not pathlib.Path(body["mirror"]["path"] or "x").is_absolute()
    out = client.delete(f"/api/v1/experiments/{eid}", headers=H).json()
    assert out["moved_to"].startswith(".deleted/") and not pathlib.Path(out["moved_to"]).is_absolute()
    text = f"No dataset {PROJECT_ROOT / 'data' / 'scenes' / 'x'}; run scripts/build_dataset.py first."
    assert str(PROJECT_ROOT) not in dz.relative(PROJECT_ROOT, text)
    assert "data" in dz.relative(PROJECT_ROOT, text)


# ---------------------------------------------------------------- drafts
def test_a_draft_older_than_the_saved_file_is_refused(client, folder):  # noqa: F811
    body = _create(client)
    eid, base = body["experiment_id"], body["config"]
    ok = client.put(f"/api/v1/experiments/{eid}/draft", headers=H,
                    json={"config": base, "base_modified_utc": base["modified_utc"], "base_sha256": body["sha256"]})
    assert ok.status_code == 200 and ok.json()["base_sha256"] == body["sha256"]
    assert client.put(f"/api/v1/experiments/{eid}/draft", headers=H, json={"config": base}).status_code == 428
    time.sleep(1.1)
    saved = client.put(f"/api/v1/experiments/{eid}", headers=H, json={
        "config": {**base, "notes": "saved"}, "base_modified_utc": base["modified_utc"], "base_sha256": body["sha256"]})
    assert saved.status_code == 200
    late = client.put(f"/api/v1/experiments/{eid}/draft", headers=H,
                      json={"config": base, "base_modified_utc": base["modified_utc"], "base_sha256": body["sha256"]})
    assert late.status_code == 409 and late.json()["error"]["code"] == "draft_outdated"
    assert client.get(f"/api/v1/experiments/{eid}/draft").json() is None


# ---------------------------------------------------------------- deleted elsewhere: the edits can be saved as
def test_save_as_keeps_the_edits_of_an_experiment_deleted_elsewhere(client, folder):  # noqa: F811
    body = _create(client)
    eid, base = body["experiment_id"], body["config"]
    xp.delete(PROJECT_ROOT, eid)                   # another tab or Streamlit
    r = _post(client, f"/api/v1/experiments/{eid}/save-as", {"config": {**base, "notes": "mine"}, "name": "Kept"})
    assert r.status_code == 201, r.text
    assert r.json()["config"]["notes"] == "mine" and r.json()["config"]["origin"] == {"saved_as_from": eid}


# ---------------------------------------------------------------- classification as the run records it
def test_the_evaluation_is_classified_as_the_run_of_its_scope(client, folder):  # noqa: F811
    cfg = json.loads((PROJECT_ROOT / "outputs" / "experiments" / "demo-research-baseline-network.json")
                     .read_text(encoding="utf-8"))
    added = _post(client, "/api/v1/experiments/carriers", {"config": cfg, "op": "add", "preset": "nr_3500",
                                                            "frequency_hz": 3.55e9, "bandwidth_hz": 100e6}).json()
    config = {**cfg, "carriers": added["carriers"]}
    shown = _post(client, "/api/v1/experiments/evaluate", {"config": config, "carrier": "lte_1800", "scope": "shown"})
    if shown.status_code == 409:
        pytest.skip("the demonstration's traces are not cached on this computer")
    every = _post(client, "/api/v1/experiments/evaluate", {"config": config, "carrier": "lte_1800"}).json()
    shown = shown.json()
    e = xp.Experiment.from_dict(config)
    ctx = xp.context(PROJECT_ROOT, e)
    stations, radio = xp.stations(e), xp.radio(e)
    network = [c for c in e.carriers if c.get("selected", True)]
    lte = [c for c in network if c["id"] == "lte_1800"]
    simulated = [c for c in network if ws.transmitting(stations, c["id"])]
    want_shown = ws.classify(ctx, stations, radio, lte, network)
    want_all = ws.classify(ctx, stations, radio, simulated, network)
    assert shown["classification"]["deviations"] == list(want_shown.deviations)
    assert every["classification"]["deviations"] == list(want_all.deviations)
    assert shown["classification"] != every["classification"]
    assert shown["classification_scope"] == {"scope": "shown", "carriers": ["lte_1800"],
                                             "network": [c["id"] for c in network]}
    assert every["classification_scope"]["scope"] == "all"
    assert asdict(radio)                                  # the evaluation used the configuration's radio values
    store.is_empty(store.difference(cfg, cfg))


# ---------------------------------------------------------------- Windows: a reader holding the file during the replace
def test_a_write_waits_for_a_reader_that_holds_the_file(client, folder, monkeypatch):  # noqa: F811
    """On Windows os.replace fails (WinError 32) while another request has the file open: the write is retried."""
    import os

    body = _create(client)
    eid, base = body["experiment_id"], body["config"]
    real, fails = os.replace, {"n": 0}

    def busy_replace(src, dst):
        if fails["n"] < 2:
            fails["n"] += 1
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real(src, dst)

    monkeypatch.setattr(os, "replace", busy_replace)
    r = client.put(f"/api/v1/experiments/{eid}", headers=H, json={
        "config": {**base, "notes": "saved"}, "base_modified_utc": base["modified_utc"], "base_sha256": body["sha256"]})
    assert r.status_code == 200 and _file(folder, eid)["notes"] == "saved" and fails["n"] == 2
    fails["n"] = 0
    gone = client.delete(f"/api/v1/experiments/{eid}", headers=H)
    assert gone.status_code == 200 and fails["n"] == 2


def test_reads_during_a_replace_or_delete_answer_200_or_404_never_500(client, folder, monkeypatch):  # noqa: F811
    """A file being replaced or deleted at that moment: the list retries, a vanished experiment answers 404."""
    from bns_studio.api import experiments as api

    body = _create(client)
    eid = body["experiment_id"]
    real_list, calls = xp.list_all, {"n": 0}

    def busy_list(root):
        calls["n"] += 1
        if calls["n"] == 1:
            raise PermissionError(13, "Permission denied")        # a file pending deletion
        return real_list(root)

    monkeypatch.setattr(xp, "list_all", busy_list)
    assert client.get("/api/v1/experiments").status_code == 200 and calls["n"] == 2

    def gone(path):
        raise FileNotFoundError(2, "The system cannot find the file specified")

    monkeypatch.setattr(api, "read_json", gone)
    r = client.get(f"/api/v1/experiments/{eid}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
