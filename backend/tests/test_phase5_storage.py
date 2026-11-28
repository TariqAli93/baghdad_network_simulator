"""Storage use and safe cleanup (A16): only regenerable data is offered; a cleanup moves it to a recycle batch after an
explicit confirmation of its count and size, is audited, can be restored; only emptying a batch deletes. Runs,
experiments, raw data, backups, scenes and referenced artifacts are never touched. Temporary roots only."""

from __future__ import annotations

import hashlib
import os
import time

import pytest
from archive_tree import AREA, project_root
from sqlalchemy import select

from bns_studio.database import models as m
from bns_studio.services import areas as sa
from bns_studio.services import storage as st

FAKE_KEY = "ab" + "c" * 62


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    root, db, store = project_root(tmp_path / "a")
    cache = root / "data" / "cache" / "pathgain" / "ab"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / f"{FAKE_KEY}.json").write_text("{}", encoding="utf-8")
    (cache / f"{FAKE_KEY}.npz").write_bytes(b"N" * 1000)
    work = root / "data" / "cache" / "work"
    dead = work / "run-999999-deadbeef"
    (dead / "batch-001.staging").mkdir(parents=True)
    (dead / "batch-001.json").write_text("{}", encoding="utf-8")
    old = time.time() - 7200
    for p in (dead / "batch-001.json", dead / "batch-001.staging", dead):
        os.utime(p, (old, old))
    (work / f"run-{os.getpid()}-cafebabe").mkdir()                  # a live process: never offered
    staged = store.stage("export", "run.zip")
    staged.write_bytes(b"zip" * 100)
    export = store.publish(staged)
    staged = store.stage("photo", "roof.jpg")
    staged.write_bytes(b"\xff\xd8\xff" + b"P" * 50)
    photo = store.publish(staged)
    staged = store.stage("photo", "spare.jpg")
    staged.write_bytes(b"\xff\xd8\xff" + b"Q" * 50)
    spare = store.publish(staged)                                   # an unreferenced photograph
    obs = sa.create_observation(db, root, AREA, "way/919688856", {"method_class": "measured", "height_m": 56.0})
    with db.session() as s:
        s.add(m.Artifact(id=photo.id, kind="photo", path=photo.relative_path, filename=photo.filename,
                         media_type="image/jpeg", bytes=photo.bytes, sha256=photo.sha256))
        s.flush()
        s.get(m.BuildingObservation, obs["id"]).photo_artifact_id = photo.id
    return root, db, store, tmp_path / "a" / "studio", {"export": export, "photo": photo, "spare": spare,
                                                        "dead": dead}


def protected(root):
    out = {}
    for rel in ("outputs/runs", "outputs/experiments", "data/raw", "data/scenes"):
        for p in sorted((root / rel).rglob("*")):
            if p.is_file():
                out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def test_usage_measures_every_category_and_offers_only_regenerable_data(setup):
    root, db, store, data, x = setup
    u = st.usage(root, data, db, store)
    cats = {c["id"]: c for c in u["categories"]}
    assert cats["pathgain_unreferenced"]["entries"] == 1 and cats["pathgain_referenced"]["entries"] > 0
    assert cats["artifacts_photos"]["files"] == 2 and cats["artifacts_exports"]["files"] == 1
    assert cats["runs"]["bytes"] > 0 and cats["scenes"]["bytes"] > 0 and cats["database"]["bytes"] > 0
    assert not cats["runs"]["cleanable"] and not cats["scenes"]["cleanable"] and not cats["backups"]["cleanable"]
    assert u["cleanup"]["pathgain_unreferenced"]["count"] == 1
    assert [c["id"] for c in st.candidates(root, db, store, "work_folders")] == ["run-999999-deadbeef"]
    assert [c["id"] for c in st.candidates(root, db, store, "exports")] == [x["export"].id]     # no photograph


def test_cleanup_needs_the_confirmed_count_and_size_moves_to_recycle_and_is_audited(setup):
    root, db, store, data, x = setup
    before = protected(root)
    offer = st.usage(root, data, db, store)["cleanup"]["pathgain_unreferenced"]
    with pytest.raises(st.StorageError) as e:
        st.cleanup(root, data, db, store, "pathgain_unreferenced", {"count": 1, "bytes": 1})
    assert e.value.code == "confirmation_mismatch"
    assert (root / "data" / "cache" / "pathgain" / "ab" / f"{FAKE_KEY}.npz").exists()
    done = st.cleanup(root, data, db, store, "pathgain_unreferenced", offer)
    assert done["count"] == 1 and not (root / "data" / "cache" / "pathgain" / "ab" / f"{FAKE_KEY}.npz").exists()
    moved = data / "recycle" / done["batch"] / "files" / "data" / "cache" / "pathgain" / "ab" / f"{FAKE_KEY}.npz"
    assert moved.read_bytes() == b"N" * 1000
    for cat in ("work_folders", "exports"):
        st.cleanup(root, data, db, store, cat, st.summary(st.candidates(root, db, store, cat)))
    assert not x["dead"].exists() and store.lookup(x["export"].id) is None
    assert store.lookup(x["photo"].id) is not None and store.lookup(x["spare"].id) is not None
    assert (root / "data" / "cache" / "work" / f"run-{os.getpid()}-cafebabe").exists()
    assert protected(root) == before                                  # runs, experiments, raw, scenes untouched
    with db.session() as s:
        audits = list(s.scalars(select(m.AuditLog).where(m.AuditLog.action == "cleanup")))
    assert sorted(a.diff["category"] for a in audits) == ["exports", "pathgain_unreferenced", "work_folders"]


def test_a_batch_restores_exactly_and_only_emptying_deletes(setup):
    root, db, store, data, x = setup
    offer = st.summary(st.candidates(root, db, store, "exports"))
    batch = st.cleanup(root, data, db, store, "exports", offer)["batch"]
    st.restore(root, data, db, store, batch)
    assert store.lookup(x["export"].id) == x["export"] and store.path_of(x["export"]).read_bytes() == b"zip" * 100
    with pytest.raises(st.StorageError):
        st.restore(root, data, db, store, batch)                      # restored once
    batch = st.cleanup(root, data, db, store, "exports", offer)["batch"]
    rec = {b["batch"]: b for b in st.recycle_batches(data)}[batch]
    with pytest.raises(st.StorageError) as e:
        st.empty(data, db, batch, {"count": 1, "bytes": 0})
    assert e.value.code == "confirmation_mismatch"
    st.empty(data, db, batch, {"count": rec["count"], "bytes": rec["bytes"]})
    assert not (data / "recycle" / batch / "artifacts").exists()
    assert {b["batch"]: b for b in st.recycle_batches(data)}[batch]["state"] == "emptied"


def test_the_guard_refuses_everything_outside_the_cleanable_roots(setup):
    root, _db, store, data, _x = setup
    for p in (root / "outputs" / "runs" / "x", root / "data" / "raw" / "osm" / "x.json", root / "data" / "scenes",
              root / "data" / "cache" / "pathgain", data / "backups" / "x.sqlite", store.staging / "x"):
        with pytest.raises(st.StorageError):
            st.guard(root, store, p)
    st.guard(root, store, root / "data" / "cache" / "work" / "run-1-abcdef12")
    with pytest.raises(st.StorageError):
        st.candidates(root, None, store, "runs")
