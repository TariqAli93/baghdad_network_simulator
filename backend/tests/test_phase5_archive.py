"""Project archives (.bnsproj): export, the round trip into a fresh root, and malicious archives refused before
anything is written. Temporary roots only."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import struct
import zipfile
import zlib
from pathlib import Path

import pytest
from archive_tree import AREA, DEMO_EXPERIMENT, DEMO_RUN, SNAPSHOT, VARIANT, project_root
from PIL import Image
from sqlalchemy import func, select

from bns_studio.database import models as m
from bns_studio.services import archive as ar
from bns_studio.services import areas as sa


def _photo() -> bytes:
    """A real 8x8 JPEG as the studio stores it (attach_photo strips it: stripping again changes nothing)."""
    out = io.BytesIO()
    Image.new("RGB", (8, 8), (90, 60, 30)).save(out, "JPEG")
    return sa.strip_metadata(out.getvalue(), "image/jpeg")


PHOTO = _photo()


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    root, db, store = project_root(tmp_path / "a")
    return observed(root, db, store)


def observed(root, db, store):
    """The project with one observation and its photograph (fixture values)."""
    obs = sa.create_observation(db, root, AREA, "way/919688856",
                                {"method_class": "measured", "height_m": 56.5, "uncertainty_m": 0.5,
                                 "source": "laser rangefinder (fixture)", "observer": "test", "note": "",
                                 "observed_at": "2026-11-28"})
    staged = store.stage("photo", "roof.jpg")
    staged.write_bytes(PHOTO)
    photo = store.publish(staged, media_type="image/jpeg")
    with db.session() as s:
        s.add(m.Artifact(id=photo.id, kind="photo", path=photo.relative_path, filename=photo.filename,
                         media_type=photo.media_type, bytes=photo.bytes, sha256=photo.sha256))
        s.flush()
        s.get(m.BuildingObservation, obs["id"]).photo_artifact_id = photo.id
    return root, db, store


@pytest.fixture
def exported(source):
    root, db, store = source
    artifact, record = ar.export_project(root, db, store, AREA)
    return source, store.path_of(artifact), record


def natural(db, store) -> dict:
    """The rows that must survive the round trip, by natural key (database ids differ between databases)."""
    with db.session() as s:
        runs = {r.run_key: (r.kind, r.classification_result, r.manifest_sha256, r.summary_sha256, r.arrays_sha256,
                            r.status, r.legacy_experiment_id, r.scene_fingerprint) for r in s.scalars(select(m.Run))}
        exps = {e.legacy_id: (e.name, e.area, e.variant, e.deleted, e.source_sha256)
                for e in s.scalars(select(m.Experiment))}
        snaps = {o.name: (o.sha256, o.source) for o in s.scalars(select(m.OsmSnapshot))}
        scenes = {b.variant: (b.scene_fingerprint, b.building_count, b.buildings_sha256)
                  for b in s.scalars(select(m.SceneBuild))}
        cache = sorted(c.key for c in s.scalars(select(m.PathgainCacheEntry)))
        obs = {}
        for o in s.scalars(select(m.BuildingObservation)):
            a = store.lookup(o.photo_artifact_id) if o.photo_artifact_id else None
            obs[o.building_key] = (o.height_m, o.levels, o.method_class, o.method, o.uncertainty_m, o.source,
                                   o.observer, o.observed_at, a.sha256 if a else None)
    return {"runs": runs, "experiments": exps, "snapshots": snaps, "scenes": scenes, "cache": cache, "obs": obs}


def tree(root: Path, rels: list[str]) -> dict:
    out = {}
    for rel in rels:
        base = root / rel
        for p in sorted(base.rglob("*")) if base.is_dir() else ([base] if base.is_file() else []):
            if p.is_file():
                out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


KEPT = ["outputs/runs", "outputs/experiments", "data/raw/osm", "data/raw/heights", "data/scenes", "data/cache"]


def test_export_lists_every_file_with_its_checksum_and_the_runs_classification(exported):
    (root, _db, _store), path, record = exported
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        exp = json.loads(z.read("EXPORT.json"))
        for f in exp["files"]:
            assert hashlib.sha256(z.read(f["path"])).hexdigest() == f["sha256"]
    assert {f"runs/development/{DEMO_RUN}/network.npz", f"experiments/{DEMO_EXPERIMENT}.json",
            f"raw/osm/{SNAPSHOT}.json", f"scenes/{AREA}/{VARIANT}/scene.xml", "database.json"} <= names
    assert any(n.startswith("cache/pathgain/") and n.endswith(".npz") for n in names)
    assert any(n.startswith("photos/") for n in names)
    assert exp["format"] == ar.FORMAT and exp["schema_version"] == ar.SCHEMA_VERSION and exp["commit"]
    assert exp["engine_versions"]["sionna-rt"] and exp["runs"][0]["classification"]["result"]
    assert exp["scene_builds"][0]["scene_fingerprint"] and exp["snapshots"][0]["sha256"]
    assert "GlobalBuildingAtlas" in exp["gba"] and exp["cache"]["entries"] > 0
    assert not any("gba" in n.lower() for n in names)


def test_round_trip_into_a_fresh_root_keeps_every_checksum_and_the_same_rows(exported, tmp_path, monkeypatch):
    (root_a, db_a, store_a), path, _ = exported
    root_b, db_b, store_b = project_root(tmp_path / "b", with_project=False)
    report = ar.import_archive(root_b, db_b, store_b, path, data_dir=tmp_path / "b" / "studio")
    assert report["observations_added"] == 1 and report["photos"] == 1 and report["written"]
    assert tree(root_a, KEPT) == tree(root_b, KEPT)                          # every file, identical
    assert natural(db_a, store_a) == natural(db_b, store_b)                  # the same database rows
    with db_b.session() as s:                                                # provenance on every imported record
        audits = [a for a in s.scalars(select(m.AuditLog).where(m.AuditLog.action == "import"))
                  if "archive" in (a.diff or {})]
    kinds = {a.diff.get("imported") for a in audits}
    assert kinds == {"run", "experiment", "observation"}
    assert all(a.diff["archive_sha256"] == report["sha256"] for a in audits)
    again = ar.import_archive(root_b, db_b, store_b, path, data_dir=tmp_path / "b" / "studio")
    assert again["written"] == [] and again["observations_added"] == 0 and again["observations_skipped"] == 1
    assert natural(db_a, store_a) == natural(db_b, store_b)                  # idempotent


def test_a_conflict_refuses_the_whole_import_and_writes_nothing(exported, tmp_path):
    (_root_a, _db_a, _store_a), path, _ = exported
    root_b, db_b, store_b = project_root(tmp_path / "b", with_project=False)
    other = root_b / "outputs" / "experiments" / f"{DEMO_EXPERIMENT}.json"
    other.write_text('{"experiment_id": "demo-research-baseline-network", "edited": true}', encoding="utf-8")
    before = tree(root_b, KEPT)
    with pytest.raises(ar.ArchiveError) as e:
        ar.import_archive(root_b, db_b, store_b, path, data_dir=tmp_path / "b" / "studio")
    assert e.value.code == "conflicts" and e.value.details["conflicts"][0]["item"].startswith("experiments/")
    assert tree(root_b, KEPT) == before and store_b.all() == []


def test_the_area_must_be_configured_with_the_same_definition(exported, tmp_path):
    (_root_a, _db_a, _store_a), path, _ = exported
    root_b, db_b, store_b = project_root(tmp_path / "b", with_project=False)
    cfg = root_b / "configs" / "study_area.yaml"
    text = cfg.read_text(encoding="utf-8")
    start = text.index("  tahrir_bab_al_sharqi_study:")
    cfg.write_text(text[:start] + text[start:].replace("margin_m: 150.0", "margin_m: 151.0", 1), encoding="utf-8")
    with pytest.raises(ar.ArchiveError) as e:
        ar.import_archive(root_b, db_b, store_b, path, data_dir=tmp_path / "b" / "studio")
    assert e.value.code == "area_differs"


# ---------------------------------------------------------------- malicious archives
def make(tmp_path, files: dict[str, bytes], *, record: dict | None = None, list_files: bool = True,
         extra: list[zipfile.ZipInfo] | None = None) -> Path:
    path = tmp_path / "evil.bnsproj"
    rec = record or {"format": ar.FORMAT, "schema_version": ar.SCHEMA_VERSION, "project": {"area": AREA}}
    if list_files:
        rec["files"] = [{"path": k, "bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()} for k, v in files.items()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
        for info in extra or []:
            z.writestr(info, b"target")
        z.writestr("EXPORT.json", json.dumps(rec))
    return path


@pytest.mark.parametrize(("name", "code"), [
    ("../evil.txt", "unsafe_name"), ("/etc/passwd", "unsafe_name"), ("C:/Windows/win.ini", "unsafe_name"),
    ("//server/share/x.json", "unsafe_name"), ("..\\evil.txt", "unsafe_name"),       # "\" read as "/" too
    ("experiments/../../x.json", "unsafe_name"), ("runs/development/r/./manifest.json", "unsafe_name"),
    ("experiments/a\x01.json", "unsafe_name"), ("outputs/runs/development/r/manifest.json", "not_allowed"),
    ("runs/development/r/sub/manifest.json", "not_allowed"), ("configs/study_area.yaml", "not_allowed"),
    ("raw/heights/gba/tahrir_bab_al_sharqi_v2.json", "gba_content"),
    ("raw/heights/tahrir_bab_al_sharqi_v2/gba_buildings.csv", "gba_content"),
    ("scenes/other_area/osm/scene.xml", "not_allowed")])
def test_unsafe_and_unexpected_entry_names_are_refused(tmp_path, name, code):
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(make(tmp_path, {name: b"x"}))
    assert e.value.code == code


def test_symbolic_links_are_refused(tmp_path):
    link = zipfile.ZipInfo("experiments/link.json")
    link.external_attr = (0o120777 << 16)
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(make(tmp_path, {}, extra=[link]))
    assert e.value.code == "symlink"


def test_zip_bombs_are_refused_by_ratio_total_size_entries_and_archive_size(tmp_path, monkeypatch):
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(make(tmp_path, {"experiments/a.json": b"\0" * (50 * 1024 * 1024)}))
    assert e.value.code == "zip_bomb"
    monkeypatch.setattr(ar, "MAX_TOTAL_BYTES", 10)
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(make(tmp_path, {"experiments/a.json": b"x" * 20}))
    assert e.value.code == "zip_bomb"
    monkeypatch.setattr(ar, "MAX_TOTAL_BYTES", 8 * 1024 ** 3)
    monkeypatch.setattr(ar, "MAX_ENTRIES", 2)
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(make(tmp_path, {f"experiments/{i}.json": b"{}" for i in range(3)}))
    assert e.value.code == "too_many_entries"
    monkeypatch.setattr(ar, "MAX_ARCHIVE_BYTES", 10)
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(make(tmp_path, {"experiments/a.json": b"{}"}))
    assert e.value.code == "too_large"


def test_checksums_listing_schema_duplicates_and_format_are_checked(tmp_path):
    path = make(tmp_path, {"experiments/a.json": b"{}"})
    with zipfile.ZipFile(path) as z:
        rec = json.loads(z.read("EXPORT.json"))
    rec["files"][0]["sha256"] = "0" * 64
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(make(tmp_path, {"experiments/a.json": b"{}"}, record=rec, list_files=False))
    assert e.value.code == "checksum"
    rec["files"] = []
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(make(tmp_path, {"experiments/a.json": b"{}"}, record=rec, list_files=False))
    assert e.value.code == "unlisted"
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(make(tmp_path, {}, record={"format": ar.FORMAT, "schema_version": 99,
                                                       "project": {"area": AREA}}))
    assert e.value.code == "schema"
    dup = tmp_path / "dup.bnsproj"
    with zipfile.ZipFile(dup, "w") as z, pytest.warns(UserWarning):
        z.writestr("experiments/a.json", b"{}")
        z.writestr("experiments/a.json", b"{}")
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(dup)
    assert e.value.code == "duplicate"
    junk = tmp_path / "junk.bnsproj"
    junk.write_bytes(b"not a zip at all")
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(junk)
    assert e.value.code == "not_zip"
    nothing = tmp_path / "nothing.bnsproj"
    with zipfile.ZipFile(nothing, "w") as z:
        z.writestr("experiments/a.json", b"{}")
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(nothing)
    assert e.value.code == "missing_export"


def test_a_gba_derived_run_never_enters_an_archive(tmp_path, monkeypatch):
    from export_tree import GBA_RUN, gba_root

    from bns_studio.artifacts import ArtifactStore
    from bns_studio.database import Database, upgrade
    from bns_studio.services import exports as ex

    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    root, _ = gba_root(tmp_path / "g")
    (root / "outputs" / "experiments").mkdir(parents=True, exist_ok=True)
    db = Database(tmp_path / "g" / "studio" / "bns.sqlite")
    upgrade(db)
    store = ArtifactStore(tmp_path / "g" / "studio")
    artifact, record = ar.export_project(root, db, store, "tahrir_bab_al_sharqi_v2")
    assert record["runs"] == [] and any(GBA_RUN in x["item"] for x in record["excluded"])
    ref = ex.gba_reference(root)
    with zipfile.ZipFile(store.path_of(artifact)) as z:
        assert not any(GBA_RUN in n or "gba" in n.lower() for n in z.namelist())
        for n in z.namelist():
            if n.endswith((".json", ".csv", ".md", ".geojson")):
                assert ex.scan_text(z.read(n).decode("utf-8"), ref, {})["leaks"] == [], n


def test_uploads_are_kept_outside_every_data_folder(tmp_path):
    path = ar.stage_upload(tmp_path / "studio")
    assert path.parent == tmp_path / "studio" / "archives" / "uploads" and path.suffix == ".bnsproj"
    assert io.BytesIO is not None


# ---------------------------------------------------------------- forged archives (Phase 5 review): refused whole
TABLES = {"runs": m.Run, "experiments": m.Experiment, "stations": m.Station, "observations": m.BuildingObservation,
          "artifacts": m.Artifact, "scene_builds": m.SceneBuild, "buildings": m.Building,
          "snapshots": m.OsmSnapshot, "pathgain": m.PathgainCacheEntry, "metrics": m.ResultMetric}
LOGS = {"import_records": m.ImportRecord, "audit": m.AuditLog, "events": m.Event}


@pytest.fixture(scope="module")
def good(tmp_path_factory):
    """(archive, its files, its EXPORT.json): the study district's real archive with an observation and a photo."""
    base = tmp_path_factory.mktemp("good")
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("BNS_EXPERIMENTS_DIR", raising=False)
        root, db, store = observed(*project_root(base / "a"))
        artifact, _ = ar.export_project(root, db, store, AREA)
        db.dispose()
    path = store.path_of(artifact)
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist() if n != "EXPORT.json"}
        rec = json.loads(z.read("EXPORT.json"))
    return path, files, rec


def forge(tmp_path, good, *, add=None, drop=(), record=None, database=None, name="forged.bnsproj") -> Path:
    """A well-formed, self-consistent forgery of the good archive: entries added or replaced (`add`), dropped,
    EXPORT.json edited by `record(rec)`, database.json by `database(d)`; the file list and checksums recomputed."""
    _, files, rec = good
    files, rec = dict(files), json.loads(json.dumps(rec))
    for n in drop:
        files.pop(n)
    files.update(add or {})
    if database is not None:
        d = json.loads(files["database.json"])
        database(d)
        files["database.json"] = json.dumps(d).encode()
    if record is not None:
        record(rec)
    rec["files"] = [{"path": n, "bytes": len(v), "sha256": hashlib.sha256(v).hexdigest(), "kind": "x"}
                    for n, v in files.items()]
    out = tmp_path / name
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, v in files.items():
            z.writestr(n, v)
        z.writestr("EXPORT.json", json.dumps(rec))
    return out


def state(root: Path, db, store, data: Path, logs: bool = True) -> dict:
    """Everything an import could change: every file and folder of the project tree, the database's rows, the
    artifact store, the staging folder."""
    files = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in root.rglob("*") if p.is_file()}
    dirs = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_dir()}
    with db.session() as s:
        rows = {t: s.scalar(select(func.count()).select_from(model))
                for t, model in {**TABLES, **(LOGS if logs else {})}.items()}
    staging = data / "archives" / "s"
    return {"files": files, "dirs": dirs, "rows": rows, "artifacts": sorted(a.id for a in store.all()),
            "staging": sorted(p.name for p in staging.iterdir()) if staging.is_dir() else []}


@pytest.fixture
def target(tmp_path, monkeypatch):
    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    root, db, store = project_root(tmp_path / "b", with_project=False)
    return root, db, store, tmp_path / "b" / "studio"


def refused(target, path: Path, code: str) -> ar.ArchiveError:
    """The import is refused with `code`, and nothing changed: the tree, the database (logs included), the store."""
    root, db, store, data = target
    before = state(root, db, store, data)
    with pytest.raises(ar.ArchiveError) as e:
        ar.import_archive(root, db, store, path, data_dir=data)
    assert e.value.code == code, (e.value.code, str(e.value), e.value.details)
    assert state(root, db, store, data) == before
    return e.value


def _photo_name(good) -> str:
    return next(n for n in good[1] if n.startswith("photos/"))


def _cache_pair(good) -> tuple[str, str]:
    js = sorted(n for n in good[1] if n.startswith("cache/") and n.endswith(".json"))[0]
    return js, js[:-5] + ".npz"


def test_the_good_archive_imports(good, target):
    root, db, store, data = target
    report = ar.import_archive(root, db, store, good[0], data_dir=data)
    assert report["observations_added"] == 1 and report["photos"] == 1
    assert report["migration"]["state"] == "completed"
    assert not list((data / "archives" / "s").iterdir())                 # the staging tree is gone


@pytest.mark.parametrize("names", [
    ("experiments/Zz-case.json", "experiments/zz-case.json"),             # one file on Windows
    ("scenes/{area}/{variant}/meshes/Extra.ply", "scenes/{area}/{variant}/meshes/extra.PLY")])
def test_names_that_differ_only_in_case_are_refused(good, target, tmp_path, names):
    add = {n.format(area=AREA, variant=VARIANT): b"{}" for n in names}
    refused(target, forge(tmp_path, good, add=add), "duplicate")


@pytest.mark.parametrize("name", [
    f"scenes/{AREA}/{VARIANT}/meshes/extra.ply.", f"scenes/{AREA}/{VARIANT}/meshes/extra.ply ",
    "experiments/con.json", "experiments/aux.json", "experiments/COM1.json", "experiments/lpt9.json",
    f"scenes/{AREA}/{VARIANT}/nul", f"scenes/{AREA}/{VARIANT}/meshes/prn.ply", f"runs/development/{DEMO_RUN}/nul"])
def test_trailing_dots_spaces_and_device_names_are_refused(good, target, tmp_path, name):
    add = {f"scenes/{AREA}/{VARIANT}/meshes/extra.ply": b"ply"} if name.endswith(("ply.", "ply ")) else {}
    refused(target, forge(tmp_path, good, add={**add, name: b"x"}), "unsafe_name")
    assert ar.safe_name(name) is not None


def test_a_photograph_missing_from_the_zip_is_refused_before_anything_is_written(good, target, tmp_path):
    photo = _photo_name(good)

    def elsewhere(d):
        p = d["building_observations"][0]["photo"]
        p["path"] = f"photos/{p['sha256']}-not-in-the-archive.jpg"
    err = refused(target, forge(tmp_path, good, database=elsewhere, drop=[photo]), "missing_file")
    assert "not-in-the-archive" in err.details["name"]


@pytest.mark.parametrize("change", [
    {"height_m": "tall"}, {"height_m": -3.0}, {"method_class": "guess"}, {"observed_at": "yesterday"},
    {"note": "x" * 3000}, {"levels": "seven"}, {"status": "deleted"}, {"building_key": "../../etc"},
    {"source": "line\x07bell"}])
def test_observations_are_validated_with_the_apis_own_rules_before_writing(good, target, tmp_path, change):
    def edit(d):
        d["building_observations"][0].update(change)
    refused(target, forge(tmp_path, good, database=edit), "invalid_observation")


@pytest.mark.parametrize("database", [
    lambda d: d.update(building_observations={"a": 1}), lambda d: d.update(building_observations=[1]),
    lambda d: d.update(study_area=[1]), lambda d: d["building_observations"][0].update(photo="photos/x")])
def test_malformed_database_records_are_schema_errors(good, target, tmp_path, database):
    refused(target, forge(tmp_path, good, database=database), "schema")


def test_an_existing_scene_build_is_never_changed_in_place(good, tmp_path, monkeypatch):
    """A consistent forgery (the extra mesh's fingerprint recorded) of a scene variant that exists here: refused
    as a conflict, the scene folder untouched; an inconsistent one is refused by the fingerprint."""
    from bns.simulation.cache import scene_fingerprint

    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    root, db, store = project_root(tmp_path / "c")
    extra = f"scenes/{AREA}/{VARIANT}/meshes/zz_extra.ply"
    copy = tmp_path / "scene"
    shutil.copytree(root / "data" / "scenes" / AREA / VARIANT, copy)
    (copy / "meshes" / "zz_extra.ply").write_bytes(b"ply\nformat ascii 1.0\nend_header\n")
    fingerprint = scene_fingerprint(copy)

    def record(rec):
        for sb in rec["scene_builds"]:
            if sb["variant"] == VARIANT:
                sb["scene_fingerprint"] = fingerprint
    add = {extra: (copy / "meshes" / "zz_extra.ply").read_bytes()}
    t = (root, db, store, tmp_path / "c" / "studio")
    err = refused(t, forge(tmp_path, good, add=add, record=record), "conflicts")
    assert any(c["item"] == f"scenes/{AREA}/{VARIANT}" for c in err.details["conflicts"])
    assert not (root / "data" / "scenes" / AREA / VARIANT / "meshes" / "zz_extra.ply").exists()
    refused(t, forge(tmp_path, good, add=add, name="inconsistent.bnsproj"), "invalid_scene")


def test_a_run_of_another_study_area_is_refused(good, target, tmp_path):
    from bns.runtime import PROJECT_ROOT

    run_id = "multi_site-tahrir_bab_al_sharqi_v2-osm-preview-1sites-20261127T001247Z"
    src = PROJECT_ROOT / "outputs" / "runs" / "development" / run_id
    if not src.is_dir():
        pytest.skip("the v2 run is not on this computer")
    add = {f"runs/development/{run_id}/{p.name}": p.read_bytes() for p in src.iterdir() if p.is_file()}
    err = refused(target, forge(tmp_path, good, add=add, record=lambda r: r["runs"].append(
        {"run_id": run_id, "mode": "development"})), "other_area")
    assert err.details["area"] == "tahrir_bab_al_sharqi_v2"


def test_run_folders_must_be_complete_runs_that_name_their_folder(good, target, tmp_path):
    prefix = f"runs/development/{DEMO_RUN}"
    refused(target, forge(tmp_path, good, drop=[f"{prefix}/network.npz"]), "invalid_run")
    refused(target, forge(tmp_path, good, add={f"{prefix}/manifest.json": b"[1, 2]"}, name="x.bnsproj"),
            "invalid_run")
    manifest = json.loads(good[1][f"{prefix}/manifest.json"])
    manifest["run_id"] = "another-run"
    refused(target, forge(tmp_path, good, add={f"{prefix}/manifest.json": json.dumps(manifest).encode()},
                          name="y.bnsproj"), "invalid_run")


def _listed(name):
    return lambda r: r["experiments"].append({"experiment_id": name})


def test_experiments_must_parse_and_be_named_by_their_id(good, target, tmp_path):
    exp = good[1][f"experiments/{DEMO_EXPERIMENT}.json"]
    refused(target, forge(tmp_path, good, add={"experiments/other-name.json": exp}, record=_listed("other-name")),
            "invalid_experiment")
    for i, body in enumerate((b"[1, 2]", b'{"experiment_id": "broken"}', b"not json")):
        refused(target, forge(tmp_path, good, add={"experiments/broken.json": body}, record=_listed("broken"),
                              name=f"b{i}.bnsproj"), "invalid_experiment")
    data = json.loads(exp)
    data["area"] = "tahrir_bab_al_sharqi_v2"
    refused(target, forge(tmp_path, good, add={f"experiments/{DEMO_EXPERIMENT}.json": json.dumps(data).encode()},
                          name="area.bnsproj"), "other_area")


def test_forged_path_gain_entries_are_refused(good, target, tmp_path):
    js, npz = _cache_pair(good)
    key = js.rsplit("/", 1)[1][:-5]
    meta = json.loads(good[1][js])
    other = ("0" if key[0] != "0" else "1") + key[1:]
    # a key no run of the archive names (a consistent entry otherwise)
    add = {f"cache/pathgain/{other[:2]}/{other}.json": json.dumps({**meta, "key": other}).encode(),
           f"cache/pathgain/{other[:2]}/{other}.npz": good[1][npz]}
    refused(target, forge(tmp_path, good, add=add, name="a.bnsproj"), "invalid_cache")
    # outside its key's folder
    kk = "00" if key[:2] != "00" else "01"
    refused(target, forge(tmp_path, good, add={f"cache/pathgain/{kk}/{key}.json": good[1][js],
                                                f"cache/pathgain/{kk}/{key}.npz": good[1][npz]},
                          name="b.bnsproj"), "invalid_cache")
    # the metadata records another key
    refused(target, forge(tmp_path, good, add={js: json.dumps({**meta, "key": other}).encode()}, name="c.bnsproj"),
            "invalid_cache")
    # the array is not the recorded one
    refused(target, forge(tmp_path, good, add={npz: good[1][npz] + b"\0"}, name="d.bnsproj"), "invalid_cache")
    # the job record gives another key
    job = json.loads(json.dumps(meta["job"]))
    job["frequency_hz"] = float(job["frequency_hz"]) * 2
    refused(target, forge(tmp_path, good, add={js: json.dumps({**meta, "job": job}).encode()}, name="e.bnsproj"),
            "invalid_cache")
    # half an entry
    refused(target, forge(tmp_path, good, drop=[npz], name="f.bnsproj"), "invalid_cache")


def _replace_photo(good, raw: bytes):
    old = _photo_name(good)
    sha = hashlib.sha256(raw).hexdigest()
    new = f"photos/{sha}-roof.jpg"

    def edit(d):
        d["building_observations"][0]["photo"].update(path=new, sha256=sha)
    return {new: raw}, [old], edit


def test_imported_photographs_pass_the_studios_image_checks(good, target, tmp_path):
    add, drop, edit = _replace_photo(good, b"\xff\xd8\xff\xe0" + b"FIXTURE-NOT-AN-IMAGE" * 20)
    refused(target, forge(tmp_path, good, add=add, drop=drop, database=edit), "invalid_photo")
    add, drop, edit = _replace_photo(good, b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    refused(target, forge(tmp_path, good, add=add, drop=drop, database=edit, name="svg.bnsproj"), "invalid_photo")
    stray = {f"photos/{'a' * 64}-stray.jpg": PHOTO}
    refused(target, forge(tmp_path, good, add=stray, name="stray.bnsproj"), "invalid_photo")


def test_an_imported_photographs_metadata_is_stripped(good, target, tmp_path):
    from test_phase5_photos import jpeg_with_exif, no_gps

    root, db, store, data = target
    add, drop, edit = _replace_photo(good, jpeg_with_exif())
    report = ar.import_archive(root, db, store, forge(tmp_path, good, add=add, drop=drop, database=edit),
                               data_dir=data)
    assert report["photos"] == 1
    with db.session() as s:
        photo_id = s.scalar(select(m.BuildingObservation.photo_artifact_id))
    a = store.lookup(photo_id)
    assert a.media_type == "image/jpeg"
    no_gps(store.path_of(a).read_bytes())


def _provenance(db, sha: str) -> list[tuple[str, str]]:
    with db.session() as s:
        return sorted((a.entity, a.diff.get("imported")) for a in s.scalars(select(m.AuditLog).where(
            m.AuditLog.action == "import")) if (a.diff or {}).get("archive_sha256") == sha)


def test_a_failure_before_the_database_import_rolls_everything_back(good, target, monkeypatch):
    """Files and folders placed, photograph published, then the database import fails: every placed file and
    folder and the photograph are removed; the retry marker remains with the tree and rows otherwise unchanged."""
    from bns_studio.migration import importer

    root, db, store, data = target
    importer.run_import(root, db, data / "migrations")             # the rows this computer's own configuration gives
    before = state(root, db, store, data, logs=False)
    with db.session() as s:
        records = s.scalar(select(func.count()).select_from(m.ImportRecord))

    def boom(*args, **kwargs):
        raise RuntimeError("fixture failure of the database import")
    monkeypatch.setattr(importer, "run_import", boom)
    with pytest.raises(RuntimeError):
        ar.import_archive(root, db, store, good[0], data_dir=data)
    after = state(root, db, store, data, logs=False)
    # Config locking leaves its empty, reusable OS-lock file and parent directories behind.
    after["files"].pop("outputs/studio/locks/study_area.yaml.lock", None)
    after["dirs"].difference_update({"outputs/studio", "outputs/studio/locks"})
    assert after == before
    with db.session() as s:
        assert s.scalar(select(func.count()).select_from(m.ImportRecord)) == records
        rolled = s.scalar(select(m.Event).where(m.Event.type == "data.archive.import_rolled_back"))
    assert rolled is not None and rolled.payload["files_removed"] > 0 and rolled.payload["runs_kept"] == []
    markers = list((data / "archives" / "pending").glob("*.json"))
    assert len(markers) == 1
    retry = json.loads(markers[0].read_text(encoding="utf-8"))
    assert retry["runs"] and retry["experiments"]


def test_a_refused_record_after_the_database_import_keeps_only_the_recorded_runs(good, target, monkeypatch):
    """The importer recorded the run, then the import fails: everything else is rolled back (rows and files); the
    run stays with its folder (runs are never deleted, migration 0005); importing again completes the import, with
    the run's provenance recorded once."""
    from bns_studio.migration import importer

    root, db, store, data = target
    importer.run_import(root, db, data / "migrations")

    def refused_check(*args, **kwargs):
        raise ar.ArchiveError("import_failed", "fixture: the importer refused a record")
    monkeypatch.setattr(ar, "_check_imported", refused_check)
    with pytest.raises(ar.ArchiveError) as e:
        ar.import_archive(root, db, store, good[0], data_dir=data)
    assert e.value.code == "import_failed" and e.value.details["kept"] == [f"outputs/runs/development/{DEMO_RUN}"]
    assert (root / "outputs" / "runs" / "development" / DEMO_RUN / "manifest.json").is_file()
    assert not (root / "outputs" / "experiments" / f"{DEMO_EXPERIMENT}.json").exists()
    assert not (root / "data" / "scenes" / AREA).exists() and not (root / "data" / "cache" / "pathgain").exists()
    with db.session() as s:
        assert s.scalar(select(func.count()).select_from(m.Run)) == 1
        assert s.scalar(select(func.count()).select_from(m.Experiment)) == 0
        assert s.scalar(select(func.count()).select_from(m.PathgainCacheEntry)) == 0
        assert s.scalar(select(func.count()).select_from(m.BuildingObservation)) == 0
    assert store.all() == []
    monkeypatch.undo()
    report = ar.import_archive(root, db, store, good[0], data_dir=data)
    assert report["observations_added"] == 1 and report["migration"]["state"] == "completed"
    assert _provenance(db, report["sha256"]) == [("building_observation", "observation"), ("experiment", "experiment"),
                                                 ("run", "run")]


def test_a_failure_of_the_last_step_is_completed_by_importing_again(good, target, monkeypatch):
    """Observations and provenance fail after the database import: none of them is recorded (one transaction), the
    files and runs stay imported, and importing the same archive again records them, once."""
    root, db, store, data = target

    def boom(*args, **kwargs):
        raise RuntimeError("fixture failure of the last step")
    monkeypatch.setattr(ar, "_record", boom)
    with pytest.raises(ar.ArchiveError) as e:
        ar.import_archive(root, db, store, good[0], data_dir=data)
    assert e.value.code == "import_failed" and "again" in str(e.value)
    with db.session() as s:
        assert s.scalar(select(func.count()).select_from(m.BuildingObservation)) == 0
    assert _provenance(db, ar.sha256_file(good[0])) == [] and store.all() == []
    monkeypatch.undo()
    report = ar.import_archive(root, db, store, good[0], data_dir=data)
    assert report["written"] == [] and report["observations_added"] == 1 and report["photos"] == 1
    assert _provenance(db, report["sha256"]) == [("building_observation", "observation"), ("experiment", "experiment"),
                                                 ("run", "run")]
    with db.session() as s:
        events = s.scalar(select(func.count()).select_from(m.Event))
    again = ar.import_archive(root, db, store, good[0], data_dir=data)       # the same archive: nothing changes
    assert again["written"] == [] and again["observations_added"] == 0
    with db.session() as s:
        assert s.scalar(select(func.count()).select_from(m.Event)) == events
    assert len(_provenance(db, report["sha256"])) == 3


def test_a_busy_import_lock_writes_nothing(good, target, monkeypatch):
    from contextlib import contextmanager

    from bns_studio.migration import lock

    @contextmanager
    def busy(*args, **kwargs):
        raise lock.ImportBusy("another process imports")
        yield
    monkeypatch.setattr(lock, "import_lock", busy)
    refused(target, good[0], "busy")


def _zip_bytes(entries: dict[str, bytes], method=zipfile.ZIP_STORED) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", method) as z:
        for n, v in entries.items():
            z.writestr(n, v)
        z.writestr("EXPORT.json", json.dumps({
            "format": ar.FORMAT, "schema_version": ar.SCHEMA_VERSION, "project": {"area": AREA},
            "files": [{"path": n, "bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()}
                      for n, v in entries.items()]}))
    return out.getvalue()


def _record_zip(change: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("EXPORT.json", json.dumps({"format": ar.FORMAT, "schema_version": ar.SCHEMA_VERSION,
                                              "project": {"area": AREA}, "files": [], **change}))
    return out.getvalue()


def _central(data: bytes) -> list[int]:
    """Offsets of the central directory headers."""
    out, at = [], data.find(b"PK\x01\x02")
    while at >= 0:
        out.append(at)
        at = data.find(b"PK\x01\x02", at + 4)
    return out


def malformed_archives() -> dict[str, bytes]:
    """ZIPs zipfile itself trips over and malformed records (each must be an ArchiveError: 422, never a 500)."""
    body = b'{"experiment_id": "a"}' * 50
    one = _zip_bytes({"experiments/a.json": body})
    crc = struct.pack("<I", zlib.crc32(body))
    out = {"lying_crc": one.replace(crc, struct.pack("<I", zlib.crc32(body) ^ 0xFFFF))}
    # the local header and the central directory both declare a larger size than the stored entry has
    lying = bytearray(one)
    for header, field_at in ((0, 22), (_central(one)[0], 24)):     # uncompressed size: local +22, central +24
        lying[header + field_at:header + field_at + 4] = struct.pack("<I", len(body) + 64)
        lying[header + field_at - 4:header + field_at] = struct.pack("<I", len(body) + 64)    # compressed size
    out["lying_size"] = bytes(lying)
    # two directory entries for one local file (overlapped entries)
    two = _zip_bytes({"experiments/a.json": body, "experiments/b.json": body})
    lap = bytearray(two)
    second = _central(two)[1]
    lap[second + 42:second + 46] = two[_central(two)[0] + 42:_central(two)[0] + 46]
    out["overlapped"] = bytes(lap)
    out["project_list"] = _record_zip({"project": [AREA]})
    out["files_not_records"] = _record_zip({"files": ["experiments/a.json"]})
    out["database_list"] = _zip_bytes({"database.json": b"[]"})
    out["observation_not_record"] = _zip_bytes({"database.json": b'{"building_observations": [1]}'})
    return out


@pytest.mark.parametrize("case", sorted(malformed_archives()))
def test_malformed_zips_and_records_are_refused_as_archive_errors(tmp_path, case):
    path = tmp_path / f"{case}.bnsproj"
    path.write_bytes(malformed_archives()[case])
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(path)
    assert e.value.code in ("damaged", "not_zip", "schema", "checksum", "zip_bomb"), e.value.code
    if case == "overlapped":
        assert e.value.code == "damaged" and "Overlapped" in str(e.value)


def test_the_whole_archive_ratio_catches_many_small_bombs(tmp_path):
    """Entries of at most 1 MiB are exempt from the per-entry ratio; together they are not."""
    path = tmp_path / "bombs.bnsproj"
    entries = {f"experiments/{i}.json": b"\0" * ar.SMALL_ENTRY for i in range(64)}
    path.write_bytes(_zip_bytes(entries, zipfile.ZIP_DEFLATED))
    with pytest.raises(ar.ArchiveError) as e:
        ar.validate_archive(path)
    assert e.value.code == "zip_bomb" and "whole" in str(e.value)


def test_a_gba_derived_experiment_never_enters_an_archive(tmp_path, monkeypatch):
    """An experiment on the osm+gba variant (its stations' roof heights are GBA heights) and one on a variant whose
    scene's provenance names GBA are left out and named in EXPORT.json."""
    from export_tree import gba_root

    from bns.runtime import PROJECT_ROOT
    from bns_studio.artifacts import ArtifactStore
    from bns_studio.database import Database, upgrade
    from bns_studio.services import exports as ex

    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    root, planted = gba_root(tmp_path / "g", variant="osm+external")
    exps = root / "outputs" / "experiments"
    exps.mkdir(parents=True, exist_ok=True)
    base = json.loads((PROJECT_ROOT / "outputs" / "experiments" / f"{DEMO_EXPERIMENT}.json")
                      .read_text(encoding="utf-8"))
    for exp_id, variant in (("gba-by-name", "osm+gba"), ("gba-by-provenance", "osm+external")):
        e = {**base, "experiment_id": exp_id, "area": "tahrir_bab_al_sharqi_v2", "variant": variant}
        e["stations"] = [{**base["stations"][0], "roof_height_m": planted}]
        (exps / f"{exp_id}.json").write_text(json.dumps(e), encoding="utf-8")
    db = Database(tmp_path / "g" / "studio" / "bns.sqlite")
    upgrade(db)
    store = ArtifactStore(tmp_path / "g" / "studio")
    artifact, record = ar.export_project(root, db, store, "tahrir_bab_al_sharqi_v2")
    assert record["experiments"] == []
    items = " ".join(x["item"] for x in record["excluded"])
    assert "experiment gba-by-name" in items and "experiment gba-by-provenance" in items
    ref = ex.gba_reference(root)
    with zipfile.ZipFile(store.path_of(artifact)) as z:
        assert not any(n.startswith("experiments/") for n in z.namelist())
        for n in z.namelist():
            if n.endswith((".json", ".csv", ".md", ".geojson")):
                assert ex.scan_text(z.read(n).decode("utf-8"), ref, {})["leaks"] == [], n


def test_import_into_workspace_without_area_definition(exported, tmp_path):
    import yaml

    _, path, _ = exported
    root, db, store = project_root(tmp_path / "fresh", with_project=False)
    cfg = root / "configs" / "study_area.yaml"
    data = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    data["areas"].pop(AREA)
    cfg.write_text(yaml.safe_dump(data), encoding="utf-8")
    before = cfg.read_bytes()
    with ar.staged_archive(root, path, tmp_path / "fresh" / "studio") as (archive, contents):
        assert ar.plan_import(root, db, archive, contents).conflicts == []
    assert cfg.read_bytes() == before
    out = ar.import_archive(root, db, store, path, data_dir=tmp_path / "fresh" / "studio")
    assert out["written"] and cfg.read_bytes() == before
    assert sa.area_entry(root, AREA)["snapshot"] == SNAPSHOT
    assert natural(db, store)["runs"][DEMO_RUN]
    assert ar.import_archive(root, db, store, path, data_dir=tmp_path / "fresh" / "studio")["written"] == []


def test_archive_refuses_unsafe_scene_reference(tmp_path):
    folder = tmp_path / "scene"
    folder.mkdir()
    (folder / "scene.xml").write_text(
        '<scene><shape type="ply"><string name="filename" value="../../secret.ply"/></shape></scene>'
    )
    with pytest.raises(ar.ArchiveError, match="unsafe scene mesh"):
        ar._check_scene_xml(folder)


def test_archive_schema_one_still_readable(tmp_path):
    path = make(tmp_path, {}, record={"format": ar.FORMAT, "schema_version": 1, "project": {"area": AREA}})
    assert ar.validate_archive(path).record["schema_version"] == 1
