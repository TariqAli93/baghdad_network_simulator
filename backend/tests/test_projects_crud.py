"""Task 04: projects as the user's own records: an empty project, editing, opening, saved state, activity,
search, persistence across a restart, isolation between projects and study areas attached to a project."""

from __future__ import annotations

import sqlite3

import pytest
from area_tree import H, tiny_area_body
from fastapi.testclient import TestClient

from bns_studio.main import create_app

P = "/api/v1/projects"


def _new(client, name="Karrada coverage", description=""):
    r = client.post(P, json={"name": name, "description": description}, headers=H)
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------------ creation
def test_an_empty_project_needs_only_a_name(client):
    assert client.get(P).json() == []
    p = _new(client, "  Karrada   coverage  ", "first look")
    assert p["name"] == "Karrada coverage" and p["description"] == "first look"
    assert p["study_areas"] == [] and p["status"] == "empty" and p["legacy_area"] is None
    assert p["counts"] == {"experiments": 0, "deleted_experiments": 0, "runs": 0, "invalid_runs": 0,
                           "scene_builds": 0, "buildings": 0}
    assert [x["id"] for x in client.get(P).json()] == [p["id"]]
    detail = client.get(f"{P}/{p['id']}").json()
    assert detail["experiments"] == [] and detail["runs"] == [] and detail["scene_builds"] == []


@pytest.mark.parametrize("name,code", [("", "name_required"), ("   ", "name_required"), ("x" * 201, "name_too_long"),
                                       ("a\x07b", "name_invalid")])
def test_unusable_names_are_refused(client, name, code):
    r = client.post(P, json={"name": name}, headers=H)
    assert r.status_code == 422 and r.json()["error"]["code"] == code
    assert client.get(P).json() == []


def test_names_are_unique_ignoring_case(client):
    _new(client, "Karrada")
    r = client.post(P, json={"name": "karrada"}, headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "name_taken"


def test_creation_needs_the_session_token(client):
    assert client.post(P, json={"name": "x"}).status_code == 403
    assert client.get(P).json() == []


# ------------------------------------------------------------------ editing
def test_rename_and_describe_with_the_revision_read(client):
    p = _new(client, "Old name")
    r = client.patch(f"{P}/{p['id']}", json={"revision": p["revision"], "name": "New name", "description": "why"},
                     headers=H)
    assert r.status_code == 200, r.text
    edited = r.json()
    assert edited["name"] == "New name" and edited["description"] == "why" and edited["revision"] == p["revision"] + 1
    stale = client.patch(f"{P}/{p['id']}", json={"revision": p["revision"], "name": "Other"}, headers=H)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "changed_elsewhere"
    assert client.get(f"{P}/{p['id']}").json()["name"] == "New name"


def test_a_rename_to_another_projects_name_is_refused(client):
    _new(client, "First")
    second = _new(client, "Second")
    r = client.patch(f"{P}/{second['id']}", json={"revision": second["revision"], "name": "FIRST"}, headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "name_taken"


def test_an_unknown_project_is_404(client):
    assert client.get(f"{P}/nope").status_code == 404
    assert client.patch(f"{P}/nope", json={"revision": 1, "name": "x"}, headers=H).status_code == 404
    assert client.post(f"{P}/nope/open", headers=H).status_code == 404
    assert client.put(f"{P}/nope/state", json={"state": {}}, headers=H).status_code == 404


# ------------------------------------------------------------------ opening, saved state, activity, search
def test_opening_and_saved_state_do_not_move_the_revision(client):
    p = _new(client, "Stateful")
    opened = client.post(f"{P}/{p['id']}/open", headers=H).json()
    assert opened["last_opened_at"] and opened["revision"] == p["revision"]
    r = client.put(f"{P}/{p['id']}/state", json={"state": {"screen": "studio", "area": None}}, headers=H)
    assert r.status_code == 200 and r.json()["state"] == {"screen": "studio", "area": None}
    again = client.get(f"{P}/{p['id']}").json()
    assert again["state"] == {"screen": "studio", "area": None} and again["revision"] == p["revision"]
    # an edit made with the revision read before opening still applies
    r = client.patch(f"{P}/{p['id']}", json={"revision": p["revision"], "name": "Renamed"}, headers=H)
    assert r.status_code == 200


@pytest.mark.parametrize("state", [{"password": "x"}, {"screen": 3}, {"screen": "x" * 9000}])
def test_only_known_short_state_is_saved(client, state):
    p = _new(client)
    r = client.put(f"{P}/{p['id']}/state", json={"state": state}, headers=H)
    assert r.status_code == 422


def test_recent_activity_lists_the_projects_changes(client):
    p = _new(client, "Active")
    client.patch(f"{P}/{p['id']}", json={"revision": p["revision"], "description": "changed"}, headers=H)
    acts = client.get(f"{P}/{p['id']}/activity").json()
    assert [a["action"] for a in acts] == ["update", "create"]
    assert all(a["entity"] == "project" and a["entity_id"] == p["id"] for a in acts)


def test_search_sort_and_recent_order(client):
    a = _new(client, "Karrada north", "towers along the river")
    b = _new(client, "Mansour", "")
    c = _new(client, "Adhamiya", "river bank")
    assert [x["name"] for x in client.get(P, params={"q": "RIVER"}).json()] == ["Karrada north", "Adhamiya"]
    assert [x["name"] for x in client.get(P, params={"q": "mans"}).json()] == ["Mansour"]
    assert client.get(P, params={"q": "nothing"}).json() == []
    assert [x["name"] for x in client.get(P, params={"sort": "name"}).json()] == ["Adhamiya", "Karrada north",
                                                                                   "Mansour"]
    for x in (b, c):
        client.post(f"{P}/{x['id']}/open", headers=H)
    assert [x["id"] for x in client.get(P, params={"sort": "recent"}).json()][:2] == [c["id"], b["id"]]
    assert a["id"] in [x["id"] for x in client.get(P).json()]


# ------------------------------------------------------------------ persistence and isolation
def test_projects_persist_across_a_restart(settings):
    with TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as c:
        p = _new(c, "Kept")
        c.put(f"{P}/{p['id']}/state", json={"state": {"screen": "planning"}}, headers=H)
    with TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as c:
        [again] = c.get(P).json()
        assert again["name"] == "Kept" and again["state"] == {"screen": "planning"}
    con = sqlite3.connect(settings.database_path)
    assert con.execute("SELECT COUNT(*) FROM study_areas").fetchone()[0] == 0     # created nothing else
    con.close()


def test_a_study_area_created_in_a_project_belongs_to_it_only(studio):
    one = _new(studio, "One")
    two = _new(studio, "Two")
    r = studio.post("/api/v1/study-areas", json={**tiny_area_body("one_area"), "project_id": one["id"]}, headers=H)
    assert r.status_code == 201, r.text
    first = studio.get(f"{P}/{one['id']}").json()
    second = studio.get(f"{P}/{two['id']}").json()
    assert [a["name"] for a in first["study_areas"]] == ["one_area"] and first["status"] == "areas"
    assert second["study_areas"] == [] and second["status"] == "empty"
    assert [a["entity"] for a in studio.get(f"{P}/{one['id']}/activity").json()][0] == "study_area"
    assert studio.get(f"{P}/{two['id']}/activity").json()[0]["action"] == "create"
    assert {x["name"] for x in studio.get(P, params={"q": "one_area"}).json()} == {"One"}


def test_an_area_for_an_unknown_project_is_refused_before_anything_is_written(studio, area_root):
    before = (area_root / "configs" / "study_area.yaml").read_bytes()
    r = studio.post("/api/v1/study-areas", json={**tiny_area_body("orphan_area"), "project_id": "missing"},
                    headers=H)
    assert r.status_code == 404
    assert (area_root / "configs" / "study_area.yaml").read_bytes() == before


def test_the_import_keeps_an_attached_area_in_its_project(studio, area_root):
    """A later data import (as after a scene build) must not make a second project for an area the user attached."""
    from bns_studio.migration.importer import run_import

    one = _new(studio, "Owner")
    assert studio.post("/api/v1/study-areas", json={**tiny_area_body("owned_area"), "project_id": one["id"]},
                       headers=H).status_code == 201
    app_db = studio.app.state.db
    run_import(area_root, app_db, area_root / "reports")
    names = [p["name"] for p in studio.get(P).json()]
    assert names.count("owned_area") == 0 and "Owner" in names


@pytest.mark.parametrize("action,code", [("archive", "project_archived"), ("trash", "project_in_trash")])
def test_inactive_project_refuses_area_before_workspace_write(studio, area_root, action, code):
    from bns.storage import for_root

    project = _new(studio, "Inactive")
    assert studio.post(f"{P}/{project['id']}/{action}", headers=H).status_code == 200
    ws = for_root(area_root)
    research = ws.research_config("study_area.yaml").read_bytes()
    assert not ws.user_area_config.exists()
    r = studio.post("/api/v1/study-areas",
                    json={**tiny_area_body("inactive_area"), "project_id": project["id"]}, headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == code
    assert not ws.user_area_config.exists()
    assert not (ws.study_areas / "inactive_area.json").exists()
    assert ws.research_config("study_area.yaml").read_bytes() == research


def test_project_rectangle_does_not_prepare_data(studio, area_root):
    from bns.storage import for_root

    project = _new(studio, "Draw on map")
    other = _new(studio, "Other map")
    ws = for_root(area_root)
    original = ws.research_config("study_area.yaml").read_bytes()
    body = {**tiny_area_body("map_rectangle"), "project_id": project["id"],
            "shape": {"kind": "rectangle", "bounds": [44.37, 33.30, 44.375, 33.305]}}
    proposed = studio.post("/api/v1/study-areas/proposal", json=body, headers=H)
    assert proposed.status_code == 200 and proposed.json()["valid"], proposed.text
    assert not ws.user_area_config.exists()
    made = studio.post("/api/v1/study-areas", json=body, headers=H)
    assert made.status_code == 201, made.text
    assert made.json()["area"]["variants"] == [] and not made.json()["area"]["snapshot_present"]
    assert ws.user_area_config.exists() and ws.research_config("study_area.yaml").read_bytes() == original
    assert not (ws.scenes / "map_rectangle").exists()
    assert not (ws.raw / "osm" / "map_rectangle.json").exists()
    assert studio.get(f"{P}/{other['id']}").json()["study_areas"] == []



def test_area_lifecycle_revisions_and_reference_protection(studio, area_root):
    from bns.storage import for_root

    project = _new(studio, "Area lifecycle")
    pid = project["id"]
    body = tiny_area_body("original_area", project_id=pid)
    assert studio.post("/api/v1/study-areas", json=body, headers=H).status_code == 201
    base = f"{P}/{pid}/areas"
    [original] = studio.get(base).json()
    url = f"{base}/{original['id']}"
    renamed = studio.patch(url, json={"revision": original["revision"], "display_name": "New display",
                                      "description": "Metadata only"}, headers=H).json()
    assert renamed["name"] == "original_area" and renamed["display_name"] == "New display"
    ws = for_root(area_root)
    before = ws.user_area_config.read_bytes()
    scene = ws.scenes / "original_area" / "osm"
    scene.mkdir(parents=True)
    (scene / "scene.xml").write_text("<scene/>")
    deps = studio.get(url + "/dependencies").json()
    assert deps["scenes"] == ["osm"] and not deps["can_delete"]
    assert studio.post(url + "/lifecycle/delete", json={"revision": renamed["revision"],
                                                        "confirm": "original_area"}, headers=H).status_code == 409
    r = studio.post(url + "/revise", json={"revision": renamed["revision"], "name": "revised_area",
                                          "display_name": "Revision 2", "shape": body["shape"],
                                          "margin_m": 200}, headers=H)
    assert r.status_code == 201, r.text
    revised = r.json()
    assert revised["revised_from"] == original["id"] and revised["margin_m"] == 200
    assert (scene / "scene.xml").read_text() == "<scene/>"
    assert b"original_area:" in before and b"original_area:" in ws.user_area_config.read_bytes()
    assert not (ws.scenes / "revised_area").exists()
    records = {x["name"]: x for x in studio.get(base).json()}
    assert records["original_area"]["lifecycle"] == "archived"
    assert studio.get(f"{P}/{pid}").json()["state"]["area"] == "revised_area"
    assert studio.put(f"{P}/{pid}/state", json={"state": {"area": "original_area"}},
                      headers=H).status_code == 409
    restored = studio.post(url + "/lifecycle/restore",
                           json={"revision": records["original_area"]["revision"]}, headers=H)
    assert restored.status_code == 200 and restored.json()["lifecycle"] == "active"
    other = _new(studio, "Other")
    assert studio.get(f"{P}/{other['id']}/areas/{original['id']}/dependencies").status_code == 404


def test_an_archived_area_refuses_building_data_and_observation_writes(studio, area_root):
    """Task 07/09: an archived area keeps its records readable but takes no new building data or observation; it
    is refused (409 area_inactive) before any file is written, and works again once restored."""
    from area_tree import tiny_snapshot

    from bns.storage import for_root

    pid = _new(studio, "Archived area writes")["id"]
    assert studio.post("/api/v1/study-areas", json=tiny_area_body("frozen_area", project_id=pid),
                       headers=H).status_code == 201
    base = f"{P}/{pid}/areas"
    [area] = studio.get(base).json()
    archived = studio.post(f"{base}/{area['id']}/lifecycle/archive", json={"revision": area["revision"]}, headers=H)
    assert archived.status_code == 200, archived.text
    raw = for_root(area_root).raw / "osm"
    attempts = [
        studio.post("/api/v1/study-areas/frozen_area/snapshots?format=overpass_json", headers=H,
                    files={"file": ("tiny.json", tiny_snapshot(), "application/json")}),
        studio.post("/api/v1/study-areas/frozen_area/snapshots/fetch", json={"confirm": True}, headers=H),
        studio.post("/api/v1/study-areas/frozen_area/snapshots/reuse", json={"source": "tahrir_bab_al_sharqi_v2"},
                    headers=H),
        studio.post("/api/v1/study-areas/frozen_area/observations", headers=H,
                    json={"variant": "osm", "building_id": "way/900001", "height_m": 12.0, "method_class": "measured",
                          "source": "laser rangefinder"}),
    ]
    for r in attempts:
        assert r.status_code == 409 and r.json()["error"]["code"] == "area_inactive", r.text
    assert not list(raw.glob("frozen_area*"))
    restored = studio.post(f"{base}/{area['id']}/lifecycle/restore", json={"revision": archived.json()["revision"]},
                           headers=H)
    assert restored.status_code == 200
    up = studio.post("/api/v1/study-areas/frozen_area/snapshots?format=overpass_json", headers=H,
                     files={"file": ("tiny.json", tiny_snapshot(), "application/json")})
    assert up.status_code == 201, up.text


def test_unused_area_delete_keeps_tombstone_and_configuration(studio, area_root):
    from bns.storage import for_root

    pid = _new(studio, "Delete area")["id"]
    assert studio.post("/api/v1/study-areas", json=tiny_area_body("unused_area", project_id=pid),
                       headers=H).status_code == 201
    base = f"{P}/{pid}/areas"
    [area] = studio.get(base).json()
    url = f"{base}/{area['id']}"
    before = for_root(area_root).user_area_config.read_bytes()
    assert studio.get(url + "/dependencies").json()["can_delete"]
    r = studio.post(url + "/lifecycle/delete", json={"revision": area["revision"], "confirm": "unused_area"},
                    headers=H)
    assert r.status_code == 200, r.text
    assert studio.get(base).json() == []
    assert for_root(area_root).user_area_config.read_bytes() == before
    assert studio.get(f"{P}/{pid}").json()["study_areas"] == []
