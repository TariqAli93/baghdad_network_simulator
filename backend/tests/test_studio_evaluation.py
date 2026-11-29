"""Phase 3: trace status and evaluation from the path-gain cache.

The scientific check: for the demonstration experiment the evaluation of every carrier from the cache equals the
recorded arrays of the run made from the same configuration bit for bit (sinr_db, rx_power_dbm, rate_bps after the
float32 cast of the grid format, and the summary values)."""

from __future__ import annotations

import copy
import json

import numpy as np
import pinned
import pytest
from pinned import pinned_demo  # noqa: F401  (fixture)
from studio_data import EXPERIMENT, SCENE, TOKEN, needs

from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT
from bns.simulation.cache import PathGainCache

pytestmark = pytest.mark.usefixtures("pinned_demo")

H = {"x-csrf-token": TOKEN}
REAL = PROJECT_ROOT / "outputs" / "experiments"
CACHE = PathGainCache(PROJECT_ROOT / "data" / "cache" / "pathgain")
MIXED = "exp-20261127T200551-acceptance-mixed-generation-netw-43a0"
VARIANT_RUN = "exp-20261127T201127-acceptance-variant-bs-02-on-3-55-6662"


def _config(eid: str) -> dict:
    path = pinned.source(REAL / f"{eid}.json")                 # the demonstration as committed
    needs(path, f"the experiment {eid}")
    return json.loads(path.read_text(encoding="utf-8"))


def _run_of(config: dict):
    """The saved workspace run of this experiment that recorded exactly this configuration."""
    for run_id in xp.runs_of(PROJECT_ROOT, config["experiment_id"]):
        folder = next((PROJECT_ROOT / "outputs" / "runs").glob(f"*/{run_id}"))
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        recorded = (manifest.get("experiment") or {}).get("config") or {}
        if {k: v for k, v in recorded.items() if k not in ("modified_utc", "created_utc")} == \
                {k: v for k, v in config.items() if k not in ("modified_utc", "created_utc")}:
            return folder, manifest
    pytest.skip("no run of the demonstration experiment with its current configuration on this computer")


def _grid(client, evaluation_id: str, layer: str) -> tuple[dict, np.ndarray]:
    meta = client.get(f"/api/v1/experiments/evaluations/{evaluation_id}/grids/{layer}/meta").json()
    r = client.get(f"/api/v1/experiments/evaluations/{evaluation_id}/grids/{layer}")
    assert r.status_code == 200 and r.headers["content-type"] == "application/octet-stream"
    values = np.frombuffer(r.content, dtype="<f4").reshape(meta["shape"])
    return meta, values


def test_trace_status_counts_are_the_workspaces(client):
    for eid in (EXPERIMENT, MIXED, VARIANT_RUN):
        if not (REAL / f"{eid}.json").is_file():
            continue
        config = _config(eid)
        r = client.post("/api/v1/experiments/trace-status", json={"config": config}, headers=H)
        assert r.status_code == 200, r.text
        body = r.json()
        e = xp.Experiment.from_dict(config)
        ctx = xp.context(PROJECT_ROOT, e)
        stations = xp.stations(e)
        carriers = [c for c in e.carriers if c.get("selected", True)]
        design = ws.jobs(ctx, stations, carriers)
        expected = ws.trace_status({c["id"]: ws.evaluation_jobs(design, carriers, c["id"]) for c in carriers}, CACHE)
        got = {c["carrier_id"]: c for c in body["carriers"]}
        assert list(got) == [c["id"] for c in carriers]
        for cid, st in expected.items():
            assert (got[cid]["jobs"], got[cid]["cached"], got[cid]["missing"], got[cid]["complete"]) == \
                (st.jobs, st.cached, st.missing, st.complete), (eid, cid)
            assert got[cid]["transmitting"] == bool(ws.transmitting(stations, cid))
        unique = {sj.job.key() for js in design.values() for sj in js}
        assert body["all"]["jobs"] == len(unique)
        assert body["all"]["missing"] == sum(1 for k in unique if not CACHE.has(k))


def test_the_evaluation_from_the_cache_equals_the_saved_run_bit_for_bit(client):
    needs(SCENE, "the study district's scene")
    config = _config(EXPERIMENT)
    folder, manifest = _run_of(config)
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    status = client.post("/api/v1/experiments/trace-status", json={"config": config}, headers=H).json()
    if not all(c["complete"] for c in status["carriers"]):
        pytest.skip("the demonstration's traces are not all in this computer's path-gain cache")
    compared = 0
    with np.load(folder / "network.npz") as arrays:
        for c in status["carriers"]:
            cid = c["carrier_id"]
            r = client.post("/api/v1/experiments/evaluate", json={"config": config, "carrier": cid}, headers=H)
            assert r.status_code == 200, r.text
            ev = r.json()
            assert ev["source"] == "cache" and ev["label"] == "evaluated from the cache (not a saved run)"
            for layer in ("sinr_db", "rx_power_dbm", "rate_bps"):
                meta, mine = _grid(client, ev["evaluation_id"], layer)
                recorded = arrays[f"{cid}_{layer}"]
                outdoor = arrays["outdoor"].astype(bool)
                expected = np.where(outdoor, recorded.astype("<f4"), np.float32(np.nan)).astype("<f4")
                assert mine.tobytes() == expected.tobytes(), (cid, layer)            # bit for bit
                run_meta = client.get(f"/api/v1/runs/{folder.name}/grids/{cid}/{layer}/meta").json()
                assert meta["sha256"] == run_meta["sha256"] and meta["corners_wgs84"] == run_meta["corners_wgs84"]
                compared += 1
            recorded = summary["results"][cid]["network"]
            for k, v in recorded.items():
                assert ev["summary"][k] == v, (cid, k)
    assert compared == 3 * len(status["carriers"])


def test_unmasked_grids_and_index_layers_keep_the_run_format(client):
    config = _config(EXPERIMENT)
    cid = "lte_1800"
    r = client.post("/api/v1/experiments/evaluate", json={"config": config, "carrier": cid}, headers=H)
    if r.status_code == 409:
        pytest.skip("traces not cached on this computer")
    ev = r.json()
    assert ev["layers"][:3] == ["path_gain_db", "rx_power_dbm", "sinr_db"] and "serving_site" in ev["layers"]
    meta = client.get(f"/api/v1/experiments/evaluations/{ev['evaluation_id']}/grids/serving_site/meta").json()
    assert meta["index_labels"] == ev["station_ids"] and meta["row_order"] == "south_to_north"
    assert meta["run_id"] == f"evaluation:{ev['evaluation_id']}"
    raw = client.get(f"/api/v1/experiments/evaluations/{ev['evaluation_id']}/grids/sinr_db?masked=false")
    assert not np.isnan(np.frombuffer(raw.content, dtype="<f4")).any()
    assert client.get(f"/api/v1/experiments/evaluations/{'0' * 64}/grids/sinr_db").json()["error"]["code"] == \
        "evaluation_expired"
    assert client.get(f"/api/v1/experiments/evaluations/{ev['evaluation_id']}/grids/nope").status_code == 404
    gens = {g["generation"]: g for g in ev["generations"]}
    assert set(gens) == {"4g", "5g", "6g"}
    assert client.get(f"/api/v1/experiments/evaluations/{gens['5g']['evaluation_id']}/grids/serving_carrier/meta") \
        .json()["index_labels"] == gens["5g"]["carriers"]


def test_radio_values_re_evaluate_from_the_cache_without_tracing(client):
    config = _config(EXPERIMENT)
    first = client.post("/api/v1/experiments/evaluate", json={"config": config, "carrier": "nr_3500"}, headers=H)
    if first.status_code == 409:
        pytest.skip("traces not cached on this computer")
    loaded = copy.deepcopy(config)
    loaded["radio"]["interference_activity"] = 0.3
    loaded["radio"]["coverage_threshold"] = 10.0
    second = client.post("/api/v1/experiments/evaluate", json={"config": loaded, "carrier": "nr_3500"}, headers=H)
    assert second.status_code == 200
    a, b = first.json(), second.json()
    assert a["evaluation_id"] != b["evaluation_id"] and b["source"] == "cache"
    e = xp.Experiment.from_dict(loaded)
    ctx = xp.context(PROJECT_ROOT, e)
    carriers = [c for c in e.carriers if c.get("selected", True)]
    direct = ws.evaluate(ctx, xp.stations(e), next(c for c in carriers if c["id"] == "nr_3500"), xp.radio(e),
                         CACHE.get, carriers)
    assert b["summary"]["coverage_fraction"] == direct.summary["coverage_fraction"]
    c = ws.classify(ctx, xp.stations(e), xp.radio(e), carriers=carriers, network=carriers)
    assert b["classification"]["configuration"] == c.configuration == "Sensitivity Analysis"


def test_missing_traces_answer_409_with_counts(client):
    config = _config(EXPERIMENT)
    moved = copy.deepcopy(config)
    moved["stations"][0]["azimuth_deg"] = 7.123             # a bearing no run traced
    r = client.post("/api/v1/experiments/evaluate", json={"config": moved, "carrier": "lte_1800"}, headers=H)
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "traces_missing" and err["details"]["missing"] == 3 and err["details"]["jobs"] == 3
    status = client.post("/api/v1/experiments/trace-status", json={"config": moved}, headers=H).json()
    lte = next(c for c in status["carriers"] if c["carrier_id"] == "lte_1800")
    assert lte["missing"] == 3 and not lte["complete"]
    assert status["all"]["missing"] == 15
    off = copy.deepcopy(config)
    off["stations"][0]["enabled"] = False
    assert client.post("/api/v1/experiments/evaluate", json={"config": off, "carrier": "lte_1800"},
                       headers=H).json()["error"]["code"] == "no_transmitter"
    bad = {**config, "profile": "huge"}
    out = client.post("/api/v1/experiments/evaluate", json={"config": bad, "carrier": "lte_1800"}, headers=H)
    assert out.status_code == 422 and out.json()["error"]["code"] == "invalid_configuration"
