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


def test_reconcile_at_start_checks_sizes_and_hashes_only_when_asked(store):
    """The start-up reconcile reads sizes only (no file is hashed before the server serves); verify=True hashes."""
    a = _publish(store, body=b"aaaa")
    store.path_of(a).write_bytes(b"bbbb")
    quick = store.reconcile()
    assert quick.verified == 0 and quick.checksum_failed == [] and quick.damaged == []
    report = store.reconcile(verify=True)
    assert report.checksum_failed == [a.id] and report.verified == 1
    assert store.path_of(a).exists()


def test_every_checksum_is_verified_in_the_background_after_start_up(tmp_path, monkeypatch, caplog):
    """The server starts without hashing; a background check then hashes every artifact, names the damaged ones
    (checksum_failed) in a warning and in POST /data/integrity."""
    import logging
    import time

    from fastapi.testclient import TestClient
    from studio_data import TOKEN

    from bns_studio.main import create_app
    from bns_studio.settings import Settings

    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "0")
    data = tmp_path / "studio"
    pre = ArtifactStore(data)
    good = _publish(pre, body=b"good")
    bad = _publish(pre, name="b.html", body=b"aaaa")
    pre.path_of(bad).write_bytes(b"bbbb")                        # same size: only a hash sees it
    settings = Settings(data_dir=data, static_dir=tmp_path / "dist", session_token=TOKEN)
    caplog.set_level(logging.WARNING, logger="bns_studio.data")
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        assert c.app.state.artifacts_reconcile.verified == 0          # nothing hashed before serving
        deadline = time.monotonic() + 30
        while c.app.state.artifacts_verify["state"] not in ("completed", "failed") and time.monotonic() < deadline:
            time.sleep(0.05)
        check = c.app.state.artifacts_verify
        assert check["state"] == "completed" and check["checked"] == 2 and check["ok"] == 1
        assert check["checksum_failed"] == [bad.id] and check["seconds"] >= 0
        r = c.post("/api/v1/data/integrity", headers={"X-CSRF-Token": TOKEN})
        assert r.status_code == 200 and r.json()["background"]["checksum_failed"] == [bad.id]
    assert any("checksum_failed" in rec.getMessage() and bad.id in rec.getMessage() for rec in caplog.records)
    assert good.id not in " ".join(rec.getMessage() for rec in caplog.records)


def test_a_retired_artifact_leaves_the_index_and_can_return(store, tmp_path):
    a = _publish(store, kind="export", name="run.zip", body=b"zip")
    moved = store.retire(a.id, tmp_path / "recycle")
    assert not store.path_of(a).exists() and moved.read_bytes() == b"zip" and store.lookup(a.id) is None
    store.restore(a, moved)
    assert store.lookup(a.id) == a and store.path_of(a).read_bytes() == b"zip"
