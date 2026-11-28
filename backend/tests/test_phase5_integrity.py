"""Artifact integrity (Phase 5): every artifact's SHA-256 verified on demand and at start (a reconcile extension);
damaged and missing files are reported, never deleted; a retired (recycled) artifact leaves the index and returns."""

from __future__ import annotations

import pytest

from bns_studio.artifacts import ArtifactStore


@pytest.fixture
def store(tmp_path):
    return ArtifactStore(tmp_path / "studio")


def _publish(store, kind="report", name="a.html", body=b"<html>ok</html>"):
    staged = store.stage(kind, name)
    staged.write_bytes(body)
    return store.publish(staged)


def test_verify_reports_damaged_and_missing_files_without_deleting_them(store):
    good = _publish(store, body=b"good")
    bad = _publish(store, name="b.html", body=b"original")
    gone = _publish(store, name="c.html", body=b"gone")
    path = store.path_of(bad)
    path.write_bytes(b"ORIGINAL")                                # same size, other content: only a hash sees it
    store.path_of(gone).unlink()
    report = store.verify()
    assert report.checked == 3 and report.ok == [good.id]
    assert [d["id"] for d in report.damaged] == [bad.id] and report.damaged[0]["actual_sha256"] != bad.sha256
    assert report.missing == [gone.id]
    assert path.read_bytes() == b"ORIGINAL" and store.lookup(bad.id) is not None        # nothing deleted or forgotten
    only = store.verify([good.id, "report-" + "0" * 64])
    assert only.checked == 1 and only.unknown == ["report-" + "0" * 64]


def test_reconcile_at_start_verifies_every_checksum(store):
    a = _publish(store, body=b"aaaa")
    store.path_of(a).write_bytes(b"bbbb")
    report = store.reconcile()
    assert report.checksum_failed == [a.id] and report.verified == 1
    assert store.path_of(a).exists()


def test_a_retired_artifact_leaves_the_index_and_can_return(store, tmp_path):
    a = _publish(store, kind="export", name="run.zip", body=b"zip")
    moved = store.retire(a.id, tmp_path / "recycle")
    assert not store.path_of(a).exists() and moved.read_bytes() == b"zip" and store.lookup(a.id) is None
    store.restore(a, moved)
    assert store.lookup(a.id) == a and store.path_of(a).read_bytes() == b"zip"
