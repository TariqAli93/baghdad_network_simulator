"""Phase 4 Reports, 6G Roadmap, parameter sources (P17) and Study Area statistics through the API. Real data is
read only; the roadmap notes are written to a temporary root, never to outputs/roadmap of the repository."""

from __future__ import annotations

import hashlib
import html
import json
import re

import pytest
from export_tree import config_root
from fastapi.testclient import TestClient
from studio_data import STUDY_AREA, TOKEN, VARIANT

from bns.app import evidence, sources
from bns.i18n import translate
from bns.reporting.report import LIMITATION_KEYS
from bns.runtime import PROJECT_ROOT
from bns_studio.main import create_app
from bns_studio.settings import Settings

H = {"X-CSRF-Token": TOKEN}
DEMO = "multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-20261127T162816Z"
NOTES = PROJECT_ROOT / "outputs" / "roadmap" / "student_recommendations.json"


@pytest.fixture
def demo(runs):
    if DEMO not in [r["run_id"] for r in runs]:
        pytest.skip("the demonstration run is not on this computer")
    return DEMO


def _cells(page: str, carrier: str) -> dict[str, str]:
    row = re.search(rf"<tr data-carrier='{re.escape(carrier)}'>(.*?)</tr>", page, re.S).group(1)
    return dict(re.findall(r"data-key='(\w+)' data-value='([^']*)'", row))


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_the_report_holds_the_recorded_numbers_sources_and_fixed_limitations(client, demo, lang):
    page = client.get(f"/api/v1/runs/{demo}/report", params={"lang": lang}).text
    summary = json.loads((PROJECT_ROOT / "outputs" / "runs" / "development" / DEMO / "summary.json")
                         .read_text(encoding="utf-8"))
    for cid, r in summary["results"].items():
        cells = _cells(page, cid)
        for key, value in cells.items():
            recorded = r["network"].get(key)
            assert (float(value) if value else None) == recorded, (cid, key)
    reg = sources.registry(PROJECT_ROOT)
    assert "<tr data-ref='3GPP-TR38914'>" in page and html.escape(reg["3GPP-TR38914"]["title"]) in page
    for key in LIMITATION_KEYS:
        assert html.escape(" ".join(translate(lang, f"limitations.general.{key}").split())) in page
    assert page.count("Simulation Results" if lang == "en" else "class='label'") >= 2


def test_the_report_file_export_is_the_served_report(client, demo):
    served = client.get(f"/api/v1/runs/{demo}/report", params={"lang": "en"}).content
    r = client.post(f"/api/v1/exports/runs/{demo}/report", headers=H, params={"lang": "en"})
    assert r.status_code == 201 and r.json()["kind"] == "report" and r.json()["media_type"] == "text/html"
    body = client.get(r.json()["url"]).content
    assert body == served and hashlib.sha256(body).hexdigest() == r.json()["sha256"]


# ---------------------------------------------------------------- roadmap notes: a temporary root only
@pytest.fixture
def temp_client(tmp_path, monkeypatch):
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "0")
    root = config_root(tmp_path)
    settings = Settings(root=root, data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        yield c, root


def test_student_notes_are_saved_like_the_legacy_page_and_never_in_the_repository(temp_client):
    before = NOTES.read_bytes() if NOTES.exists() else None
    c, root = temp_client
    url = "/api/v1/roadmap/notes/spectrum"
    assert c.get("/api/v1/roadmap").json()["student_notes"] == {}
    r = c.put(url, headers=H, json={"text": "نطاق 8 GHz أولًا", "base_token": None})
    assert r.status_code == 200 and r.json()["text"] == "نطاق 8 GHz أولًا" and r.json()["token"]
    first = r.json()
    on_disk = json.loads((root / "outputs" / "roadmap" / "student_recommendations.json").read_text(encoding="utf-8"))
    assert on_disk == {"spectrum": {"text": "نطاق 8 GHz أولًا", "saved_utc": first["saved_utc"]}}   # legacy format
    assert c.get("/api/v1/roadmap").json()["student_notes"]["spectrum"] == first
    stale = c.put(url, headers=H, json={"text": "other", "base_token": None})
    assert stale.status_code == 409 and stale.json()["error"]["details"]["current"] == first
    second = c.put(url, headers=H, json={"text": "second", "base_token": first["token"]}).json()
    # within the same second: saved_utc may be equal, the token is not, so the first editor's save is refused
    assert second["token"] != first["token"]
    again = c.put(url, headers=H, json={"text": "third", "base_token": first["token"]})
    assert again.status_code == 409 and again.json()["error"]["details"]["current"]["text"] == "second"
    assert c.put("/api/v1/roadmap/notes/launch", headers=H, json={"text": "x", "base_token": None}).status_code \
        == 404
    assert c.put(url, json={"text": "x", "base_token": None}).status_code == 403
    assert (NOTES.read_bytes() if NOTES.exists() else None) == before          # the repository's file untouched


def test_an_unreadable_notes_file_is_reported_and_never_overwritten(temp_client):
    c, root = temp_client
    path = root / "outputs" / "roadmap" / "student_recommendations.json"
    path.parent.mkdir(parents=True)
    path.write_text("{broken", encoding="utf-8")
    body = c.get("/api/v1/roadmap").json()
    assert body["student_notes"] == {} and "could not be read" in body["notes_problem"]
    assert str(root) not in body["notes_problem"] and str(root).replace("\\", "/") not in body["notes_problem"]
    r = c.put("/api/v1/roadmap/notes/spectrum", headers=H, json={"text": "x", "base_token": None})
    assert r.status_code == 422 and path.read_text(encoding="utf-8") == "{broken"
    assert str(root) not in r.text


def test_no_run_with_both_carriers_gives_not_available(temp_client):
    c, _ = temp_client
    body = c.get("/api/v1/roadmap/site-reuse").json()
    assert body == {"available": False, "reason": "no run with both carriers on the same sites",
                    "definition": evidence.SITE_REUSE_DEFINITION,
                    "assumption": "docs/assumptions.md section 14 (provisional)", "rows": []}


def test_site_reuse_rows_are_the_core_indicator(client):
    body = client.get("/api/v1/roadmap/site-reuse").json()
    expected = evidence.site_reuse(PROJECT_ROOT)
    assert body["available"] == bool(expected) and body["rows"] == json.loads(json.dumps(expected))
    for r in body["rows"]:
        assert r["carrier_5g"]["preset"] == "nr_3500" and r["carrier_6g"]["preset"] in ("c6g_8000", "c6g_15000")


# ---------------------------------------------------------------- parameter sources and the Radio page
def test_every_parameter_is_served_with_its_registered_sources(client):
    body = client.get("/api/v1/parameters").json()
    rows = sources.parameter_rows(PROJECT_ROOT)
    assert [(r["entity"], r["field"]) for r in body["rows"]] == [(r["entity"], r["field"]) for r in rows]
    assert all(s["known"] for r in body["rows"] for s in r["sources"])
    one = client.get("/api/v1/parameters/radio_system/noise_figure_db").json()
    assert one["value"] == next(r["value"] for r in rows if r["field"] == "noise_figure_db") and one["sources"]
    assert client.get("/api/v1/parameters/radio_system/nothing").status_code == 404
    assert body["database"]["available"] is True


def test_the_radio_overview_has_noise_power_eirp_and_rate_mappings(client):
    body = client.get("/api/v1/radio").json()
    assert [s["id"] for s in body["scenarios"]] == [s["id"] for s in sources.scenario_rows(PROJECT_ROOT)]
    assert {s["status"] for s in body["scenarios"]} == {"deployed", "assumed", "candidate"}
    assert body["rate_mappings"][0]["label"] == "theoretical upper bound"
    refs = client.get("/api/v1/references").json()
    assert len(refs) == len(sources.registry(PROJECT_ROOT)) > 20


# ---------------------------------------------------------------- Study Area statistics
def test_study_area_statistics_follow_the_core_and_keep_evaluations_aggregate(client):
    base = f"/api/v1/study-areas/{STUDY_AREA}/variants/{VARIANT}"
    if client.get(f"{base}/quality").status_code != 200:
        pytest.skip("the study district's dataset is not on this computer")
    body = client.get(f"{base}/statistics").json()
    q = client.get(f"{base}/quality").json()
    assert body["study_district"] and body["provenance"]["buildings"] == q["buildings"]
    assert body["display_category_counts"] == q["display_category_counts"]
    heights = [t["height_m"] for t in body["tallest"]]
    assert heights == sorted(heights, reverse=True) and len(heights) == 25
    assert body["methodology"] and body["site_rule"] and body["candidates_gate"]["state"]
    assert all(r["key"] and r["configuration_key"] for r in body["methodology"])           # translated on display
    assert {"centre", "receiver_area"} <= {r["key"] for r in body["methodology"]}
    assert body["tallest_restricted"] is False and body["candidates_gate"]["state_key"]
    assert [g["priorities"] for g in body["observations"]] == [["P0", "P1"], ["P2"], ["S"]]


def test_external_evaluations_never_carry_a_single_building_value(client):
    url = "/api/v1/study-areas/tahrir_bab_al_sharqi_v2/variants/osm+gba/statistics"
    r = client.get(url)
    if r.status_code != 200:
        pytest.skip("the development dataset with GBA heights is not on this computer")
    ext = {e["dataset"]: e for e in r.json()["external"]}
    raw = json.loads((PROJECT_ROOT / "outputs" / "datasets" / "tahrir_bab_al_sharqi_v2" / "gba_evaluation.json")
                     .read_text(encoding="utf-8"))
    assert ext["gba"]["values"]["receiver_with_gba"] == raw["receiver_with_gba"]
    assert "tower_gba_m" in ext["gba"]["left_out"] and "tower_gba_m" not in ext["gba"]["values"]
    assert str(raw["tower_gba_m"]) not in json.dumps(r.json()["external"])
    assert r.json()["tallest_restricted"] is True and "CC BY-NC" in r.json()["tallest_licence"]
