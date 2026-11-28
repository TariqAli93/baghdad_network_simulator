"""Phase 5, Studio: the WRC-27 band check in the live validation (A6, a warning, never an error) and the new-experiment
templates (A13: the research baseline and the recorded sensitivity cases, classified by bns).

Every write goes to a temporary experiments folder (BNS_EXPERIMENTS_DIR); nothing is traced."""

from __future__ import annotations

import json
import shutil

import pytest
from studio_data import EXPERIMENT, SCENE, STUDY_AREA, TOKEN, needs

from bns.analysis import classification as cl
from bns.app import carriers as ca
from bns.app import design_actions as da
from bns.app import experiments as xp
from bns.app import spectrum
from bns.runtime import PROJECT_ROOT
from bns_studio.services import design as dz

REAL = PROJECT_ROOT / "outputs" / "experiments"
H = {"x-csrf-token": TOKEN}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    needs(SCENE, "the study district's scene")
    out = tmp_path / "experiments"
    out.mkdir()
    if (REAL / f"{EXPERIMENT}.json").is_file():
        shutil.copy2(REAL / f"{EXPERIMENT}.json", out / f"{EXPERIMENT}.json")
    monkeypatch.setenv(xp.ENV, str(out))
    return out


def _demo() -> dict:
    path = REAL / f"{EXPERIMENT}.json"
    needs(path, "the demonstration experiment")
    return json.loads(path.read_text(encoding="utf-8"))


def _moved_8g(config: dict) -> dict:
    """The demonstration with its 8 GHz candidate carrier moved to 8.45 GHz / 200 MHz (outside 7.75-8.4 GHz)."""
    scene = PROJECT_ROOT / "data" / "scenes" / config["area"] / config["variant"]
    carriers = []
    for c in config["carriers"]:
        if c["id"] == "c6g_8000":
            c = {**ca.customize(c, frequency_hz=8.45e9, bandwidth_hz=200e6, scene_dir=scene), "selected": True}
        carriers.append(c)
    stations = [{**s, "carriers": None} for s in config["stations"]]
    return {**config, "carriers": carriers, "stations": stations}


# ---------------------------------------------------------------- A6: WRC-27
def test_the_issue_mapping_of_the_band_check():
    presets = [{**c, "selected": True} for c in ca.presets(PROJECT_ROOT)]
    assert dz.spectrum_issues(PROJECT_ROOT, presets) == []                 # both candidate presets are inside
    outside = {"id": "c6g_8000.f8450b200", "preset": "c6g_8000", "frequency_hz": 8.45e9, "bandwidth_hz": 200e6}
    [issue] = dz.spectrum_issues(PROJECT_ROOT, [outside, {**outside, "id": "nr_28000.x", "preset": "nr_28000"}])
    ref = spectrum.wrc27_check(PROJECT_ROOT, 8.45e9, 200e6)
    assert (issue.code, issue.carrier, issue.where) == ("carrier_outside_wrc27", "c6g_8000.f8450b200", "carriers")
    assert issue.values == {"channel_low_mhz": 8350.0, "channel_high_mhz": 8550.0,
                            "nearest_low_mhz": ref["nearest"]["low_hz"] / 1e6,
                            "nearest_high_mhz": ref["nearest"]["high_hz"] / 1e6,
                            "region": 1, "source": "ITU-RES256"}
    assert (issue.values["nearest_low_mhz"], issue.values["nearest_high_mhz"]) == (7750.0, 8400.0)
    assert "ITU-RES256" in issue.message and "8350-8550 MHz" in issue.message


def test_a_candidate_6g_carrier_outside_the_bands_is_a_warning_that_never_blocks(client, folder):
    config = _moved_8g(_demo())
    v = client.post("/api/v1/experiments/validate", json={"config": config}, headers=H).json()
    assert v["valid"] is True and not any(e["code"] == "carrier_outside_wrc27" for e in v["errors"])
    [w] = [w for w in v["warnings"] if w["code"] == "carrier_outside_wrc27"]
    assert w["carrier"] == "c6g_8000.f8450b200" and w["values"]["source"] == "ITU-RES256"
    clean = client.post("/api/v1/experiments/validate", json={"config": _demo()}, headers=H).json()
    assert not any(w["code"] == "carrier_outside_wrc27" for w in clean["warnings"])
    # Save goes through (a warning never blocks)
    detail = client.get(f"/api/v1/experiments/{EXPERIMENT}").json()
    saved = client.put(f"/api/v1/experiments/{EXPERIMENT}", json={
        "config": {**config, "modified_utc": detail["config"]["modified_utc"]},
        "base_modified_utc": detail["config"]["modified_utc"], "base_sha256": detail["sha256"]}, headers=H)
    assert saved.status_code == 200, saved.text


# ---------------------------------------------------------------- A13: templates
def test_the_templates_are_the_baseline_and_the_recorded_rain_cases_classified_by_bns(client, folder):
    r = client.get("/api/v1/experiments/templates", params={"area": STUDY_AREA})
    assert r.status_code == 200, r.text
    out = r.json()
    kinds = [t["kind"] for t in out["templates"]]
    assert kinds[0] == "baseline" and kinds[1:] == ["sensitivity"] * len(da.sensitivity_templates(PROJECT_ROOT))
    assert out["templates"][0]["classification"]["configuration"] == cl.BASELINE
    for t, ref in zip(out["templates"][1:], da.sensitivity_templates(PROJECT_ROOT), strict=True):
        assert {k: t[k] for k in ref} == ref
        assert t["classification"]["configuration"] == cl.SENSITIVITY
        assert t["classification"]["deviations"] == [f"rain_rate_mm_h = {ref['value']}"]
    assert client.get("/api/v1/experiments/templates", params={"area": "../x"}).status_code == 422


def test_a_sensitivity_experiment_is_created_from_the_baseline_with_one_value(client, folder):
    t = next(x for x in da.sensitivity_templates(PROJECT_ROOT) if x["approved"])
    r = client.post("/api/v1/experiments", json={"name": "Rain sensitivity", "area": STUDY_AREA, "template": t["id"]},
                    headers=H)
    assert r.status_code == 201, r.text
    created = r.json()["config"]
    base = client.post("/api/v1/experiments", json={"name": "Baseline", "area": STUDY_AREA,
                                                    "template": "research_baseline"}, headers=H).json()["config"]
    assert (base["profile"], base["backend"]) == ("standard", "cpu") and base["origin"] == {}
    assert created["origin"] == {"template": t["id"]} and created["stations"] == []
    assert {k for k in created if created[k] != base[k]} <= {"experiment_id", "name", "radio", "origin",
                                                             "created_utc", "modified_utc"}
    assert {k for k in created["radio"] if created["radio"][k] != base["radio"][k]} == {"rain_rate_mm_h"}
    assert created["radio"]["rain_rate_mm_h"] == t["value"]
    assert (folder / f"{created['experiment_id']}.json").is_file()
    v = client.post("/api/v1/experiments/validate", json={"config": created}, headers=H).json()
    assert v["valid"]
    assert client.post("/api/v1/experiments", json={"name": "x", "template": "rain_rate_mm_h:999"},
                       headers=H).status_code == 404
    assert client.post("/api/v1/experiments", json={"name": "x", "template": t["id"], "duplicate_of": EXPERIMENT},
                       headers=H).status_code == 422
