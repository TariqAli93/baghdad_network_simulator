"""Offline basemap of the study region, extracted once from a public PMTiles v3 build by HTTP range requests.

    uv run python -m bns_studio.tiles.prepare [--bbox W,S,E,N] [--maxzoom 15] [--source URL] [--out FILE] [--replace]

Reads the source's header and root directory (first 16 KiB), the leaf directories that cover the region, and
the tiles of every zoom level that intersect the bounding box; writes a new clustered archive and a JSON record
of what was extracted (source, build, box, zoom range, tile count, size, SHA-256). Only range requests for a
public box are sent; nothing else leaves the computer. The studio itself never contacts the internet: it serves
the prepared archive from data/tiles.

Default box: the study district (configs/study_area.yaml, tahrir_bab_al_sharqi_study: 1000 m receivers plus
150 m margin) with a 3 km context margin on every side. Default source: the newest Protomaps daily build
(https://build.protomaps.com/<YYYYMMDD>.pmtiles, listed in https://build-metadata.protomaps.dev/builds.json),
an ODbL Produced Work of OpenStreetMap; OpenStreetMap attribution is required wherever it is shown.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from bns.runtime import PROJECT_ROOT
from bns_studio.tiles.archive import (
    FIRST_FETCH,
    HEADER_LEN,
    Entry,
    FormatError,
    Header,
    compression_name,
    decode_directory,
    decompress,
    find_entry,
    tile_ids_in,
    tile_type_name,
    write_archive,
)

DEFAULT_AREA = "tahrir_bab_al_sharqi_study"
CONTEXT_MARGIN_M = 3000.0
BUILDS_INDEX = "https://build-metadata.protomaps.dev/builds.json"
BUILD_URL = "https://build.protomaps.com/{key}"
BUILD_KEY = re.compile(r"(\d{8})\.pmtiles")
ATTRIBUTION = "Basemap: Protomaps · © OpenStreetMap contributors (ODbL)"
LICENCE = "Open Database License 1.0 (ODbL): a Produced Work of OpenStreetMap data; Protomaps basemap schema"
GAP = 64 * 1024                 # tiles closer than this are fetched in one request
SPAN = 4 * 1024 * 1024          # but no request asks for more than this
MAX_DEPTH = 4                   # root and up to three levels of leaves


class PrepareError(RuntimeError):
    pass


def default_bbox(root: Path = PROJECT_ROOT, area: str = DEFAULT_AREA,
                 margin_m: float = CONTEXT_MARGIN_M) -> tuple[float, float, float, float]:
    """(W, S, E, N) of the area's clip box (receivers + margin) widened by margin_m, through its local projection."""
    from bns.geospatial.study_area import load_study_areas

    areas = load_study_areas(Path(root) / "configs" / "study_area.yaml")
    if area not in areas:
        raise PrepareError(f"No study area {area!r} in configs/study_area.yaml")
    south, west, north, east = areas[area].bbox_degrees(pad_m=margin_m)
    return (round(west, 6), round(south, 6), round(east, 6), round(north, 6))


def parse_bbox(text: str) -> tuple[float, float, float, float]:
    try:
        w, s, e, n = (float(v) for v in text.split(","))
    except ValueError as exc:
        raise PrepareError("--bbox needs four numbers: W,S,E,N in degrees") from exc
    if not (-180 <= w < e <= 180 and -85.06 <= s < n <= 85.06):
        raise PrepareError(f"Not a valid W,S,E,N box: {text}")
    return w, s, e, n


class Remote:
    """Range reads of one remote archive; every response must be a 206 of exactly the requested bytes, and the
    archive must not change (same ETag) while it is read."""

    def __init__(self, client, url: str):
        self.client, self.url = client, url
        self.etag: str | None = None
        self.size: int | None = None
        self.requests = 0
        self.downloaded = 0
        self.lock = threading.Lock()                # requests run in a small thread pool

    def get(self, offset: int, length: int) -> bytes:
        if length <= 0:
            return b""
        end = offset + length - 1
        with self.client.stream("GET", self.url, headers={"Range": f"bytes={offset}-{end}"}) as r:
            with self.lock:
                self.requests += 1
            if r.status_code != 206:
                # a server that ignores Range would send the whole archive (about 140 GB): never read that body
                raise PrepareError(f"{self.url} answered {r.status_code} to a range request (206 expected)")
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", r.headers.get("content-range", ""))
            if not match or int(match[1]) != offset or int(match[2]) > end:
                raise PrepareError(f"Unexpected Content-Range {r.headers.get('content-range')!r}")
            etag = r.headers.get("etag")
            with self.lock:
                if self.requests == 1:
                    self.etag = etag
                    self.size = int(match[3]) if match[3] != "*" else None
                elif etag != self.etag:
                    raise PrepareError("The source archive changed while it was read (different ETag); run again")
            body = b"".join(r.iter_bytes())
        if len(body) != int(match[2]) - offset + 1:
            raise PrepareError("Response body does not match its Content-Range")
        with self.lock:
            self.downloaded += len(body)
        return body


@dataclass
class Extract:
    header: Header
    metadata: dict
    tiles: list[tuple[int, bytes]]
    missing: int
    max_zoom: int
    requests: int
    downloaded: int
    etag: str | None
    source_bytes: int | None


def extract(client, url: str, bbox: tuple[float, float, float, float], min_zoom: int = 0, max_zoom: int = 15,
            workers: int = 4) -> Extract:
    remote = Remote(client, url)
    first = remote.get(0, FIRST_FETCH)
    header = Header.parse(first[:HEADER_LEN])
    if header.root_offset + header.root_length > len(first):
        raise FormatError("root directory is not inside the first 16 KiB")
    root = decode_directory(decompress(first[header.root_offset:header.root_offset + header.root_length],
                                       header.internal_compression))
    metadata = json.loads(decompress(remote.get(header.metadata_offset, header.metadata_length),
                                     header.internal_compression) or b"{}")
    top = min(max_zoom, header.max_zoom)
    bottom = max(min_zoom, header.min_zoom)
    if bottom > top:
        raise PrepareError(f"The source has zoom levels {header.min_zoom}-{header.max_zoom} only")
    wanted = tile_ids_in(bbox, bottom, top)

    def leaf(key: tuple[int, int]) -> list[Entry]:
        offset, length = key
        directory = decode_directory(decompress(remote.get(header.leaf_offset + offset, length),
                                                header.internal_compression))
        if not directory:
            raise FormatError("empty leaf directory")
        return directory

    found: dict[int, Entry] = {}
    missing = 0
    pending: dict[int, list[Entry]] = dict.fromkeys(wanted, root)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for _depth in range(MAX_DEPTH):
            needs: dict[tuple[int, int], list[int]] = {}
            for tile_id, directory in pending.items():
                entry = find_entry(directory, tile_id)
                if entry is None:
                    missing += 1
                elif entry.run_length > 0:
                    found[tile_id] = entry
                else:
                    needs.setdefault((entry.offset, entry.length), []).append(tile_id)
            if not needs:
                pending = {}
                break
            leaves = dict(zip(needs, pool.map(leaf, list(needs)), strict=True))
            pending = {tile_id: leaves[key] for key, ids in needs.items() for tile_id in ids}
        if pending:
            raise FormatError("directories nested deeper than the specification allows")

        # fetch every distinct content once, neighbouring contents in one request
        contents = sorted({(e.offset, e.length) for e in found.values()})
        spans: list[list[tuple[int, int]]] = []
        for offset, length in contents:
            if spans:
                start = spans[-1][0][0]
                end = spans[-1][-1][0] + spans[-1][-1][1]
                if offset - end <= GAP and offset + length - start <= SPAN:
                    spans[-1].append((offset, length))
                    continue
            spans.append([(offset, length)])

        def fetch(span: list[tuple[int, int]]) -> dict[tuple[int, int], bytes]:
            start = span[0][0]
            stop = max(o + n for o, n in span)
            body = remote.get(header.tile_data_offset + start, stop - start)
            return {(o, n): body[o - start:o - start + n] for o, n in span}

        data: dict[tuple[int, int], bytes] = {}
        for part in pool.map(fetch, spans):
            data.update(part)
    tiles = [(tile_id, data[(found[tile_id].offset, found[tile_id].length)]) for tile_id in sorted(found)]
    return Extract(header, metadata, tiles, missing, top, remote.requests, remote.downloaded, remote.etag,
                   remote.size)


def latest_build(client) -> tuple[str, dict]:
    """(key, record) of the newest build in the Protomaps build index."""
    r = client.get(BUILDS_INDEX)
    r.raise_for_status()
    builds = [b for b in r.json() if BUILD_KEY.fullmatch(str(b.get("key", "")))]
    if not builds:
        raise PrepareError("The Protomaps build index lists no builds")
    newest = max(builds, key=lambda b: b["key"])
    return newest["key"], newest


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _place(tmp: Path, path: Path, replace: bool) -> None:
    """Move the finished `tmp` to `path`: replaced only when `replace` (the command line's --replace); otherwise a
    hard link that refuses an existing target, so a file that appeared meanwhile is never replaced."""
    try:
        if replace:
            os.replace(tmp, path)
            return
        try:
            os.link(tmp, path)
        except FileExistsError:
            raise PrepareError(f"{path.name} appeared meanwhile; it is never replaced") from None
        except OSError:                                  # no hard links on this volume: an exclusive copy
            try:
                with open(path, "xb") as out, open(tmp, "rb") as f:
                    while chunk := f.read(1 << 20):
                        out.write(chunk)
            except FileExistsError:
                raise PrepareError(f"{path.name} appeared meanwhile; it is never replaced") from None
    finally:
        tmp.unlink(missing_ok=True)


def _write_json(path: Path, value: dict, replace: bool = True) -> None:
    partial = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.partial")
    partial.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _place(partial, path, replace)


def prepare(out: Path, bbox: tuple[float, float, float, float], url: str, *, client, max_zoom: int = 15,
            min_zoom: int = 0, bbox_basis: str = "", build: dict | None = None, workers: int = 4,
            replace: bool = False) -> dict:
    """Extract, write the archive and its record (out + '.json'); returns the record. Both are written next to
    their targets and linked into place: an existing archive or record (or one that appears meanwhile) is never
    replaced unless `replace` (the command line's explicit --replace)."""
    out = Path(out)
    record_path = out.with_name(out.name + ".json")
    if not replace and (out.exists() or record_path.exists()):
        raise PrepareError(f"{out.name} exists; it is never replaced")
    t0 = time.perf_counter()
    ex = extract(client, url, bbox, min_zoom=min_zoom, max_zoom=max_zoom, workers=workers)
    if not ex.tiles:
        raise PrepareError("The source holds no tile inside the box")
    seconds_fetch = time.perf_counter() - t0
    created = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    key = BUILD_KEY.search(url)
    record_source = {
        "url": url,
        "build": key[1] if key else None,
        "build_date": f"{key[1][:4]}-{key[1][4:6]}-{key[1][6:]}" if key else None,
        "schema_version": str(ex.metadata.get("version", "")) or None,
        "name": ex.metadata.get("name"),
        "osm_replication_time": ex.metadata.get("planetiler:osm:osmosisreplicationtime"),
        "etag": ex.etag,
        "bytes": ex.source_bytes,
        "index_record": build,
    }
    metadata = dict(ex.metadata)
    metadata["bns_studio:extract"] = {"source": url, "bbox": list(bbox), "min_zoom": min_zoom, "max_zoom": ex.max_zoom,
                                      "created": created}
    w, s, e, n = bbox
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.{uuid.uuid4().hex[:8]}.writing")
    try:
        stats = write_archive(tmp, ex.tiles, tile_type=ex.header.tile_type,
                              tile_compression=ex.header.tile_compression, metadata=metadata, bounds=bbox,
                              center=((w + e) / 2, (s + n) / 2, min(14, ex.max_zoom)))
        size, digest = tmp.stat().st_size, sha256_file(tmp)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    record = {
        "archive": out.name,
        "bytes": size,
        "sha256": digest,
        "source": record_source,
        "bbox": list(bbox),
        "bbox_basis": bbox_basis,
        "min_zoom": min_zoom,
        "max_zoom": ex.max_zoom,
        "requested_max_zoom": max_zoom,
        "tile_type": tile_type_name(ex.header.tile_type),
        "tile_compression": compression_name(ex.header.tile_compression),
        "tiles": {"addressed": stats.addressed_tiles, "entries": stats.tile_entries,
                  "contents": stats.tile_contents, "missing_in_source": ex.missing,
                  "leaf_directories": stats.leaf_directories},
        "schema": "protomaps-basemap",
        "licence": LICENCE,
        "attribution": ATTRIBUTION,
        "prepared": {"at": created, "tool": "bns_studio.tiles.prepare", "requests": ex.requests,
                     "downloaded_bytes": ex.downloaded, "extract_seconds": round(seconds_fetch, 2),
                     "total_seconds": round(time.perf_counter() - t0, 2)},
    }
    _place(tmp, out, replace)
    try:
        _write_json(record_path, record, replace)
    except BaseException:
        out.unlink(missing_ok=True)                      # the archive just linked is this call's own
        raise
    return record


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bns_studio.tiles.prepare", description=__doc__.split("\n\n")[0])
    ap.add_argument("--bbox", help="W,S,E,N in degrees (default: the study district plus a 3 km context margin)")
    ap.add_argument("--area", default=DEFAULT_AREA, help="study area of the default box")
    ap.add_argument("--margin-m", type=float, default=CONTEXT_MARGIN_M, help="context margin of the default box")
    ap.add_argument("--minzoom", type=int, default=0)
    ap.add_argument("--maxzoom", type=int, default=15, help="highest zoom to extract (capped at the source's)")
    ap.add_argument("--source", help="PMTiles v3 URL (default: the newest Protomaps daily build)")
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "data" / "tiles" / "baghdad.pmtiles")
    ap.add_argument("--replace", action="store_true", help="replace an existing archive of the same name")
    ap.add_argument("--workers", type=int, default=4, help="parallel range requests (at most 8)")
    args = ap.parse_args(argv)

    import httpx

    try:
        bbox = parse_bbox(args.bbox) if args.bbox else default_bbox(area=args.area, margin_m=args.margin_m)
        basis = (f"--bbox {args.bbox}" if args.bbox else
                 f"{args.area} clip box (receiver area + margin, configs/study_area.yaml) + {args.margin_m:g} m")
        if args.out.exists() and not args.replace:
            raise PrepareError(f"{args.out} exists; pass --replace to rebuild it")
        if not 0 <= args.minzoom <= args.maxzoom <= 22:
            raise PrepareError("zoom levels must satisfy 0 <= minzoom <= maxzoom <= 22")
        headers = {"User-Agent": "bns-studio-tiles-prepare (one-time offline extract of a study region)"}
        with httpx.Client(timeout=httpx.Timeout(60.0, connect=20.0), headers=headers, follow_redirects=False,
                          limits=httpx.Limits(max_connections=8)) as client:
            build = None
            url = args.source
            if not url:
                key, build = latest_build(client)
                url = BUILD_URL.format(key=key)
            print(f"Source {url}\nBox {bbox} (W,S,E,N; {basis})\nZoom {args.minzoom}-{args.maxzoom}")
            record = prepare(args.out, bbox, url, client=client, max_zoom=args.maxzoom, min_zoom=args.minzoom,
                             bbox_basis=basis, build=build, workers=max(1, min(8, args.workers)),
                             replace=args.replace)
    except (PrepareError, FormatError, httpx.HTTPError) as exc:
        print(f"Tile preparation failed: {exc}", file=sys.stderr)
        return 1
    except PermissionError as exc:
        print(f"Cannot replace {args.out} (in use by the studio server?): {exc}", file=sys.stderr)
        return 1
    t = record["tiles"]
    print(f"Wrote {args.out} ({record['bytes']:,} bytes, {t['addressed']} tiles, zoom {record['min_zoom']}-"
          f"{record['max_zoom']}, {record['prepared']['requests']} requests, "
          f"{record['prepared']['extract_seconds']} s)\nSHA-256 {record['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
