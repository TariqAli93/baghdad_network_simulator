"""Artifact publication: staging, checksum verification, atomic move, the index, reconcile, download by id."""

from __future__ import annotations

import hashlib
import json
import os
import time

import pytest
from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns_studio import artifacts as art
from bns_studio.artifacts import ArtifactError, ArtifactStore, safe_filename
from bns_studio.main import create_app
from bns_studio.settings import Settings


@pytest.fixture
def store(tmp_path):
    return ArtifactStore(tmp_path / "studio")


def _publish(store, kind="report", name="summary.html", body=b"<html>ok</html>", **kw):
    staged = store.stage(kind, name)
    staged.write_bytes(body)
    return staged, store.publish(staged, **kw)


def test_file_names_are_made_safe():
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("C:\\Windows\\win.ini") == "win.ini"
    assert safe_filename("\\\\192.0.2.1\\share\\x.csv") == "x.csv"
    assert safe_filename("CON.txt") == "_CON.txt" and safe_filename("lpt1") == "_lpt1"
    assert safe_filename(".hidden") == "hidden"
    assert safe_filename("") == "artifact" and safe_filename("...") == "artifact"
    assert safe_filename("a b?c*<d>.csv") == "a_b_c_d_.csv"
    assert safe_filename("تقرير التغطية.html") == "تقرير_التغطية.html"
    long = safe_filename("x" * 300 + ".html")
    assert len(long) == art.MAX_NAME and long.endswith(".html")


def test_staging_paths_stay_in_the_staging_folder(store):
    staged = store.stage("report", "../../outside.html")
    assert staged.parent == store.staging and staged.name.endswith("-report-outside.html")
    assert art.STAGED.fullmatch(staged.name)
    for kind in ("Report", "../x", "a-b", "", "x" * 40, "r/x"):
        with pytest.raises(ArtifactError):
            store.stage(kind, "x.html")


def test_publish_moves_the_file_into_place_and_records_it(store):
    body = b"<html>coverage</html>"
    staged, a = _publish(store, body=body, meta={"run_id": "run-1"})
    sha = hashlib.sha256(body).hexdigest()
    assert a.id.startswith("report-") and a.id != f"report-{sha}"            # content, name and meta
    assert a.sha256 == sha and a.bytes == len(body) and a.media_type == "text/html"
    target = store.root / "report" / sha[:2] / f"{sha}-summary.html"
    assert target.read_bytes() == body and not staged.exists()
    assert store.lookup(a.id) == a and store.all() == [a]
    index = json.loads((store.root / "index.json").read_text(encoding="utf-8"))
    assert index["artifacts"][a.id]["meta"] == {"run_id": "run-1"}
    assert not list(store.root.glob(".index.json.*.partial"))


def test_a_checksum_mismatch_is_refused_and_nothing_is_published(store):
    staged = store.stage("export", "cells.csv")
    staged.write_bytes(b"a,b\n1,2\n")
    with pytest.raises(ArtifactError) as e:
        store.publish(staged, expected_sha256="0" * 64)
    assert e.value.code == "checksum_mismatch"
    assert staged.exists() and not (store.root / "export").exists() and store.all() == []
    with pytest.raises(ArtifactError):
        store.publish(staged, expected_sha256="not-a-checksum")
    a = store.publish(staged, expected_sha256=hashlib.sha256(b"a,b\n1,2\n").hexdigest().upper())
    assert a.kind == "export" and a.media_type == "text/csv"


def test_only_staged_files_can_be_published(store, tmp_path):
    outside = tmp_path / "x.html"
    outside.write_bytes(b"x")
    with pytest.raises(ArtifactError):
        store.publish(outside)
    store.staging.mkdir(parents=True, exist_ok=True)
    odd = store.staging / "no-pattern.html"
    odd.write_bytes(b"x")
    with pytest.raises(ArtifactError):
        store.publish(odd)
    with pytest.raises(ArtifactError):
        store.publish(store.stage("report", "never-written.html"))


def test_publication_is_atomic_when_the_move_fails(store, monkeypatch):
    staged = store.stage("report", "r.html")
    staged.write_bytes(b"content")

    def fail(*_a, **_k):
        raise OSError("disk removed")
    monkeypatch.setattr(art.os, "replace", fail)
    with pytest.raises(OSError):
        store.publish(staged)
    monkeypatch.undo()
    assert staged.read_bytes() == b"content" and store.all() == []
    assert not (store.root / "report").exists() or not any((store.root / "report").rglob("*-r.html"))


def test_a_lost_record_is_restored_by_reconcile(store, monkeypatch):
    _, first = _publish(store, name="a.html", body=b"first")
    staged = store.stage("report", "b.html")
    staged.write_bytes(b"second")
    original = art.os.replace

    def fail_index(src, dst):
        if str(dst).endswith("index.json"):
            raise OSError("crash while writing the index")
        return original(src, dst)
    monkeypatch.setattr(art.os, "replace", fail_index)
    with pytest.raises(OSError):
        store.publish(staged)
    monkeypatch.undo()
    assert [a.id for a in store.all()] == [first.id]                  # the old index is intact
    report = store.reconcile()
    sha = hashlib.sha256(b"second").hexdigest()
    [restored] = report.reindexed
    assert store.lookup(restored).filename == "b.html" and store.lookup(restored).sha256 == sha
    assert store.reconcile().reindexed == []                           # recorded now: not restored twice


def test_identical_content_with_the_same_name_and_meta_is_one_artifact(store):
    _, a = _publish(store, name="one.html", body=b"same", meta={"run_id": "run-1"})
    staged, b = _publish(store, name="one.html", body=b"same", meta={"run_id": "run-1"})
    assert a == b and not staged.exists() and len(store.all()) == 1
    assert len(list((store.root / "report").rglob("*"))) == 2              # the prefix folder and one file


def test_identical_content_of_another_run_or_name_is_its_own_artifact(store):
    """Phase 4 review m4: a second run's byte-identical CSV must keep its own name and run id (the first record's
    were returned before)."""
    _, a = _publish(store, name="cells_run1.csv", body=b"x,y;1,2;", meta={"run_id": "run-1"})
    _, b = _publish(store, name="cells_run1.csv", body=b"x,y;1,2;", meta={"run_id": "run-2"})
    _, c = _publish(store, name="cells_run2.csv", body=b"x,y;1,2;", meta={"run_id": "run-2"})
    assert len({a.id, b.id, c.id}) == 3 and a.sha256 == b.sha256 == c.sha256
    assert (b.meta, c.filename) == ({"run_id": "run-2"}, "cells_run2.csv")
    assert {x.id for x in store.all()} == {a.id, b.id, c.id}
    assert store.path_of(a) == store.path_of(b) and store.path_of(c).read_bytes() == b"x,y;1,2;"


def test_reconcile_moves_old_staged_files_and_reports_missing_ones(store):
    _, kept = _publish(store, name="kept.html", body=b"kept")
    _, gone = _publish(store, name="gone.html", body=b"gone")
    _, short = _publish(store, name="short.html", body=b"short body")
    store.path_of(gone).unlink()
    store.path_of(short).write_bytes(b"x")
    old = store.stage("report", "old.html")
    old.write_bytes(b"left over")
    hour_ago = time.time() - 3700
    os.utime(old, (hour_ago, hour_ago))
    fresh = store.stage("report", "fresh.html")
    fresh.write_bytes(b"being written")
    stray = store.root / "report" / "ab" / "stray.txt"
    stray.parent.mkdir(parents=True, exist_ok=True)
    stray.write_bytes(b"?")

    report = store.reconcile()
    assert report.orphaned == [old.name] and report.in_progress == [fresh.name]
    assert (store.orphans / old.name).read_bytes() == b"left over" and not old.exists()     # moved, not deleted
    assert fresh.exists()
    assert report.missing == [gone.id] and report.damaged == [short.id]
    assert store.lookup(gone.id) is not None                                  # records are kept
    assert report.unrecognised == ["report/ab/stray.txt"] and stray.exists()
    assert store.path_of(kept).exists()
    # a second leftover with the same name does not overwrite the first orphan
    again = store.staging / old.name
    again.write_bytes(b"second")
    os.utime(again, (hour_ago, hour_ago))
    assert store.reconcile().orphaned == [old.name]
    assert (store.orphans / f"{old.name}.1").read_bytes() == b"second"


def test_reconcile_without_artifacts_creates_nothing(store):
    assert store.reconcile().orphaned == [] and not store.root.exists()


def test_ids_are_validated_before_the_index_is_read(store, monkeypatch):
    _, a = _publish(store)
    reads = []
    monkeypatch.setattr(store.index, "lookup", lambda i: reads.append(i))
    for bad in ("../index.json", "report-xyz", "report-" + "A" * 64, "Report-" + a.sha256, a.sha256,
                f"report-{a.sha256}/../x", "\\\\192.0.2.1\\share", ""):
        assert store.lookup(bad) is None
    assert reads == []


# ---------------------------------------------------------------- the API
@pytest.fixture
def settings_a(tmp_path):
    return Settings(data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", tiles_dir=tmp_path / "tiles",
                    session_token=TOKEN)


def test_the_server_reconciles_at_start_and_lists_artifacts(settings_a):
    s = ArtifactStore(settings_a.data_dir)
    _, a = _publish(s, name="Coverage تقرير.html", body=b"<html>" + b"x" * 5000 + b"</html>")
    old = s.stage("report", "old.html")
    old.write_bytes(b"leftover")
    os.utime(old, (time.time() - 7200,) * 2)
    with TestClient(create_app(settings_a), base_url="http://127.0.0.1:8600") as c:
        assert not old.exists() and (s.orphans / old.name).exists()
        out = c.get("/api/v1/artifacts").json()
        assert out["reconcile"]["orphaned"] == [old.name]
        [item] = out["artifacts"]
        assert item["id"] == a.id and item["available"] and item["url"] == f"/api/v1/artifacts/{a.id}"
        assert item["filename"] == "Coverage_تقرير.html"


def test_downloads_by_id_with_ranges(settings_a):
    s = ArtifactStore(settings_a.data_dir)
    body = bytes(range(256)) * 40
    _, a = _publish(s, kind="export", name="grid.bin", body=body)
    with TestClient(create_app(settings_a), base_url="http://127.0.0.1:8600") as c:
        url = f"/api/v1/artifacts/{a.id}"
        r = c.get(url)
        assert r.status_code == 200 and r.content == body
        assert r.headers["content-type"] == "application/octet-stream"
        assert r.headers["content-disposition"] == "attachment; filename=\"grid.bin\"; filename*=UTF-8''grid.bin"
        r = c.get(url, headers={"Range": "bytes=100-199"})
        assert r.status_code == 206 and r.content == body[100:200]
        assert r.headers["content-range"] == f"bytes 100-199/{len(body)}"
        r = c.get(url, headers={"Range": f"bytes={len(body)}-"})
        assert r.status_code == 416 and r.headers["content-range"] == f"bytes */{len(body)}"
        r = c.head(url)
        assert r.status_code == 200 and r.content == b"" and r.headers["content-length"] == str(len(body))
        for bad in ("export-xyz", "..%5C..%5Cindex.json", "%5C%5C192.0.2.1%5Cshare", "export-" + "0" * 64):
            r = c.get(f"/api/v1/artifacts/{bad}")
            assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", bad
        s.path_of(a).unlink()
        assert c.get(url).status_code == 410
        assert c.get("/api/v1/artifacts").json()["artifacts"][0]["available"] is False


def test_the_artifact_api_accepts_no_paths_or_uploads(settings_a):
    with TestClient(create_app(settings_a), base_url="http://127.0.0.1:8600") as c:
        spec = c.get("/api/v1/openapi.json").json()["paths"]
    mine = {path: set(ops) for path, ops in spec.items() if path.startswith("/api/v1/artifacts")}
    assert mine == {"/api/v1/artifacts": {"get"}, "/api/v1/artifacts/{artifact_id}": {"get"}}
    assert not [p for p in spec if p.startswith("/tiles")]                       # served outside the API schema
