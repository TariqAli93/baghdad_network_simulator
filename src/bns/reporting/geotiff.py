"""GeoTIFF of one result grid in the grid's own local transverse Mercator (no dependency beyond numpy).

    write_geotiff(path, values, x0=..., y0=..., cell_size_m=..., crs=TransverseMercator.from_proj(proj))
    read_geotiff(path) -> GeoTiff(values, x0, y0, cell_size_m, crs, ...)

`values` are float32, indexed [y, x] with row 0 the southernmost row (the run convention). The file is a classic
little-endian TIFF, one uncompressed strip, SampleFormat IEEE float, rows north to south as GeoTIFF expects: the
rows are reordered, never resampled, so every float32 bit is kept (read_geotiff turns them back).

Georeferencing (GeoTIFF 1.1, OGC 19-008r4): RasterPixelIsPoint, ModelPixelScale (cell, cell, 0) and one
ModelTiepoint that ties raster point (0, ny - 1), the centre of the south-west cell, to (x0, y0). The projection is
user-defined (ProjectedCSType and Projection 32767): CT_TransverseMercator with the natural-origin latitude and
longitude of the area, scale 1, false easting and northing 0, metres, on WGS 84 (GeographicType 4326) - exactly
`+proj=tmerc +lat_0 +lon_0 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m`, the projection every scene uses
(bns.geospatial.study_area.local_transformer). Any other projection is refused, never approximated.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

# TIFF tags
IMAGE_WIDTH, IMAGE_LENGTH, BITS_PER_SAMPLE, COMPRESSION, PHOTOMETRIC = 256, 257, 258, 259, 262
IMAGE_DESCRIPTION, STRIP_OFFSETS, SAMPLES_PER_PIXEL, ROWS_PER_STRIP, STRIP_BYTE_COUNTS = 270, 273, 277, 278, 279
PLANAR_CONFIG, SOFTWARE, SAMPLE_FORMAT = 284, 305, 339
MODEL_PIXEL_SCALE, MODEL_TIEPOINT = 33550, 33922
GEO_KEY_DIRECTORY, GEO_DOUBLE_PARAMS, GEO_ASCII_PARAMS = 34735, 34736, 34737
GDAL_NODATA = 42113
# GeoKeys
GT_MODEL_TYPE, GT_RASTER_TYPE, GT_CITATION = 1024, 1025, 1026
GEOGRAPHIC_TYPE, GEOG_ANGULAR_UNITS = 2048, 2054
PROJECTED_CS_TYPE, PCS_CITATION, PROJECTION, PROJ_COORD_TRANS, PROJ_LINEAR_UNITS = 3072, 3073, 3074, 3075, 3076
PROJ_NAT_ORIGIN_LONG, PROJ_NAT_ORIGIN_LAT, PROJ_FALSE_EASTING, PROJ_FALSE_NORTHING = 3080, 3081, 3082, 3083
PROJ_SCALE_AT_NAT_ORIGIN = 3092
USER_DEFINED, CT_TRANSVERSE_MERCATOR, RASTER_PIXEL_IS_AREA, RASTER_PIXEL_IS_POINT = 32767, 1, 1, 2
_TYPES = {1: ("B", 1), 2: ("s", 1), 3: ("H", 2), 4: ("I", 4), 12: ("d", 8)}
_BYTE, _ASCII, _SHORT, _LONG, _DOUBLE = 1, 2, 3, 4, 12


@dataclass(frozen=True)
class TransverseMercator:
    """The scene projection: transverse Mercator on WGS 84, metres."""

    lat0: float
    lon0: float
    k: float = 1.0
    false_easting: float = 0.0
    false_northing: float = 0.0

    @classmethod
    def from_proj(cls, text: str) -> TransverseMercator:
        """From a PROJ string such as StudyArea.transformer() uses; ValueError for anything else."""
        params: dict[str, str] = {}
        for token in str(text).split():
            if not token.startswith("+"):
                raise ValueError(f"not a PROJ string: {text!r}")
            key, _, value = token[1:].partition("=")
            params[key] = value
        if params.get("proj") != "tmerc":
            raise ValueError(f"only the transverse Mercator of a scene is written, not {params.get('proj')!r}")
        if params.get("units", "m") != "m":
            raise ValueError(f"units must be metres, not {params.get('units')!r}")
        if params.get("datum") != "WGS84" and params.get("ellps") != "WGS84":
            raise ValueError("the datum must be WGS 84")
        extra = set(params) - {"proj", "lat_0", "lon_0", "k", "k_0", "x_0", "y_0", "datum", "ellps", "units",
                               "no_defs", "type", "towgs84"}
        if extra or params.get("towgs84", "0,0,0,0,0,0,0").strip("0,.") != "":
            raise ValueError(f"unsupported PROJ parameters: {sorted(extra) or 'towgs84'}")
        return cls(lat0=float(params.get("lat_0", 0.0)), lon0=float(params.get("lon_0", 0.0)),
                   k=float(params.get("k", params.get("k_0", 1.0))), false_easting=float(params.get("x_0", 0.0)),
                   false_northing=float(params.get("y_0", 0.0)))

    def proj_string(self) -> str:
        return (f"+proj=tmerc +lat_0={self.lat0!r} +lon_0={self.lon0!r} +k={self.k!r} +x_0={self.false_easting!r} "
                f"+y_0={self.false_northing!r} +datum=WGS84 +units=m +no_defs")


@dataclass
class GeoTiff:
    values: np.ndarray                 # float32 [y, x], row 0 southernmost
    x0: float                          # centre of cell [0, 0] (south-west), metres
    y0: float
    cell_size_m: float
    crs: TransverseMercator
    description: str = ""
    nodata: str | None = None
    geokeys: dict = field(default_factory=dict)
    tags: dict = field(default_factory=dict)

    @property
    def x_centers(self) -> np.ndarray:
        return self.x0 + self.cell_size_m * np.arange(self.values.shape[1])

    @property
    def y_centers(self) -> np.ndarray:
        return self.y0 + self.cell_size_m * np.arange(self.values.shape[0])


def geokeys(crs: TransverseMercator, citation: str) -> tuple[list[int], list[float], str]:
    """(GeoKeyDirectory, GeoDoubleParams, GeoAsciiParams) of the user-defined transverse Mercator."""
    doubles = [crs.lon0, crs.lat0, crs.false_easting, crs.false_northing, crs.k]
    gt_cit = f"{citation}|"
    pcs_cit = f"Local transverse Mercator ({crs.proj_string()})|"
    ascii_params = gt_cit + pcs_cit
    keys = [(GT_MODEL_TYPE, 0, 1, 1), (GT_RASTER_TYPE, 0, 1, RASTER_PIXEL_IS_POINT),
            (GT_CITATION, GEO_ASCII_PARAMS, len(gt_cit), 0),
            (GEOGRAPHIC_TYPE, 0, 1, 4326), (GEOG_ANGULAR_UNITS, 0, 1, 9102),
            (PROJECTED_CS_TYPE, 0, 1, USER_DEFINED), (PCS_CITATION, GEO_ASCII_PARAMS, len(pcs_cit), len(gt_cit)),
            (PROJECTION, 0, 1, USER_DEFINED), (PROJ_COORD_TRANS, 0, 1, CT_TRANSVERSE_MERCATOR),
            (PROJ_LINEAR_UNITS, 0, 1, 9001),
            (PROJ_NAT_ORIGIN_LONG, GEO_DOUBLE_PARAMS, 1, 0), (PROJ_NAT_ORIGIN_LAT, GEO_DOUBLE_PARAMS, 1, 1),
            (PROJ_FALSE_EASTING, GEO_DOUBLE_PARAMS, 1, 2), (PROJ_FALSE_NORTHING, GEO_DOUBLE_PARAMS, 1, 3),
            (PROJ_SCALE_AT_NAT_ORIGIN, GEO_DOUBLE_PARAMS, 1, 4)]
    directory = [1, 1, 0, len(keys)] + [v for k in sorted(keys) for v in k]
    return directory, doubles, ascii_params


def decode_geokeys(directory, doubles=(), ascii_params: str = "") -> dict[int, object]:
    """GeoKey -> value (int, float or text) from the three GeoTIFF tags as any reader returns them."""
    d = [int(v) for v in directory]
    doubles = [float(v) for v in (doubles if isinstance(doubles, (list, tuple)) else [doubles])]
    text = ascii_params.decode("ascii") if isinstance(ascii_params, bytes) else str(ascii_params or "")
    out: dict[int, object] = {}
    for i in range(d[3]):
        key, loc, count, value = d[4 + 4 * i: 8 + 4 * i]
        if loc == 0:
            out[key] = value
        elif loc == GEO_DOUBLE_PARAMS:
            out[key] = doubles[value] if count == 1 else tuple(doubles[value:value + count])
        elif loc == GEO_ASCII_PARAMS:
            out[key] = text[value:value + count].rstrip("|\x00")
        else:
            raise ValueError(f"GeoKey {key} stored in tag {loc}, which this reader does not decode")
    return out


def crs_from_geokeys(keys: dict) -> TransverseMercator:
    if keys.get(GT_MODEL_TYPE) != 1 or keys.get(PROJ_COORD_TRANS) != CT_TRANSVERSE_MERCATOR:
        raise ValueError("not a projected transverse Mercator GeoTIFF")
    if keys.get(PROJ_LINEAR_UNITS, 9001) != 9001 or keys.get(GEOGRAPHIC_TYPE) != 4326:
        raise ValueError("only metres on WGS 84 are read")
    return TransverseMercator(lat0=float(keys[PROJ_NAT_ORIGIN_LAT]), lon0=float(keys[PROJ_NAT_ORIGIN_LONG]),
                              k=float(keys.get(PROJ_SCALE_AT_NAT_ORIGIN, 1.0)),
                              false_easting=float(keys.get(PROJ_FALSE_EASTING, 0.0)),
                              false_northing=float(keys.get(PROJ_FALSE_NORTHING, 0.0)))


def write_geotiff(path: Path, values: np.ndarray, *, x0: float, y0: float, cell_size_m: float,
                  crs: TransverseMercator, description: str = "", nodata: str | None = "nan",
                  software: str = "Baghdad Network Simulator (bns.reporting.geotiff)") -> None:
    v = np.asarray(values)
    if v.ndim != 2 or v.dtype != np.float32:
        raise ValueError(f"a 2-D float32 grid is written as recorded, not {v.dtype} with shape {v.shape}")
    if not (float(cell_size_m) > 0 and np.isfinite(cell_size_m)):
        raise ValueError(f"cell size must be positive, not {cell_size_m}")
    ny, nx = v.shape
    pixels = np.ascontiguousarray(v[::-1]).astype("<f4").tobytes()      # north-up rows, every bit kept
    directory, doubles, ascii_params = geokeys(crs, "Baghdad Network Simulator result grid")
    entries = [(IMAGE_WIDTH, _LONG, [nx]), (IMAGE_LENGTH, _LONG, [ny]), (BITS_PER_SAMPLE, _SHORT, [32]),
               (COMPRESSION, _SHORT, [1]), (PHOTOMETRIC, _SHORT, [1]),
               (STRIP_OFFSETS, _LONG, [0]), (SAMPLES_PER_PIXEL, _SHORT, [1]), (ROWS_PER_STRIP, _LONG, [ny]),
               (STRIP_BYTE_COUNTS, _LONG, [len(pixels)]), (PLANAR_CONFIG, _SHORT, [1]), (SOFTWARE, _ASCII, software),
               (SAMPLE_FORMAT, _SHORT, [3]),
               (MODEL_PIXEL_SCALE, _DOUBLE, [float(cell_size_m), float(cell_size_m), 0.0]),
               (MODEL_TIEPOINT, _DOUBLE, [0.0, float(ny - 1), 0.0, float(x0), float(y0), 0.0]),
               (GEO_KEY_DIRECTORY, _SHORT, directory), (GEO_DOUBLE_PARAMS, _DOUBLE, doubles),
               (GEO_ASCII_PARAMS, _ASCII, ascii_params)]
    if description:
        entries.append((IMAGE_DESCRIPTION, _ASCII, description))
    if nodata is not None:
        entries.append((GDAL_NODATA, _ASCII, nodata))
    entries.sort(key=lambda e: e[0])

    def encoded(kind, value) -> bytes:
        if kind == _ASCII:
            raw = value.encode("utf-8") + b"\x00"       # ImageDescription may hold UTF-8 (label dots); keys are ASCII
            return raw
        fmt, _ = _TYPES[kind]
        return struct.pack(f"<{len(value)}{fmt}", *value)

    ifd_size = 2 + 12 * len(entries) + 4
    cursor = 8 + ifd_size
    blobs, layout = [], []
    for tag, kind, value in entries:
        raw = encoded(kind, value)
        count = len(raw) if kind == _ASCII else len(value)
        if len(raw) <= 4:
            layout.append((tag, kind, count, raw.ljust(4, b"\x00"), None))
        else:
            cursor += cursor % 2                        # word boundary
            layout.append((tag, kind, count, None, cursor))
            blobs.append((cursor, raw))
            cursor += len(raw)
    data_offset = cursor + (-cursor % 8)
    out = bytearray(b"II" + struct.pack("<HI", 42, 8))
    out += struct.pack("<H", len(entries))
    for tag, kind, count, inline, offset in layout:
        if tag == STRIP_OFFSETS:
            inline = struct.pack("<I", data_offset)
        out += struct.pack("<HHI", tag, kind, count) + (inline if inline is not None else struct.pack("<I", offset))
    out += struct.pack("<I", 0)
    for offset, raw in blobs:
        out += b"\x00" * (offset - len(out)) + raw
    out += b"\x00" * (data_offset - len(out)) + pixels
    Path(path).write_bytes(bytes(out))


def _read_tags(data: bytes) -> dict[int, object]:
    if data[:4] != b"II*\x00":
        raise ValueError("not a little-endian classic TIFF")
    (ifd,) = struct.unpack_from("<I", data, 4)
    (n,) = struct.unpack_from("<H", data, ifd)
    tags: dict[int, object] = {}
    for i in range(n):
        tag, kind, count, raw = struct.unpack_from("<HHI4s", data, ifd + 2 + 12 * i)
        if kind not in _TYPES:
            continue
        fmt, size = _TYPES[kind]
        nbytes = size * count
        blob = raw[:nbytes] if nbytes <= 4 else data[struct.unpack("<I", raw)[0]:][:nbytes]
        if kind == _ASCII:
            tags[tag] = blob.rstrip(b"\x00").decode("utf-8")
        else:
            values = struct.unpack(f"<{count}{fmt}", blob)
            tags[tag] = values[0] if count == 1 else values
    return tags


def read_geotiff(path: Path) -> GeoTiff:
    """A single-band float32 GeoTIFF with one tie point and a pixel scale (what write_geotiff writes)."""
    data = Path(path).read_bytes()
    tags = _read_tags(data)
    if tags.get(SAMPLE_FORMAT) != 3 or tags.get(BITS_PER_SAMPLE) != 32 or tags.get(COMPRESSION, 1) != 1:
        raise ValueError("only uncompressed float32 GeoTIFFs are read")
    nx, ny = int(tags[IMAGE_WIDTH]), int(tags[IMAGE_LENGTH])
    offsets = tags[STRIP_OFFSETS] if isinstance(tags[STRIP_OFFSETS], tuple) else (tags[STRIP_OFFSETS],)
    counts = tags[STRIP_BYTE_COUNTS] if isinstance(tags[STRIP_BYTE_COUNTS], tuple) else (tags[STRIP_BYTE_COUNTS],)
    raw = b"".join(data[o:o + c] for o, c in zip(offsets, counts, strict=True))
    north_up = np.frombuffer(raw, dtype="<f4", count=nx * ny).reshape(ny, nx)
    keys = decode_geokeys(tags[GEO_KEY_DIRECTORY], tags.get(GEO_DOUBLE_PARAMS, ()), tags.get(GEO_ASCII_PARAMS, ""))
    sx, sy, _ = tags[MODEL_PIXEL_SCALE]
    if sx != sy:
        raise ValueError(f"square cells expected, not {sx} x {sy}")
    i, j, _, x, y, _ = tags[MODEL_TIEPOINT][:6]
    shift = 0.5 if keys.get(GT_RASTER_TYPE, RASTER_PIXEL_IS_AREA) == RASTER_PIXEL_IS_AREA else 0.0
    x0 = x + (0 - i + shift) * sx                     # centre of column 0
    y0 = y - ((ny - 1) - j + shift) * sy               # centre of the southernmost row
    return GeoTiff(values=np.ascontiguousarray(north_up[::-1]).astype(np.float32), x0=float(x0), y0=float(y0),
                   cell_size_m=float(sx), crs=crs_from_geokeys(keys), description=str(tags.get(IMAGE_DESCRIPTION, "")),
                   nodata=tags.get(GDAL_NODATA), geokeys=keys, tags=tags)
