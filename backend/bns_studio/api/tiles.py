"""Offline map tiles: the PMTiles archives of settings.tiles_dir (data/tiles), never anything from the internet.

GET /tiles/{name}.pmtiles serves an archive by HTTP ranges (MapLibre's pmtiles protocol reads it there, outside
/api/v1); GET /api/v1/tiles lists the archives with their header, checksum, preparation record and attribution.

An archive is found by exact name in a listing of the tiles folder (names matching NAME only, regular files only,
no links followed); no part of a request path is ever handed to the filesystem.
"""

from __future__ import annotations

import hashlib
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from bns_studio.api.common import KeyedCache, read_json
from bns_studio.errors import ApiError
from bns_studio.ranges import serve_file
from bns_studio.tiles.archive import (
    FormatError,
    compression_name,
    read_header,
    read_metadata,
    tile_type_name,
)

router = APIRouter(tags=["tiles"])

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
SUFFIX = ".pmtiles"
RECORD_SUFFIX = ".pmtiles.json"
MEDIA_TYPE = "application/vnd.pmtiles"
OSM = "© OpenStreetMap contributors (ODbL)"
PROTOMAPS = "protomaps-basemap"
_TAG = re.compile(r"<[^>]*>")
_described = KeyedCache(size=16)


class TileHeader(BaseModel):
    tile_type: str = Field(description="mvt, png, jpeg, webp, avif, mlt")
    tile_compression: str
    min_zoom: int
    max_zoom: int
    bounds: list[float] = Field(description="W, S, E, N in degrees")
    center: list[float] = Field(description="longitude, latitude, zoom")
    addressed_tiles: int
    tile_contents: int
    clustered: bool


class TileArchive(BaseModel):
    name: str
    url: str = Field(description="same-origin URL of the archive (HTTP range requests)")
    bytes: int
    modified: str
    sha256: str
    valid: bool
    problem: str | None = None
    header: TileHeader | None = None
    basemap_schema: str | None = Field(None, description="'protomaps-basemap' for a Protomaps basemap archive")
    schema_version: str | None = None
    attribution: str = Field(description="plain text, never HTML")
    record: dict[str, Any] | None = Field(None, description="the preparation record (<name>.pmtiles.json)")
    record_matches: bool | None = Field(None, description="the recorded SHA-256 equals the archive's")


class TileCatalog(BaseModel):
    archives: list[TileArchive]
    attribution: str = Field(description="attribution of every listed archive, plain text")


def archives(folder: Path) -> dict[str, Path]:
    """Archives directly in the tiles folder, by name (without .pmtiles); listing a fixed folder is safe."""
    found: dict[str, Path] = {}
    try:
        with os.scandir(folder) as entries:
            for e in entries:
                stem = e.name[:-len(SUFFIX)] if e.name.endswith(SUFFIX) else ""
                if stem and NAME.fullmatch(stem) and e.is_file(follow_symlinks=False):
                    found[stem] = Path(e.path)
    except OSError:
        return {}
    return found


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def plain(text: str) -> str:
    return " ".join(_TAG.sub("", text).split())


def _describe(name: str, path: Path, size: int, mtime_ns: int) -> TileArchive:
    """Header, checksum and record of one archive (cached by size and modification time)."""
    problem = header = metadata = None
    try:
        h = read_header(path)
        compression = compression_name(h.tile_compression)
        header = TileHeader(tile_type=tile_type_name(h.tile_type), tile_compression=compression,
                            min_zoom=h.min_zoom, max_zoom=h.max_zoom, bounds=list(h.bounds), center=list(h.center),
                            addressed_tiles=h.addressed_tiles, tile_contents=h.tile_contents, clustered=h.clustered)
        metadata = read_metadata(path, h)
    except (FormatError, OSError, ValueError) as exc:
        problem = f"Not a readable PMTiles v3 archive: {exc}"
    metadata = metadata or {}
    record = None
    try:
        value = read_json(path.with_name(path.name + ".json"))
        record = value if isinstance(value, dict) else None
    except (OSError, ValueError):
        record = None
    digest = _sha256(path)
    is_protomaps = (record or {}).get("schema") == PROTOMAPS or metadata.get("name") == "Protomaps Basemap"
    osm_derived = is_protomaps or "openstreetmap" in (str(metadata.get("attribution", "")) +
                                                     str(metadata.get("description", ""))).lower()
    text = plain(str((record or {}).get("attribution") or ""))
    if not text:
        text = OSM if osm_derived else f"{name}: source not recorded"
    elif osm_derived and OSM not in text:
        text = f"{text} · {OSM}"
    recorded = (record or {}).get("sha256")
    return TileArchive(
        name=name, url=f"/tiles/{name}{SUFFIX}", bytes=size,
        modified=datetime.fromtimestamp(mtime_ns / 1e9, UTC).isoformat().replace("+00:00", "Z"),
        sha256=digest, valid=problem is None, problem=problem, header=header,
        basemap_schema=PROTOMAPS if is_protomaps else None,
        schema_version=str(metadata["version"]) if metadata.get("version") is not None else None,
        attribution=text, record=record, record_matches=(recorded == digest) if recorded else None)


def describe(name: str, path: Path) -> TileArchive:
    st = os.stat(path)
    record = path.with_name(path.name + ".json")
    try:
        rst = os.stat(record)
        record_key = (rst.st_size, rst.st_mtime_ns)
    except OSError:
        record_key = None
    key = (str(path), st.st_size, st.st_mtime_ns, record_key)
    return _described.get(key, lambda: _describe(name, path, st.st_size, st.st_mtime_ns))


@router.get("/api/v1/tiles", response_model=TileCatalog)
def list_tile_archives(request: Request) -> TileCatalog:
    folder = Path(request.app.state.settings.tiles_dir)
    listed = []
    for name, path in sorted(archives(folder).items()):
        try:
            listed.append(describe(name, path))
        except OSError:
            continue                                       # removed while listing
    parts: list[str] = []
    for a in listed:
        for part in a.attribution.split(" · "):
            if part not in parts:
                parts.append(part)
    return TileCatalog(archives=listed, attribution=" · ".join(parts))


@router.api_route("/tiles/{name}.pmtiles", methods=["GET", "HEAD"], include_in_schema=False)
def get_tile_archive(name: str, request: Request):
    path = archives(Path(request.app.state.settings.tiles_dir)).get(name) if NAME.fullmatch(name) else None
    if path is None:
        raise ApiError(404, "not_found", "No such tile archive")
    return serve_file(request, path, MEDIA_TYPE, headers={"Cache-Control": "no-cache"})
