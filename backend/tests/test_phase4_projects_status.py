"""Phase 4, Projects parity: the research status (legacy Research status page) and the background runs of the former
Run Simulation page (legacy History), read from the core. Nothing here is written; the cancel of a running script
run is checked with the core's cancel replaced (no run is started, no run folder is touched)."""

from __future__ import annotations

from pathlib import Path

import pytest
from studio_data import TOKEN

from bns import i18n
from bns.analysis import readiness
from bns.app import control
from bns.app import research_status as rs
from bns.runtime import PROJECT_ROOT
from bns_studio.services import history

H = {"x-csrf-token": TOKEN}


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_the_research_status_is_the_cores_with_the_legacy_wording(client, lang):
    history._CACHE.clear()
    r = client.get("/api/v1/projects/research-status", params={"lang": lang})
    assert r.status_code == 200, r.text
    out = r.json()
    s = rs.status(PROJECT_ROOT)
    tr = i18n.translator(lang)
    assert [(i["id"], i["state"], i["detail"]) for i in out["indicators"]] == \
        [(i.id, i.state, i.detail) for i in s.indicators]
    assert [i["title"] for i in out["indicators"]] == [tr(f"readiness.title.{i.id}") for i in s.indicators]
    assert [i["state_text"] for i in out["indicators"]] == [tr(f"readiness.state.{i.state}") for i in s.indicators]
    assert [x["key"] for x in out["limitations"]] == list(rs.LIMITATIONS)
    assert [x["text"] for x in out["limitations"]] == [tr(f"limitations.general.{k}") for k in rs.LIMITATIONS]
    assert out["dataset"]["state"] == s.dataset_state and out["configuration"]["state"] == s.configuration
    assert out["configuration"]["baseline"] == (s.configuration == readiness.BASELINE)
    assert out["validation"]["done"] == s.validation_done
    assert out["validation"]["text"] == tr("dashboard.status.validation_done" if s.validation_done
                                           else "dashboard.status.validation_text")
    assert out["area"]["name"] == s.area["name"] and out["lang"] == lang
    assert client.get("/api/v1/projects/research-status", params={"lang": "fr"}).status_code == 422


def test_the_research_status_route_is_not_a_project_id(client):
    assert client.get("/api/v1/projects/research-status").status_code == 200
    assert client.get("/api/v1/projects/script-runs").status_code == 200
    assert client.get("/api/v1/projects/no-such-project").status_code == 404


def test_script_runs_are_the_cores_run_control_states(client):
    out = client.get("/api/v1/projects/script-runs").json()
    expected = control.history(PROJECT_ROOT)[:history.SCRIPT_RUNS]
    assert [r["id"] for r in out] == [f.name for f in expected]
    for r, folder in zip(out, expected, strict=True):
        s = control.state(folder)
        from bns_studio.services.design import relative
        assert (r["execution"], r["running"]) == (s.execution, s.running)
        assert r["log_tail"] == [relative(PROJECT_ROOT, line) for line in s.log_tail]   # the project's paths relative
        assert r["output_run"] == (s.output.name if s.output else None)


def test_cancelling_a_finished_script_run_is_refused_and_a_running_one_writes_its_cancel_file(client, monkeypatch):
    runs = control.history(PROJECT_ROOT)
    if not runs:
        pytest.skip("no script runs on this computer")
    done = next((f for f in runs if not control.state(f).running), None)
    if done is not None:
        r = client.post(f"/api/v1/projects/script-runs/{done.name}/cancel", headers=H)
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_running"
    folder = runs[0]
    real = control.state
    calls: list[Path] = []
    monkeypatch.setattr(control, "state", lambda f: (lambda s: s.__class__(**{**s.__dict__, "running": True}))(real(f)))
    monkeypatch.setattr(control, "cancel", lambda f: calls.append(Path(f)))
    r = client.post(f"/api/v1/projects/script-runs/{folder.name}/cancel", headers=H)
    assert r.status_code == 200, r.text
    assert calls == [folder]                                    # the core's cancel, on that folder only
    assert client.post("/api/v1/projects/script-runs/none/cancel", headers=H).status_code == 404
    assert client.post(f"/api/v1/projects/script-runs/{folder.name}/cancel").status_code == 403


def test_script_run_answers_never_disclose_absolute_paths(client):
    body = client.get("/api/v1/projects/script-runs").text
    for root in (str(PROJECT_ROOT), PROJECT_ROOT.as_posix(), str(PROJECT_ROOT).replace("\\", "\\\\")):
        assert root not in body
