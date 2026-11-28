"""Small valid PMTiles v3 archives for the tests, written with the reference implementation (`pmtiles` package)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer

PROTOMAPS_META = {"name": "Protomaps Basemap", "version": "4.15.2", "type": "baselayer",
                  "attribution": '<a href="https://www.openstreetmap.org/copyright">&copy; OpenStreetMap</a>',
                  "vector_layers": [{"id": "earth", "fields": {}}]}


def tile_bytes(z: int, x: int, y: int, size: int = 300) -> bytes:
    """Deterministic, distinct, incompressible-looking content for one tile."""
    seed = f"{z}/{x}/{y}".encode()
    out = bytearray()
    while len(out) < size:
        seed = hashlib.sha256(seed).digest()
        out += seed
    return bytes(out[:size])


def reference_archive(path: Path, max_zoom: int = 3, metadata: dict | None = None,
                      bounds=(44.0, 33.0, 45.0, 34.0)) -> dict[tuple[int, int, int], bytes]:
    """Every tile of zoom 0..max_zoom, written by pmtiles.writer.Writer; returns {(z, x, y): bytes}."""
    tiles = {(z, x, y): tile_bytes(z, x, y) for z in range(max_zoom + 1)
             for x in range(1 << z) for y in range(1 << z)}
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        w = Writer(f)
        for (z, x, y), data in sorted(tiles.items(), key=lambda kv: zxy_to_tileid(*kv[0])):
            w.write_tile(zxy_to_tileid(z, x, y), data)
        w.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.NONE,
                    "min_lon_e7": int(bounds[0] * 1e7), "min_lat_e7": int(bounds[1] * 1e7),
                    "max_lon_e7": int(bounds[2] * 1e7), "max_lat_e7": int(bounds[3] * 1e7),
                    "center_zoom": 2, "center_lon_e7": int((bounds[0] + bounds[2]) / 2 * 1e7),
                    "center_lat_e7": int((bounds[1] + bounds[3]) / 2 * 1e7)},
                   PROTOMAPS_META if metadata is None else metadata)
    return tiles
