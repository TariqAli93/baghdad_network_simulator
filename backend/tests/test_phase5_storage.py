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


# ---------------------------------------------------------------- Phase 5 review: references, busy, journal
KEY_VALIDATION = "1a" + "0" * 62
KEY_EDGE = "2b" + "1" * 62
KEY_NESTED = "3c" + "2" * 62
SPARE_KEY = "fe" + "d" * 62


def plant(root, key: str, body: bytes = b"N" * 100) -> None:
    folder = root / "data" / "cache" / "pathgain" / key[:2]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{key}.json").write_text("{}", encoding="utf-8")
    (folder / f"{key}.npz").write_bytes(body)


def test_every_manifest_under_runs_and_validation_references_its_keys_at_any_depth(setup):
    """Validation manifests (jobs as a dict of dicts), antenna-placement edge_jobs (lists in a dict), deeper folders:
    every 64-hex value of a manifest is a reference."""
    import json

    root, db, store, data, _x = setup
    for key in (KEY_VALIDATION, KEY_EDGE, KEY_NESTED):
        plant(root, key)
    v = root / "outputs" / "validation" / "tr38901-fixture"
    v.mkdir(parents=True)
    (v / "manifest.json").write_text(json.dumps({"jobs": {"UMa": {"bands": {"nr_3500": KEY_VALIDATION}}}}),
                                     encoding="utf-8")
    a = root / "outputs" / "runs" / "development" / "antenna_placement-fixture"
    a.mkdir(parents=True)
    (a / "manifest.json").write_text(json.dumps({"edge_jobs": {"nr_3500": [KEY_EDGE]}}), encoding="utf-8")
    deep = root / "outputs" / "validation" / "matlab" / "case-1"
    deep.mkdir(parents=True)
    (deep / "manifest.json").write_text(json.dumps([{"x": [[KEY_NESTED]]}]), encoding="utf-8")
    used = st.referenced_keys(root)
    assert {KEY_VALIDATION, KEY_EDGE, KEY_NESTED} <= used
    ids = [c["id"] for c in st.candidates(root, db, store, "pathgain_unreferenced")]
    assert ids == [FAKE_KEY]


@pytest.mark.parametrize("state", ["queued", "running", "cancelling"])
def test_cache_cleanup_is_refused_while_a_job_is_queued_or_running(setup, state):
    root, db, store, data, _x = setup
    with db.session() as s:
        s.add(m.Job(kind="workspace_run", state=state, request={}, input_hash="0" * 64))
    offer = st.summary(st.candidates(root, db, store, "pathgain_unreferenced"))
    with pytest.raises(st.StorageError) as e:
        st.cleanup(root, data, db, store, "pathgain_unreferenced", offer)
    assert e.value.code == "busy"
    assert (root / "data" / "cache" / "pathgain" / "ab" / f"{FAKE_KEY}.npz").exists()
    assert st.recycle_batches(data) == []


def test_cache_cleanup_is_refused_while_a_workspace_run_is_active(setup, monkeypatch):
    from bns.app import workspace_runs as wr

    root, db, store, data, _x = setup
    monkeypatch.setattr(wr, "active", lambda r: type("RunState", (), {"folder": root / "x"})())
    offer = st.summary(st.candidates(root, db, store, "pathgain_unreferenced"))
    with pytest.raises(st.StorageError) as e:
        st.cleanup(root, data, db, store, "pathgain_unreferenced", offer)
    assert e.value.code == "busy" and st.recycle_batches(data) == []


@pytest.mark.skipif(os.name != "nt", reason="a file held open blocks a move only on Windows")
def test_a_file_held_open_rolls_the_cleanup_back(setup):
    """The second entry's array is open (WinError 32): the first entry, already moved, is moved back; no batch is
    left; the error names the file."""
    root, db, store, data, _x = setup
    plant(root, SPARE_KEY)
    offer = st.summary(st.candidates(root, db, store, "pathgain_unreferenced"))
    assert offer["count"] == 2
    held = root / "data" / "cache" / "pathgain" / SPARE_KEY[:2] / f"{SPARE_KEY}.npz"
    with open(held, "rb"):
        with pytest.raises(st.StorageError) as e:
            st.cleanup(root, data, db, store, "pathgain_unreferenced", offer)
    assert e.value.code == "in_use" and SPARE_KEY in e.value.details["path"]
    for key in (FAKE_KEY, SPARE_KEY):
        assert (root / "data" / "cache" / "pathgain" / key[:2] / f"{key}.npz").is_file()
        assert (root / "data" / "cache" / "pathgain" / key[:2] / f"{key}.json").is_file()
    assert st.recycle_batches(data) == []


def test_the_journal_comes_first_and_a_failed_rollback_leaves_a_restorable_batch(setup, monkeypatch):
    """RECYCLE.json is written before anything moves and after every item; when moving back fails too, the batch
    stays visible ("incomplete") and restore puts every moved file back."""
    import json

    root, db, store, data, _x = setup
    plant(root, SPARE_KEY)
    offer = st.summary(st.candidates(root, db, store, "pathgain_unreferenced"))
    real, calls, seen = st._move, {"n": 0}, []

    def flaky(src, dst):
        calls["n"] += 1
        journal = list((data / "recycle").glob("*/RECYCLE.json"))
        seen.append(json.loads(journal[0].read_text(encoding="utf-8"))["state"] if journal else None)
        if calls["n"] >= 3:                         # the second entry's first file, then every move back
            raise PermissionError(32, "The process cannot access the file (fixture)", str(src))
        return real(src, dst)
    monkeypatch.setattr(st, "_move", flaky)
    with pytest.raises(st.StorageError) as e:
        st.cleanup(root, data, db, store, "pathgain_unreferenced", offer)
    assert e.value.code == "incomplete" and seen[0] == "moving"          # the journal existed before the first move
    monkeypatch.setattr(st, "_move", real)
    batch = e.value.details["batch"]
    listed = {b["batch"]: b for b in st.recycle_batches(data)}
    assert listed[batch]["state"] == "incomplete"
    rec = json.loads((data / "recycle" / batch / "RECYCLE.json").read_text(encoding="utf-8"))
    assert [i["moved"] for i in rec["items"]] == [[f"data/cache/pathgain/ab/{FAKE_KEY}.json",
                                                   f"data/cache/pathgain/ab/{FAKE_KEY}.npz"], []]
    st.restore(root, data, db, store, batch)
    for key in (FAKE_KEY, SPARE_KEY):
        assert (root / "data" / "cache" / "pathgain" / key[:2] / f"{key}.npz").is_file()


# ---------------------------------------------------------------- one scan per usage (Phase 6)
def test_usage_reads_the_manifests_and_lists_the_cache_once(setup, monkeypatch):
    """GET /api/v1/data/storage took 0.7 s on the development PC: the manifests were scanned and the cache listed
    twice (once for the categories, once for the cleanup offer) and the cleanable roots resolved for every candidate
    file (docs/web-studio/phase6-backend.md). Once each now; the categories and offers are the same numbers."""
    root, db, store, data, _x = setup
    expected = {c: st.summary(st.candidates(root, db, store, c)) for c in st.CATEGORIES}
    calls = {"referenced_keys": 0, "_scan_cache": 0}
    for name in calls:
        real = getattr(st, name)

        def counted(*a, _real=real, _name=name, **k):
            calls[_name] += 1
            return _real(*a, **k)
        monkeypatch.setattr(st, name, counted)
    u = st.usage(root, data, db, store)
    assert calls == {"referenced_keys": 1, "_scan_cache": 1}
    assert u["cleanup"] == expected
    cats = {c["id"]: c for c in u["categories"]}
    assert cats["pathgain_unreferenced"]["entries"] == expected["pathgain_unreferenced"]["count"] == 1
    assert cats["pathgain_unreferenced"]["bytes"] == expected["pathgain_unreferenced"]["bytes"]


def test_every_offered_file_is_still_guarded(setup, monkeypatch):
    root, db, store, data, _x = setup
    guarded = []
    real = st.guard

    def counted(root_, store_, path, *a, **k):
        guarded.append(path)
        return real(root_, store_, path, *a, **k)
    monkeypatch.setattr(st, "guard", counted)
    items = st.candidates(root, db, store, "pathgain_unreferenced")
    assert sorted(map(str, guarded)) == sorted(str(p) for i in items for p in i["path"])


def test_the_cache_listing_finds_what_a_glob_finds(setup):
    """One listing per shard (os.scandir) gives the entries and sizes the per-file glob and stat gave: files under
    the wrong shard, other names and folders are not entries."""
    root, *_ = setup
    cache = root / "data" / "cache" / "pathgain"
    (cache / "ab" / "notes.txt").write_text("x", encoding="utf-8")
    (cache / "cd").mkdir(exist_ok=True)
    (cache / "cd" / f"{FAKE_KEY}.npz").write_bytes(b"wrong shard")
    (cache / "ab" / ("ab" + "d" * 62)).mkdir()
    expected: dict = {}
    for p in sorted(cache.glob("*/*")):
        if p.is_file() and st.CACHE_NAME.fullmatch(p.stem) and p.parent.name == p.stem[:2]:
            expected.setdefault(p.stem, []).append(p)
    entries, sizes = st._scan_cache(root)
    assert {k: sorted(v) for k, v in entries.items()} == expected
    assert sizes == {k: sum(p.stat().st_size for p in v) for k, v in expected.items()}
    assert st.cache_entries(root) == entries
