"""Stations from a file: CSV, GeoJSON points and KML placemarks, placed by the core (bns.app.workspace.place).

    read_points(raw, "csv" | "geojson" | "kml") -> [ImportPoint]      the file, read safely (size and row limits)
    place_points(ctx, points, template, stations, to_local) -> [ImportRow]   each point placed by the core

Nothing here decides where a station may stand: every point goes through ws.place, so a point on a roof becomes the
roof's rooftop station (antenna = roof + mast), a monument is refused, and open ground needs an antenna height
(hypothetical station). Refused rows keep the core's reason code (outside, monument, rooftop_only, height_needed) or
the reader's (missing_coordinates, not_a_number, out_of_range, not_a_point, bad_properties, bad_height, duplicate).

CSV (documented format, UTF-8, a byte-order mark allowed, comma or semicolon separated, lines starting with # are
comments, a header row naming the columns, case-insensitive):
    name        optional label of the row
    lon, lat    WGS 84 degrees            } exactly one of the two pairs
    x, y        scene metres (east, north of the area centre, the area's local transverse Mercator)
    height_m    optional antenna height above ground, used only for a station on open ground (hypothetical)
GeoJSON (RFC 7946): Point features (or a bare Point / Feature); [lon, lat] in WGS 84; properties name, height_m. A
z coordinate is an elevation, never an antenna height, and is ignored.
KML 2.2: Placemarks with a Point; <name>; ExtendedData Data name="height_m". The altitude of a coordinate is
ignored (KML altitudes are above sea level or ground by altitudeMode, not antenna heights). A document type or
entity declaration is refused before anything is parsed (no entity expansion, no external entity); KMZ is not read.
"""

from __future__ import annotations

import csv
import io
import json
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace
from xml.parsers import expat

from bns.app import workspace as ws

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 500
FORMATS = ("csv", "geojson", "kml")
DUPLICATE_M = 0.5                    # two open-ground stations closer than this are the same point


class StationImportError(ValueError):
    """The file cannot be read at all. `code`: format, too_large, too_many_rows, empty, not_utf8, columns,
    not_geojson, not_kml, declaration."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ImportPoint:
    index: int                        # 1-based row, feature or placemark number
    name: str
    lon: float | None = None
    lat: float | None = None
    x: float | None = None
    y: float | None = None
    height_m: float | None = None
    code: str | None = None           # why the row cannot be placed (None: readable)
    message: str = ""


@dataclass(frozen=True)
class ImportRow:
    index: int
    name: str
    station: ws.Station | None
    code: str | None = None
    message: str = ""
    values: dict = field(default_factory=dict)


def _number(text) -> float | None:
    if text is None or (isinstance(text, str) and not text.strip()):
        return None
    return float(text)


def _point(index: int, name: str, *, lon=None, lat=None, x=None, y=None, height=None) -> ImportPoint:
    """One readable point or the reason it is not."""
    pair = (lon, lat) if lon is not None or lat is not None else (x, y)
    if pair[0] in (None, "") or pair[1] in (None, ""):
        return ImportPoint(index, name, code="missing_coordinates", message="a coordinate is empty")
    try:
        a, b = _number(pair[0]), _number(pair[1])
        h = _number(height)
    except (TypeError, ValueError):
        return ImportPoint(index, name, code="not_a_number", message="a value is not a number")
    if a is None or b is None:
        return ImportPoint(index, name, code="missing_coordinates", message="a coordinate is empty")
    if not (math.isfinite(a) and math.isfinite(b)):
        return ImportPoint(index, name, code="out_of_range", message="a coordinate is not finite")
    if h is not None and not (math.isfinite(h) and h > 0):
        return ImportPoint(index, name, code="bad_height", message="height_m must be a positive number")
    if lon is not None or lat is not None:
        if not (-180 <= a <= 180 and -90 <= b <= 90):
            return ImportPoint(index, name, code="out_of_range", message=f"({a}, {b}) is not a longitude/latitude")
        return ImportPoint(index, name, lon=a, lat=b, height_m=h)
    return ImportPoint(index, name, x=a, y=b, height_m=h)


def _text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise StationImportError("not_utf8", "The file is not UTF-8 text") from exc


def _csv(raw: bytes) -> list[ImportPoint]:
    text = _text(raw)
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines:
        raise StationImportError("empty", "The file holds no rows")
    delimiter = ";" if lines[0].count(";") > lines[0].count(",") else ","
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    header = [h.strip().lower() for h in next(reader)]
    geo, local = {"lon", "lat"} <= set(header), {"x", "y"} <= set(header)
    if geo == local:
        raise StationImportError("columns", "The header needs exactly one coordinate pair: lon,lat or x,y")
    col = {h: i for i, h in enumerate(header)}
    out = []
    for n, cells in enumerate(reader, start=1):
        if n > MAX_ROWS:
            raise StationImportError("too_many_rows", f"At most {MAX_ROWS} stations per file")

        row = {h: cells[i].strip() for h, i in col.items() if i < len(cells)}
        name = row.get("name") or f"row {n}"
        if geo:
            out.append(_point(n, name, lon=row.get("lon"), lat=row.get("lat"), height=row.get("height_m")))
        else:
            out.append(_point(n, name, x=row.get("x"), y=row.get("y"), height=row.get("height_m")))
    return out


def _geojson(raw: bytes) -> list[ImportPoint]:
    try:
        doc = json.loads(_text(raw))
    except ValueError as exc:
        raise StationImportError("not_geojson", f"Not JSON: {exc}") from None
    if not isinstance(doc, dict):
        raise StationImportError("not_geojson", "Not a GeoJSON object")
    if doc.get("type") == "FeatureCollection":
        features = doc.get("features")
    elif doc.get("type") == "Feature":
        features = [doc]
    elif doc.get("type") == "Point":
        features = [{"type": "Feature", "geometry": doc, "properties": {}}]
    else:
        raise StationImportError("not_geojson", "Expected a FeatureCollection, a Feature or a Point")
    if not isinstance(features, list):
        raise StationImportError("not_geojson", "features must be a list")
    if len(features) > MAX_ROWS:
        raise StationImportError("too_many_rows", f"At most {MAX_ROWS} stations per file")
    out = []
    for n, f in enumerate(features, start=1):
        props = (f.get("properties") or {}) if isinstance(f, dict) else {}
        if not isinstance(props, dict):                      # properties: [1], "x", 7: a reason on the row
            out.append(ImportPoint(n, f"feature {n}", code="bad_properties",
                                   message="a feature's properties must be an object"))
            continue
        name = str(props.get("name") or f"feature {n}")[:120]
        geom = f.get("geometry") if isinstance(f, dict) else None
        if not isinstance(geom, dict) or geom.get("type") != "Point":
            out.append(ImportPoint(n, name, code="not_a_point", message="only Point geometries are stations"))
            continue
        c = geom.get("coordinates")
        if not isinstance(c, list) or len(c) < 2:
            out.append(ImportPoint(n, name, code="missing_coordinates", message="a Point needs [lon, lat]"))
            continue
        out.append(_point(n, name, lon=c[0], lat=c[1], height=props.get("height_m")))
    return out


def _refuse_declarations(raw: bytes) -> None:
    """The bns.geospatial.osm_xml approach: expat stops at any document type or entity declaration."""

    def refuse(*_args):
        raise StationImportError("declaration", "The file declares a document type or entities; plain KML only")

    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.UnparsedEntityDeclHandler = refuse
    parser.NotationDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    try:
        parser.Parse(raw, True)
    except expat.ExpatError as exc:
        raise StationImportError("not_kml", f"Not readable as XML: {exc}") from None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _kml(raw: bytes) -> list[ImportPoint]:
    _refuse_declarations(raw)
    root = ET.fromstring(raw)
    if _local(root.tag) != "kml":
        raise StationImportError("not_kml", "The document is not KML")
    placemarks = [e for e in root.iter() if _local(e.tag) == "Placemark"]
    if len(placemarks) > MAX_ROWS:
        raise StationImportError("too_many_rows", f"At most {MAX_ROWS} stations per file")
    out = []
    for n, pm in enumerate(placemarks, start=1):
        children = {_local(c.tag): c for c in pm}
        name = " ".join((children["name"].text or "").split())[:120] if "name" in children else ""
        name = name or f"placemark {n}"
        height = None
        for d in pm.iter():
            if _local(d.tag) == "Data" and d.get("name") == "height_m":
                value = next((v for v in d if _local(v.tag) == "value"), None)
                height = (value.text or "").strip() if value is not None else None
        point = next((e for e in pm.iter() if _local(e.tag) == "Point"), None)
        if point is None:
            out.append(ImportPoint(n, name, code="not_a_point", message="only Point placemarks are stations"))
            continue
        coords = next((e for e in point if _local(e.tag) == "coordinates"), None)
        parts = [p.strip() for p in ((coords.text or "") if coords is not None else "").strip().split(",")]
        if len(parts) < 2 or not parts[0] or not parts[1]:
            out.append(ImportPoint(n, name, code="missing_coordinates", message="a Point needs lon,lat"))
            continue
        out.append(_point(n, name, lon=parts[0], lat=parts[1], height=height))
    return out


def read_points(raw: bytes, fmt: str) -> list[ImportPoint]:
    if fmt not in FORMATS:
        raise StationImportError("format", f"Station files are {', '.join(FORMATS)}, not {fmt!r}")
    if len(raw) > MAX_BYTES:
        raise StationImportError("too_large", f"A station file is limited to {MAX_BYTES // (1024 * 1024)} MiB")
    if not raw.strip():
        raise StationImportError("empty", "The file is empty")
    return {"csv": _csv, "geojson": _geojson, "kml": _kml}[fmt](raw)


def _duplicate(s: ws.Station, others: list[ws.Station]) -> ws.Station | None:
    for o in others:
        if s.mount == ws.ROOFTOP and o.mount == ws.ROOFTOP and s.building_id == o.building_id:
            return o
        if s.mount == ws.HYPOTHETICAL and o.mount == ws.HYPOTHETICAL and math.hypot(s.x - o.x, s.y - o.y) < DUPLICATE_M:
            return o
    return None


def place_points(ctx: ws.Context, points: list[ImportPoint], template: ws.StationTemplate,
                 stations: list[ws.Station], to_local) -> list[ImportRow]:
    """Each readable point placed by ws.place after the stations already there and the rows placed before it; a
    point on a roof that already has a station (or on the same open-ground point) is a duplicate.
    `to_local(lon, lat) -> (x, y)` is the area's projection."""
    placed: list[ws.Station] = list(stations)
    out = []
    for p in points:
        if p.code is not None:
            out.append(ImportRow(p.index, p.name, None, p.code, p.message))
            continue
        x, y = (p.x, p.y) if p.x is not None else to_local(p.lon, p.lat)
        t = template if p.height_m is None else replace(template, hypothetical_height_m=p.height_m)
        try:
            s = ws.place(ctx, float(x), float(y), t, placed)
        except ws.PlacementError as exc:
            out.append(ImportRow(p.index, p.name, None, exc.code, str(exc), dict(exc.values)))
            continue
        twin = _duplicate(s, placed)
        if twin is not None:
            out.append(ImportRow(p.index, p.name, None, "duplicate", f"the same place as station {twin.station_id}",
                                 {"station": twin.station_id}))
            continue
        placed.append(s)
        out.append(ImportRow(p.index, p.name, s))
    return out
