"""Offline tiles: archives served by exact name with HTTP ranges, and the listing with header, checksum, attribution."""

from __future__ import annotations

import builtins
import hashlib
import json
import os
import pathlib
import time
from email.utils import formatdate

import pytest
from fastapi.testclient import TestClient
from pmtiles.reader import Reader
from pmtiles.tile import deserialize_header
from studio_data import TOKEN
from tile_data import reference_archive

from bns_studio import ranges
from bns_studio.main import create_app
from bns_studio.settings import Settings

URL = "/tiles/baghdad.pmtiles"


@pytest.fixture
def tiles_settings(tmp_path):
    return Settings(data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", tiles_dir=tmp_path / "tiles",
                    session_token=TOKEN)


@pytest.fixture
def tclient(tiles_settings):
    with TestClient(create_app(tiles_settings), base_url="http://127.0.0.1:8600") as c:
        yield c


@pytest.fixture
def archive(tiles_settings):
    path = tiles_settings.tiles_dir / "baghdad.pmtiles"
    tiles = reference_archive(path, max_zoom=3)
    return path, path.read_bytes(), tiles


def test_a_range_answers_206_with_exactly_those_bytes(tclient, archive):
    _, data, _ = archive
    r = tclient.get(URL, headers={"Range": "bytes=10-99", "Accept-Encoding": "gzip"})
    assert r.status_code == 206 and r.content == data[10:100]
    assert r.headers["content-range"] == f"bytes 10-99/{len(data)}"
    assert r.headers["content-length"] == "90" and r.headers["accept-ranges"] == "bytes"
    assert r.headers["content-type"] == "application/vnd.pmtiles"
    assert "content-encoding" not in r.headers                    # a partial response is never re-encoded
    st = os.stat(archive[0])
    assert r.headers["etag"] == f'"{st.st_size:x}-{st.st_mtime_ns:x}"'
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["cross-origin-resource-policy"] == "same-origin"      # the guard's headers still apply


def test_open_ended_suffix_and_clamped_ranges(tclient, archive):
    _, data, _ = archive
    n = len(data)
    r = tclient.get(URL, headers={"Range": "bytes=100-"})
    assert r.status_code == 206 and r.content == data[100:] and r.headers["content-range"] == f"bytes 100-{n - 1}/{n}"
    r = tclient.get(URL, headers={"Range": "bytes=-50"})
    assert r.status_code == 206 and r.content == data[-50:]
    assert r.headers["content-range"] == f"bytes {n - 50}-{n - 1}/{n}"
    r = tclient.get(URL, headers={"Range": f"bytes=-{n + 500}"})
    assert r.status_code == 206 and r.content == data
    # the first request of a PMTiles reader (16 KiB) on a smaller archive: clamped to the end
    r = tclient.get(URL, headers={"Range": "bytes=0-16383"})
    assert r.status_code == 206 and r.content == data[:16384] and r.headers["content-length"] == str(min(n, 16384))


def test_unsatisfiable_ranges_answer_416_with_the_size(tclient, archive):
    _, data, _ = archive
    n = len(data)
    for spec in (f"bytes={n}-", f"bytes={n + 10}-{n + 20}", "bytes=-0", f"bytes={n}-{n},{n + 5}-"):
        r = tclient.get(URL, headers={"Range": spec})
        assert r.status_code == 416, spec
        assert r.headers["content-range"] == f"bytes */{n}"
        assert r.json()["error"]["code"] == "range_not_satisfiable"


def test_several_ranges_and_invalid_headers_get_the_whole_file(tclient, archive):
    _, data, _ = archive
    for spec in ("bytes=0-9,20-29", "bytes=abc", "items=0-5", "bytes=50-10", "bytes=", "bytes=--5"):
        r = tclient.get(URL, headers={"Range": spec})
        assert r.status_code == 200 and r.content == data, spec
        assert "content-range" not in r.headers


def test_head_answers_the_headers_only(tclient, archive):
    _, data, _ = archive
    r = tclient.head(URL)
    assert r.status_code == 200 and r.content == b"" and r.headers["content-length"] == str(len(data))
    assert r.headers["accept-ranges"] == "bytes"
    r = tclient.head(URL, headers={"Range": "bytes=0-126"})
    assert r.status_code == 206 and r.content == b"" and r.headers["content-length"] == "127"
    assert r.headers["content-range"] == f"bytes 0-126/{len(data)}"


def test_if_range_keeps_the_range_only_for_the_current_version(tclient, archive):
    path, data, _ = archive
    etag = tclient.head(URL).headers["etag"]
    r = tclient.get(URL, headers={"Range": "bytes=0-9", "If-Range": etag})
    assert r.status_code == 206 and r.content == data[:10]
    for stale in ('"0-0"', "W/" + etag, formatdate(0, usegmt=True), "not a date"):
        r = tclient.get(URL, headers={"Range": "bytes=0-9", "If-Range": stale})
        assert r.status_code == 200 and r.content == data, stale
    r = tclient.get(URL, headers={"Range": "bytes=0-9", "If-Range": formatdate(os.stat(path).st_mtime, usegmt=True)})
    assert r.status_code == 206
    assert tclient.get(URL, headers={"If-None-Match": etag}).status_code == 304
    # a rewritten archive gets another ETag, so a reader's cached directories are invalidated
    os.utime(path, ns=(time.time_ns(), time.time_ns() + 5_000_000_000))
    assert tclient.head(URL).headers["etag"] != etag


def test_a_pmtiles_reader_reads_every_tile_over_http(tclient, archive):
    _, data, tiles = archive

    def get_bytes(offset, length):
        r = tclient.get(URL, headers={"Range": f"bytes={offset}-{offset + length - 1}"})
        assert r.status_code == 206
        return r.content

    reader = Reader(get_bytes)
    assert deserialize_header(get_bytes(0, 127))["max_zoom"] == 3
    for (z, x, y), content in tiles.items():
        assert reader.get(z, x, y) == content
    assert reader.metadata()["name"] == "Protomaps Basemap"


def test_the_listing_reports_header_checksum_and_attribution(tclient, archive, tiles_settings):
    path, data, tiles = archive
    out = tclient.get("/api/v1/tiles").json()
    [a] = out["archives"]
    assert a["name"] == "baghdad" and a["url"] == URL and a["bytes"] == len(data)
    assert a["sha256"] == hashlib.sha256(data).hexdigest() and a["valid"] and a["problem"] is None
    h = a["header"]
    assert h["tile_type"] == "mvt" and h["tile_compression"] == "none" and (h["min_zoom"], h["max_zoom"]) == (0, 3)
    assert h["bounds"] == [44.0, 33.0, 45.0, 34.0] and h["center"] == [44.5, 33.5, 2]
    assert h["addressed_tiles"] == len(tiles)
    assert a["basemap_schema"] == "protomaps-basemap" and a["schema_version"] == "4.15.2"
    assert "© OpenStreetMap contributors (ODbL)" in a["attribution"] and "<" not in a["attribution"]
    assert "© OpenStreetMap contributors (ODbL)" in out["attribution"]
    assert a["record"] is None and a["record_matches"] is None
    record = path.with_name("baghdad.pmtiles.json")
    record.write_text(json.dumps({"sha256": a["sha256"], "schema": "protomaps-basemap",
                                  "attribution": "Basemap: Protomaps · <b>x</b>"}), encoding="utf-8")
    a = tclient.get("/api/v1/tiles").json()["archives"][0]
    assert a["record_matches"] is True
    assert a["attribution"] == "Basemap: Protomaps · x · © OpenStreetMap contributors (ODbL)"
    record.write_text(json.dumps({"sha256": "0" * 64}), encoding="utf-8")
    assert tclient.get("/api/v1/tiles").json()["archives"][0]["record_matches"] is False


def test_the_checksum_is_computed_once_per_version(tclient, archive, monkeypatch):
    from bns_studio.api import tiles as api

    calls = []
    original = api._sha256
    monkeypatch.setattr(api, "_sha256", lambda p: calls.append(p) or original(p))
    api._described.items.clear()
    for _ in range(3):
        tclient.get("/api/v1/tiles")
    assert len(calls) == 1


def test_only_regular_archives_with_safe_names_are_listed_and_served(tclient, tiles_settings, archive):
    folder = tiles_settings.tiles_dir
    (folder / "broken.pmtiles").write_bytes(b"not an archive" * 20)
    (folder / "bad name.pmtiles").write_bytes(b"x")
    (folder / ".hidden.pmtiles").write_bytes(b"x")
    (folder / "notes.txt").write_text("x", encoding="utf-8")
    (folder / "dir.pmtiles").mkdir()
    listed = {a["name"]: a for a in tclient.get("/api/v1/tiles").json()["archives"]}
    assert set(listed) == {"baghdad", "broken"}
    assert not listed["broken"]["valid"] and "PMTiles" in listed["broken"]["problem"]
    for url in ("/tiles/bad%20name.pmtiles", "/tiles/.hidden.pmtiles", "/tiles/dir.pmtiles", "/tiles/notes.txt",
                "/tiles/missing.pmtiles", "/tiles/baghdad.PMTILES"):
        assert tclient.get(url).status_code == 404, url


def test_no_folder_no_archives(tclient):
    out = tclient.get("/api/v1/tiles").json()
    assert out == {"archives": [], "attribution": ""}
    assert tclient.get(URL).status_code == 404


def test_no_tile_request_path_reaches_the_filesystem(tclient, archive, monkeypatch):
    """UNC and traversal names are refused before anything is opened, listed or stat'ed (SMB on Windows)."""
    touched: list[str] = []

    def spy(fn):
        def wrapper(*a, **k):
            if a:
                touched.append(str(a[0]))
            return fn(*a, **k)
        return wrapper

    for name in ("resolve", "is_file", "exists", "stat", "open"):
        original = getattr(pathlib.Path, name)

        def method(self, *a, _original=original, **k):
            touched.append(str(self))
            return _original(self, *a, **k)
        monkeypatch.setattr(pathlib.Path, name, method)
    monkeypatch.setattr(os, "stat", spy(os.stat))
    monkeypatch.setattr(os, "scandir", spy(os.scandir))
    monkeypatch.setattr(builtins, "open", spy(builtins.open))
    for path in ("/tiles/%5C%5C192.0.2.1%5Cshare%5Cx.pmtiles", "/tiles/..%5C..%5Cpyproject.pmtiles",
                 "/tiles/..%2F..%2Fpyproject.pmtiles", "/tiles//192.0.2.2/share/x.pmtiles",
                 "///192.0.2.3/tiles/x.pmtiles", "/tiles/%2F%2F192.0.2.4%2Fs%2Fx.pmtiles",
                 "/tiles/C:%5CWindows%5Cwin.pmtiles", "/tiles/C:/Windows/win.pmtiles"):
        t = time.perf_counter()
        r = tclient.get(path, headers={"Range": "bytes=0-10"})
        assert time.perf_counter() - t < 2.0
        # 404 from the tile route; paths outside it reach the application's catch-all (503 without a build)
        assert r.status_code in (404, 503) and b"PMTiles" not in r.content, path
    assert not [p for p in touched if "192.0.2" in p or "Windows" in p or "pyproject" in p], touched
    assert tclient.get(URL, headers={"Range": "bytes=0-6"}).content == b"PMTiles"


def test_a_range_of_a_large_archive_reads_only_that_range(tclient, tiles_settings, monkeypatch):
    big = tiles_settings.tiles_dir / "big.pmtiles"
    big.parent.mkdir(parents=True)
    size = 50 * 1024 * 1024
    with open(big, "wb") as f:
        f.write(b"PMTiles\x03")
        f.seek(size - 8)
        f.write(b"LASTBYTE")
    reads: list[int] = []

    class Counting:
        def __init__(self, f):
            self.f = f

        def seek(self, n):
            return self.f.seek(n)

        def read(self, n):
            reads.append(n)
            return self.f.read(n)

        def close(self):
            self.f.close()

    monkeypatch.setattr(ranges, "open_file", lambda p: Counting(open(p, "rb")))
    start, length = 20_000_000, 1_000_000
    r = tclient.get("/tiles/big.pmtiles", headers={"Range": f"bytes={start}-{start + length - 1}"})
    assert r.status_code == 206 and len(r.content) == length
    assert sum(reads) == length and max(reads) <= ranges.CHUNK
    reads.clear()
    r = tclient.get("/tiles/big.pmtiles", headers={"Range": "bytes=-8"})
    assert r.content == b"LASTBYTE" and reads == [8]
    reads.clear()
    with tclient.stream("GET", "/tiles/big.pmtiles", headers={"Accept-Encoding": "identity"}) as s:
        assert s.status_code == 200 and s.headers["content-length"] == str(size)
        total = sum(len(chunk) for chunk in s.iter_raw())
    assert total == size and max(reads) <= ranges.CHUNK and len(reads) == size // ranges.CHUNK


def test_tiles_an_overlong_or_non_ascii_range_is_ignored_not_an_error():
    """More than 18 digits (Python refuses integers above 4,300 digits: a 500 before) or non-ASCII digits make the
    header invalid, so it is ignored and the whole file is the answer."""
    assert ranges.parse_range("bytes=" + "9" * 5000 + "-", 100) is None
    assert ranges.parse_range("bytes=0-" + "9" * 5000, 100) is None
    assert ranges.parse_range("bytes=-" + "9" * 19, 100) is None
    assert ranges.parse_range("bytes=٣-٤", 100) is None
    assert ranges.parse_range("bytes=0-" + "9" * 18, 100) == (0, 99)
