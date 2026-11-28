"""The PMTiles v3 implementation against the reference implementation (the `pmtiles` package)."""

from __future__ import annotations

import gzip
import math
import random

import pytest
from pmtiles import tile as ref
from pmtiles.reader import MemorySource, Reader, all_tiles
from tile_data import reference_archive, tile_bytes

from bns_studio.tiles import archive as a


def test_tile_ids_follow_the_specification_and_the_reference():
    # the specification's order of zoom 1: (0,0), (0,1), (1,1), (1,0)
    assert [a.zxy_to_tileid(1, x, y) for x, y in ((0, 0), (0, 1), (1, 1), (1, 0))] == [1, 2, 3, 4]
    assert a.zxy_to_tileid(0, 0, 0) == 0 and a.zxy_to_tileid(2, 0, 0) == 5
    rng = random.Random(7)
    for _ in range(5000):
        z = rng.randint(0, 24)
        x, y = rng.randrange(1 << z), rng.randrange(1 << z)
        tile_id = a.zxy_to_tileid(z, x, y)
        assert tile_id == ref.zxy_to_tileid(z, x, y)
        assert a.tileid_to_zxy(tile_id) == (z, x, y) == ref.tileid_to_zxy(tile_id)
    with pytest.raises(ValueError):
        a.zxy_to_tileid(3, 8, 0)


def test_directories_round_trip_with_the_reference():
    rng = random.Random(3)
    entries, offset, tile_id = [], 0, 0
    for _ in range(500):
        tile_id += rng.randint(1, 50)
        length = rng.randint(1, 5000)
        run = rng.choice([0, 1, 1, 1, 4])
        gap = rng.choice([0, 0, 0, 17])                  # mostly contiguous offsets (the 0 shortcut)
        entries.append(a.Entry(tile_id, offset + gap, length, run))
        offset += gap + length
    ours = a.encode_directory(entries)
    theirs = gzip.decompress(ref.serialize_directory([ref.Entry(*e) for e in entries]))
    assert ours == theirs
    decoded = a.decode_directory(ours)
    assert decoded == entries
    found = a.find_entry(decoded, entries[10].tile_id)
    assert found == entries[10]


def test_written_archives_read_back_with_the_reference_reader():
    tiles = [(t, tile_bytes(*a.tileid_to_zxy(t), size=50 + t % 40)) for t in range(0, 341)]   # zoom 0..4
    tiles += [(t, b"same") for t in range(341, 400)]                                         # one run (zoom 5)
    path_bytes = _write(tiles, metadata={"name": "x", "version": "1"})
    get = MemorySource(path_bytes)
    header = ref.deserialize_header(path_bytes[:127])
    assert header["clustered"] and header["tile_type"] == ref.TileType.MVT
    assert header["addressed_tiles_count"] == 400 and header["tile_contents_count"] == 342
    assert header["min_zoom"] == 0 and header["max_zoom"] == 5
    assert header["tile_entries_count"] == 342                                   # the run is one entry
    got = {ref.zxy_to_tileid(*zxy): data for zxy, data in all_tiles(get)}
    assert got == dict(tiles)
    assert Reader(get).metadata() == {"name": "x", "version": "1"}
    ours = a.Header.parse(path_bytes)
    assert ours.bounds == (44.0, 33.0, 45.0, 34.0) and ours.center == (44.5, 33.5, 3)
    assert ours.serialize() == path_bytes[:127]


def test_leaf_directories_are_written_when_the_root_is_full():
    rng = random.Random(5)                                                   # irregular lengths: no tiny root
    tiles = [(t, tile_bytes(*a.tileid_to_zxy(t), size=rng.randint(10, 900))) for t in range(0, 1365)]  # zoom 0..5
    data = _write(tiles, root_limit=200, leaf_size=32)
    header = ref.deserialize_header(data[:127])
    assert header["leaf_directory_length"] > 0 and header["root_length"] <= 200
    get = MemorySource(data)
    assert {ref.zxy_to_tileid(*zxy): d for zxy, d in all_tiles(get)} == dict(tiles)
    for t, d in tiles[::53]:
        assert Reader(get).get(*a.tileid_to_zxy(t)) == d


def test_reference_archives_parse_here(tmp_path):
    tiles = reference_archive(tmp_path / "r.pmtiles", max_zoom=3)
    header = a.read_header(tmp_path / "r.pmtiles")
    assert (header.min_zoom, header.max_zoom, header.addressed_tiles) == (0, 3, len(tiles))
    assert a.read_metadata(tmp_path / "r.pmtiles", header)["name"] == "Protomaps Basemap"
    raw = (tmp_path / "r.pmtiles").read_bytes()
    root = a.decode_directory(a.decompress(raw[header.root_offset:header.root_offset + header.root_length],
                                           header.internal_compression))
    e = a.find_entry(root, a.zxy_to_tileid(2, 1, 3))
    start = header.tile_data_offset + e.offset
    assert raw[start:start + e.length] == tiles[(2, 1, 3)]


def test_the_writer_refuses_unordered_or_empty_input(tmp_path):
    with pytest.raises(ValueError):
        _write([(5, b"a"), (3, b"b")])
    with pytest.raises(ValueError):
        _write([(5, b"a"), (5, b"b")])
    with pytest.raises(ValueError):
        _write([])
    assert not list(tmp_path.iterdir())


def test_headers_of_other_files_are_refused():
    with pytest.raises(a.FormatError):
        a.Header.parse(b"PK\x03\x04" + bytes(200))
    with pytest.raises(a.FormatError):
        a.Header.parse(b"PMTiles\x02" + bytes(200))
    with pytest.raises(a.FormatError):
        a.Header.parse(b"PMTiles\x03")
    with pytest.raises(a.FormatError):
        a.decode_directory(b"\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff")


def test_tile_ranges_cover_the_box():
    bbox = (44.369, 33.295, 44.448, 33.361)
    assert a.tile_range(bbox, 0) == (0, 0, 0, 0)
    for z in (10, 13, 15):
        x0, x1, y0, y1 = a.tile_range(bbox, z)
        n = 1 << z

        def lon(x, n=n):
            return x / n * 360.0 - 180.0

        def lat(y, n=n):
            return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
        assert lon(x0) <= bbox[0] < lon(x0 + 1) and lon(x1) <= bbox[2] < lon(x1 + 1)
        assert lat(y0 + 1) < bbox[3] <= lat(y0) and lat(y1 + 1) < bbox[1] <= lat(y1)
    ids = a.tile_ids_in(bbox, 0, 15)
    assert ids == sorted(set(ids)) and len(ids) == sum(
        (r[1] - r[0] + 1) * (r[3] - r[2] + 1) for r in (a.tile_range(bbox, z) for z in range(16)))


def _write(tiles, metadata=None, **kw) -> bytes:
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "t.pmtiles"
        a.write_archive(path, tiles, tile_type=a.TileType.MVT, tile_compression=a.Compression.NONE,
                        metadata=metadata or {}, bounds=(44.0, 33.0, 45.0, 34.0), center=(44.5, 33.5, 3), **kw)
        return path.read_bytes()
