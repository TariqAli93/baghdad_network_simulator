"""Study areas: where the simulation happens, defined in configs/study_area.yaml.

The research configuration (configs/study_area.yaml) is read together with the study areas a user created in a
workspace outside the repository (bns.storage: Workspace.area_configs); `load_area_configs` and `area_entries` are
the one way to read both. In the repository's own (legacy) layout the user areas are in the research file itself.

An area is a rectangle of receivers around a centre point plus a margin of
surrounding buildings. Coordinates inside the project are metres in a local
transverse Mercator projection centred on the area (x east, y north).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml
from pyproj import Transformer
from shapely.geometry import Polygon, box

from bns.geospatial.grid import Grid
from bns.storage import Workspace, for_root

# development fixture     frozen data for tests and reproducibility; never for results
# provisional study area  candidate study district used for development; not approved
# study district          the area the thesis reports on (only with approved: true)
ROLES = ("development fixture", "provisional study area", "study district")


def local_transformer(lat0: float, lon0: float) -> Transformer:
    """WGS84 lon/lat -> transverse Mercator centred on (lat0, lon0), scale 1, metres."""
    crs = f"+proj=tmerc +lat_0={lat0} +lon_0={lon0} +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m"
    return Transformer.from_crs("EPSG:4326", crs, always_xy=True)


@dataclass(frozen=True)
class StudyArea:
    name: str
    role: str                               # one of ROLES
    approved: bool                          # approved by the supervisor as the study district
    center_lat: float
    center_lon: float
    receiver_size_m: tuple[float, float]    # east-west, north-south extent of the receiver grid
    margin_m: float                         # buildings are kept this far beyond the receivers
    description: str = ""
    snapshot: str = ""                      # OSM snapshot name in data/raw/osm (default: name)

    def __post_init__(self):
        if not self.snapshot:
            object.__setattr__(self, "snapshot", self.name)
        if self.role not in ROLES:
            raise ValueError(f"role must be one of {ROLES}, not {self.role!r}.")
        if not (-90.0 <= self.center_lat <= 90.0 and -180.0 <= self.center_lon <= 180.0):
            raise ValueError("centre must be a valid latitude and longitude in degrees.")
        if min(self.receiver_size_m) <= 0 or self.margin_m < 0:
            raise ValueError("receiver size must be positive and the margin non-negative.")

    @property
    def is_research_dataset(self) -> bool:
        """Only an approved study district may carry thesis results."""
        return self.role == "study district" and self.approved

    @property
    def half_extent_m(self) -> tuple[float, float]:
        return (self.receiver_size_m[0] / 2.0 + self.margin_m,
                self.receiver_size_m[1] / 2.0 + self.margin_m)

    def transformer(self) -> Transformer:
        """WGS84 longitude/latitude -> local metres (use direction="INVERSE" to go back)."""
        return local_transformer(self.center_lat, self.center_lon)

    def bbox_degrees(self, pad_m: float = 20.0) -> tuple[float, float, float, float]:
        """South, west, north, east of the area including margin, padded by pad_m."""
        hx, hy = self.half_extent_m
        t = self.transformer()
        west, south = t.transform(-hx - pad_m, -hy - pad_m, direction="INVERSE")
        east, north = t.transform(hx + pad_m, hy + pad_m, direction="INVERSE")
        return south, west, north, east

    def clip_box(self) -> Polygon:
        hx, hy = self.half_extent_m
        return box(-hx, -hy, hx, hy)

    def receiver_box(self) -> Polygon:
        sx, sy = self.receiver_size_m
        return box(-sx / 2.0, -sy / 2.0, sx / 2.0, sy / 2.0)

    def receiver_grid(self, cell_size_m: float, height_m: float) -> Grid:
        return Grid((0.0, 0.0), tuple(self.receiver_size_m), cell_size_m, height_m)


STUDIO_DESCRIPTION = "Created in the studio on "      # the description the studio writes for an area it creates


def created_in_studio(entry: dict, name: str | None = None, root: Path | None = None) -> bool:
    """Whether a configs/study_area.yaml entry was created in the studio: `origin: studio`, or, for entries written
    before that field existed, the description the studio generates AND the studio's creation record
    (outputs/studio/areas/<name>.json). A description alone never counts (a project area could start with the same
    words). Such an area is the user's data: it shows its own name, never a translation."""
    if entry.get("origin") == "studio":
        return True
    if name is None or root is None or not str(entry.get("description", "")).startswith(STUDIO_DESCRIPTION):
        return False
    return (for_root(root).study_areas / f"{name}.json").is_file()


def load_study_areas(path: Path) -> dict[str, StudyArea]:
    """The areas of one file (prefer load_area_configs, which also reads a workspace's user areas)."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {name: study_area_from_entry(name, entry) for name, entry in data["areas"].items()}


def area_entries(paths) -> dict[str, dict]:
    """The `areas` mappings of the given study-area files, merged in order; a missing file has none. A name in two
    files must hold the same entry (a user area copied by the workspace migration); a different one is refused (a
    user area never replaces a research area)."""
    merged: dict[str, dict] = {}
    for path in paths:
        path = Path(path)
        if not path.is_file():
            continue
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for name, entry in (data.get("areas") or {}).items():
            if name in merged and merged[name] != entry:
                raise ValueError(f"study area {name!r} is defined twice (again in {path.name})")
            merged[name] = entry
    return merged


def study_area_from_entry(name: str, entry: dict) -> StudyArea:
    return StudyArea(
        name=name, role=entry["role"], approved=bool(entry["approved"]),
        center_lat=float(entry["center"]["lat"]), center_lon=float(entry["center"]["lon"]),
        receiver_size_m=tuple(float(v) for v in entry["receiver_area_m"]),
        margin_m=float(entry["margin_m"]), description=entry.get("description", ""),
        snapshot=entry.get("snapshot", ""))


def load_area_configs(workspace: Workspace | Path | str) -> dict[str, StudyArea]:
    """Every study area of a workspace (or of the workspace of a root): research configuration and user areas."""
    ws = workspace if isinstance(workspace, Workspace) else for_root(workspace)
    return {name: study_area_from_entry(name, entry) for name, entry in area_entries(ws.area_configs).items()}
