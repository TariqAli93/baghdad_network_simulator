"""Extraction of a region from a remote PMTiles archive by range requests (a mock server; no network)."""

from __future__ import annotations

import hashlib
import json
import math
import re

import httpx
import pytest
from pmtiles.reader import MemorySource, Reader, all_tiles
from pmtiles.tile import deserialize_header
from tile_data import tile_bytes

from bns_studio.tiles import archive as a
from bns_studio.tiles import prepare as p

SOURCE_URL = "https://build.example/20261127.pmtiles"
BBOX = (44.369, 33.295, 44.448, 33.361)
META = {"name": "Protomaps Basemap", "version": "4.15.2", "description": "from OpenStreetMap",
        "attribution": "<a>&copy; OpenStreetMap</a>"}


def _source(tmp_path, max_zoom=10):
    """A remote-like archive: every tile of zoom 0..max_zoom over a box around Baghdad, leaf directories forced."""
    wide = (43.5, 32.5, 45.5, 34.0)
    ids = a.tile_ids_in(wide, 0, max_zoom)
    tiles = [(t, tile_bytes(*a.tileid_to_zxy(t), size=40 + t % 97)) for t in ids]
    path = tmp_path / "source.pmtiles"
    a.write_archive(path, tiles, tile_type=a.TileType.MVT, tile_compression=a.Compression.GZIP, metadata=META,
                    bounds=wide, center=(44.5, 33.3, 6), root_limit=60, leaf_size=8)
    return path.read_bytes(), dict(tiles)


class RangeServer:
    def __init__(self, data: bytes, etag: str = '"v1"'):
        self.data, self.etag, self.requests, self.ignore_range, self.change_after = data, etag, [], False, None
        self.body_read = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request.headers.get("range"))
        etag = self.etag if self.change_after is None or len(self.requests) <= self.change_after else '"v2"'
        if self.ignore_range:
            def body():
                self.body_read = True
                yield self.data
            return httpx.Response(200, headers={"etag": etag, "content-length": str(len(self.data))}, content=body())
        m = re.fullmatch(r"bytes=(\d+)-(\d+)", request.headers["range"])
        first, last = int(m[1]), min(int(m[2]), len(self.data) - 1)
        return httpx.Response(206, content=self.data[first:last + 1],
                              headers={"etag": etag, "content-range": f"bytes {first}-{last}/{len(self.data)}"})


def test_the_extract_holds_exactly_the_tiles_of_the_box(tmp_path):
    data, tiles = _source(tmp_path)
    assert deserialize_header(data[:127])["leaf_directory_length"] > 0        # leaves are exercised
    server = RangeServer(data)
    out = tmp_path / "tiles" / "baghdad.pmtiles"
    with httpx.Client(transport=httpx.MockTransport(server)) as client:
        record = p.prepare(out, BBOX, SOURCE_URL, client=client, max_zoom=16, bbox_basis="test box")
    got = {a.zxy_to_tileid(*zxy): content for zxy, content in all_tiles(MemorySource(out.read_bytes()))}
    expected = {t: tiles[t] for t in a.tile_ids_in(BBOX, 0, 10)}
    assert got == expected
    header = deserialize_header(out.read_bytes()[:127])
    assert header["clustered"] and header["max_zoom"] == 10 and header["min_zoom"] == 0
    assert header["tile_compression"].name == "GZIP" and header["tile_type"].name == "MVT"
    assert a.Header.parse(out.read_bytes()).bounds == BBOX
    meta = Reader(MemorySource(out.read_bytes())).metadata()
    assert meta["name"] == "Protomaps Basemap" and meta["bns_studio:extract"]["source"] == SOURCE_URL
    # the record next to the archive
    saved = json.loads(out.with_name("baghdad.pmtiles.json").read_text(encoding="utf-8"))
    assert saved == record
    assert record["sha256"] == hashlib.sha256(out.read_bytes()).hexdigest() and record["bytes"] == out.stat().st_size
    assert record["source"]["build"] == "20261127" and record["source"]["build_date"] == "2026-11-27"
    assert record["source"]["schema_version"] == "4.15.2" and record["source"]["etag"] == '"v1"'
    assert record["max_zoom"] == 10 and record["requested_max_zoom"] == 16             # capped at the source's
    assert record["tiles"]["addressed"] == len(expected) and record["tiles"]["missing_in_source"] == 0
    assert "© OpenStreetMap contributors (ODbL)" in record["attribution"]
    assert record["prepared"]["requests"] == len(server.requests)
    # neighbouring tiles share requests: the 11 tiles of the box (less than 64 KiB apart) come in one request
    data_start = deserialize_header(data[:127])["tile_data_offset"]
    starts = [int(r.split("=")[1].split("-")[0]) for r in server.requests]
    assert len(expected) == 11 and len([s for s in starts if s >= data_start]) == 1
    assert not list(out.parent.glob("*.partial"))


def test_a_server_that_ignores_ranges_is_refused_without_reading_its_body(tmp_path):
    data, _ = _source(tmp_path, max_zoom=4)
    server = RangeServer(data)
    server.ignore_range = True
    with httpx.Client(transport=httpx.MockTransport(server)) as client, pytest.raises(p.PrepareError, match="206"):
        p.prepare(tmp_path / "x.pmtiles", BBOX, SOURCE_URL, client=client)
    assert not server.body_read and not (tmp_path / "x.pmtiles").exists()


def test_a_source_that_changes_while_read_is_refused(tmp_path):
    data, _ = _source(tmp_path, max_zoom=6)
    server = RangeServer(data)
    server.change_after = 2
    with httpx.Client(transport=httpx.MockTransport(server)) as client, pytest.raises(p.PrepareError, match="ETag"):
        p.prepare(tmp_path / "x.pmtiles", BBOX, SOURCE_URL, client=client, workers=1)
    assert not (tmp_path / "x.pmtiles").exists()


def test_the_default_box_is_the_study_district_with_a_3_km_margin():
    w, s, e, n = p.default_bbox()
    assert w < 44.4085 < e and s < 33.3280 < n
    half = 1000 / 2 + 150 + 3000
    width_m = (e - w) * 111_320 * math.cos(math.radians(33.328))
    height_m = (n - s) * 110_900
    assert abs(width_m - 2 * half) < 0.01 * 2 * half and abs(height_m - 2 * half) < 0.01 * 2 * half


def test_the_command_refuses_to_overwrite_and_bad_boxes(tmp_path, capsys):
    out = tmp_path / "baghdad.pmtiles"
    out.write_bytes(b"x")
    assert p.main(["--out", str(out), "--source", SOURCE_URL]) == 1
    assert "--replace" in capsys.readouterr().err and out.read_bytes() == b"x"
    assert p.main(["--out", str(tmp_path / "y.pmtiles"), "--bbox", "45,33,44,34"]) == 1
    assert p.main(["--out", str(tmp_path / "y.pmtiles"), "--bbox", "1,2,3"]) == 1
