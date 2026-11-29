"""The offline basemap (A2) is never replaced (Phase 5 review): tiles.prepare writes next to the target and links it
into place, refusing a target that exists or appears meanwhile; the API starts at most one preparation, atomically.
A mock range server and a mocked fetch: no network."""

from __future__ import annotations

import threading

import httpx
import pytest
from test_tile_prepare import BBOX, SOURCE_URL, RangeServer, _source

from bns_studio.tiles import prepare as p


def test_an_existing_archive_is_never_replaced(tmp_path):
    data, _ = _source(tmp_path)
    out = tmp_path / "tiles" / "area.pmtiles"
    out.parent.mkdir()
    out.write_bytes(b"the user's archive")
    with httpx.Client(transport=httpx.MockTransport(RangeServer(data))) as client, pytest.raises(p.PrepareError):
        p.prepare(out, BBOX, SOURCE_URL, client=client)
    assert out.read_bytes() == b"the user's archive" and not out.with_name("area.pmtiles.json").exists()
    assert sorted(x.name for x in out.parent.iterdir()) == ["area.pmtiles"]


def test_an_archive_that_appears_meanwhile_is_kept_and_nothing_is_left(tmp_path, monkeypatch):
    data, _ = _source(tmp_path)
    out = tmp_path / "tiles" / "area.pmtiles"
    real = p.write_archive

    def racing(path, *args, **kwargs):
        stats = real(path, *args, **kwargs)
        out.write_bytes(b"written by another process")          # appears after the check, before the link
        return stats
    monkeypatch.setattr(p, "write_archive", racing)
    with httpx.Client(transport=httpx.MockTransport(RangeServer(data))) as client, pytest.raises(p.PrepareError) as e:
        p.prepare(out, BBOX, SOURCE_URL, client=client)
    assert "never replaced" in str(e.value)
    assert out.read_bytes() == b"written by another process"
    assert sorted(x.name for x in out.parent.iterdir()) == ["area.pmtiles"]     # no temporary file, no record


def test_replace_is_only_the_command_lines_explicit_choice(tmp_path):
    data, _ = _source(tmp_path)
    out = tmp_path / "tiles" / "area.pmtiles"
    out.parent.mkdir()
    out.write_bytes(b"old")
    with httpx.Client(transport=httpx.MockTransport(RangeServer(data))) as client:
        record = p.prepare(out, BBOX, SOURCE_URL, client=client, replace=True)
    assert out.stat().st_size == record["bytes"] and out.read_bytes() != b"old"


def test_at_most_one_basemap_preparation_starts(tmp_path, monkeypatch):
    """Eight simultaneous confirmed requests: exactly one starts (202); the others are refused (409)."""
    from archive_tree import AREA, project_root
    from fastapi.testclient import TestClient
    from studio_data import TOKEN

    from bns_studio.main import create_app
    from bns_studio.services import storage as st
    from bns_studio.settings import Settings

    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "0")
    root, db, _ = project_root(tmp_path / "a", with_project=False)
    db.dispose()
    release = threading.Event()

    def fake(out, bbox, basis):
        release.wait(30)
        out.write_bytes(b"PMTiles fixture")
        return {"archive": out.name, "bytes": 15, "sha256": "0" * 64}
    monkeypatch.setattr(st, "fetch_basemap", fake)
    settings = Settings(root=root, data_dir=tmp_path / "a" / "studio", static_dir=tmp_path / "dist",
                        tiles_dir=tmp_path / "a" / "tiles", session_token=TOKEN)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        barrier, codes = threading.Barrier(8), []

        def post():
            barrier.wait()
            codes.append(c.post("/api/v1/data/basemap", headers={"X-CSRF-Token": TOKEN},
                                json={"area": AREA, "confirm": True}).status_code)
        threads = [threading.Thread(target=post) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        release.set()
        assert sorted(codes) == [202] + [409] * 7
