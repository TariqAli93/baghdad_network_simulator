"""The write flow of the Study Area screen on a TEMPORARY repository root: create an area, import its snapshot
(an Overpass JSON or .osm file, or a download with the network mocked), build its scene with the real
scripts/build_dataset.py, record observations, apply them as a new variant. No network, no ray tracing."""

from __future__ import annotations

import csv
import hashlib
import io
import json

import pytest
from area_tree import H, copy_worklist, tiny_area_body, tiny_osm_xml, tiny_snapshot
from sqlalchemy import select

from bns.geospatial import osm_source
from bns_studio.database import models as m
from bns_studio.services import areas as svc

P = "/api/v1/study-areas"
NAME = "tiny_area"


def create(studio, name=NAME):
    r = studio.post(P, json=tiny_area_body(name), headers=H)
    assert r.status_code == 201, r.json()


def upload(studio, raw, fmt="overpass_json", name=NAME, filename="export.json"):
    return studio.post(f"{P}/{name}/snapshots", params={"format": fmt}, headers=H,
                       files={"file": (filename, raw, "application/octet-stream")})


def build(studio, body=None, name=NAME):
    r = studio.post(f"{P}/{name}/builds", json=body or {}, headers=H)
    assert r.status_code == 202, r.json()
    done = studio.app.state.dataset_builds.wait(r.json()["id"], timeout=300)
    assert done["state"] == "completed", done
    return done


# ------------------------------------------------------------------ snapshots
def test_an_uploaded_overpass_file_becomes_the_areas_new_snapshot(studio, area_root):
    create(studio)
    raw = tiny_snapshot()
    r = upload(studio, raw, filename="C:\\Users\\x\\..\\evil/../name.json")
    info = r.json()
    assert r.status_code == 201, info
    assert info["sha256"] == hashlib.sha256(raw).hexdigest() and info["name"] == NAME
    assert info["source"]["kind"] == "file" and info["source"]["filename"] == "name.json"
    assert info["extent"]["buildings"] == 5
    # the five buildings stand within 160 m of the centre of a 900 m x 800 m box: the file looks cut small
    assert [w["code"] for w in info["warnings"]] == ["partial_coverage"]
    assert min(info["warnings"][0]["details"]["gaps_m"].values()) > 200
    stored = area_root / "data" / "raw" / "osm"
    assert (stored / f"{NAME}.json").read_bytes() == raw
    assert sorted(p.name for p in stored.iterdir()) == [f"{NAME}.json", f"{NAME}.meta.json"]
    data, meta = osm_source.load_snapshot(stored, NAME)          # the CLI reads it like a download
    assert meta["sha256"] == info["sha256"]
    restored = studio.get(f"{P}/{NAME}/snapshot").json()
    assert restored["sha256"] == info["sha256"]
    assert restored["extent"]["height_tag"] == 1 and restored["extent"]["levels_only"] == 1
    assert restored["extent"]["missing_heights"] == 3
    assert restored["warnings"] == info["warnings"]
    # never overwritten
    again = upload(studio, tiny_snapshot(buildings=[(0, 0, 10, {"building": "yes"})]))
    assert again.status_code == 409 and again.json()["error"]["code"] == "snapshot_exists"
    assert (stored / f"{NAME}.json").read_bytes() == raw


def test_an_osm_xml_file_is_converted_and_its_original_kept(studio, area_root):
    create(studio)
    raw = tiny_osm_xml()
    r = upload(studio, raw, fmt="osm_xml", filename="josm.osm")
    info = r.json()
    assert r.status_code == 201, info
    stored = area_root / "data" / "raw" / "osm"
    assert (stored / f"{NAME}.source.osm").read_bytes() == raw
    assert info["source"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert info["sha256"] == hashlib.sha256((stored / f"{NAME}.json").read_bytes()).hexdigest()
    assert info["source"]["conversion"]["building_ways"] == 5 and info["extent"]["buildings"] == 5


@pytest.mark.parametrize(("raw", "fmt", "code"), [
    (b"{not json", "overpass_json", "invalid_file"),
    (b'{"elements": {}}', "overpass_json", "invalid_file"),
    (b"<gpx/>", "osm_xml", "invalid_file"),
    (b'{"elements": []}', "overpass_json", "no_buildings"),
])
def test_files_that_are_not_osm_data_are_refused(studio, area_root, raw, fmt, code):
    create(studio)
    r = upload(studio, raw, fmt=fmt)
    assert r.status_code == 422 and r.json()["error"]["code"] == code
    assert list((area_root / "data" / "raw" / "osm").iterdir()) == []


def test_a_file_of_another_place_is_refused(studio, area_root):
    create(studio)
    r = upload(studio, tiny_snapshot(centre=(44.50, 33.40)))
    assert r.status_code == 422 and r.json()["error"]["code"] == "outside_area"


def test_an_unknown_format_or_area_is_refused(studio):
    create(studio)
    assert upload(studio, tiny_snapshot(), fmt="shapefile").status_code == 422
    assert upload(studio, tiny_snapshot(), name="no_such_area").status_code == 404
    assert upload(studio, tiny_snapshot(), name="..").status_code in (404, 405)


def test_the_overpass_download_runs_only_on_confirmation_and_is_stored_once(studio, area_root, monkeypatch):
    create(studio)
    calls = []

    class Answer:
        def __init__(self, raw):
            self.raw = io.BytesIO(raw)

        def read(self, size=-1):
            return self.raw.read(size)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(request, timeout):                 # no network in tests
        calls.append(request.full_url)
        return Answer(tiny_snapshot())

    monkeypatch.setattr(osm_source.urllib.request, "urlopen", fake_urlopen)
    assert studio.post(f"{P}/{NAME}/snapshots/fetch", json={"confirm": False}, headers=H).status_code == 422
    assert calls == []
    r = studio.post(f"{P}/{NAME}/snapshots/fetch", json={"confirm": True}, headers=H)
    assert r.status_code == 201, r.json()
    assert calls == [osm_source.OVERPASS_ENDPOINTS[0]] and r.json()["source"]["kind"] == "overpass"
    assert r.json()["extent"]["buildings"] == 5
    again = studio.post(f"{P}/{NAME}/snapshots/fetch", json={"confirm": True}, headers=H)
    assert again.status_code == 409 and len(calls) == 1


def test_a_failed_download_answers_502_and_stores_nothing(studio, area_root, monkeypatch):
    create(studio)

    def down(request, timeout):
        raise OSError("offline")

    monkeypatch.setattr(osm_source.urllib.request, "urlopen", down)
    r = studio.post(f"{P}/{NAME}/snapshots/fetch", json={"confirm": True}, headers=H)
    assert r.status_code == 502 and r.json()["error"]["code"] == "overpass_failed"
    assert list((area_root / "data" / "raw" / "osm").iterdir()) == []


# ------------------------------------------------------------------ builds, observations, apply
def test_create_import_build_observe_apply_gives_a_new_variant(studio, area_root):
    db = studio.app.state.db
    project = studio.post("/api/v1/projects", json={"name": "Project-owned area"}, headers=H)
    assert project.status_code == 201, project.json()
    area = studio.post(P, json={**tiny_area_body(NAME), "project_id": project.json()["id"]}, headers=H)
    assert area.status_code == 201, area.json()
    assert studio.post(f"{P}/{NAME}/builds", json={}, headers=H).json()["error"]["code"] == "snapshot_missing"
    assert upload(studio, tiny_snapshot()).status_code == 201
    options = studio.get(f"{P}/{NAME}/build-options").json()
    assert options["snapshot"]["name"] == NAME and options["running"] is None
    assert "synthetic_urban" in [h["name"] for h in options["height_models"]]

    first = build(studio)
    assert first["variant"] == first["built_variant"] == "osm" and first["exit_code"] == 0
    assert first["import"]["state"] == "completed", first["import"]
    area = next(a for a in studio.get(P).json() if a["name"] == NAME)
    assert area["variants"] == ["osm"] and area["snapshot_present"]
    assert (area_root / "outputs" / "datasets" / NAME / "osm" / "dataset_manifest.json").is_file()
    got = studio.get(f"{P}/builds/{first['id']}", params={"tail": 5}).json()
    assert got["state"] == "completed" and any("buildings" in ln for ln in got["log_tail"])
    with db.session() as s:
        row = s.scalar(select(m.SceneBuild).join(m.StudyArea).where(m.StudyArea.name == NAME))
        assert row.variant == "osm" and row.building_count == 5
        types = [e.type for e in s.scalars(select(m.Event).where(m.Event.topic == "dataset"))]
    assert types.index("dataset.build.queued") < types.index("dataset.build.completed") < types.index(
        "dataset.imported")
    # the same build again is refused: a scene is never rebuilt in place
    again = studio.post(f"{P}/{NAME}/builds", json={}, headers=H)
    assert again.status_code == 409 and again.json()["error"]["code"] == "variant_exists"

    # an observation of the building without height information (way/900003)
    buildings = studio.get(f"{P}/{NAME}/variants/osm/buildings").json()["features"]
    target = next(f["properties"] for f in buildings if f["properties"]["id"] == "way/900003")
    assert target["cat"] == "placeholder"
    obs = {"building_id": "way/900003", "variant": "osm", "method_class": "measured", "height_m": 27.5,
           "uncertainty_m": 0.5, "source": "laser rangefinder", "note": "parapet\nincluded", "observer": "T. Ali",
           "observed_at": "2026-11-28"}
    r = studio.post(f"{P}/{NAME}/observations", json=obs, headers=H)
    created = r.json()
    assert r.status_code == 201, created
    assert created["category"] == "observed" and created["resulting_height_m"] == 27.5
    assert created["note"] == "parapet included" and created["status"] == "recorded" and created["revision"] == 1
    dup = studio.post(f"{P}/{NAME}/observations", json=obs, headers=H)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "observation_exists"
    stale = studio.put(f"{P}/{NAME}/observations/{created['id']}", json={**obs, "revision": 7}, headers=H)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "revision_conflict"
    upd = studio.put(f"{P}/{NAME}/observations/{created['id']}",
                     json={k: v for k, v in obs.items() if k not in ("building_id", "variant")} | {
                         "height_m": 28.0, "revision": 1}, headers=H).json()
    assert upd["height_m"] == 28.0 and upd["revision"] == 2
    counted = {"building_id": "way/900005", "variant": "osm", "method_class": "storey_count", "storeys": 6,
               "observer": "T. Ali"}
    assert studio.post(f"{P}/{NAME}/observations", json=counted, headers=H).json()["resulting_height_m"] == 18.0
    bad = studio.post(f"{P}/{NAME}/observations", json={**counted, "building_id": "way/900004", "storeys": None},
                      headers=H)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_observation"
    unknown = studio.post(f"{P}/{NAME}/observations", json={**obs, "building_id": "way/1"}, headers=H)
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "unknown_building"
    # the recorded scene never changes
    assert studio.get(f"{P}/{NAME}/variants/osm/buildings/way/900003").json()["properties"]["height_m"] == 9.0
    worklist = studio.get(f"{P}/{NAME}/worklist").json()
    assert worklist["configured"] is False and worklist["items"] == []

    # apply: a new observation file (fieldwork format) and a new variant built with it
    r = studio.post(f"{P}/{NAME}/observations/apply", json={"base_variant": "osm"}, headers=H)
    assert r.status_code == 202, r.json()
    applied = studio.app.state.dataset_builds.wait(r.json()["id"], timeout=300)
    assert applied["state"] == "completed", applied
    sha = applied["options"]["observations_sha256"]
    assert applied["variant"] == f"osm+observations-{sha[:8]}" and applied["origin"] == "observations"
    file = area_root / applied["options"]["observations"]
    assert file.parent == area_root / "data" / "raw" / "heights" / NAME and file.name.startswith("studio-")
    assert hashlib.sha256(file.read_bytes()).hexdigest() == sha
    rows = list(csv.DictReader(io.StringIO("".join(
        ln for ln in file.read_text(encoding="utf-8").splitlines(keepends=True) if not ln.startswith("#")))))
    assert [(r["building_id"], r["method_class"], r["height_m"], r["storeys"]) for r in rows] == [
        ("way/900003", "measured", "28.0", ""), ("way/900005", "storey_count", "", "6")]
    new = applied["variant"]
    detail = studio.get(f"{P}/{NAME}/variants/{new}/buildings/way/900003").json()
    assert detail["properties"]["height_m"] == 28.0 and detail["display_category"] == "observed"
    assert detail["properties"]["height_source"] == f"manual:{file.name}"
    assert detail["properties"]["height_uncertainty_m"] == 0.5
    counted_b = studio.get(f"{P}/{NAME}/variants/{new}/buildings/way/900005").json()
    assert counted_b["properties"]["height_m"] == 18.0 and counted_b["display_category"] == "estimated"
    assert studio.get(f"{P}/{NAME}/variants/osm/buildings/way/900003").json()["properties"]["height_m"] == 9.0
    manifest = json.loads((area_root / "outputs" / "datasets" / NAME / new / "dataset_manifest.json").read_text())
    assert manifest["inputs"]["observations"]["sha256"] == sha
    assert all(o["status"] == "exported" for o in studio.get(f"{P}/{NAME}/observations").json())
    # the same observations again: the same file content, the same variant: refused
    again = studio.post(f"{P}/{NAME}/observations/apply", json={"base_variant": "osm"}, headers=H)
    assert again.status_code == 409 and again.json()["error"]["code"] == "variant_exists"
    # delete with the revision that was read
    current = next(o for o in studio.get(f"{P}/{NAME}/observations").json() if o["building_id"] == "way/900005")
    assert studio.delete(f"{P}/{NAME}/observations/{current['id']}", params={"revision": 99},
                         headers=H).status_code == 409
    assert studio.delete(f"{P}/{NAME}/observations/{current['id']}", params={"revision": current["revision"]},
                         headers=H).status_code == 204
    assert [o["building_id"] for o in studio.get(f"{P}/{NAME}/observations").json()] == ["way/900003"]


def test_a_height_model_build_names_its_variant_like_the_script(studio):
    create(studio)
    assert upload(studio, tiny_snapshot()).status_code == 201
    done = build(studio, {"height_model": "synthetic_urban", "seed": 7})
    assert done["variant"] == done["built_variant"] == "synthetic_urban-seed7"
    bad = studio.post(f"{P}/{NAME}/builds", json={"height_model": "no_such_model"}, headers=H)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "unknown_height_model"
    missing = studio.post(f"{P}/{NAME}/builds", json={"add_footprints": ["3d_globfp"]}, headers=H)
    assert missing.status_code == 409 and missing.json()["error"]["code"] == "extract_missing"


def test_one_build_at_a_time_and_never_during_a_simulation(studio, monkeypatch):
    create(studio)
    assert upload(studio, tiny_snapshot()).status_code == 201
    builds = studio.app.state.dataset_builds
    first = studio.post(f"{P}/{NAME}/builds", json={}, headers=H).json()
    second = studio.post(f"{P}/{NAME}/builds", json={"height_model": "synthetic_urban"}, headers=H)
    assert second.status_code == 409 and second.json()["error"]["code"] == "build_running"
    assert builds.wait(first["id"])["state"] == "completed"

    class Running:
        class folder:
            name = "20261128T000000Z-run"

    from bns_studio.services import dataset_builds

    monkeypatch.setattr(dataset_builds.wr, "active", lambda root: Running())
    busy = studio.post(f"{P}/{NAME}/builds", json={"height_model": "synthetic_urban"}, headers=H)
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "simulation_running"


def test_a_failed_build_is_recorded_with_its_log(studio, area_root):
    create(studio)
    assert upload(studio, tiny_snapshot()).status_code == 201
    (area_root / "scripts" / "build_dataset.py").write_text("import sys\nprint('broken on purpose')\nsys.exit(3)\n")
    r = studio.post(f"{P}/{NAME}/builds", json={}, headers=H)
    done = studio.app.state.dataset_builds.wait(r.json()["id"])
    assert done["state"] == "failed" and done["exit_code"] == 3 and "broken on purpose" in done["error"]
    assert done["import"] is None


def test_builds_left_running_by_a_stopped_server_become_interrupted(studio, area_root):
    builds = studio.app.state.dataset_builds
    folder = svc.studio_dir(area_root) / "builds" / "019ac000-0000-7000-8000-000000000001"
    folder.mkdir(parents=True)
    (folder / "state.json").write_text(json.dumps({
        "id": folder.name, "area": NAME, "origin": "build", "variant": "osm", "built_variant": None,
        "options": {"height_model": None, "seed": None, "height_datasets": [], "add_footprints": [],
                    "observations": None, "observations_sha256": None, "observation_count": 0},
        "command": [], "state": "running", "created_utc": "2026-11-28T00:00:00Z", "started_utc": None,
        "finished_utc": None, "exit_code": None, "seconds": None, "pid": 999999, "process_created": 1.0,
        "error": None, "import": None}))
    assert builds.reconcile() == [folder.name]
    got = studio.get(f"{P}/builds/{folder.name}").json()
    assert got["state"] == "interrupted" and "server stopped" in got["error"]
    assert studio.get(f"{P}/builds/not-a-build").status_code == 404


def test_observations_need_the_area_in_the_database(studio):
    create(studio)
    r = studio.get(f"{P}/{NAME}/observations")
    assert r.status_code == 200 and r.json() == []


def test_the_worklist_of_the_study_district_follows_the_configured_rule(studio, area_root):
    rel = svc.area_entry(area_root, "tahrir_bab_al_sharqi_study")["observations"]["worklist"]
    from bns.runtime import PROJECT_ROOT

    if not (PROJECT_ROOT / rel).is_file():
        pytest.skip("the study district's worklist is not on this computer")
    copy_worklist(area_root, rel)
    w = studio.get(f"{P}/tahrir_bab_al_sharqi_study/worklist").json()
    assert w["configured"] and w["required_priorities"] == ["P0", "P1", "P2", "S"]
    assert w["listed"] == len(w["items"]) == w["missing"] and w["observed"] == 0
    assert {i["priority"] for i in w["items"]} <= {"P0", "P1", "P2", "S"}
    p0 = next(i for i in w["items"] if i["priority"] == "P0")
    assert p0["accepted"] == ["measured", "documented"] and p0["state"] == "missing"
    s = next(i for i in w["items"] if i["priority"] == "S")
    assert s["accepted"] == ["storey_count", "measured", "documented"]


def test_an_import_by_another_process_is_recorded_on_the_build(studio, monkeypatch):
    from contextlib import contextmanager

    from bns_studio.migration import lock

    @contextmanager
    def held_elsewhere(db_path, *, wait=0.0):
        raise lock.ImportBusy("another process is importing into bns.sqlite")
        yield

    create(studio)
    assert upload(studio, tiny_snapshot()).status_code == 201
    monkeypatch.setattr(lock, "import_lock", held_elsewhere)
    done = build(studio)
    assert done["import"]["state"] == "busy" and "another process" in done["import"]["error"]
    got = studio.get(f"{P}/builds/{done['id']}").json()
    assert got["state"] == "completed" and got["database_import"]["state"] == "busy"
    assert next(a for a in studio.get(P).json() if a["name"] == NAME)["variants"] == ["osm"]



# ------------------------------------------------------------------ review fixes: recovery, duplicates, paths
def _record(area_root, build_id, **fields):
    folder = svc.studio_dir(area_root) / "builds" / build_id
    folder.mkdir(parents=True)
    state = {"id": build_id, "area": NAME, "origin": "build", "variant": "osm", "built_variant": None,
             "options": {"height_model": None, "seed": None, "height_datasets": [], "add_footprints": [],
                         "observations": None, "observations_sha256": None, "observation_count": 0},
             "command": [], "state": "running", "created_utc": "2026-11-28T00:00:00Z", "started_utc": None,
             "finished_utc": None, "exit_code": None, "seconds": None, "pid": None, "process_created": None,
             "error": None, "import": None, **fields}
    (folder / "state.json").write_text(json.dumps(state))
    return folder


def _fake_scene(area_root, variant, folder):
    scene = area_root / "data" / "scenes" / NAME / variant
    scene.mkdir(parents=True)
    (scene / "scene.xml").write_text("<scene version='2.1.0'/>")
    (folder / "build.log").write_text(f"{NAME} [{variant}]: 5 buildings; heights observed 0 %\nscene: x\n")


def test_an_import_killed_midway_is_run_again_at_start_up(studio, area_root):
    create(studio)
    assert upload(studio, tiny_snapshot()).status_code == 201
    done = build(studio)
    builds = studio.app.state.dataset_builds
    folder = svc.studio_dir(area_root) / "builds" / done["id"]
    state = json.loads((folder / "state.json").read_text())
    state["import"] = {"state": "running", "started_utc": "2026-11-28T00:00:00Z"}
    (folder / "state.json").write_text(json.dumps(state))
    assert done["id"] in builds.reconcile()
    again = builds.wait(done["id"])
    assert again["import"]["state"] == "completed" and again["import"].get("resumed") is True


def test_an_orphan_build_that_finishes_is_completed_and_imported(studio, area_root):
    import subprocess
    import sys

    import psutil

    create(studio)
    builds = studio.app.state.dataset_builds
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
    folder = _record(area_root, "019ac000-0000-7000-8000-0000000000a2", variant="synthetic_urban-seed9",
                     pid=proc.pid, process_created=psutil.Process(proc.pid).create_time())
    _fake_scene(area_root, "synthetic_urban-seed9", folder)
    assert builds.reconcile() == []                       # still running: followed, not interrupted
    got = builds.wait(folder.name, timeout=60)
    proc.wait()
    assert got["state"] == "completed" and got["exit_code"] is None and "exit code is not known" in got["note"]
    assert got["import"]["state"] == "completed"
    # a dead orphan whose script had finished is completed too; one that had not is interrupted
    done = _record(area_root, "019ac000-0000-7000-8000-0000000000a3", variant="synthetic_urban-seed8",
                   pid=999999, process_created=1.0)
    _fake_scene(area_root, "synthetic_urban-seed8", done)
    cut = _record(area_root, "019ac000-0000-7000-8000-0000000000a4", variant="synthetic_urban-seed7",
                  pid=999999, process_created=1.0)
    assert sorted(builds.reconcile()) == [done.name, cut.name]
    assert builds.wait(done.name)["state"] == "completed"
    assert builds.get(cut.name)["state"] == "interrupted"


def test_a_failed_apply_reuses_its_observation_file(studio, area_root):
    create(studio)
    assert upload(studio, tiny_snapshot()).status_code == 201
    build(studio)
    obs = {"building_id": "way/900003", "variant": "osm", "method_class": "measured", "height_m": 21.0}
    assert studio.post(f"{P}/{NAME}/observations", json=obs, headers=H).status_code == 201
    (area_root / "scripts" / "build_dataset.py").write_text("import sys\nsys.exit(4)\n")
    first = studio.app.state.dataset_builds.wait(
        studio.post(f"{P}/{NAME}/observations/apply", json={"base_variant": "osm"}, headers=H).json()["id"])
    second = studio.app.state.dataset_builds.wait(
        studio.post(f"{P}/{NAME}/observations/apply", json={"base_variant": "osm"}, headers=H).json()["id"])
    assert first["state"] == second["state"] == "failed"
    assert first["options"]["observations"] == second["options"]["observations"]
    assert len(list((area_root / "data" / "raw" / "heights" / NAME).glob("studio-*.csv"))) == 1


def test_responses_carry_no_absolute_paths(studio, area_root):
    import re

    create(studio)
    raw = tiny_snapshot()
    assert upload(studio, raw).status_code == 201
    again = upload(studio, raw).json()["error"]["message"]
    (area_root / "scripts" / "build_dataset.py").write_text(
        "import pathlib\nprint('root', pathlib.Path(__file__).resolve().parents[1])\nraise RuntimeError('boom')\n")
    r = studio.post(f"{P}/{NAME}/builds", json={}, headers=H)
    studio.app.state.dataset_builds.wait(r.json()["id"])
    got = studio.get(f"{P}/builds/{r.json()['id']}").json()
    listed = studio.get(f"{P}/builds", params={"area": NAME}).json()[0]
    text = json.dumps([again, got, listed])
    for form in {str(area_root), str(area_root).replace("\\", "/"), str(area_root).replace("\\", "\\\\")}:
        assert form.lower() not in text.lower()
    assert not re.search(r"[A-Za-z]:[\\/]{1,2}(Users|Program|Windows)", text), text
    assert "boom" in got["error"] and "scripts" in got["error"]


@pytest.mark.parametrize("text", ["nul \x00 byte", "del \x7f", "c1 \x9b"])
def test_observation_texts_with_control_characters_are_refused(text):
    from bns_studio.errors import ApiError

    with pytest.raises(ApiError) as caught:
        svc._clean_fields({"note": text, "source": "", "observer": ""})
    assert caught.value.status == 422 and caught.value.code == "invalid_observation"
    assert svc._clean_fields({"note": "two\nlines\tand tab", "observed_at": None})["note"] == "two lines and tab"


def test_verified_download_can_be_reused_offline(studio, area_root):
    create(studio, "source_area")
    create(studio, "target_area")
    source = svc.area_of(area_root, "source_area")
    raw = tiny_snapshot()
    folder = svc.raw_osm(area_root)
    import bns.geospatial.osm_source as osm

    bbox = source.bbox_degrees()
    meta = {"area": {"name": "source_area"}, "query": osm.overpass_query(bbox),
            "endpoint": osm.OVERPASS_ENDPOINTS[0], "fetched_utc": "2026-11-28T00:00:00+00:00",
            "bbox_south_west_north_east": list(bbox), "licence": osm.LICENCE,
            "sha256": hashlib.sha256(raw).hexdigest()}
    osm._write_snapshot(folder, source.snapshot, raw, meta)
    original = (folder / "source_area.meta.json").read_bytes()
    candidates = studio.get(f"{P}/target_area/snapshots/compatible").json()
    assert [x["name"] for x in candidates] == ["source_area"]
    r = studio.post(f"{P}/target_area/snapshots/reuse", json={"source": "source_area"}, headers=H)
    assert r.status_code == 201, r.text
    assert r.json()["sha256"] == meta["sha256"] and r.json()["source"]["kind"] == "reused"
    assert r.json()["fetched_utc"] == meta["fetched_utc"]
    assert (folder / "source_area.meta.json").read_bytes() == original
    assert (folder / "source_area.json").read_bytes() == (folder / "target_area.json").read_bytes() == raw
    assert studio.post(f"{P}/target_area/snapshots/reuse", json={"source": "source_area"},
                       headers=H).status_code == 409


def test_import_is_not_claimed_to_cover_its_requested_box(studio):
    create(studio, "source_area")
    create(studio, "target_area")
    assert upload(studio, tiny_snapshot(), name="source_area").status_code == 201
    assert studio.get(f"{P}/target_area/snapshots/compatible").json() == []
    r = studio.post(f"{P}/target_area/snapshots/reuse", json={"source": "source_area"}, headers=H)
    assert r.status_code == 422 and r.json()["error"]["code"] == "snapshot_incompatible"


def test_cancelled_download_is_not_published(studio, area_root, monkeypatch):
    create(studio)

    class Answer(io.BytesIO):
        def read(self, size=-1):
            assert svc.download_status(area_root, NAME)["phase"] == "downloading"
            svc.cancel_download(area_root, NAME)
            return super().read(size)

    monkeypatch.setattr(osm_source.urllib.request, "urlopen", lambda *_a, **_kw: Answer(tiny_snapshot()))
    r = studio.post(f"{P}/{NAME}/snapshots/fetch", json={"confirm": True}, headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "download_cancelled"
    assert studio.get(f"{P}/{NAME}/snapshots/fetch").json()["phase"] == "idle"
    assert studio.get(f"{P}/{NAME}/snapshot").status_code == 404


def test_overpass_error_payload_never_becomes_snapshot(studio, monkeypatch):
    create(studio)
    raw = json.dumps({"elements": [], "remark": "runtime error: timeout"}).encode()
    monkeypatch.setattr(osm_source.urllib.request, "urlopen", lambda *_a, **_kw: io.BytesIO(raw))
    r = studio.post(f"{P}/{NAME}/snapshots/fetch", json={"confirm": True}, headers=H)
    assert r.status_code == 502
    assert studio.get(f"{P}/{NAME}/snapshot").status_code == 404



def test_versioned_build_reuses_only_verified_outputs_and_force_new_preserves_original(studio, area_root):
    from bns.storage import for_root
    from bns.geospatial import scene_versions

    create(studio)
    assert upload(studio, tiny_snapshot()).status_code == 201
    first = build(studio, {"versioned": True})
    assert first["fingerprint"] and "+v-" in first["variant"]
    ws = for_root(area_root)
    scene = ws.scenes / NAME / first["variant"]
    original = scene_versions.scene_files(scene)
    hit = studio.post(f"{P}/{NAME}/builds", json={"versioned": True}, headers=H).json()
    assert hit["reused"] and hit["id"] == first["id"]
    second = build(studio, {"versioned": True, "force_new": True})
    assert second["variant"] != first["variant"] and second["fingerprint"] == first["fingerprint"]
    assert scene_versions.scene_files(scene) == original
    assert scene_versions.scene_files(ws.scenes / NAME / second["variant"]) == original
    # Corruption is simulated only in this test's temporary fixture, not in the user's workspace.
    (scene / "quality_report.json").write_text("{}")
    (ws.scenes / NAME / second["variant"] / "quality_report.json").write_text("{}")
    third = build(studio, {"versioned": True})
    assert third["variant"] not in (first["variant"], second["variant"])
    assert third["fingerprint"] == first["fingerprint"]


def test_versioned_cancel_and_retry(studio, area_root):
    import time

    create(studio)
    assert upload(studio, tiny_snapshot()).status_code == 201
    script = area_root / "scripts" / "build_dataset.py"
    original = script.read_bytes()
    script.write_text("import time\ntime.sleep(60)\n")
    response = studio.post(f"{P}/{NAME}/builds", json={"versioned": True}, headers=H)
    assert response.status_code == 202, response.text
    build_id = response.json()["id"]
    r = studio.post(f"{P}/builds/{build_id}/cancel", headers=H)
    assert r.status_code == 200, r.text
    done = studio.app.state.dataset_builds.wait(build_id, timeout=20)
    assert done["state"] == "cancelled", done
    script.write_bytes(original)
    retry = build(studio, {"versioned": True})
    assert retry["variant"] != done["variant"]
