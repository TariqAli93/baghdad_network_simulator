"""Project archives (.bnsproj): export, the round trip into a fresh root, and malicious archives refused before
anything is written. Temporary roots only."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from archive_tree import AREA, DEMO_EXPERIMENT, DEMO_RUN, SNAPSHOT, VARIANT, project_root
from sqlalchemy import select

from bns_studio.database import models as m
from bns_studio.services import archive as ar
from bns_studio.services import areas as sa

PHOTO = b"\xff\xd8\xff\xe0" + b"FIXTURE-JPEG" * 10          # an invented image body (a JPEG signature)


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    root, db, store = project_root(tmp_path / "a")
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
