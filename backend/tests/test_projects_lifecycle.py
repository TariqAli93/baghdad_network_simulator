"""Task 05: archive, restore, trash (soft deletion), permanent deletion of database records only, the dependency
preview, active-job protection, duplication (configuration copied, results referenced) and isolation between
projects. Every test runs on a temporary repository root (area_tree) and its own database."""

from __future__ import annotations

import pytest
from area_tree import H, tiny_area_body
from sqlalchemy import select

from bns_studio.database import models as m
from bns_studio.migration.importer import project_for_area

P = "/api/v1/projects"


def _project(c, name, area=None):
    p = c.post(P, json={"name": name}, headers=H).json()
    if area:
        r = c.post("/api/v1/study-areas", json={**tiny_area_body(area), "project_id": p["id"]}, headers=H)
        assert r.status_code == 201, r.text
    return c.get(f"{P}/{p['id']}").json()


def _names(c, state="active"):
    return [p["name"] for p in c.get(P, params={"state": state}).json()]


def _add_experiment(db, project_id, area, legacy_id):
    with db.session() as s:
        row = m.Experiment(legacy_id=legacy_id, project_id=project_id, name=legacy_id, area=area, variant="osm",
                           profile="preview", cell_size_m=10.0, rays_per_site=1000, backend="cpu", rx_height_m=1.5)
        s.add(row)
        s.flush()
        return row.id


def _add_run(db, project_id, key):
    with db.session() as s:
        s.add(m.Run(run_key=key, project_id=project_id, kind="multi_site", source="workspace",
                    manifest_generation="workspace", mode_folder="development", path=f"outputs/runs/development/{key}",
                    manifest={}, manifest_sha256="0" * 64))


# ------------------------------------------------------------------ archive and restore
def test_archive_hides_and_freezes_the_project_and_restore_brings_it_back(studio):
    p = _project(studio, "Archived one")
    r = studio.post(f"{P}/{p['id']}/archive", headers=H)
    assert r.status_code == 200 and r.json()["lifecycle"] == "archived" and r.json()["archived_at"]
    assert "Archived one" not in _names(studio) and _names(studio, "archived") == ["Archived one"]
    for call in (lambda: studio.post(f"{P}/{p['id']}/open", headers=H),
                 lambda: studio.patch(f"{P}/{p['id']}", json={"revision": p["revision"], "name": "x"}, headers=H),
                 lambda: studio.put(f"{P}/{p['id']}/state", json={"state": {}}, headers=H)):
        res = call()
        assert res.status_code == 409 and res.json()["error"]["code"] == "project_archived"
    restored = studio.post(f"{P}/{p['id']}/restore", headers=H).json()
    assert restored["lifecycle"] == "active" and restored["archived_at"] is None
    assert "Archived one" in _names(studio)
    actions = [a["action"] for a in studio.get(f"{P}/{p['id']}/activity").json()]
    assert actions[:2] == ["restore", "archive"]


def test_an_archived_project_keeps_every_record(studio):
    p = _project(studio, "Kept records", area="kept_area")
    db = studio.app.state.db
    _add_run(db, p["id"], "run-kept")
    studio.post(f"{P}/{p['id']}/archive", headers=H)
    detail = studio.get(f"{P}/{p['id']}").json()
    assert [a["name"] for a in detail["study_areas"]] == ["kept_area"] and detail["counts"]["runs"] == 1


# ------------------------------------------------------------------ trash and permanent deletion
def test_trash_is_the_reversible_default(studio):
    p = _project(studio, "Trashed")
    r = studio.post(f"{P}/{p['id']}/trash", headers=H)
    assert r.status_code == 200 and r.json()["lifecycle"] == "trash"
    assert _names(studio, "trash") == ["Trashed"] and "Trashed" not in _names(studio)
    assert studio.post(f"{P}/{p['id']}/open", headers=H).json()["error"]["code"] == "project_in_trash"
    assert studio.post(f"{P}/{p['id']}/restore", headers=H).json()["lifecycle"] == "active"


def test_the_dependency_preview_says_what_goes_and_what_stays(studio, area_root):
    p = _project(studio, "Preview", area="preview_area")
    db = studio.app.state.db
    _add_experiment(db, p["id"], "preview_area", "exp-preview")
    _add_run(db, p["id"], "run-preview")
    deps = studio.get(f"{P}/{p['id']}/dependencies").json()
    assert deps["removed_records"] == {"project": 1, "study_areas": 1, "scene_builds": 0, "buildings": 0,
                                       "experiments": 1}
    assert deps["kept_records"] == {"runs": 1}
    assert deps["files_untouched"]["run_folders"] == 1
    assert deps["can_trash"] is True and deps["can_delete_permanently"] is False
    assert [b["code"] for b in deps["purge_blockers"]] == ["not_in_trash"]


def test_permanent_deletion_removes_records_only_after_trash_and_confirmation(studio, area_root):
    p = _project(studio, "Gone soon", area="gone_area")
    db = studio.app.state.db
    _add_experiment(db, p["id"], "gone_area", "exp-gone")
    _add_run(db, p["id"], "run-gone")
    config = (area_root / "configs" / "study_area.yaml").read_bytes()
    r = studio.request("DELETE", f"{P}/{p['id']}", json={"confirm": "Gone soon"}, headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_in_trash"
    studio.post(f"{P}/{p['id']}/trash", headers=H)
    r = studio.request("DELETE", f"{P}/{p['id']}", json={"confirm": "gone soon"}, headers=H)
    assert r.status_code == 422 and r.json()["error"]["code"] == "confirmation_mismatch"
    r = studio.request("DELETE", f"{P}/{p['id']}", json={"confirm": "Gone soon"}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["removed_records"]["experiments"] == 1
    assert studio.get(f"{P}/{p['id']}").status_code == 404
    with db.session() as s:
        run = s.scalar(select(m.Run).where(m.Run.run_key == "run-gone"))
        assert run is not None and run.project_id is None                       # the run record is never deleted
        assert s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == "exp-gone")) is None
        assert s.scalar(select(m.StudyArea).where(m.StudyArea.name == "gone_area")) is None
        audit = s.scalar(select(m.AuditLog).where(m.AuditLog.entity_id == p["id"], m.AuditLog.action == "delete"))
        assert audit is not None and audit.diff["kept_runs"] == 1
    assert (area_root / "configs" / "study_area.yaml").read_bytes() == config    # no file is touched
    assert (area_root / "outputs" / "studio" / "areas" / "gone_area.json").is_file()


def test_bulk_purge_removes_the_confirmed_trash_snapshot_and_keeps_runs(studio):
    first = _project(studio, "Bulk first", area="bulk_first")
    second = _project(studio, "Bulk second")
    db = studio.app.state.db
    _add_experiment(db, first["id"], "bulk_first", "exp-bulk-first")
    _add_run(db, first["id"], "run-bulk-first")
    for project in (first, second):
        studio.post(f"{P}/{project['id']}/trash", headers=H)

    preview = studio.get(f"{P}/trash/purge", headers=H)
    assert preview.status_code == 200
    assert {item["project"]["id"] for item in preview.json()} == {first["id"], second["id"]}
    assert all(item["can_delete_permanently"] for item in preview.json())

    mismatch = studio.request(
        "DELETE",
        f"{P}/trash/purge",
        json={"project_ids": sorted([first["id"], second["id"]]), "confirm_count": 1},
        headers=H,
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "bulk_confirmation_mismatch"
    assert set(_names(studio, "trash")) == {"Bulk first", "Bulk second"}

    response = studio.request(
        "DELETE",
        f"{P}/trash/purge",
        json={"project_ids": sorted([first["id"], second["id"]]), "confirm_count": 2},
        headers=H,
    )
    assert response.status_code == 200, response.text
    assert len(response.json()) == 2
    assert _names(studio, "trash") == []
    with db.session() as s:
        run = s.scalar(select(m.Run).where(m.Run.run_key == "run-bulk-first"))
        assert run is not None and run.project_id is None
        assert s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == "exp-bulk-first")) is None
        assert len(s.scalars(select(m.AuditLog).where(m.AuditLog.action == "delete")).all()) == 2


def test_bulk_purge_refuses_all_projects_if_any_project_is_blocked(studio):
    observed = _project(studio, "Bulk observed", area="bulk_observed")
    eligible = _project(studio, "Bulk eligible")
    db = studio.app.state.db
    with db.session() as s:
        area = s.scalar(select(m.StudyArea).where(m.StudyArea.project_id == observed["id"]))
        s.add(m.BuildingObservation(study_area_id=area.id, building_key="way/bulk", method_class="measured",
                                    height_m=12.0))
    for project in (observed, eligible):
        studio.post(f"{P}/{project['id']}/trash", headers=H)

    response = studio.request(
        "DELETE",
        f"{P}/trash/purge",
        json={"project_ids": sorted([observed["id"], eligible["id"]]), "confirm_count": 2},
        headers=H,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "bulk_purge_blocked"
    assert set(_names(studio, "trash")) == {"Bulk eligible", "Bulk observed"}
    assert studio.get(f"{P}/{observed['id']}").status_code == 200
    assert studio.get(f"{P}/{eligible['id']}").status_code == 200


def test_bulk_purge_refuses_a_trash_list_changed_after_preview(studio):
    first = _project(studio, "Snapshot first")
    second = _project(studio, "Snapshot second")
    studio.post(f"{P}/{first['id']}/trash", headers=H)
    preview = studio.get(f"{P}/trash/purge", headers=H).json()
    assert [item["project"]["id"] for item in preview] == [first["id"]]
    studio.post(f"{P}/{second['id']}/trash", headers=H)

    response = studio.request(
        "DELETE",
        f"{P}/trash/purge",
        json={"project_ids": [first["id"]], "confirm_count": 1},
        headers=H,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "trash_changed"
    assert set(_names(studio, "trash")) == {
        "Snapshot first",
        "Snapshot second",
    }


def test_field_observations_block_permanent_deletion(studio):
    p = _project(studio, "Observed", area="observed_area")
    db = studio.app.state.db
    with db.session() as s:
        sa = s.scalar(select(m.StudyArea).where(m.StudyArea.project_id == p["id"]))
        s.add(m.BuildingObservation(study_area_id=sa.id, building_key="way/1", method_class="measured",
                                    height_m=12.0))
    studio.post(f"{P}/{p['id']}/trash", headers=H)
    r = studio.request("DELETE", f"{P}/{p['id']}", json={"confirm": "Observed"}, headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "observations"
    assert studio.get(f"{P}/{p['id']}").status_code == 200


# ------------------------------------------------------------------ active-job protection
def test_a_running_simulation_blocks_trash_and_deletion(studio):
    p = _project(studio, "Busy", area="busy_area")
    db = studio.app.state.db
    exp_id = _add_experiment(db, p["id"], "busy_area", "exp-busy")
    with db.session() as s:
        s.add(m.Job(kind="workspace_run", state="running", experiment_id=exp_id, legacy_experiment_id="exp-busy",
                    request={}, input_hash="0" * 64))
    deps = studio.get(f"{P}/{p['id']}/dependencies").json()
    assert deps["can_trash"] is False and deps["blockers"][0]["code"] == "active_jobs"
    r = studio.post(f"{P}/{p['id']}/trash", headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "active_jobs"
    assert studio.post(f"{P}/{p['id']}/archive", headers=H).status_code == 200     # archiving removes nothing


def test_a_running_dataset_build_of_its_area_blocks_trash(studio, monkeypatch):
    p = _project(studio, "Building", area="build_area")
    other = _project(studio, "Elsewhere")
    monkeypatch.setattr(studio.app.state.dataset_builds, "running", lambda: {"id": "b1", "area": "build_area"})
    assert studio.post(f"{P}/{p['id']}/trash", headers=H).json()["error"]["code"] == "active_jobs"
    assert studio.post(f"{P}/{other['id']}/trash", headers=H).status_code == 200    # another project is not held


# ------------------------------------------------------------------ duplication and isolation
def test_duplication_copies_configuration_and_references_results(studio):
    src = _project(studio, "Original", area="shared_area")
    db = studio.app.state.db
    _add_run(db, src["id"], "run-original")
    r = studio.post(f"{P}/{src['id']}/duplicate", json={}, headers=H)
    assert r.status_code == 201, r.text
    out = r.json()
    dup = out["project"]
    assert dup["name"] == "Original (copy)" and dup["duplicated_from"] == src["id"] and dup["id"] != src["id"]
    assert out["copied"]["study_areas"] == ["shared_area"] and out["referenced"]["runs"] == 1
    assert [a["name"] for a in dup["study_areas"]] == ["shared_area"] and dup["counts"]["runs"] == 0
    again = studio.post(f"{P}/{src['id']}/duplicate", json={}, headers=H).json()["project"]
    assert again["name"] == "Original (copy 2)"
    # editing the copy leaves the source alone
    studio.patch(f"{P}/{dup['id']}", json={"revision": dup["revision"], "description": "mine"}, headers=H)
    assert studio.get(f"{P}/{src['id']}").json()["description"] == ""
    # the shared area is named in the preview; removing the copy keeps the source's area and run
    deps = studio.get(f"{P}/{dup['id']}/dependencies").json()
    assert {x["project"] for x in deps["shared_areas"]} == {"Original", "Original (copy 2)"}
    studio.post(f"{P}/{dup['id']}/trash", headers=H)
    r = studio.request("DELETE", f"{P}/{dup['id']}", json={"confirm": "Original (copy)"}, headers=H)
    assert r.status_code == 200
    kept = studio.get(f"{P}/{src['id']}").json()
    assert [a["name"] for a in kept["study_areas"]] == ["shared_area"] and kept["counts"]["runs"] == 1


def test_a_trashed_project_is_not_duplicated(studio):
    p = _project(studio, "In trash")
    studio.post(f"{P}/{p['id']}/trash", headers=H)
    assert studio.post(f"{P}/{p['id']}/duplicate", json={}, headers=H).json()["error"]["code"] == "project_in_trash"


def test_an_experiment_belongs_to_the_project_that_holds_it_or_the_one_asked_for(studio):
    db = studio.app.state.db
    src = _project(studio, "First owner", area="owned_area")
    dup = studio.post(f"{P}/{src['id']}/duplicate", json={}, headers=H).json()["project"]
    with db.session() as s:
        assert project_for_area(s, "owned_area")[0] == src["id"]                # the oldest project with the area
        assert project_for_area(s, "owned_area", prefer=dup["id"])[0] == dup["id"]
        assert project_for_area(s, "nowhere") is None
    _add_experiment(db, dup["id"], "owned_area", "exp-owned")
    with db.session() as s:                                                       # an existing owner wins
        assert project_for_area(s, "owned_area", experiment_id="exp-owned", prefer=src["id"])[0] == dup["id"]


def test_lists_are_isolated_between_states(studio):
    names = {n: _project(studio, n)["id"] for n in ("Alpha", "Beta", "Gamma")}
    studio.post(f"{P}/{names['Beta']}/archive", headers=H)
    studio.post(f"{P}/{names['Gamma']}/trash", headers=H)
    assert _names(studio) == ["Alpha"]
    assert _names(studio, "archived") == ["Beta"] and _names(studio, "trash") == ["Gamma"]
    assert sorted(_names(studio, "all")) == ["Alpha", "Beta", "Gamma"]


@pytest.mark.parametrize("path", ["archive", "restore", "trash", "duplicate", "dependencies"])
def test_an_unknown_project_is_404(studio, path):
    r = (studio.get(f"{P}/nope/{path}") if path == "dependencies"
         else studio.post(f"{P}/nope/{path}", json={}, headers=H))
    assert r.status_code == 404
