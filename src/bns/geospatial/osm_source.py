"""OpenStreetMap buildings: download once, store with a hash, parse into polygons.

A snapshot is the raw Overpass response saved next to a small metadata file
with its SHA-256. Every later run reads the snapshot, never the network, so
the building data behind a result can always be identified.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import LineString, Polygon
from shapely.ops import linemerge, polygonize, unary_union

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)
LICENCE = "OpenStreetMap contributors, ODbL 1.0"


@dataclass(frozen=True)
class OsmBuilding:
    building_id: str        # "way/<id>" or "relation/<id>" (with "#n" for extra parts)
    polygon: Polygon        # local metres
    tags: dict


# --- snapshots ----------------------------------------------------------------------


def overpass_query(bbox: tuple[float, float, float, float]) -> str:
    # "out geom" (not "out tags geom") is required: only the full output carries the member
    # ways of multipolygon relations together with their coordinates.
    south, west, north, east = bbox
    return (f"[out:json][timeout:120][bbox:{south:.6f},{west:.6f},{north:.6f},{east:.6f}];"
            '(way["building"];relation["building"];);out geom;')


class DownloadCancelled(RuntimeError):
    """The caller cancelled before the immutable snapshot was committed."""


def fetch_snapshot(raw_dir: Path, name: str, bbox, area_info: dict | None = None,
                   replace: bool = False, *, progress=None, max_bytes: int | None = None,
                   validate=None, deadline_s: float = 360.0) -> dict:
    """Download the buildings of a bounding box and store them with their hash.

    An existing snapshot is never overwritten unless replace=True: snapshots are
    the record of the data behind earlier results.
    """
    if not replace and any((Path(raw_dir) / f"{name}{suffix}").exists() for suffix in (".json", ".meta.json")):
        raise FileExistsError(
            f"Snapshot '{name}' already exists in {raw_dir}. Use a new snapshot name "
            "(configs/study_area.yaml) or replace it explicitly.")
    query = overpass_query(bbox)
    body = urllib.parse.urlencode({"data": query}).encode()
    last_error = None
    deadline = time.monotonic() + deadline_s
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            if progress:
                progress("downloading", 0)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Overpass download deadline exceeded")
            request = urllib.request.Request(endpoint, data=body,
                                             headers={"User-Agent": "bns-dataset-builder/0.2"})
            with urllib.request.urlopen(request, timeout=min(180, remaining)) as response:
                if max_bytes is None and progress is None:
                    raw = response.read()
                else:
                    chunks = bytearray()
                    while True:
                        if progress:
                            progress("downloading", len(chunks))
                        if time.monotonic() >= deadline:
                            raise TimeoutError("Overpass download deadline exceeded")
                        part = response.read(65536)
                        if not part:
                            break
                        chunks.extend(part)
                        if max_bytes is not None and len(chunks) > max_bytes:
                            raise ValueError("Overpass response exceeds the supported snapshot size")
                    raw = bytes(chunks)
            if progress:
                progress("validating", len(raw))
            if time.monotonic() >= deadline:
                raise TimeoutError("Overpass download deadline exceeded")
            data = json.loads(raw)
            if not isinstance(data, dict) or not isinstance(data.get("elements"), list) or data.get("remark"):
                raise ValueError("Incomplete or invalid Overpass response")
            if validate:
                validate(data)
            break
        except DownloadCancelled:
            raise
        except Exception as error:             # try the next mirror
            last_error = error
    else:
        if progress:
            progress("validating", 0)
        raise RuntimeError(f"All Overpass endpoints failed: {last_error}")
    base = data.get("osm3s") if isinstance(data.get("osm3s"), dict) else {}
    meta = {"area": area_info or {"name": name},
            "bbox_south_west_north_east": list(bbox), "query": query, "endpoint": endpoint,
            "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "osm_base_utc": base.get("timestamp_osm_base"),
            "sha256": hashlib.sha256(raw).hexdigest(), "licence": LICENCE}
    if progress:
        progress("saving", len(raw))  # final cancellation checkpoint before committing
    raw_dir = Path(raw_dir)
    if replace:                      # explicit legacy CLI option; the studio never uses it
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{name}.json").write_bytes(raw)
        (raw_dir / f"{name}.meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    else:
        _write_snapshot(raw_dir, name, raw, meta)
    return meta


def store_snapshot(raw_dir: Path, name: str, raw: bytes, *, source: dict, area_info: dict | None = None,
                   bbox=None) -> dict:
    """Store an Overpass JSON snapshot that did not come from fetch_snapshot (a local file, or the conversion of
    an .osm file by bns.geospatial.osm_xml): the bytes exactly as given, with their SHA-256 and `source` (what the
    file was, its own checksum, a converter). Never overwrites: a snapshot or metadata file of that name refuses
    the call. load_snapshot reads it like a downloaded one."""
    raw_dir = Path(raw_dir)
    data_path, meta_path = raw_dir / f"{name}.json", raw_dir / f"{name}.meta.json"
    if data_path.exists() or meta_path.exists():
        raise FileExistsError(
            f"Snapshot '{name}' already exists in {raw_dir}. Snapshots are never overwritten: use a new name.")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ValueError(f"Not an Overpass JSON snapshot: {exc}") from None
    if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
        raise ValueError("Not an Overpass JSON snapshot: an object with a list of 'elements' is required.")
    base = data.get("osm3s") if isinstance(data.get("osm3s"), dict) else {}
    meta = {"area": area_info or {"name": name},
            "bbox_south_west_north_east": None if bbox is None else list(bbox), "query": None,
            "imported_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "osm_base_utc": base.get("timestamp_osm_base"), "source": source,
            "sha256": hashlib.sha256(raw).hexdigest(), "licence": LICENCE}
    _write_snapshot(raw_dir, name, raw, meta)
    return meta


def _write_snapshot(raw_dir: Path, name: str, raw: bytes, meta: dict) -> None:
    """Publish a new raw snapshot/metadata pair without replacing either existing path."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    data_path, meta_path = raw_dir / f"{name}.json", raw_dir / f"{name}.meta.json"
    if meta_path.exists():
        raise FileExistsError(meta_path)
    data_created = meta_created = False
    try:
        with open(data_path, "xb") as handle:
            data_created = True
            handle.write(raw)
        with open(meta_path, "x", encoding="utf-8") as handle:
            meta_created = True
            handle.write(json.dumps(meta, indent=2))
    except BaseException:
        if meta_created:
            meta_path.unlink(missing_ok=True)
        if data_created:
            data_path.unlink(missing_ok=True)
        raise


def reuse_snapshot(source_dir: Path, source_name: str, target_dir: Path, target_name: str,
                   area_info: dict) -> dict:
    """Copy exact verified bytes and retain source query, timestamps, extent, licence and original metadata."""
    raw = (source_dir / f"{source_name}.json").read_bytes()
    meta = json.loads((source_dir / f"{source_name}.meta.json").read_text(encoding="utf-8"))
    if hashlib.sha256(raw).hexdigest() != meta.get("sha256"):
        raise ValueError("Source snapshot checksum mismatch")
    new_meta = {**meta, "area": area_info, "reused_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "source": {"kind": "reused", "snapshot": source_name, "original_metadata": meta}}
    _write_snapshot(target_dir, target_name, raw, new_meta)
    return new_meta


def building_extent(overpass_json: dict) -> dict:
    """How many building elements a snapshot holds and the WGS84 bounds of their coordinates (west, south, east,
    north; None without coordinates): a check that a file covers the intended area before it is stored."""
    lons, lats, buildings = [], [], 0
    elements = overpass_json.get("elements", [])
    for element in elements:
        if not isinstance(element, dict) or "building" not in (element.get("tags") or {}):
            continue
        buildings += 1
        points = list(element.get("geometry") or [])
        for m in element.get("members") or []:
            points += m.get("geometry") or []
        for p in points:
            if isinstance(p, dict) and "lat" in p and "lon" in p:
                lats.append(float(p["lat"]))
                lons.append(float(p["lon"]))
    bounds = [min(lons), min(lats), max(lons), max(lats)] if lons else None
    return {"elements": len(elements), "buildings": buildings, "bounds_west_south_east_north": bounds}


def load_snapshot(raw_dir: Path, name: str) -> tuple[dict, dict]:
    """Read a stored snapshot and check it against its recorded hash."""
    data_path = Path(raw_dir) / f"{name}.json"
    meta_path = Path(raw_dir) / f"{name}.meta.json"
    if not data_path.exists() or not meta_path.exists():
        raise FileNotFoundError(
            f"No OpenStreetMap snapshot for '{name}' in {raw_dir}. "
            "Run scripts/build_dataset.py with --fetch to download one.")
    raw = data_path.read_bytes()
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError(f"Snapshot {data_path.name} does not match its recorded SHA-256.")
    return json.loads(raw), meta


# --- parsing ------------------------------------------------------------------------


def _project(geometry: list[dict], transformer: Transformer) -> list[tuple[float, float]]:
    xs, ys = transformer.transform([p["lon"] for p in geometry], [p["lat"] for p in geometry])
    return list(zip(xs, ys))


def _polygons(geometry) -> list[Polygon]:
    if geometry.is_empty:
        return []
    if geometry.geom_type == "Polygon":
        return [geometry]
    return [p for part in getattr(geometry, "geoms", []) for p in _polygons(part)]


def _rings_to_area(members: list[dict], roles: tuple[str, ...], transformer: Transformer):
    lines = [LineString(_project(m["geometry"], transformer)) for m in members
             if m.get("type") == "way" and m.get("role", "") in roles
             and len(m.get("geometry", [])) >= 2]
    if not lines:
        return None
    merged = linemerge(lines) if len(lines) > 1 else lines[0]
    polygons = list(polygonize(merged))
    return unary_union(polygons) if polygons else None


def parse_buildings(overpass_json: dict, transformer: Transformer) -> tuple[list[OsmBuilding], dict]:
    """Buildings mapped as closed ways or as multipolygon relations, in local metres.

    Anything that cannot be turned into a polygon is counted under "skipped"
    with the reason, never dropped silently.
    """
    buildings: list[OsmBuilding] = []
    skipped: Counter = Counter()
    relations = 0
    relations_missing_members = 0
    for element in overpass_json.get("elements", []):
        tags = element.get("tags", {})
        if "building" not in tags:
            continue
        kind, osm_id = element.get("type"), element.get("id")
        if kind == "way":
            points = _project(element.get("geometry", []), transformer)
            if len(points) < 4 or points[0] != points[-1]:
                skipped["way is not a closed ring"] += 1
                continue
            polygon = Polygon(points)
            if polygon.area <= 0:
                skipped["way with zero area"] += 1
                continue
            buildings.append(OsmBuilding(f"way/{osm_id}", polygon, tags))
        elif kind == "relation":
            members = element.get("members", [])
            if not any("geometry" in m for m in members):
                skipped["relation stored without member geometry"] += 1
                continue
            if any(m.get("type") == "way" and "geometry" not in m for m in members):
                relations_missing_members += 1
            outer = _rings_to_area(members, ("outer", ""), transformer)
            if outer is None:
                skipped["relation without a closed outer ring"] += 1
                continue
            inner = _rings_to_area(members, ("inner",), transformer)
            parts = _polygons(outer if inner is None else outer.difference(inner))
            if not parts:
                skipped["relation with zero area"] += 1
                continue
            relations += 1
            for index, polygon in enumerate(parts):
                suffix = "" if len(parts) == 1 else f"#{index + 1}"
                buildings.append(OsmBuilding(f"relation/{osm_id}{suffix}", polygon, tags))
        else:
            skipped[f"unsupported element type {kind}"] += 1
    report = {"buildings_read": len(buildings), "relations_read": relations,
              "relations_with_missing_members": relations_missing_members,
              "skipped": dict(skipped)}
    return buildings, report


def find_duplicates(buildings: list[OsmBuilding], min_overlap: float = 0.9) -> list[tuple[str, str]]:
    """Pairs of buildings whose footprints overlap by at least `min_overlap` of the smaller one.

    Such pairs are usually the same building mapped twice. They are reported,
    not removed: the footprint cleaner later gives overlapping ground to the
    taller of the two.
    """
    return overlapping_pairs([b.building_id for b in buildings], [b.polygon for b in buildings],
                             min_overlap)


def overlapping_pairs(ids: list[str], polygons, min_overlap: float) -> list[tuple[str, str]]:
    """Id pairs whose shapes overlap by at least `min_overlap` of the smaller area."""
    import shapely

    polygons = [shapely.make_valid(p) for p in polygons]
    if not polygons:
        return []
    tree = shapely.STRtree(polygons)
    pairs = []
    for i, j in zip(*tree.query(polygons, predicate="intersects"), strict=True):
        if i >= j:
            continue
        smaller = min(polygons[i].area, polygons[j].area)
        if smaller > 0 and polygons[i].intersection(polygons[j]).area >= min_overlap * smaller:
            pairs.append(tuple(sorted((ids[i], ids[j]))))
    return sorted(pairs)
