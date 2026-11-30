"""Study areas created in the studio: proposal and creation, OSM snapshots, observations, the worklist.

Nothing scientific is computed here. The rectangle of a drawn outline comes from bns.geospatial.area_outline,
snapshots are stored through bns.geospatial.osm_source (and osm_xml for .osm files), observations are validated
by bns.geospatial.heights.validate_observation and exported with heights.write_observations_csv, the worklist
status is bns.geospatial.pipeline.observation_status. Scenes are built by scripts/build_dataset.py
(services/dataset_builds.py).

Every function takes the repository root, so tests run on a temporary copy (configs, raw data, scripts). No path
is ever built from a request: area names, building ids and observation ids are checked against patterns and
against the configuration, the database or a listing first.

configs/study_area.yaml stays the core's single source of study areas. A new area is appended to its `areas`
mapping as text (comments and every other entry are kept byte for byte). The new text is parsed and verified in
memory first (it must load through bns.geospatial.study_area.load_study_areas and leave every earlier entry
unchanged); only then is a copy of the old file put into outputs/studio/backups/ and the new file written
atomically (temporary file in configs/, os.replace, retried on a Windows sharing violation), and only if the file
still holds the bytes that were read. Writers are serialised across processes by an OS lock on
outputs/studio/locks/study_area.yaml.lock (released by the operating system when its process ends). Existing
entries are never changed or deleted; names and descriptions with non-printable characters are refused.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml
from shapely.geometry import Polygon
from shapely.geometry import box as shapely_box
from sqlalchemy import select
from sqlalchemy.orm import Session

from bns.geospatial import area_outline as ao
from bns.geospatial import heights as ht
from bns.geospatial import osm_source, osm_xml, pipeline
from bns.geospatial.study_area import StudyArea, area_entries, load_area_configs, load_study_areas, local_transformer
from bns.storage import for_root
from bns_studio.database import Database
from bns_studio.database import models as m
from bns_studio.database.events import publish
from bns_studio.errors import ApiError

# ------------------------------------------------------------------ names, limits (docs/assumptions.md section 13)
NAME = re.compile(r"[a-z][a-z0-9_]{2,47}")
RESERVED_NAMES = frozenset({"builds", "proposal"})          # path segments of /api/v1/study-areas
# Windows device names: a folder data/scenes/nul cannot hold files (also with an extension: nul.txt)
WINDOWS_DEVICES = frozenset({"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in "0123456789¹²³"),
                             *(f"LPT{i}" for i in "0123456789¹²³")})
OBSERVATION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ROLE = "provisional study area"

MIN_SIDE_M = 100.0             # a side shorter than ten 10 m cells is refused
MAX_SIDE_M = 4000.0            # refused beyond (the largest area is 4 km², see MAX_KM2)
MAX_KM2 = 4.0                  # geometry.py's proposed maximum, enforced as a refusal for areas the studio creates
PROPOSED_MIN_KM2 = 0.25        # geometry.py's proposed minimum: a warning
MEASURED_KM2 = 1.0             # benchmarks and convergence were measured on the 1 km² study area
MARGIN_MIN_M, MARGIN_MAX_M = 0.0, 1000.0
CONFIGURED_MARGIN_M = 150.0    # every configured area keeps 150 m of buildings beyond the receivers
MAX_PROJECTION_LAT = 84.0      # the UTM range geometry.py measures in; beyond it the outline is refused
LIMITS_SOURCE = ("sides 100-4000 m and at most 4 km² are refusals (technical: docs/benchmarks.md measured traces "
                 "only on the 1 km² area, 0.85 GB peak, time proportional to the rays); 0.25 km² is the proposed "
                 "minimum of geometry.py (a warning); provisional, docs/assumptions.md section 13")
DESCRIPTION_MAX = 500
OSM_MAX_BYTES = 50 * 1024 * 1024   # the 1 km² snapshot is 0.8 MB: 4 km² at ten times its density still fits
OSM_FORMATS = ("overpass_json", "osm_xml")
PARTIAL_GAP_M = 100.0              # a side of the area's box this far from the file's outermost building: a warning

CONFIG_LOCK_WAIT_S = 10.0          # how long a creation waits for another writer of configs/study_area.yaml

_CONFIG_LOCK = threading.Lock()     # this process's threads; the OS lock below serialises processes
_FETCH_LOCK = threading.Lock()
_FETCH_STATE_LOCK = threading.Lock()
_FETCH_STATE: dict[tuple[Path, str], dict] = {}


def config_path(root: Path) -> Path:
    """Where a new study area is written: the workspace user-area configuration in either layout (bns.storage)."""
    return for_root(root).user_area_config


USER_AREAS_HEADER = (b"# Study areas created in this workspace (bns.storage). The research areas are in the\n"
                     b"# application's configs/study_area.yaml; both are read together (load_area_configs).\n"
                     b"areas:\n")


def research_config_path(root: Path) -> Path:
    return for_root(root).research_config("study_area.yaml")


def raw_osm(root: Path) -> Path:
    """Where this workspace writes OpenStreetMap snapshots (bns.storage; data/raw/osm in the legacy layout)."""
    return for_root(root).raw / "osm"


def snapshot_folder(root: Path, snapshot: str) -> Path:
    """The folder holding a snapshot: this workspace's own, else the committed research data."""
    return for_root(root).find_raw("osm", f"{snapshot}.json").parent


def snapshot_exists(root: Path, snapshot: str) -> bool:
    """A snapshot of this name exists in any raw folder (snapshots are never overwritten or shadowed)."""
    return any((d / "osm" / f"{snapshot}{s}").exists() for d in for_root(root).raw_dirs
               for s in (".json", ".meta.json"))


def studio_dir(root: Path) -> Path:
    """outputs/studio of the repository: config backups, area records, build folders (git-ignored)."""
    return for_root(root).studio_dir


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _issue(code: str, message: str, **details: Any) -> dict:
    return {"code": code, "message": message, "details": details}


def windows_reserved(name: str) -> bool:
    """A Windows device name (CON, PRN, AUX, NUL, COM0-9, LPT0-9), with or without an extension."""
    return str(name).split(".")[0].strip().upper() in WINDOWS_DEVICES


def unprintable(text: str) -> tuple[int, str] | None:
    """(position, "U+XXXX") of the first character that is not printable text: C0 and C1 controls and DEL (tab and
    line breaks included), unpaired surrogates, line and paragraph separators, the noncharacters U+FFFE/U+FFFF."""
    for i, ch in enumerate(str(text)):
        if unicodedata.category(ch) in ("Cc", "Cs", "Zl", "Zp") or ord(ch) in (0xFFFE, 0xFFFF):
            return i, f"U+{ord(ch):04X}"
    return None


def scrub_paths(text: str | None, root: Path) -> str | None:
    """Text for a response without absolute paths: paths under the repository become relative, the home folder
    becomes "~", any other absolute Windows path keeps only its last component."""
    if not text:
        return text
    out = str(text)
    for base, short in ((Path(root).resolve(), ""), (Path.home(), "~" + os.sep)):
        for form in {str(base), str(base).replace("\\", "/"), str(base).replace("\\", "\\\\")}:
            out = re.sub(re.escape(form) + r"[\\/]{0,2}", lambda _m, s=short: s, out, flags=re.IGNORECASE)
    return re.sub(r"(?:\b[A-Za-z]:|\\\\[^\\/\s]+)[\\/]+(?:[^\\/\s\"'<>|]+[\\/]+)*", "", out)


def config_lock_file(root: Path) -> Path:
    return studio_dir(root) / "locks" / "study_area.yaml.lock"


def _try_lock(f) -> bool:
    f.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(f) -> None:
    f.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextmanager
def config_lock(root: Path, wait: float | None = None) -> Iterator[None]:
    """Hold the writers' lock of configs/study_area.yaml: this process's threads, then an exclusive OS lock (msvcrt
    or flock, as bns_studio.migration.lock) on outputs/studio/locks/study_area.yaml.lock, which the operating system
    releases when the holding process ends. 409 `config_busy` after `wait` seconds."""
    wait = CONFIG_LOCK_WAIT_S if wait is None else wait
    deadline = time.monotonic() + wait
    busy = ApiError(409, "config_busy", "Another studio or process is writing configs/study_area.yaml; try again")
    if not _CONFIG_LOCK.acquire(timeout=max(wait, 0.01)):
        raise busy
    try:
        path = config_lock_file(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a+b") as f:
            while not _try_lock(f):
                if time.monotonic() >= deadline:
                    raise busy
                time.sleep(0.05)
            try:
                yield
            finally:
                _unlock(f)
    finally:
        _CONFIG_LOCK.release()


def areas_of(root: Path) -> dict[str, StudyArea]:
    return load_area_configs(root)


def area_of(root: Path, name: str) -> StudyArea:
    area = areas_of(root).get(name)              # a lookup in the configuration, never a path
    if area is None:
        raise ApiError(404, "not_found", f"No study area {name!r}")
    return area


def area_entry(root: Path, name: str) -> dict:
    return area_entries(for_root(root).area_configs).get(name) or {}


def height_policy(root: Path) -> ht.HeightPolicy:
    return ht.load_height_policy(research_config_path(root))


# ------------------------------------------------------------------ the rectangle of an outline
def shape_rectangle(shape: dict) -> tuple[ao.LocalRectangle, list[list[list[float]]], str]:
    """(exact rectangle, outline rings for display, kind) of a shape request. Kinds: polygon (GeoJSON rings),
    rectangle (bounds, or centre with width and height: the core's rectangle as entered), circle (centre, radius).
    ValueError for an unusable shape."""
    if shape.get("type") == "Polygon":
        rings = shape["coordinates"]
        return ao.enclosing_rectangle(rings), [[list(p[:2]) for p in r] for r in rings], "polygon"
    if shape.get("kind") == "circle":
        lon, lat = shape["center"]
        rect = ao.circle_rectangle(lon, lat, float(shape["radius_m"]))
        return rect, [ao.circle_ring(lon, lat, float(shape["radius_m"]))], "circle"
    if shape.get("kind") == "rectangle":
        if shape.get("bounds") is not None:
            w, s, e, n = shape["bounds"]
            ring = [[w, s], [e, s], [e, n], [w, n], [w, s]]
            return ao.enclosing_rectangle([ring]), [ring], "rectangle"
        lon, lat = shape["center"]
        rect = ao.circle_rectangle(lon, lat, 1.0)       # validates the centre
        rect = ao.LocalRectangle(rect.center_lat, rect.center_lon, float(shape["width_m"]), float(shape["height_m"]))
        if not (math.isfinite(rect.width_m) and math.isfinite(rect.height_m) and min(rect.width_m, rect.height_m) > 0):
            raise ValueError("A rectangle needs a positive width and height in metres.")
        return rect, [ao.rectangle_ring(rect)], "rectangle"
    raise ValueError("Unknown shape: a GeoJSON Polygon, a rectangle or a circle is expected.")


def _receiver_polygon_in(frame: ao.LocalRectangle, other: StudyArea) -> Polygon:
    """Another area's receiver box, expressed in the frame of `frame` (local metres)."""
    ring = ao.rectangle_ring(ao.LocalRectangle(other.center_lat, other.center_lon, *other.receiver_size_m), per_side=8)
    t = local_transformer(frame.center_lat, frame.center_lon)
    xs, ys = t.transform([p[0] for p in ring], [p[1] for p in ring])
    return Polygon(list(zip(xs, ys, strict=True)))


def _name_issues(root: Path, name: str | None, required: bool) -> list[dict]:
    if not name:
        return [_issue("name_required", "A study area needs a name")] if required else []
    if not NAME.fullmatch(name):
        return [_issue("name_invalid", "Names are 3-48 characters: a lower-case letter, then lower-case letters, "
                       "digits or underscores", pattern=NAME.pattern)]
    if name in RESERVED_NAMES or windows_reserved(name):
        return [_issue("name_reserved", f"{name!r} is reserved (by the studio or by Windows)", name=name)]
    if name in areas_of(root):
        return [_issue("name_taken", f"A study area {name!r} exists; existing areas are never changed (create a "
                       "new one instead)", name=name)]
    out = []
    if snapshot_exists(root, name):
        out.append(_issue("snapshot_name_taken", f"An OpenStreetMap snapshot {name!r} exists; snapshots are never "
                          "overwritten, so the area needs another name", name=name))
    if (for_root(root).scenes / name).exists() or (for_root(root).datasets / name).exists():
        out.append(_issue("name_has_data", f"Scenes or dataset reports named {name!r} exist; choose another name",
                          name=name))
    if (for_root(root).study_areas / f"{name}.json").exists():
        out.append(_issue("name_used_before", f"The name {name!r} was used by an area created earlier", name=name))
    return out


def proposal(root: Path, shape: dict, *, margin_m: float, name: str | None = None, description: str = "",
             outline_check: dict | None = None, require_name: bool = False) -> dict:
    """What creating this area would write, with every refusal (errors) and every warning. Writes nothing.
    `outline_check` is geometry.py's validation of the drawn outline (valid, reason, area_m2)."""
    errors, warnings = _name_issues(root, name, require_name), []
    bad = unprintable(description)
    if bad is not None:
        errors.append(_issue("text_invalid", f"The description holds a character that is not printable text "
                             f"({bad[1]} at position {bad[0]})", field="description", position=bad[0],
                             codepoint=bad[1]))
    description = _clean_description(description)
    rect = outline = None
    kind = "polygon" if shape.get("type") == "Polygon" else str(shape.get("kind"))
    try:
        exact, outline, kind = shape_rectangle(shape)
        rect = ao.config_rectangle(exact)
    except (ValueError, KeyError, TypeError) as exc:
        code = "outside_projection" if "antimeridian" in str(exc) or "range" in str(exc) else "invalid_geometry"
        errors.append(_issue(code, str(exc)))
    if outline_check is not None and not outline_check.get("valid", True):
        errors.append(_issue("invalid_geometry", "The outline is not a valid polygon (self-intersecting, or rings "
                             "that cross)", reason=outline_check.get("reason")))
    if not (math.isfinite(margin_m) and MARGIN_MIN_M <= margin_m <= MARGIN_MAX_M):
        errors.append(_issue("margin_invalid", f"The margin must be {MARGIN_MIN_M:g}-{MARGIN_MAX_M:g} m",
                             margin_m=margin_m, min_m=MARGIN_MIN_M, max_m=MARGIN_MAX_M))
    elif margin_m < CONFIGURED_MARGIN_M:
        warnings.append(_issue("margin_small", f"The configured areas keep {CONFIGURED_MARGIN_M:g} m of buildings "
                               "beyond the receivers; a smaller margin leaves out buildings that shadow the edge",
                               margin_m=margin_m, configured_m=CONFIGURED_MARGIN_M))
    if len(description) > DESCRIPTION_MAX:
        errors.append(_issue("description_too_long", f"The description is limited to {DESCRIPTION_MAX} characters",
                             max=DESCRIPTION_MAX))
    out: dict[str, Any] = {"name": name, "kind": kind, "margin_m": margin_m, "rectangle": None, "outline": None,
                           "outline_area_m2": None, "receiver_box": None, "clip_box": None}
    if rect is not None:
        km2 = rect.area_m2 / 1e6
        if abs(rect.center_lat) > MAX_PROJECTION_LAT:
            errors.append(_issue("outside_projection", f"Study areas are created within ±{MAX_PROJECTION_LAT:g}° "
                                 "latitude", latitude=rect.center_lat))
        if min(rect.width_m, rect.height_m) < MIN_SIDE_M:
            errors.append(_issue("too_small", f"Each side of the simulated rectangle needs at least {MIN_SIDE_M:g} m",
                                 width_m=rect.width_m, height_m=rect.height_m, min_side_m=MIN_SIDE_M))
        if max(rect.width_m, rect.height_m) > MAX_SIDE_M or km2 > MAX_KM2:
            errors.append(_issue("too_large", f"The simulated rectangle may have sides up to {MAX_SIDE_M:g} m and "
                                 f"{MAX_KM2:g} km²", width_m=rect.width_m, height_m=rect.height_m, area_km2=km2,
                                 max_side_m=MAX_SIDE_M, max_km2=MAX_KM2))
        elif km2 < PROPOSED_MIN_KM2:
            warnings.append(_issue("below_proposed_minimum", f"{km2:.3f} km² is below the proposed minimum of "
                                   f"{PROPOSED_MIN_KM2:g} km²", area_km2=km2, min_km2=PROPOSED_MIN_KM2))
        if km2 > MEASURED_KM2 * 1.01 and km2 <= MAX_KM2:
            warnings.append(_issue("larger_than_measured", "Trace times and the ray counts of the profiles were "
                                   "measured on the 1 km² study area (docs/benchmarks.md, docs/convergence.md); this "
                                   "area has receivers farther from a site than those measurements covered",
                                   area_km2=km2, measured_km2=MEASURED_KM2))
        outline_m2 = (outline_check or {}).get("area_m2")
        if outline_m2 is None:
            try:
                outline_m2 = ao.local_area_m2(outline)
            except ValueError:
                outline_m2 = None
        if outline_m2 and outline_m2 < 0.5 * rect.area_m2 and kind != "circle":
            warnings.append(_issue("outline_much_smaller", "The drawn outline covers less than half of the simulated "
                                   "rectangle: the whole rectangle is simulated, the outline is only shown",
                                   outline_km2=outline_m2 / 1e6, rectangle_km2=km2))
        receiver = shapely_box(-rect.width_m / 2, -rect.height_m / 2, rect.width_m / 2, rect.height_m / 2)
        for other_name, other in areas_of(root).items():
            if abs(other.center_lat - rect.center_lat) > 0.5 or abs(other.center_lon - rect.center_lon) > 0.5:
                continue
            overlap = receiver.intersection(_receiver_polygon_in(rect, other)).area
            if overlap > 1.0:
                warnings.append(_issue("overlaps_area", f"Overlaps the study area {other_name}", area=other_name,
                                       overlap_km2=overlap / 1e6, share_of_new=overlap / receiver.area))
        out.update(rectangle={"center_lat": rect.center_lat, "center_lon": rect.center_lon, "width_m": rect.width_m,
                              "height_m": rect.height_m, "area_m2": rect.area_m2, "area_km2": km2},
                   outline={"type": "Polygon", "coordinates": outline}, outline_area_m2=outline_m2,
                   receiver_box={"type": "Polygon", "coordinates": [ao.rectangle_ring(rect)]},
                   clip_box={"type": "Polygon", "coordinates": [ao.rectangle_ring(rect, margin_m=max(0.0, margin_m))]}
                   if math.isfinite(margin_m) else None)
    out.update(errors=errors, warnings=warnings, valid=not errors, limits=limits())
    return out


def limits() -> dict:
    return {"min_side_m": MIN_SIDE_M, "max_side_m": MAX_SIDE_M, "max_km2": MAX_KM2,
            "proposed_min_km2": PROPOSED_MIN_KM2, "measured_km2": MEASURED_KM2, "margin_min_m": MARGIN_MIN_M,
            "margin_max_m": MARGIN_MAX_M, "configured_margin_m": CONFIGURED_MARGIN_M, "source": LIMITS_SOURCE}


# ------------------------------------------------------------------ writing configs/study_area.yaml
def _yaml_float(v: float) -> str:
    return repr(float(v))


# how a study area's boundary was given in the studio (recorded with the area; never inferred from its text)
CREATION_METHODS = ("entered", "drawn", "copied")


def creation_method(shape: dict) -> str:
    """'entered' for a rectangle given by its centre and size (typed in), 'drawn' for an outline drawn on the map
    (a polygon, a circle, or a rectangle given by its bounds). A copy is 'copied' only once checked (create_area)."""
    if shape.get("kind") == "rectangle" and shape.get("bounds") is None and shape.get("center") is not None:
        return "entered"
    return "drawn"


def _how(method: str, kind: str, copied_from: str | None) -> str:
    if method == "copied":
        return f"from the boundary of the study area {copied_from} (same centre, receiver area and building margin)"
    if method == "entered":
        return "from an entered centre and size"
    return f"from a drawn {kind}"


def creation_description(created: str, method: str, kind: str, copied_from: str | None, rect: ao.LocalRectangle,
                         user_text: str) -> str:
    """The description written into configs/study_area.yaml (English, recorded; the interface shows a translation
    built from the creation record). It starts with the core's marker of a studio area (STUDIO_DESCRIPTION)."""
    if method == "drawn":
        text = (f"Created in the studio on {created[:10]} {_how(method, kind, copied_from)}; the simulated area is its "
                f"enclosing rectangle {rect.width_m:g} m x {rect.height_m:g} m (the outline is shown only).")
    else:
        text = (f"Created in the studio on {created[:10]} {_how(method, kind, copied_from)}; the simulated area is "
                f"the rectangle {rect.width_m:g} m x {rect.height_m:g} m.")
    return text + (f" {user_text}" if user_text else "")


def entry_text(name: str, rect: ao.LocalRectangle, margin_m: float, description: str, created: str,
               kind: str, newline: str, *, method: str = "drawn", copied_from: str | None = None) -> str:
    """The new area's block (two-space indent, as the file's entries). Strings are JSON-quoted: a JSON string is a
    YAML double-quoted scalar, so any description (Arabic included) loads back unchanged. Its comment says how the
    boundary was given (an outline drawn, a centre and size entered, or another area's boundary copied)."""
    record = "outline" if method == "drawn" else "record"
    how = f"from the boundary of {copied_from}" if method == "copied" else _how(method, kind, copied_from)
    lines = [
        f"  # created in the studio on {created} {how} ({record}: outputs/studio/areas/{name}.json)",
        f"  {name}:",
        f"    role: {ROLE}",
        "    approved: false",
        "    origin: studio",
        f"    description: {json.dumps(description, ensure_ascii=False)}",
        f"    center: {{lat: {_yaml_float(rect.center_lat)}, lon: {_yaml_float(rect.center_lon)}}}",
        f"    receiver_area_m: [{_yaml_float(rect.width_m)}, {_yaml_float(rect.height_m)}]",
        f"    margin_m: {_yaml_float(margin_m)}",
        f"    snapshot: {name}",
    ]
    return newline.join(lines) + newline


def insert_entry(text: str, block: str, newline: str) -> str:
    """`text` with `block` appended to the `areas:` mapping: after its last entry, before the comments and blank
    lines that precede the next top-level key (or at the end of the file)."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, ln in enumerate(lines) if re.match(r"^areas:\s*(#.*)?$", ln.rstrip("\r\n"))), None)
    if start is None:
        raise ValueError("configs/study_area.yaml has no top-level 'areas:' mapping")
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^[^\s#]", lines[i])), len(lines))
    k = end
    while k > start + 1 and (not lines[k - 1].strip() or lines[k - 1].startswith("#")):
        k -= 1
    head = "".join(lines[:k])
    if head and not head.endswith(("\n", "\r")):
        head += newline
    return head + newline + block + "".join(lines[k:])


def _expected_entry(name: str, rect: ao.LocalRectangle, margin_m: float, description: str) -> dict:
    return {"role": ROLE, "approved": False, "origin": "studio", "description": description,
            "center": {"lat": rect.center_lat, "lon": rect.center_lon},
            "receiver_area_m": [rect.width_m, rect.height_m], "margin_m": float(margin_m), "snapshot": name}


def retrying_io(fn, attempts: int = 60, pause: float = 0.025):
    """`fn()`, retried on PermissionError: on Windows a file that another thread or process has open (a request
    reading it) cannot be replaced, and a file being replaced cannot be opened, for a moment."""
    for i in range(attempts):
        try:
            return fn()
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(pause)
    raise AssertionError("unreachable")


class ConfigChanged(RuntimeError):
    """The file no longer holds the bytes it was read with."""


def atomic_write(path: Path, raw: bytes, *, unchanged_from: bytes | None = None, must_not_exist: bool = False) -> None:
    """Write a file atomically: a temporary file in the same folder, then os.replace (retried on a Windows sharing
    violation). With `unchanged_from`, the file must still hold those bytes just before it is replaced
    (ConfigChanged otherwise; nothing is replaced)."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(raw)
    try:
        if unchanged_from is not None and retrying_io(path.read_bytes) != unchanged_from:
            raise ConfigChanged(f"{path.name} changed since it was read")
        if must_not_exist and path.exists():
            raise ConfigChanged(f"{path.name} was created meanwhile")
        retrying_io(lambda: os.replace(tmp, path))
    finally:
        tmp.unlink(missing_ok=True)


def _exclusive_copy(raw: bytes, folder: Path, stem: str, suffix: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for n in range(1000):
        path = folder / (f"{stem}{suffix}" if n == 0 else f"{stem}-{n}{suffix}")
        try:
            with open(path, "xb") as handle:
                handle.write(raw)
            return path
        except FileExistsError:
            continue
    raise ApiError(500, "backup_failed", "No free backup file name")


def _clean_description(text: str | None) -> str:
    return " ".join(str(text or "").split())


def verify_text(before: str, new: str, name: str, expected: dict) -> None:
    """The new file, in memory, before anything is written: it parses, holds every earlier entry and top-level
    key unchanged plus exactly the new entry, and the core's loader reads the new area with its role, approval
    and snapshot (from a temporary copy outside configs/). ValueError otherwise."""
    old = yaml.safe_load(before) or {}
    parsed = yaml.safe_load(new) or {}
    if set(parsed) != set(old):
        raise ValueError(f"top-level keys changed: {sorted(set(parsed) ^ set(old))}")
    for key in old:
        if key != "areas" and parsed[key] != old[key]:
            raise ValueError(f"top-level entry {key!r} changed")
    old_areas, new_areas = old.get("areas") or {}, parsed.get("areas") or {}
    if list(new_areas) != [*old_areas, name]:
        raise ValueError("the areas mapping does not hold exactly the earlier areas plus the new one")
    for key, value in old_areas.items():
        if new_areas[key] != value:
            raise ValueError(f"the entry of {key!r} changed")
    if new_areas[name] != expected:
        raise ValueError(f"the new entry reads back as {new_areas[name]!r}")
    with tempfile.TemporaryDirectory(prefix="bns-area-check-") as tmp:
        candidate = Path(tmp) / "study_area.yaml"
        candidate.write_text(new, encoding="utf-8")
        area = load_study_areas(candidate)[name]
    if (area.role, area.approved, area.snapshot) != (ROLE, False, name):
        raise ValueError("the new area does not load with its role, approval and snapshot")


def _check_copy(root: Path, source: str, method: str, rect: dict, margin_m: float) -> None:
    """A boundary copied from `source` must be that area's rectangle and margin exactly, entered as a centre and size
    (422 `copy_unknown_area`, `copy_mismatch`): the record then names its source truthfully."""
    try:
        src = areas_of(root).get(source) if NAME.fullmatch(source or "") else None
    except (OSError, ValueError, KeyError):
        src = None
    if src is None:
        raise ApiError(422, "copy_unknown_area", f"The study area {source!r} to copy is not configured",
                       {"copied_from": source})
    same = (method == "entered"
            and math.isclose(rect["center_lat"], src.center_lat, rel_tol=0, abs_tol=1e-9)
            and math.isclose(rect["center_lon"], src.center_lon, rel_tol=0, abs_tol=1e-9)
            and math.isclose(rect["width_m"], src.receiver_size_m[0], rel_tol=0, abs_tol=1e-6)
            and math.isclose(rect["height_m"], src.receiver_size_m[1], rel_tol=0, abs_tol=1e-6)
            and math.isclose(float(margin_m), src.margin_m, rel_tol=0, abs_tol=1e-6))
    if not same:
        raise ApiError(422, "copy_mismatch", f"The boundary is not the study area {source!r}'s (centre, receiver area "
                       "and building margin): record it as entered instead", {"copied_from": source})


def create_area(root: Path, shape: dict, *, name: str, margin_m: float, description: str = "",
                outline_check: dict | None = None, db: Database | None = None, copied_from: str | None = None) -> dict:
    """Append the area to configs/study_area.yaml and keep its creation record (the outline, how the boundary was
    given: entered, drawn or copied from another area) in outputs/studio/areas/<name>.json.
    Order: proposal (refusals: 409/422) -> a copy checked against its source (422) -> new text built and verified in
    memory (500, nothing written) -> backup of the old file -> atomic replace, only if the file still holds the bytes
    read (409 `config_changed`). Answers the creation record."""
    root = Path(root)
    with config_lock(root):
        p = proposal(root, shape, margin_m=margin_m, name=name, description=description,
                     outline_check=outline_check, require_name=True)
        if p["errors"]:
            status = 409 if any(e["code"] in ("name_taken", "snapshot_name_taken", "name_has_data",
                                              "name_used_before") for e in p["errors"]) else 422
            raise ApiError(status, "area_refused", "The study area cannot be created", {"proposal": p})
        user_text = _clean_description(description)
        r = p["rectangle"]
        method = creation_method(shape)
        if copied_from is not None:
            _check_copy(root, copied_from, method, r, margin_m)
            method = "copied"
        rect = ao.LocalRectangle(r["center_lat"], r["center_lon"], r["width_m"], r["height_m"])
        created = utc_now()
        text_desc = creation_description(created, method, p["kind"], copied_from, rect, user_text)
        path = config_path(root)
        # the workspace's first user area starts its own file (never configs/, Task 06): nothing is written before the
        # new text is verified, and the file must still not exist when it is written
        existed = path.exists()
        before = retrying_io(path.read_bytes) if existed else USER_AREAS_HEADER
        text = before.decode("utf-8")
        newline = "\r\n" if "\r\n" in text else "\n"
        try:
            new_text = insert_entry(text, entry_text(name, rect, margin_m, text_desc, created, p["kind"], newline,
                                                     method=method, copied_from=copied_from), newline)
            verify_text(text, new_text, name, _expected_entry(name, rect, margin_m, text_desc))
        except Exception as exc:
            raise ApiError(500, "config_write_failed", "The extended configs/study_area.yaml did not verify; "
                           "nothing was written", {"reason": scrub_paths(f"{type(exc).__name__}: {exc}", root)}
                           ) from exc
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        backup = _exclusive_copy(before, studio_dir(root) / "backups", f"study_area-{stamp}", ".yaml") \
            if existed else None
        after = new_text.encode("utf-8")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(path, after, unchanged_from=before if existed else None, must_not_exist=not existed)
        except ConfigChanged as exc:
            raise ApiError(409, "config_changed", "configs/study_area.yaml changed while the area was being added "
                           "(edited elsewhere); nothing was written, try again", {"backup": _rel(root, backup)}
                           ) from exc
        except OSError as exc:
            raise ApiError(500, "config_write_failed", "configs/study_area.yaml could not be replaced; the "
                           "previous file is unchanged", {"reason": f"{type(exc).__name__}",
                                                          "backup": _rel(root, backup)}) from exc
        record = {"name": name, "created_utc": created, "kind": p["kind"], "method": method,
                  "copied_from": copied_from, "user_description": user_text or None, "shape": shape,
                  "outline": p["outline"], "outline_area_m2": p["outline_area_m2"], "rectangle": p["rectangle"],
                  "margin_m": margin_m, "description": text_desc, "warnings": p["warnings"],
                  "config": {"path": for_root(root).rel(path), "sha256_before": hashlib.sha256(before).hexdigest(),
                             "sha256_after": hashlib.sha256(after).hexdigest(), "backup": _rel(root, backup)}}
        _exclusive_copy(json.dumps(record, indent=2, ensure_ascii=False).encode("utf-8"), for_root(root).study_areas,
                        name, ".json")
    if db is not None:
        with db.session() as s:
            publish(s, "dataset", "dataset.area.created", name, payload={"area": name, "kind": p["kind"],
                                                                         "method": method, "copied_from": copied_from},
                    journal="study_area_config", audit={"created": record["rectangle"], "margin_m": margin_m,
                                                         "config": record["config"]}, action="create")
    return record


def _rel(root: Path, path: Path) -> str:
    """A path for a response: relative to the repository, else its name only (never an absolute path)."""
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return Path(path).name


def outline_record(root: Path, name: str) -> dict | None:
    """The creation record of an area created in the studio (outline for display), or None."""
    if not NAME.fullmatch(name or ""):
        return None
    path = for_root(root).study_areas / f"{name}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------ OpenStreetMap snapshots
def snapshot_info(root: Path, area: StudyArea) -> dict | None:
    """The stored snapshot of an area (its metadata, size, building count), None when there is none."""
    folder = snapshot_folder(root, area.snapshot)
    meta_path = folder / f"{area.snapshot}.meta.json"
    data_path = folder / f"{area.snapshot}.json"
    if not meta_path.is_file() or not data_path.is_file():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    source = meta.get("source") or ({"kind": "overpass", "endpoint": meta.get("endpoint")} if meta.get("endpoint")
                                    else {"kind": "unknown"})
    return {"name": area.snapshot, "sha256": meta.get("sha256"), "bytes": data_path.stat().st_size,
            "source": source, "fetched_utc": meta.get("fetched_utc"), "imported_utc": meta.get("imported_utc"),
            "osm_base_utc": meta.get("osm_base_utc"), "licence": meta.get("licence"),
            "bbox_south_west_north_east": meta.get("bbox_south_west_north_east")}


def _safe_filename(name: str | None) -> str | None:
    """The uploaded file's name as text for the record only (never a path)."""
    if not name:
        return None
    base = re.split(r"[\\/]", str(name))[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._ ()-]", "_", base)[:120]
    return cleaned or None


def _coverage(area: StudyArea, extent: dict) -> tuple[list[dict], list[dict]]:
    """(errors, warnings) of a snapshot's building extent against the area's bounding box with margin."""
    south, west, north, east = area.bbox_degrees(pad_m=0.0)
    bounds = extent["bounds_west_south_east_north"]
    if not extent["buildings"] or bounds is None:
        return [_issue("no_buildings", "The file holds no building with coordinates")], []
    w, s, e, n = bounds
    if e < west or w > east or n < south or s > north:
        return [_issue("outside_area", "None of the file's buildings lies in the study area's box",
                       file_bounds=bounds, area_bounds=[west, south, east, north])], []
    # metres between each side of the area's box (receivers and margin) and the file's outermost building
    t = area.transformer()
    (x_w, x_e), (y_s, y_n) = t.transform([max(w, west), min(e, east)], [max(s, south), min(n, north)])
    hx, hy = area.half_extent_m
    gaps = {"west": x_w + hx, "east": hx - x_e, "south": y_s + hy, "north": hy - y_n}
    if max(gaps.values()) > PARTIAL_GAP_M:
        return [], [_issue("partial_coverage", f"The file has no building within {max(gaps.values()):.0f} m of a side "
                           "of the study area's box (receivers and margin): if the file was cut smaller than the "
                           "area, the buildings it misses are missing from the scene",
                           gaps_m={k: round(v, 1) for k, v in gaps.items()}, file_bounds=bounds,
                           area_bounds=[west, south, east, north])]
    return [], []


def import_snapshot(root: Path, name: str, raw: bytes, fmt: str, filename: str | None = None,
                    db: Database | None = None) -> dict:
    """Store an uploaded OpenStreetMap file as the area's NEW snapshot (never overwrites)."""
    area = area_of(root, name)
    if fmt not in OSM_FORMATS:
        raise ApiError(422, "unsupported_format", f"format must be one of {list(OSM_FORMATS)}", {"format": fmt})
    if len(raw) > OSM_MAX_BYTES:
        raise ApiError(413, "too_large", f"OpenStreetMap files are limited to {OSM_MAX_BYTES // (1024 * 1024)} MB",
                       {"bytes": len(raw), "max_bytes": OSM_MAX_BYTES})
    folder = raw_osm(root)
    if snapshot_exists(root, area.snapshot):
        raise ApiError(409, "snapshot_exists", f"The area's snapshot {area.snapshot!r} exists; snapshots are never "
                       "overwritten (create a new study area for other data)", {"snapshot": area.snapshot})
    shown = _safe_filename(filename)
    conversion = None
    if fmt == "osm_xml":
        try:
            data, conversion = osm_xml.overpass_from_osm_xml(raw)
        except ValueError as exc:
            raise ApiError(422, "invalid_file", f"Not an OpenStreetMap XML file: {exc}") from exc
        stored = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
    else:
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise ApiError(422, "invalid_file", f"Not an Overpass JSON file: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
            raise ApiError(422, "invalid_file", "Not an Overpass JSON file: an object with a list of 'elements' "
                           "is expected")
        stored = raw
    extent = osm_source.building_extent(data)
    errors, _ = _coverage(area, extent)
    if errors:
        raise ApiError(422, errors[0]["code"], errors[0]["message"], {"errors": errors, "extent": extent})
    source = {"kind": "file", "format": fmt, "filename": shown, "bytes": len(raw),
              "sha256": hashlib.sha256(raw).hexdigest()}
    original = None
    if fmt == "osm_xml":
        original = folder / f"{area.snapshot}.source.osm"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            with open(original, "xb") as handle:
                handle.write(raw)
        except FileExistsError as exc:
            raise ApiError(409, "snapshot_exists", "The original of a converted snapshot of this name exists",
                           {"snapshot": area.snapshot}) from exc
        source.update(original=_rel(root, original), converter="bns.geospatial.osm_xml", conversion=conversion)
    try:
        meta = osm_source.store_snapshot(folder, area.snapshot, stored, source=source,
                                         area_info={"name": area.name, "lat": area.center_lat,
                                                    "lon": area.center_lon}, bbox=area.bbox_degrees())
    except FileExistsError as exc:
        if original is not None:
            original.unlink(missing_ok=True)
        raise ApiError(409, "snapshot_exists", f"The snapshot {area.snapshot!r} exists; snapshots are never "
                       "overwritten", {"snapshot": area.snapshot}) from exc
    except ValueError as exc:
        if original is not None:
            original.unlink(missing_ok=True)
        raise ApiError(422, "invalid_file", str(exc)) from exc
    info = snapshot_details(root, area) or {}
    _publish(db, "dataset.snapshot.stored", name, {"area": name, "snapshot": area.snapshot, "sha256": meta["sha256"],
                                                  "source": "file", "format": fmt})
    return info


def snapshot_details(root: Path, area: StudyArea) -> dict | None:
    """Verified raw source statistics, not a processed scene or a claim of measured building heights."""
    info = snapshot_info(root, area)
    if info is None:
        return None
    try:
        data, meta = osm_source.load_snapshot(snapshot_folder(root, area.snapshot), area.snapshot)
        extent = osm_source.building_extent(data)
        policy = height_policy(root)
        counts = {"height_tag": 0, "levels_only": 0, "missing_heights": 0, "height_tag_warnings": 0}
        for element in data["elements"]:
            tags = element.get("tags") or {} if isinstance(element, dict) else {}
            if "building" not in tags:
                continue
            h = ht.height_from_osm_tags(tags, policy, str(element.get("id", "")), meta["sha256"])
            key = ("height_tag" if h.source == "osm:height" else
                   "levels_only" if h.source == "osm:building:levels" else "missing_heights")
            counts[key] += 1
            counts["height_tag_warnings"] += bool(h.warnings)
        errors, warnings = _coverage(area, extent)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ApiError(422, "snapshot_invalid", "The stored snapshot could not be verified",
                       {"reason": scrub_paths(str(exc), root)}) from exc
    info.update(extent={**extent, **counts}, warnings=errors + warnings)
    return info


def _download_key(root: Path, name: str) -> tuple[Path, str]:
    return root.resolve(), name


def download_status(root: Path, name: str) -> dict:
    area_of(root, name)
    with _FETCH_STATE_LOCK:
        state = _FETCH_STATE.get(_download_key(root, name))
        return ({"phase": state["phase"], "bytes": state["bytes"]} if state else {"phase": "idle", "bytes": 0})


def cancel_download(root: Path, name: str) -> dict:
    area_of(root, name)
    with _FETCH_STATE_LOCK:
        state = _FETCH_STATE.get(_download_key(root, name))
        if not state or state["phase"] == "saving":
            raise ApiError(409, "download_not_cancellable", "No cancellable download; saving cannot be interrupted")
        state["phase"] = "cancelling"
        return {"phase": "cancelling", "bytes": state["bytes"]}


def fetch_snapshot(root: Path, name: str, db: Database | None = None) -> dict:
    """Explicit download with cooperative cancellation, bounded response size and exclusive storage."""
    area = area_of(root, name)
    folder = raw_osm(root)
    if snapshot_exists(root, area.snapshot):
        raise ApiError(409, "snapshot_exists", "The area's snapshot exists; snapshots are never overwritten")
    if not _FETCH_LOCK.acquire(blocking=False):
        raise ApiError(409, "fetch_running", "A download from the Overpass API is in progress")
    key = _download_key(root, name)
    with _FETCH_STATE_LOCK:
        _FETCH_STATE[key] = {"phase": "downloading", "bytes": 0}

    def progress(phase: str, count: int) -> None:
        with _FETCH_STATE_LOCK:
            state = _FETCH_STATE[key]
            if state["phase"] == "cancelling":
                raise osm_source.DownloadCancelled("Download cancelled")
            state.update(phase=phase, bytes=count)

    def validate(data: dict) -> None:
        extent = osm_source.building_extent(data)
        errors, _ = _coverage(area, extent)
        if errors:
            raise ValueError(errors[0]["message"])

    try:
        meta = osm_source.fetch_snapshot(folder, area.snapshot, area.bbox_degrees(),
                                         {"name": area.name, "lat": area.center_lat, "lon": area.center_lon},
                                         progress=progress, max_bytes=OSM_MAX_BYTES, validate=validate)
    except osm_source.DownloadCancelled as exc:
        raise ApiError(409, "download_cancelled", "Download cancelled; no snapshot was stored") from exc
    except FileExistsError as exc:
        raise ApiError(409, "snapshot_exists", "The snapshot exists; snapshots are never overwritten") from exc
    except RuntimeError as exc:
        raise ApiError(502, "overpass_failed", "The Overpass API could not be reached or answered with an error",
                       {"reason": scrub_paths(str(exc), root)}) from exc
    finally:
        with _FETCH_STATE_LOCK:
            _FETCH_STATE.pop(key, None)
        _FETCH_LOCK.release()
    info = snapshot_details(root, area) or {}
    _publish(db, "dataset.snapshot.stored", name, {"area": name, "snapshot": area.snapshot, "sha256": meta["sha256"],
                                                  "source": "overpass"})
    return info


def _compatible_snapshot(root: Path, area: StudyArea, source_name: str) -> tuple[Path, dict] | None:
    """Only verified downloads whose recorded query box contains the requested box (including margin).
    An imported file's target box is not evidence that its source covered that box."""
    if not NAME.fullmatch(source_name) or source_name == area.snapshot:
        return None
    folder = snapshot_folder(root, source_name)
    try:
        path = folder / f"{source_name}.json"
        if not path.is_file() or path.stat().st_size > OSM_MAX_BYTES:
            return None
        data, meta = osm_source.load_snapshot(folder, source_name)
        bounds = meta.get("bbox_south_west_north_east")
        if not (meta.get("query") and meta.get("endpoint") and meta.get("fetched_utc") and
                meta.get("licence") == osm_source.LICENCE and isinstance(bounds, list) and len(bounds) == 4):
            return None
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in bounds):
            return None
        south, west, north, east = area.bbox_degrees()
        s, w, n, e = bounds
        if not (s <= south and w <= west and n >= north and e >= east):
            return None
        if data.get("remark") or _coverage(area, osm_source.building_extent(data))[0]:
            return None
        return folder, meta
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def compatible_snapshots(root: Path, name: str) -> list[dict]:
    area = area_of(root, name)
    if snapshot_exists(root, area.snapshot):
        return []
    names = {p.name.removesuffix(".meta.json") for base in for_root(root).raw_dirs
             for p in (base / "osm").glob("*.meta.json")}
    out = []
    for source in sorted(names):
        found = _compatible_snapshot(root, area, source)
        if found:
            _, meta = found
            out.append({"name": source, "sha256": meta["sha256"], "fetched_utc": meta["fetched_utc"],
                        "licence": meta["licence"], "bbox_south_west_north_east": meta["bbox_south_west_north_east"]})
    return out


def reuse_snapshot(root: Path, name: str, source: str, db: Database | None = None) -> dict:
    area = area_of(root, name)
    if snapshot_exists(root, area.snapshot):
        raise ApiError(409, "snapshot_exists", "The area's snapshot exists; snapshots are never overwritten")
    found = _compatible_snapshot(root, area, source)
    if found is None:
        raise ApiError(422, "snapshot_incompatible", "Source checksum or geographic coverage could not be verified")
    folder, _ = found
    try:
        meta = osm_source.reuse_snapshot(folder, source, raw_osm(root), area.snapshot,
                                         {"name": name, "lat": area.center_lat, "lon": area.center_lon})
    except FileExistsError as exc:
        raise ApiError(409, "snapshot_exists", "The snapshot exists; snapshots are never overwritten") from exc
    except (OSError, ValueError) as exc:
        raise ApiError(422, "snapshot_invalid", "The source snapshot could not be reused") from exc
    _publish(db, "dataset.snapshot.stored", name, {"area": name, "snapshot": area.snapshot, "sha256": meta["sha256"],
                                                  "source": "reused"})
    return snapshot_details(root, area) or {}


def _publish(db: Database | None, type_: str, entity: str, payload: dict) -> None:
    if db is None:
        return
    with db.session() as s:
        publish(s, "dataset", type_, entity, payload=payload)


# ------------------------------------------------------------------ worklist (configs/study_area.yaml observations)
def _inside(root: Path, rel: str) -> Path:
    path = (Path(root) / rel).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ApiError(500, "config_invalid", "The configured worklist is outside the repository", {"path": rel})
    return path


def worklist_rows(root: Path, name: str) -> tuple[dict, list[dict]] | None:
    """(the area's observation requirement, the worklist rows) or None when the area has no worklist."""
    requirement = area_entry(root, name).get("observations") or {}
    if not requirement.get("worklist"):
        return None
    path = _inside(root, requirement["worklist"])
    if not path.is_file():
        raise ApiError(409, "worklist_missing", "The configured worklist file is missing (scripts/fieldwork_package.py "
                       "writes it)", {"worklist": requirement["worklist"]})
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(line for line in handle if not line.startswith("#")))
    return requirement, rows


def worklist(root: Path, name: str, observations: list[dict]) -> dict:
    """Which required worklist buildings have an observation of an accepted method class (the core's rule)."""
    area_of(root, name)
    found = worklist_rows(root, name)
    if found is None:
        return {"area": name, "configured": False, "worklist": None, "required_priorities": [],
                "method_requirements": {}, "preferred": {}, "stage": None, "listed": 0, "observed": 0,
                "missing": 0, "insufficient": 0, "items": []}
    requirement, rows = found
    accepted = pipeline.accepted_methods(rows, requirement)
    required = list(accepted)
    as_rows = [_csv_row(o) for o in observations]
    status = pipeline.observation_status(required, as_rows, [], accepted)
    missing, insufficient = set(status["missing"]), set(status["insufficient"])
    by_building = {o["building_id"]: o for o in observations}
    items = []
    for r in rows:
        bid = r["building_id"]
        if bid not in accepted:
            continue
        state = "insufficient" if bid in insufficient else "missing" if bid in missing else "done"
        obs = by_building.get(bid)
        items.append({"building_id": bid, "priority": r.get("priority"), "map_no": _int_or_none(r.get("map_no")),
                      "why": r.get("why") or r.get("reasons") or "", "accepted": list(accepted[bid]),
                      "current_height_m": _float_or_none(r.get("current_height_m")),
                      "current_category": r.get("current_category") or None,
                      "current_source": r.get("current_source") or None, "state": state,
                      "observation_id": obs["id"] if obs else None})
    return {"area": name, "configured": True, "worklist": requirement["worklist"],
            "required_priorities": list(requirement.get("required_priorities") or []),
            "method_requirements": dict(requirement.get("method_requirements") or {}),
            "preferred": dict(requirement.get("preferred") or {}), "stage": requirement.get("stage"),
            "listed": status["listed"], "observed": status["observed"], "missing": len(status["missing"]),
            "insufficient": len(status["insufficient"]), "items": items}


def _int_or_none(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _float_or_none(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


# ------------------------------------------------------------------ observations (A12)
TEXT_LIMITS = {"source": 500, "note": 2000, "observer": 80, "method": 500}


def area_row_id(s: Session, name: str) -> str | None:
    """The database row of the area (created by the import with the area's first scene)."""
    return s.scalar(select(m.StudyArea.id).join(m.Project, m.StudyArea.project_id == m.Project.id)
                    .where(m.Project.legacy_area == name, m.StudyArea.name == name))


def _require_area_row(s: Session, name: str) -> str:
    sa_id = area_row_id(s, name)
    if sa_id is None:
        raise ApiError(409, "area_not_in_database", "The area enters the studio database with its first built scene "
                       "(and the import that follows); build a scene first", {"area": name})
    return sa_id


def observation_out(o: m.BuildingObservation, name: str, policy: ht.HeightPolicy) -> dict:
    height, category, _ = ht.validate_observation(_csv_row_of(o), storey_height_m=policy.storey_height_m,
                                                  max_height_m=policy.max_plausible_height_m)
    return {"id": o.id, "area": name, "building_id": o.building_key, "method_class": o.method_class,
            "height_m": o.height_m, "storeys": o.levels, "uncertainty_m": o.uncertainty_m, "source": o.source,
            "note": o.note, "observer": o.observer, "observed_at": o.observed_at, "priority": o.priority,
            "status": o.status, "category": category, "resulting_height_m": height, "created_at": o.created_at,
            "revision": o.revision, "photo_artifact_id": o.photo_artifact_id, "method": o.method or ""}


def _csv_row_of(o: m.BuildingObservation) -> dict:
    return {"building_id": o.building_key, "priority": o.priority or "", "method_class": o.method_class,
            "height_m": "" if o.height_m is None else repr(float(o.height_m)),
            "storeys": "" if o.levels is None else str(o.levels),
            "uncertainty_m": "" if o.uncertainty_m is None else repr(float(o.uncertainty_m))}


def _csv_row(o: dict) -> dict:
    return {"building_id": o["building_id"], "method_class": o["method_class"],
            "height_m": "" if o.get("height_m") is None else repr(float(o["height_m"])),
            "storeys": "" if o.get("storeys") is None else str(o["storeys"])}


def _clean_fields(values: dict) -> dict:
    out = dict(values)
    for key, limit in TEXT_LIMITS.items():
        if key in out:
            bad = unprintable(str(out[key] or "").replace("\n", " ").replace("\r", " ").replace("\t", " "))
            if bad is not None:
                problem = f"{key} holds a character that is not printable text ({bad[1]})"
                raise ApiError(422, "invalid_observation", problem, {"problems": [problem]})
            text = " ".join(str(out[key] or "").split())
            if len(text) > limit:
                raise ApiError(422, "invalid_observation", f"{key} is limited to {limit} characters",
                               {"problems": [f"{key} is limited to {limit} characters"]})
            out[key] = text
    if out.get("observed_at"):
        try:
            out["observed_at"] = date.fromisoformat(str(out["observed_at"])).isoformat()
        except ValueError:
            raise ApiError(422, "invalid_observation", "observed_at must be a date (YYYY-MM-DD)",
                           {"problems": ["observed_at must be a date (YYYY-MM-DD)"]}) from None
    else:
        out["observed_at"] = None
    return out


def _validate(values: dict, building_id: str, policy: ht.HeightPolicy) -> None:
    row = {"building_id": building_id, "method_class": values.get("method_class") or "",
           "height_m": "" if values.get("height_m") is None else repr(float(values["height_m"])),
           "storeys": "" if values.get("storeys") is None else str(values["storeys"]),
           "uncertainty_m": "" if values.get("uncertainty_m") is None else repr(float(values["uncertainty_m"]))}
    if not (row["height_m"] or row["storeys"]):
        raise ApiError(422, "invalid_observation", "An observation needs a height or a storey count",
                       {"problems": ["an observation needs height_m or storeys"]})
    _, _, problems = ht.validate_observation(row, storey_height_m=policy.storey_height_m,
                                             max_height_m=policy.max_plausible_height_m)
    if problems:
        raise ApiError(422, "invalid_observation", "; ".join(problems), {"problems": problems})


def _priorities(root: Path, name: str) -> dict[str, str]:
    try:
        found = worklist_rows(root, name)
    except ApiError:
        return {}
    if found is None:
        return {}
    requirement, rows = found
    return {r["building_id"]: r.get("priority") for r in rows}


def list_observations(db: Database, root: Path, name: str) -> list[dict]:
    area_of(root, name)
    policy = height_policy(root)
    with db.session() as s:
        sa_id = area_row_id(s, name)
        if sa_id is None:
            return []
        rows = s.scalars(select(m.BuildingObservation).where(m.BuildingObservation.study_area_id == sa_id)
                         .order_by(m.BuildingObservation.created_at, m.BuildingObservation.id))
        return [observation_out(o, name, policy) for o in rows]


FIELDS = ("method_class", "height_m", "storeys", "uncertainty_m", "method", "source", "note", "observer",
          "observed_at")


def create_observation(db: Database, root: Path, name: str, building_id: str, values: dict) -> dict:
    """One observation per building and area: editing it later is an update (its revision changes)."""
    area_of(root, name)
    policy = height_policy(root)
    values = _clean_fields(values)
    _validate(values, building_id, policy)
    priority = _priorities(root, name).get(building_id)
    with db.session() as s:
        sa_id = _require_area_row(s, name)
        existing = s.scalar(select(m.BuildingObservation).where(m.BuildingObservation.study_area_id == sa_id,
                                                                m.BuildingObservation.building_key == building_id))
        if existing is not None:
            raise ApiError(409, "observation_exists", "This building has an observation: edit it instead",
                           {"observation": observation_out(existing, name, policy)})
        o = m.BuildingObservation(study_area_id=sa_id, building_key=building_id, height_m=values.get("height_m"),
                                  levels=values.get("storeys"), method_class=values["method_class"],
                                  uncertainty_m=values.get("uncertainty_m"), method=values.get("method") or "",
                                  source=values.get("source") or "",
                                  note=values.get("note") or "", observer=values.get("observer") or "",
                                  observed_at=values.get("observed_at"), priority=priority, status="recorded")
        s.add(o)
        s.flush()
        out = observation_out(o, name, policy)
        publish(s, "dataset", "dataset.observation.created", o.id, revision=o.revision,
                payload={"area": name, "building_id": building_id}, journal="building_observation",
                audit={"created": _audit_values(out)}, action="create")
        return out


def _audit_values(o: dict) -> dict:
    return {k: o.get(k) for k in FIELDS}


def _load_observation(s: Session, name: str, observation_id: str) -> m.BuildingObservation:
    if not OBSERVATION_ID.fullmatch(observation_id or ""):
        raise ApiError(404, "not_found", f"No observation {observation_id!r}")
    sa_id = area_row_id(s, name)
    o = s.get(m.BuildingObservation, observation_id) if sa_id else None
    if o is None or o.study_area_id != sa_id:
        raise ApiError(404, "not_found", f"No observation {observation_id!r}")
    return o


def update_observation(db: Database, root: Path, name: str, observation_id: str, revision: int, values: dict) -> dict:
    area_of(root, name)
    policy = height_policy(root)
    values = _clean_fields(values)
    with db.session() as s:
        o = _load_observation(s, name, observation_id)
        if o.revision != revision:
            raise ApiError(409, "revision_conflict", "The observation was changed since it was read",
                           {"observation": observation_out(o, name, policy), "expected_revision": revision})
        _validate(values, o.building_key, policy)
        before = observation_out(o, name, policy)
        o.method_class, o.height_m, o.levels = values["method_class"], values.get("height_m"), values.get("storeys")
        o.uncertainty_m, o.method = values.get("uncertainty_m"), values.get("method") or ""
        o.source, o.note = values.get("source") or "", values.get("note") or ""
        o.observer, o.observed_at, o.status = values.get("observer") or "", values.get("observed_at"), "recorded"
        s.flush()
        out = observation_out(o, name, policy)
        diff = {k: [before[k], out[k]] for k in (*FIELDS, "status") if before.get(k) != out.get(k)}
        publish(s, "dataset", "dataset.observation.updated", o.id, revision=o.revision,
                payload={"area": name, "building_id": o.building_key}, journal="building_observation", audit=diff,
                action="update")
        return out


def delete_observation(db: Database, root: Path, name: str, observation_id: str, revision: int) -> None:
    area_of(root, name)
    policy = height_policy(root)
    with db.session() as s:
        o = _load_observation(s, name, observation_id)
        if o.revision != revision:
            raise ApiError(409, "revision_conflict", "The observation was changed since it was read",
                           {"observation": observation_out(o, name, policy), "expected_revision": revision})
        out = observation_out(o, name, policy)
        s.delete(o)
        s.flush()
        publish(s, "dataset", "dataset.observation.deleted", observation_id, revision=revision,
                payload={"area": name, "building_id": out["building_id"]}, journal="building_observation",
                audit={"deleted": out}, action="delete")


def export_rows(observations: list[dict]) -> list[dict]:
    """The area's observations as rows of the fieldwork template (scripts/build_dataset.py --observations)."""
    rows = []
    for o in sorted(observations, key=lambda o: o["building_id"]):
        rows.append({"building_id": o["building_id"], "priority": o.get("priority") or "",
                     "method_class": o["method_class"], "height_m": o.get("height_m"), "storeys": o.get("storeys"),
                     "method": o.get("method") or "", "source": o.get("source") or "",
                     "date": o.get("observed_at") or "",
                     "uncertainty_m": o.get("uncertainty_m"), "observer": o.get("observer") or "",
                     "notes": o.get("note") or ""})
    return rows


def mark_exported(db: Database, name: str, ids: list[str], file_rel: str, sha256: str) -> None:
    with db.session() as s:
        for o in s.scalars(select(m.BuildingObservation).where(m.BuildingObservation.id.in_(ids))):
            o.status = "exported"
        s.flush()
        publish(s, "dataset", "dataset.observations.exported", name,
                payload={"area": name, "file": file_rel, "sha256": sha256, "observations": len(ids)},
                journal="building_observation", audit={"file": file_rel, "sha256": sha256, "ids": ids},
                action="export")


def existing_observations_file(root: Path, name: str, sha256: str) -> Path | None:
    """A studio observation file of the area with exactly this content (SHA-256), if one was written before (an
    apply whose build failed): it is used again instead of a duplicate. Files in data/raw are never deleted."""
    for base in for_root(root).raw_dirs:
        folder = base / "heights" / name
        for path in sorted(folder.glob("studio-*.csv")) if folder.is_dir() else []:
            if hashlib.sha256(path.read_bytes()).hexdigest() == sha256:
                return path
    return None


def observations_file(root: Path, name: str) -> Path:
    """data/raw/heights/<area>/studio-<UTC timestamp>.csv (a new name; never an existing file)."""
    folder = for_root(root).raw / "heights" / name
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    for n in range(100):
        path = folder / (f"studio-{stamp}.csv" if n == 0 else f"studio-{stamp}-{n}.csv")
        if not path.exists():
            return path
    raise ApiError(500, "export_failed", "No free observation file name")


# ------------------------------------------------------------------ observation photographs (A12, Phase 5)
# Images only, recognised by their bytes (JPEG, PNG; never by a file name or a declared type), at most
# MAX_PHOTO_BYTES, decodable by Pillow within MAX_PHOTO_PIXELS (a decompression-bomb guard). Their metadata is
# STRIPPED, losslessly (the compressed pixel data is copied unchanged), by keeping only what a decoder needs:
#   JPEG  the primary image only, parsed segment by segment from SOI to its EOI: the frame (SOF0-15), the tables
#         (DHT, DQT, DAC, DRI, DNL, DHP, EXP) and every scan (SOS and its entropy-coded data with RSTn); every APPn
#         segment (APP0 JFIF/JFXX thumbnails, APP1 Exif with the GPS position and XMP, APP2 ICC/MPF, APP13 IPTC,
#         APP14 Adobe, ...), comments (COM) and JPGn extensions are dropped wherever they appear (also between and
#         after scans); everything after the primary image's EOI (a second MPO frame with its own Exif, appended
#         HTML or scripts) is dropped.
#   PNG   only the chunks of PNG_KEEP (IHDR, PLTE, IDAT, IEND; tRNS transparency; gAMA, cHRM, sRGB, iCCP, sBIT
#         colour; pHYs pixel size), IHDR first; text (tEXt, zTXt, iTXt), eXIf, tIME, private chunks (zxIf, ...), C2PA
#         (caBX) and anything after IEND are dropped.
# Chosen because a photograph's GPS position is where the observer stood (personal data), while the building's
# position is already its footprint; the observation records who, when and how. The cleaned image is an artifact
# (kind "photo", never offered by a cleanup) linked by building_observations.photo_artifact_id.
MAX_PHOTO_BYTES = 15 * 1024 * 1024
MAX_PHOTO_PIXELS = 60_000_000
JPEG_KEEP = frozenset(range(0xC0, 0xD0)) | {0xDA, 0xDB, 0xDC, 0xDD, 0xDE, 0xDF}   # frame, tables, scan
JPEG_DROP = frozenset(range(0xE0, 0xF0)) | frozenset(range(0xF0, 0xFE)) | {0xFE}   # APPn, JPGn, COM
PNG_KEEP = (b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"pHYs")


def photo_type(raw: bytes) -> tuple[str, str]:
    """(media type, extension) from the file's own bytes; 422 for anything that is not a JPEG or PNG image."""
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg", ".jpg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", ".png"
    raise ApiError(422, "not_an_image", "A photograph must be a JPEG or PNG image (checked by its content)")


def _unreadable(what: str) -> ApiError:
    return ApiError(422, "not_an_image", f"The {what} structure is not readable")


def _scan_end(raw: bytes, i: int) -> int:
    """The offset of the marker that ends the entropy-coded data starting at i (stuffed 0xFF00 and RSTn are data)."""
    n = len(raw)
    while True:
        j = raw.find(b"\xff", i)
        if j < 0 or j + 1 >= n:
            raise ApiError(422, "not_an_image", "The JPEG has no end of image")
        nxt = raw[j + 1]
        if nxt == 0x00 or 0xD0 <= nxt <= 0xD7:
            i = j + 2
            continue
        if nxt == 0xFF:                                  # fill bytes before a marker
            k = j
            while k + 1 < n and raw[k + 1] == 0xFF:
                k += 1
            if k + 1 < n and (raw[k + 1] == 0x00 or 0xD0 <= raw[k + 1] <= 0xD7):
                i = k + 2
                continue
            return j
        return j


def _strip_jpeg(raw: bytes) -> bytes:
    if raw[:2] != b"\xff\xd8":
        raise _unreadable("JPEG")
    out, i, n, scans = bytearray(b"\xff\xd8"), 2, len(raw), 0
    while True:
        if i >= n or raw[i] != 0xFF:
            raise _unreadable("JPEG")
        while i < n and raw[i] == 0xFF:                  # a marker may be preceded by fill bytes
            i += 1
        if i >= n:
            raise _unreadable("JPEG")
        marker = raw[i]
        i += 1
        if marker == 0xD9:                               # EOI of the primary image: everything after is dropped
            if not scans:
                raise ApiError(422, "not_an_image", "The JPEG has no image data")
            out += b"\xff\xd9"
            return bytes(out)
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:     # standalone markers
            out += bytes((0xFF, marker))
            continue
        if marker not in JPEG_KEEP and marker not in JPEG_DROP:
            raise _unreadable("JPEG")                    # SOI again, reserved markers
        if i + 2 > n:
            raise _unreadable("JPEG")
        length = int.from_bytes(raw[i:i + 2], "big")
        if length < 2 or i + length > n:
            raise _unreadable("JPEG")
        if marker in JPEG_KEEP:
            out += bytes((0xFF, marker)) + raw[i:i + length]
        i += length
        if marker == 0xDA:                               # the scan's entropy-coded data, up to the next marker
            end = _scan_end(raw, i)
            out += raw[i:end]
            i, scans = end, scans + 1


def _strip_png(raw: bytes) -> bytes:
    out, i, first = bytearray(raw[:8]), 8, True
    while i + 12 <= len(raw):
        length = int.from_bytes(raw[i:i + 4], "big")
        kind = raw[i + 4:i + 8]
        end = i + 12 + length
        if end > len(raw) or (first and kind != b"IHDR"):
            raise _unreadable("PNG")
        first = False
        if kind in PNG_KEEP:
            out += raw[i:end]
        i = end
        if kind == b"IEND":                              # anything after IEND is dropped
            return bytes(out)
    raise ApiError(422, "not_an_image", "The PNG has no end")


def strip_metadata(raw: bytes, media_type: str) -> bytes:
    return _strip_jpeg(raw) if media_type == "image/jpeg" else _strip_png(raw)


def _check_image(raw: bytes) -> tuple[int, int]:
    import io
    import warnings

    from PIL import Image

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as im:
                if im.width * im.height > MAX_PHOTO_PIXELS:
                    raise ApiError(422, "image_too_large", f"At most {MAX_PHOTO_PIXELS // 1_000_000} megapixels")
                size = im.size
                im.verify()
    except ApiError:
        raise
    except Exception as exc:                            # noqa: BLE001 - any decoder failure: not an image
        raise ApiError(422, "not_an_image", f"The image cannot be decoded: {type(exc).__name__}") from None
    return size


def attach_photo(db: Database, root: Path, store, name: str, observation_id: str, revision: int, raw: bytes,
                 filename: str | None) -> dict:
    """Store a photograph of the observed building and link it to the observation (optimistic revision)."""
    area_of(root, name)
    policy = height_policy(root)
    if len(raw) > MAX_PHOTO_BYTES:
        raise ApiError(413, "too_large", f"A photograph is limited to {MAX_PHOTO_BYTES // (1024 * 1024)} MiB")
    media, ext = photo_type(raw)
    clean = strip_metadata(raw, media)
    width, height = _check_image(clean)
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(filename or "photo").stem)[:60].strip("_") or "photo"
    staged = store.stage("photo", f"{stem}{ext}")
    staged.write_bytes(clean)
    artifact = store.publish(staged, hashlib.sha256(clean).hexdigest(), media_type=media,
                             meta={"observation": observation_id, "width": width, "height": height,
                                   "metadata": "stripped (primary image only: no APPn, comments, text or private "
                                               "chunks)"})
    with db.session() as s:
        o = _load_observation(s, name, observation_id)
        if o.revision != revision:
            raise ApiError(409, "revision_conflict", "The observation was changed since it was read",
                           {"observation": observation_out(o, name, policy), "expected_revision": revision})
        if s.get(m.Artifact, artifact.id) is None:
            s.add(m.Artifact(id=artifact.id, kind="photo", path=artifact.relative_path, filename=artifact.filename,
                             media_type=media, bytes=artifact.bytes, sha256=artifact.sha256))
            s.flush()
        before = o.photo_artifact_id
        o.photo_artifact_id = artifact.id
        s.flush()
        out = observation_out(o, name, policy)
        publish(s, "dataset", "dataset.observation.updated", o.id, revision=o.revision,
                payload={"area": name, "building_id": o.building_key}, journal="building_observation",
                audit={"photo_artifact_id": [before, artifact.id]}, action="update")
        return out


def detach_photo(db: Database, root: Path, name: str, observation_id: str, revision: int) -> dict:
    """Unlink the photograph (the artifact file stays: a photograph is never deleted by the studio)."""
    area_of(root, name)
    policy = height_policy(root)
    with db.session() as s:
        o = _load_observation(s, name, observation_id)
        if o.revision != revision:
            raise ApiError(409, "revision_conflict", "The observation was changed since it was read",
                           {"observation": observation_out(o, name, policy), "expected_revision": revision})
        before = o.photo_artifact_id
        o.photo_artifact_id = None
        s.flush()
        out = observation_out(o, name, policy)
        publish(s, "dataset", "dataset.observation.updated", o.id, revision=o.revision,
                payload={"area": name, "building_id": o.building_key}, journal="building_observation",
                audit={"photo_artifact_id": [before, None]}, action="update")
        return out
