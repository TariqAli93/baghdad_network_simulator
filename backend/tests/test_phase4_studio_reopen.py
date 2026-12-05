"""Phase 4, Simulation Studio parity: a saved run opened as an experiment through the API.

The required check: a run reopened as an experiment (POST /experiments/from-run), then saved by the Studio (PUT with
the version it was given), reproduces the run's recorded job keys exactly; on the demonstration run and on one run of
each manifest generation. Runs the core refuses answer 422 reopen_refused with the core's code. Every write goes to a
temporary experiments folder (BNS_EXPERIMENTS_DIR); runs are only read."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from studio_data import SCENE, TOKEN, needs

from bns.app import experiments as xp
from bns.app import reopen as ro
from bns.app import results
from bns.propagation.engine_settings import before_diffracted_ray_correction
from bns.runtime import PROJECT_ROOT
from bns_studio.migration.discover import generation

H = {"x-csrf-token": TOKEN}
RUNS = PROJECT_ROOT / "outputs" / "runs"
DEMO_RUN = ("multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-"
            "20261127T162816Z")
BY_GENERATION = {
    "workspace-mixed": "multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-4sites-ws-"
                       "20261127T205522Z",
    "workspace": "multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-2sites-ws-"
                 "20261127T150920Z",
    "classified": "site_plan-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-30cand-gpu-"
                  "20261127T012216Z",
    "pre-classification": "multi_site-tahrir_bab_al_sharqi_v2-osm-preview-1sites-20261126T113843Z",
}
MONUMENT_RUN = "multi_site-tahrir_bab_al_sharqi_v2-osm-preview-4sites-20261126T113044Z"
SINGLE_SITE = "single_site-tahrir_bab_al_sharqi_v2-osm-standard-20261126T105044Z"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    needs(SCENE, "the study district's scene")
    out = tmp_path / "experiments"
    out.mkdir()
    monkeypatch.setenv(xp.ENV, str(out))
    return out


def _run(name):
    found = [p for p in RUNS.glob(f"*/{name}") if (p / "manifest.json").is_file()]
    if not found:
        pytest.skip(f"run {name} is not on this computer")
    return results.load_run(found[0])


@pytest.mark.parametrize("name", [DEMO_RUN, *BY_GENERATION.values()], ids=["demo", *BY_GENERATION])
def test_a_run_opened_as_an_experiment_and_saved_reproduces_its_job_keys(client, folder, name):
    run = _run(name)
    expected = next((g for g, n in BY_GENERATION.items() if n == name), None)
    if expected is not None:
        assert generation(run.manifest) == expected
    r = client.post("/api/v1/experiments/from-run", json={"run_id": name, "name": "Opened"}, headers=H)
    assert r.status_code == 201, r.text
    out = r.json()
    eid = out["experiment_id"]
    assert out["reopen"]["exact"] and out["reopen"]["recorded"] == len(run.manifest["jobs"])
    assert out["config"]["origin"] == {"opened_from_run": name}
    assert (folder / f"{eid}.json").is_file()
    # the Studio saves it (an edit-free save names the version it was given) and opens it again
    saved = client.put(f"/api/v1/experiments/{eid}", json={"config": out["config"], "base_modified_utc":
                                                           out["modified_utc"], "base_sha256": out["sha256"]},
                       headers=H)
    assert saved.status_code == 200, saved.text
    detail = client.get(f"/api/v1/experiments/{eid}").json()
    e = xp.Experiment.from_dict(detail["config"])
    ctx = xp.context(PROJECT_ROOT, e)
    # these runs were traced before the diffracted-ray correction: their keys are the old engine's (bns.app.reopen)
    old = replace(ctx, engine=before_diffracted_ray_correction(ctx.engine))
    rebuilt = [sorted(ro.reproduced_jobs(c, e, run.manifest)) for c in (ctx, old)]
    assert sorted(j["key"] for j in run.manifest["jobs"]) in rebuilt
    # and it is a valid design of the Studio
    v = client.post("/api/v1/experiments/validate", json={"config": detail["config"]}, headers=H).json()
    assert v["valid"], v["errors"]


def test_the_check_writes_nothing_and_says_why_a_run_does_not_open(client, folder):
    _run(DEMO_RUN)
    ok = client.post("/api/v1/experiments/from-run/check", json={"run_id": DEMO_RUN}, headers=H).json()
    assert ok["reopenable"] and ok["check"]["exact"] and ok["code"] is None
    assert list(folder.iterdir()) == []
    for name, code in ((MONUMENT_RUN, "monument"), (SINGLE_SITE, "not_a_network")):
        if not list(RUNS.glob(f"*/{name}")):
            continue
        no = client.post("/api/v1/experiments/from-run/check", json={"run_id": name}, headers=H).json()
        assert not no["reopenable"] and no["code"] == code and no["reason"]
        refused = client.post("/api/v1/experiments/from-run", json={"run_id": name, "name": "x"}, headers=H)
        assert refused.status_code == 422 and refused.json()["error"]["code"] == "reopen_refused"
        assert refused.json()["error"]["details"]["code"] == code
    assert list(folder.iterdir()) == []


def test_run_ids_are_checked_before_any_path_is_built(client, folder):
    for bad in ("../x", "C:\\x", "\\\\server\\share"):
        r = client.post("/api/v1/experiments/from-run/check", json={"run_id": bad}, headers=H)
        assert r.status_code == 404, (bad, r.text)
    assert client.post("/api/v1/experiments/from-run/check", json={"run_id": "multi_site-none"},
                       headers=H).status_code == 404


def test_writes_need_the_session_token(client, folder):
    r = client.post("/api/v1/experiments/from-run", json={"run_id": DEMO_RUN, "name": "x"})
    assert r.status_code == 403


def test_the_first_run_is_the_cores_choice(client, folder):
    from studio_data import STUDY_AREA, VARIANT

    from bns.app import reopen

    out = client.get("/api/v1/experiments/first-run", params={"area": STUDY_AREA, "variant": VARIANT}).json()
    expected = reopen.first_run(results.list_runs(PROJECT_ROOT), STUDY_AREA, VARIANT)
    assert out["run_id"] == (expected.path.name if expected else None)
    if expected is not None:
        assert out["reopenable"] is True
    none = client.get("/api/v1/experiments/first-run", params={"area": STUDY_AREA, "variant": "osm+nothing"})
    assert none.status_code == 422
    assert json.loads(none.text)["error"]["code"] == "invalid_configuration"


def test_the_reopen_check_says_where_each_radio_value_comes_from_and_classifies_the_design(client, folder):
    name = BY_GENERATION["pre-classification"]
    _run(name)
    out = client.post("/api/v1/experiments/from-run/check", json={"run_id": name}, headers=H).json()
    radio = out["check"]["radio"]
    assert set(radio["sources"]) == {"coverage_threshold", "interference_activity", "noise_figure_db",
                                     "rain_rate_mm_h"}
    assert radio["from_today"] == [k for k, v in radio["sources"].items() if v == "baseline today"]
    assert out["classification"] is not None and out["classification"]["deviations"] is not None
    demo = client.post("/api/v1/experiments/from-run/check", json={"run_id": DEMO_RUN}, headers=H).json()
    assert set(demo["check"]["radio"]["sources"].values()) == {"experiment"}


def test_refusal_answers_never_disclose_absolute_paths(client, folder):
    for name in (MONUMENT_RUN, SINGLE_SITE):
        if not list(RUNS.glob(f"*/{name}")):
            continue
        body = client.post("/api/v1/experiments/from-run", json={"run_id": name, "name": "x"}, headers=H).text
        assert str(PROJECT_ROOT) not in body and PROJECT_ROOT.as_posix() not in body
