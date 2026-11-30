"""Shared helpers of the read-only routers: identifiers, safe paths, file caches, the area projection.

Every file is read, never written. Loads are cached under a key that includes the file's modification
time and size, so a changed file is read again and an unchanged one costs a stat. Cached objects are
shared between requests: callers never mutate them.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import warnings
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from fastapi import Request, Response
from pydantic import BaseModel

from bns.geospatial.study_area import StudyArea, area_entries, local_transformer, study_area_from_entry
from bns.storage import for_root
from bns_studio.errors import ApiError

# identifiers as they occur on disk; anything else is answered 404 before a path is built
AREA_ID = re.compile(r"[a-z0-9][a-z0-9_]{0,63}")
VARIANT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}")
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,255}")
EXPERIMENT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
CARRIER_ID = re.compile(r"[a-z0-9][a-z0-9_.]{0,95}")          # nr_3500, nr_3500.f3550b100, generation_5g
LAYER_ID = re.compile(r"[a-z0-9][a-z0-9_]{0,63}")
BUILDING_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_:./-]{0,127}")   # way/123, 3d_globfp/rec/585597


def root(request: Request) -> Path:
    return Path(request.app.state.settings.root)


def not_found(what: str, value: str) -> ApiError:
    return ApiError(404, "not_found", f"No {what} {value!r}")


def checked(value: str, pattern: re.Pattern, what: str) -> str:
    """The identifier, or 404 when it does not match its pattern or contains '..'."""
    if not pattern.fullmatch(value) or ".." in value:
        raise not_found(what, value)
    return value


def child(base: Path, name: str, what: str) -> Path:
    """base/name, only when it resolves to a direct child of base (no traversal, no link out of it)."""
    path = (base / name).resolve()
    if path.parent != base.resolve():
        raise not_found(what, name)
    return path


# ---------------------------------------------------------------- file caches (mtime-keyed)
def stamp(path: Path) -> tuple[str, int, int]:
    st = Path(path).stat()
    return str(path), st.st_mtime_ns, st.st_size


@lru_cache(maxsize=256)
def _json(path: str, mtime_ns: int, size: int) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


@lru_cache(maxsize=64)
def _yaml(path: str, mtime_ns: int, size: int) -> Any:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def read_json(path: Path) -> Any:
    """Parsed JSON (shared, never mutate). FileNotFoundError when missing."""
    return _json(*stamp(path))


def read_yaml(path: Path) -> Any:
    return _yaml(*stamp(path))


def signature(paths) -> tuple:
    """A cache key part for a set of files (path, mtime, size of each that exists)."""
    out = []
    for p in sorted(paths):
        try:
            out.append(stamp(p))
        except OSError:
            continue
    return tuple(out)


class KeyedCache:
    """A small thread-safe LRU for values whose key carries the inputs' modification times."""

    def __init__(self, size: int = 32):
        self.size, self.items, self.lock = size, {}, threading.Lock()

    def get(self, key, compute):
        with self.lock:
            if key in self.items:
                value = self.items.pop(key)
                self.items[key] = value
                return value
        value = compute()
        with self.lock:
            self.items[key] = value
            while len(self.items) > self.size:
                self.items.pop(next(iter(self.items)))
        return value


# ---------------------------------------------------------------- study areas and the local projection
def _area_stamps(base: Path) -> tuple:
    """The study-area files of the workspace of `base` (research configuration, then user areas) with their stamps;
    a missing file is part of the key too (the user file appears with the first area a user creates)."""
    out = []
    for p in for_root(base).area_configs:
        try:
            out.append(stamp(p))
        except OSError:
            out.append((str(p), -1, -1))
    return tuple(out)


@lru_cache(maxsize=8)
def _entries(stamps: tuple) -> dict[str, dict]:
    return area_entries(Path(p) for p, _, size in stamps if size >= 0)


@lru_cache(maxsize=4)
def _areas(stamps: tuple) -> dict[str, StudyArea]:
    return {name: study_area_from_entry(name, entry) for name, entry in _entries(stamps).items()}


def study_areas(base: Path) -> dict[str, StudyArea]:
    return _areas(_area_stamps(Path(base)))


def area_config(base: Path, name: str) -> dict:
    """The raw entry of a study area (fields StudyArea does not keep, e.g. primary_variant)."""
    return _entries(_area_stamps(Path(base))).get(name) or {}


def study_area(base: Path, name: str) -> StudyArea:
    area = study_areas(base).get(name)
    if area is None:
        raise not_found("study area", name)
    return area


_PROJ = threading.Lock()


@lru_cache(maxsize=16)
def _transformer(lat0: float, lon0: float):
    return local_transformer(lat0, lon0)      # the definition StudyArea.transformer() uses


def proj_string(area: StudyArea) -> str:
    """PROJ string of the area's local transverse Mercator (exact for tmerc; pyproj warns about PROJ strings
    in general, not for this projection)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        text = _transformer(area.center_lat, area.center_lon).target_crs.to_proj4()
    return text.replace(" +type=crs", "")


def to_wgs84(area: StudyArea, xs, ys) -> list[tuple[float, float]]:
    """Local scene metres (x east, y north) -> [(lon, lat)] through the area's transverse Mercator."""
    xs, ys = list(map(float, xs)), list(map(float, ys))
    if not xs:
        return []
    with _PROJ:                                  # pyproj transformers are not shared across threads unguarded
        lon, lat = _transformer(area.center_lat, area.center_lon).transform(xs, ys, direction="INVERSE")
    lon, lat = (lon, lat) if isinstance(lon, (list, tuple)) else (list(lon), list(lat))
    return [(float(a), float(b)) for a, b in zip(lon, lat, strict=True)]


def densified_box(minx: float, miny: float, maxx: float, maxy: float, per_side: int = 16):
    """Ring of a local-metre rectangle, counter-clockwise from the south-west corner, `per_side` points a side."""
    xs, ys = [], []
    for k in range(per_side):                    # south side, west -> east
        xs.append(minx + (maxx - minx) * k / per_side)
        ys.append(miny)
    for k in range(per_side):                    # east side, south -> north
        xs.append(maxx)
        ys.append(miny + (maxy - miny) * k / per_side)
    for k in range(per_side):                    # north side, east -> west
        xs.append(maxx - (maxx - minx) * k / per_side)
        ys.append(maxy)
    for k in range(per_side):                    # west side, north -> south
        xs.append(minx)
        ys.append(maxy - (maxy - miny) * k / per_side)
    xs.append(minx)
    ys.append(miny)
    return xs, ys


# ---------------------------------------------------------------- shared response models and helpers
class GeoJsonPolygon(BaseModel):
    type: str = "Polygon"
    coordinates: list[list[list[float]]]


class ClassificationOut(BaseModel):
    """bns.analysis.classification.Classification: three separate states and the result class."""

    configuration: str
    dataset: str
    validation: str
    result: str
    label: str
    details: str
    deviations: list[str]
    placement: str
    validation_scope: str


def classification_out(c) -> ClassificationOut:
    return ClassificationOut(configuration=c.configuration, dataset=c.dataset, validation=c.validation,
                             result=c.result, label=c.label, details=c.details, deviations=list(c.deviations),
                             placement=c.placement, validation_scope=c.validation_scope)


def finite(obj: Any, path: str = "$", replaced: list[str] | None = None) -> tuple[Any, list[str]]:
    """A copy with non-finite floats (Infinity, NaN: not JSON) replaced by null, and where that happened."""
    replaced = [] if replaced is None else replaced
    if isinstance(obj, float) and not math.isfinite(obj):
        replaced.append(f"{path} = {obj}")
        return None, replaced
    if isinstance(obj, dict):
        return {k: finite(v, f"{path}.{k}", replaced)[0] for k, v in obj.items()}, replaced
    if isinstance(obj, (list, tuple)):
        return [finite(v, f"{path}[{i}]", replaced)[0] for i, v in enumerate(obj)], replaced
    return obj, replaced


def json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def etagged(request: Request, body: bytes, media_type: str = "application/json",
            cache_control: str = "no-cache", headers: dict | None = None) -> Response:
    """The body with a strong ETag; 304 when the browser already holds exactly these bytes."""
    tag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
    common = {"ETag": tag, "Cache-Control": cache_control, **(headers or {})}
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=common)
    return Response(content=body, media_type=media_type, headers=common)


def as_text(value) -> str:
    """YAML dates and other scalars as text (approval dates parse as datetime.date)."""
    return value.isoformat() if hasattr(value, "isoformat") else str(value)
