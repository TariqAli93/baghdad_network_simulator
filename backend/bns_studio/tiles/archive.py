"""PMTiles version 3: header, directories, tile ids and a clustered writer (pure Python, no dependency).

Specification: https://github.com/protomaps/PMTiles/blob/main/spec/v3/spec.md. The server reads the header and
metadata of local archives; the preparation tool reads a remote archive's directories and writes a new archive.
The tests check every part against the reference implementation (the `pmtiles` package, a development
dependency) and the frontend reads the result with the `pmtiles` JavaScript library.

Layout written here (the layout of the reference writers): header (127 bytes) | root directory | metadata |
leaf directories | tile data. Header and root directory fit in the first 16 KiB, which readers fetch first.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import struct
import tempfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from enum import IntEnum
from pathlib import Path
from typing import NamedTuple

MAGIC = b"PMTiles"
VERSION = 3
HEADER_LEN = 127
FIRST_FETCH = 16384                     # readers fetch the header and the root directory in one 16 KiB request
_HEADER = struct.Struct("<7sB11Q6B4iB2i")
assert _HEADER.size == HEADER_LEN
MAX_LAT = 85.0511287798066              # the Web Mercator latitude limit


class Compression(IntEnum):
    UNKNOWN = 0
    NONE = 1
    GZIP = 2
    BROTLI = 3
    ZSTD = 4


class TileType(IntEnum):
    UNKNOWN = 0
    MVT = 1
    PNG = 2
    JPEG = 3
    WEBP = 4
    AVIF = 5
    MLT = 6


class FormatError(ValueError):
    """Not a PMTiles v3 archive, or a part of it this implementation does not read."""


@dataclass(frozen=True)
class Header:
    root_offset: int
    root_length: int
    metadata_offset: int
    metadata_length: int
    leaf_offset: int
    leaf_length: int
    tile_data_offset: int
    tile_data_length: int
    addressed_tiles: int
    tile_entries: int
    tile_contents: int
    clustered: bool
    internal_compression: int
    tile_compression: int
    tile_type: int
    min_zoom: int
    max_zoom: int
    min_lon_e7: int
    min_lat_e7: int
    max_lon_e7: int
    max_lat_e7: int
    center_zoom: int
    center_lon_e7: int
    center_lat_e7: int

    @classmethod
    def parse(cls, data: bytes) -> Header:
        if len(data) < HEADER_LEN:
            raise FormatError("shorter than a PMTiles header")
        magic, version, *rest = _HEADER.unpack_from(data)
        if magic != MAGIC:
            raise FormatError("not a PMTiles archive (wrong magic number)")
        if version != VERSION:
            raise FormatError(f"PMTiles spec version {version}; only version 3 is read")
        values = list(rest)
        values[11] = bool(values[11])                       # clustered
        return cls(*values)

    def serialize(self) -> bytes:
        v = asdict(self)
        v["clustered"] = int(self.clustered)
        return _HEADER.pack(MAGIC, VERSION, *v.values())

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return (self.min_lon_e7 / 1e7, self.min_lat_e7 / 1e7, self.max_lon_e7 / 1e7, self.max_lat_e7 / 1e7)

    @property
    def center(self) -> tuple[float, float, int]:
        return (self.center_lon_e7 / 1e7, self.center_lat_e7 / 1e7, self.center_zoom)


class Entry(NamedTuple):
    tile_id: int
    offset: int
    length: int
    run_length: int                    # 0: a leaf directory (offset/length inside the leaf section)


def _name(enum: type[IntEnum], value: int) -> str:
    try:
        return enum(value).name.lower()
    except ValueError:
        return f"unknown({value})"


def tile_type_name(value: int) -> str:
    return _name(TileType, value)


def compression_name(value: int) -> str:
    return _name(Compression, value)


# ---------------------------------------------------------------- varints and directories
def _write_varint(out: bytearray, value: int) -> None:
    if value < 0:
        raise ValueError("varints are unsigned")
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return


def _read_varint(data: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if pos >= len(data):
            raise FormatError("directory ends inside a varint")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7
        if shift > 63:
            raise FormatError("varint longer than 64 bits")


def encode_directory(entries: list[Entry]) -> bytes:
    """A directory before internal compression: count, then the tile id deltas, run lengths, lengths, offsets."""
    out = bytearray()
    _write_varint(out, len(entries))
    last = 0
    for e in entries:
        _write_varint(out, e.tile_id - last)
        last = e.tile_id
    for e in entries:
        _write_varint(out, e.run_length)
    for e in entries:
        _write_varint(out, e.length)
    for i, e in enumerate(entries):
        contiguous = i > 0 and e.offset == entries[i - 1].offset + entries[i - 1].length
        _write_varint(out, 0 if contiguous else e.offset + 1)
    return bytes(out)


def decode_directory(data: bytes) -> list[Entry]:
    n, pos = _read_varint(data, 0)
    if n > len(data):                                   # every entry needs at least four bytes
        raise FormatError("directory entry count exceeds its size")
    ids, runs, lengths, offsets = [], [], [], []
    last = 0
    for _ in range(n):
        delta, pos = _read_varint(data, pos)
        last += delta
        ids.append(last)
    for _ in range(n):
        value, pos = _read_varint(data, pos)
        runs.append(value)
    for _ in range(n):
        value, pos = _read_varint(data, pos)
        lengths.append(value)
    for i in range(n):
        value, pos = _read_varint(data, pos)
        if value == 0:
            if i == 0:
                raise FormatError("the first directory entry cannot continue a previous one")
            offsets.append(offsets[i - 1] + lengths[i - 1])
        else:
            offsets.append(value - 1)
    return [Entry(*e) for e in zip(ids, offsets, lengths, runs, strict=True)]


def decompress(data: bytes, compression: int) -> bytes:
    if compression in (Compression.NONE, Compression.UNKNOWN):
        return data
    if compression == Compression.GZIP:
        return gzip.decompress(data)
    raise FormatError(f"{compression_name(compression)} internal compression is not supported")


def compress(data: bytes, compression: int = Compression.GZIP) -> bytes:
    if compression == Compression.NONE:
        return data
    if compression == Compression.GZIP:
        return gzip.compress(data, compresslevel=9, mtime=0)       # deterministic output
    raise FormatError(f"{compression_name(compression)} internal compression is not supported")


def find_entry(entries: list[Entry], tile_id: int) -> Entry | None:
    """The entry holding tile_id: the tile itself (inside its run) or the leaf directory that covers it."""
    lo, hi = 0, len(entries) - 1
    while lo <= hi:
        mid = (lo + hi) >> 1
        diff = tile_id - entries[mid].tile_id
        if diff > 0:
            lo = mid + 1
        elif diff < 0:
            hi = mid - 1
        else:
            return entries[mid]
    if hi >= 0:
        e = entries[hi]
        if e.run_length == 0 or tile_id - e.tile_id < e.run_length:
            return e
    return None


# ---------------------------------------------------------------- tile ids (Hilbert order inside each zoom)
def zxy_to_tileid(z: int, x: int, y: int) -> int:
    if not 0 <= z <= 31:
        raise ValueError(f"zoom {z} outside 0..31")
    n = 1 << z
    if not (0 <= x < n and 0 <= y < n):
        raise ValueError(f"tile {z}/{x}/{y} outside its zoom level")
    acc = ((1 << (2 * z)) - 1) // 3                     # tiles of all lower zoom levels
    s = n >> 1
    while s:
        rx = 1 if x & s else 0
        ry = 1 if y & s else 0
        acc += s * s * ((3 * rx) ^ ry)
        x, y = x & (s - 1), y & (s - 1)
        if ry == 0:
            if rx:
                x, y = s - 1 - x, s - 1 - y
            x, y = y, x
        s >>= 1
    return acc


def tileid_to_zxy(tile_id: int) -> tuple[int, int, int]:
    if tile_id < 0:
        raise ValueError("tile ids are not negative")
    z = ((3 * tile_id + 1).bit_length() - 1) // 2
    if z > 31:
        raise ValueError("tile id beyond zoom 31")
    pos = tile_id - ((1 << (2 * z)) - 1) // 3
    x = y = 0
    s = 1
    while s < (1 << z):
        rx = 1 & (pos >> 1)
        ry = 1 & (pos ^ rx)
        if ry == 0:
            if rx:
                x, y = s - 1 - x, s - 1 - y
            x, y = y, x
        x += s * rx
        y += s * ry
        pos >>= 2
        s <<= 1
    return z, x, y


def tile_range(bbox: tuple[float, float, float, float], z: int) -> tuple[int, int, int, int]:
    """(x0, x1, y0, y1), inclusive: every Web Mercator tile of zoom z that intersects bbox (W, S, E, N, degrees)."""
    w, s, e, n = bbox
    count = 1 << z

    def tx(lon: float) -> int:
        return min(count - 1, max(0, math.floor((lon + 180.0) / 360.0 * count)))

    def ty(lat: float) -> int:
        lat = max(-MAX_LAT, min(MAX_LAT, lat))
        r = math.radians(lat)
        return min(count - 1, max(0, math.floor((1.0 - math.asinh(math.tan(r)) / math.pi) / 2.0 * count)))

    return tx(w), tx(e), ty(n), ty(s)


def tile_ids_in(bbox: tuple[float, float, float, float], min_zoom: int, max_zoom: int) -> list[int]:
    ids = []
    for z in range(min_zoom, max_zoom + 1):
        x0, x1, y0, y1 = tile_range(bbox, z)
        ids.extend(zxy_to_tileid(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))
    return sorted(ids)


# ---------------------------------------------------------------- local archives
def read_header(path: Path) -> Header:
    with open(path, "rb") as f:
        return Header.parse(f.read(HEADER_LEN))


def read_metadata(path: Path, header: Header, limit: int = 1 << 20) -> dict:
    """The archive's JSON metadata (at most `limit` bytes compressed: a header claiming more is refused)."""
    if header.metadata_length > limit:
        raise FormatError("metadata larger than the studio reads")
    with open(path, "rb") as f:
        f.seek(header.metadata_offset)
        raw = f.read(header.metadata_length)
    value = json.loads(decompress(raw, header.internal_compression) or b"{}")
    if not isinstance(value, dict):
        raise FormatError("metadata is not a JSON object")
    return value


# ---------------------------------------------------------------- writer
@dataclass(frozen=True)
class WriteStats:
    addressed_tiles: int
    tile_entries: int
    tile_contents: int
    leaf_directories: int
    bytes: int


def _e7(value: float) -> int:
    return int(round(value * 1e7))


def _directories(entries: list[Entry], root_limit: int, leaf_size: int) -> tuple[bytes, bytes, int]:
    """(compressed root, compressed leaves, leaf count): leaves only when the root alone does not fit."""
    root = compress(encode_directory(entries))
    if len(root) <= root_limit:
        return root, b"", 0
    size = leaf_size
    while True:
        leaves = bytearray()
        pointers = []
        for i in range(0, len(entries), size):
            leaf = compress(encode_directory(entries[i:i + size]))
            pointers.append(Entry(entries[i].tile_id, len(leaves), len(leaf), 0))
            leaves += leaf
        root = compress(encode_directory(pointers))
        if len(root) <= root_limit:
            return root, bytes(leaves), len(pointers)
        size *= 2


def write_archive(path: Path, tiles: Iterable[tuple[int, bytes]], *, tile_type: int, tile_compression: int,
                  metadata: dict, bounds: tuple[float, float, float, float], center: tuple[float, float, int],
                  root_limit: int = FIRST_FETCH - HEADER_LEN, leaf_size: int = 4096) -> WriteStats:
    """Write a clustered archive atomically (a temporary file next to `path`, then os.replace).

    `tiles` are (tile id, stored bytes) in strictly ascending tile id order. Identical contents (SHA-256) are
    stored once; consecutive tile ids with the same content become one run.
    """
    path = Path(path)
    entries: list[Entry] = []
    seen: dict[bytes, int] = {}
    addressed = 0
    data = tempfile.SpooledTemporaryFile(max_size=64 << 20)
    try:
        offset = 0
        for tile_id, content in tiles:
            if entries and tile_id < entries[-1].tile_id + entries[-1].run_length:
                raise ValueError("tiles must be given once each, in ascending tile id order")
            digest = hashlib.sha256(content).digest()
            known = seen.get(digest)
            addressed += 1
            if known is not None:
                last = entries[-1]
                if last.offset == known and tile_id == last.tile_id + last.run_length:
                    entries[-1] = last._replace(run_length=last.run_length + 1)
                else:
                    entries.append(Entry(tile_id, known, len(content), 1))
                continue
            data.write(content)
            seen[digest] = offset
            entries.append(Entry(tile_id, offset, len(content), 1))
            offset += len(content)
        if not entries:
            raise ValueError("an archive needs at least one tile")
        root, leaves, leaf_count = _directories(entries, root_limit, leaf_size)
        meta = compress(json.dumps(metadata, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        root_offset = HEADER_LEN
        meta_offset = root_offset + len(root)
        leaf_offset = meta_offset + len(meta)
        data_offset = leaf_offset + len(leaves)
        zooms = [tileid_to_zxy(entries[0].tile_id)[0], tileid_to_zxy(entries[-1].tile_id)[0]]
        last = entries[-1]
        zooms[1] = tileid_to_zxy(last.tile_id + last.run_length - 1)[0]
        header = Header(
            root_offset=root_offset, root_length=len(root), metadata_offset=meta_offset, metadata_length=len(meta),
            leaf_offset=leaf_offset, leaf_length=len(leaves), tile_data_offset=data_offset, tile_data_length=offset,
            addressed_tiles=addressed, tile_entries=len(entries), tile_contents=len(seen), clustered=True,
            internal_compression=Compression.GZIP, tile_compression=int(tile_compression), tile_type=int(tile_type),
            min_zoom=zooms[0], max_zoom=zooms[1],
            min_lon_e7=_e7(bounds[0]), min_lat_e7=_e7(bounds[1]), max_lon_e7=_e7(bounds[2]), max_lat_e7=_e7(bounds[3]),
            center_zoom=int(center[2]), center_lon_e7=_e7(center[0]), center_lat_e7=_e7(center[1]))
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(path.name + ".partial")
        with open(partial, "wb") as out:
            out.write(header.serialize())
            out.write(root)
            out.write(meta)
            out.write(leaves)
            data.seek(0)
            while chunk := data.read(1 << 20):
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        os.replace(partial, path)
        return WriteStats(addressed, len(entries), len(seen), leaf_count, data_offset + offset)
    finally:
        data.close()
