"""Study areas, their dataset variants, building footprints with height provenance, and quality reports.

Areas come from configs/study_area.yaml (bns.geospatial.study_area); variants are the built scenes
data/scenes/<area>/<variant>/scene.xml; buildings are the scene's buildings.geojson (already WGS84). A
building's display category follows app/ui.py height_display_category: "synthetic" when the category is
placeholder and the source a height model ("model:..."), else the recorded category. A synthetic height is
never an observation.

Phase 3 (Study Area screen) adds the writes, all through bns_studio.services.areas and .dataset_builds: a study
area created from a drawn outline, an entered centre and size, or another area's boundary copied exactly
(appended to configs/study_area.yaml as its local rectangle; how it was given is recorded, Phase 7), its
OpenStreetMap snapshot (an uploaded file or an explicit Overpass download, stored as a new snapshot), scene builds
(scripts/build_dataset.py in the background, one at a time, state on the event stream, topic "dataset"), building
observations (A12) and their export into a new observation file that a build turns into a new variant.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, FastAPI, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from bns.app.area_statistics import display_category
from bns.storage import for_root
from bns_studio.api import geometry as geo
from bns_studio.api.common import (
    AREA_ID,
    BUILDING_ID,
    VARIANT_ID,
    GeoJsonPolygon,
    KeyedCache,
    area_config,
    checked,
    child,
    densified_box,
    etagged,
    finite,
    json_bytes,
    not_found,
    read_json,
    root,
    stamp,
    study_area,
    study_areas,
    to_wgs84,
)
from bns_studio.database.models import Project
from bns_studio.errors import ApiError
from bns_studio.services import areas as svc
from bns_studio.services import dataset_builds as svc_builds
from bns_studio.services import projects as projects_svc
from bns_studio.services.area_lifecycle import require_available
from bns_studio.services.dataset_builds import DatasetBuilds

router = APIRouter(prefix="/api/v1/study-areas", tags=["study-areas"])
_BUILDINGS = KeyedCache(size=4)      # parsed footprints: a few MB per variant


class StudyAreaCreation(BaseModel):
    method: Literal["entered", "drawn", "copied"] = Field(description="how the boundary was given: a centre and size "
                                                         "typed in, an outline drawn on the map, or another study "
                                                         "area's boundary copied exactly (checked when created)")
    kind: str = Field(description="rectangle | polygon | circle (the shape the boundary was given as)")
    copied_from: str | None = Field(description="the study area whose boundary was copied")
    created_utc: str | None
    user_description: str | None = Field(description="the text the user wrote when creating it (None: none, or not "
                                                     "recorded apart from the generated description)")


class StudyAreaOut(BaseModel):
    name: str
    role: str
    approved: bool
    research_dataset: bool = Field(description="StudyArea.is_research_dataset: an approved study district")
    description: str
    center_lat: float
    center_lon: float
    receiver_area_m: list[float]
    margin_m: float
    snapshot: str
    primary_variant: str | None
    variants: list[str]
    receiver_box: GeoJsonPolygon = Field(description="receiver rectangle, WGS84, 16 points per side")
    clip_box: GeoJsonPolygon = Field(description="receivers plus the building margin, WGS84, 16 points per side")
    snapshot_present: bool = Field(False, description="the area's OpenStreetMap snapshot is stored in data/raw/osm")
    created_in_studio: str | None = Field(None, description="UTC time the studio created the area (None: configured "
                                                            "by hand)")
    drawn_outline: GeoJsonPolygon | None = Field(None, description="the outline drawn when the area was created: "
                                                 "shown only, never used to mask results (the whole receiver box "
                                                 "is simulated)")
    creation: StudyAreaCreation | None = Field(None, description="how an area created in the studio was made, from "
                                               "its creation record (None: configured by hand)")


class BuildingProperties(BaseModel):
    id: str
    h: float | None = Field(description="height_m, 1 decimal")
    cat: str = Field(description="display category: observed | estimated | synthetic | placeholder")
    src: str | None = Field(description="height_source")
    area: float | None = Field(description="footprint_area_m2")


class BuildingFeature(BaseModel):
    type: str = "Feature"
    geometry: dict[str, Any]
    properties: BuildingProperties


class BuildingCollection(BaseModel):
    type: str = "FeatureCollection"
    area: str
    variant: str
    licence: str | None
    features: list[BuildingFeature]


class BuildingDetail(BaseModel):
    id: str
    area: str
    variant: str
    display_category: str
    geometry: dict[str, Any]
    properties: dict[str, Any] = Field(description="the record as buildings.geojson holds it (provenance, method, "
                                                   "reference, uncertainty, alternatives, warnings)")


class QualityOut(BaseModel):
    area: str
    variant: str
    report: dict[str, Any] = Field(description="quality_report.json as stored (non-finite numbers as null)")
    non_finite_replaced: list[str] = Field(description="where the stored report held Infinity or NaN (not JSON)")
    buildings: int
    display_category_counts: dict[str, int]


def variants(base: Path, area: str) -> list[str]:
    folder = for_root(base).scenes / area
    return sorted(d.name for d in folder.iterdir() if (d / "scene.xml").exists()) if folder.is_dir() else []


def scene_dir(base: Path, area: str, variant: str) -> Path:
    checked(area, AREA_ID, "study area")
    checked(variant, VARIANT_ID, "dataset variant")
    study_area(base, area)
    scenes = for_root(base).scenes
    folder = child(child(scenes, area, "study area"), variant, "dataset variant")
    if not (folder / "buildings.geojson").is_file():
        raise not_found("dataset variant", f"{area}/{variant}")
    return folder


def _polygon(area, minx, miny, maxx, maxy) -> GeoJsonPolygon:
    xs, ys = densified_box(minx, miny, maxx, maxy)
    return GeoJsonPolygon(coordinates=[[list(p) for p in to_wgs84(area, xs, ys)]])


@router.get("", response_model=list[StudyAreaOut])
def list_study_areas(request: Request) -> list[StudyAreaOut]:
    return list_study_areas_at(root(request))


def list_study_areas_at(base: Path) -> list[StudyAreaOut]:
    out = []
    for name, a in study_areas(base).items():
        sx, sy = a.receiver_size_m
        hx, hy = a.half_extent_m
        out.append(StudyAreaOut(
            name=name, role=a.role, approved=a.approved, research_dataset=a.is_research_dataset,
            description=" ".join(a.description.split()), center_lat=a.center_lat, center_lon=a.center_lon,
            receiver_area_m=[sx, sy], margin_m=a.margin_m, snapshot=a.snapshot,
            primary_variant=area_config(base, name).get("primary_variant"), variants=variants(base, name),
            receiver_box=_polygon(a, -sx / 2, -sy / 2, sx / 2, sy / 2), clip_box=_polygon(a, -hx, -hy, hx, hy),
            snapshot_present=svc.snapshot_info(base, a) is not None, **_studio_fields(base, name)))
    return out


def _studio_fields(base: Path, name: str) -> dict:
    record = svc.outline_record(base, name)
    if record is None:
        return {}
    outline = record.get("outline") or {}
    return {"created_in_studio": record.get("created_utc"),
            "drawn_outline": GeoJsonPolygon(coordinates=outline["coordinates"]) if outline.get("coordinates") else None,
            "creation": _creation(record)}


# the description records written before the method was recorded (Phase 7): "drawn" whatever the input, then the
# user's own text; the user's text is recovered from it, the method from the recorded shape
_OLD_DESCRIPTION = re.compile(r"Created in the studio on \S+ from a drawn \w+; the simulated area is its enclosing "
                              r"rectangle [^()]*\(the outline is shown only\)\.(?: (?P<user>.+))?", re.S)


def _creation(record: dict) -> StudyAreaCreation:
    shape = record.get("shape") if isinstance(record.get("shape"), dict) else {}
    method = record.get("method") if record.get("method") in svc.CREATION_METHODS else svc.creation_method(shape)
    if "user_description" in record:
        user = record.get("user_description") or None
    else:
        m_old = _OLD_DESCRIPTION.fullmatch(str(record.get("description") or ""))
        user = (m_old.group("user") or None) if m_old else None
    return StudyAreaCreation(method=method, kind=str(record.get("kind") or "rectangle"),
                             copied_from=record.get("copied_from") if method == "copied" else None,
                             created_utc=record.get("created_utc"), user_description=user)


# ------------------------------------------------------------------ creating an area (phase 3)
Shape = geo.PolygonInput | geo.CircleInput | geo.RectangleInput


class AreaIssue(BaseModel):
    code: str = Field(description="machine-readable reason (the interface translates it)")
    message: str = Field(description="English explanation")
    details: dict[str, Any]


class RectangleOut(BaseModel):
    center_lat: float
    center_lon: float
    width_m: float = Field(description="east-west receiver size, as configs/study_area.yaml receives it")
    height_m: float = Field(description="north-south receiver size")
    area_m2: float
    area_km2: float


class AreaLimitsOut(BaseModel):
    min_side_m: float
    max_side_m: float
    max_km2: float
    proposed_min_km2: float
    measured_km2: float
    margin_min_m: float
    margin_max_m: float
    configured_margin_m: float
    source: str


class AreaProposalIn(BaseModel):
    name: str | None = Field(None, description="^[a-z][a-z0-9_]{2,47}$, unique; optional for a proposal")
    shape: Shape = Field(description="the drawn outline: a GeoJSON Polygon, a circle, or a rectangle (bounds, or "
                                     "centre with width and height: the core's rectangle as entered)")
    margin_m: float = Field(150.0, description="buildings kept beyond the receivers")
    description: str = Field("", max_length=2000)


class AreaProposalOut(BaseModel):
    name: str | None
    kind: str
    margin_m: float
    valid: bool = Field(description="no refusal: POST /api/v1/study-areas would create it")
    rectangle: RectangleOut | None = Field(description="the enclosing local rectangle that is simulated")
    outline: GeoJsonPolygon | None = Field(description="the outline as drawn (shown only)")
    outline_area_m2: float | None
    receiver_box: GeoJsonPolygon | None
    clip_box: GeoJsonPolygon | None
    errors: list[AreaIssue] = Field(description="refusals")
    warnings: list[AreaIssue]
    limits: AreaLimitsOut


class AreaCreateIn(AreaProposalIn):
    display_name: str | None = Field(None, max_length=200, description="Editable human-readable place name")
    name: str = Field(description="^[a-z][a-z0-9_]{2,47}$, unique")
    project_id: str | None = Field(None, max_length=36, description=(
        "the project the new area belongs to (its study_areas row is made at once); 404 when there is no such project"))
    copied_from: str | None = Field(None, max_length=48, description=(
        "the configured study area whose boundary this one copies (centre, receiver area, building margin): checked "
        "against it (422 copy_unknown_area, copy_mismatch) and recorded; the shape must be its centre and size"))


class AreaCreatedOut(BaseModel):
    name: str
    created_utc: str
    kind: str
    rectangle: RectangleOut
    margin_m: float
    description: str
    warnings: list[AreaIssue]
    config: dict[str, Any] = Field(description="configs/study_area.yaml checksums before and after, and its backup")
    area: StudyAreaOut


def _outline_check(shape) -> dict:
    """geometry.py's validation of the drawn outline (validity, area in UTM); a refused outline is invalid."""
    try:
        g = geo.validate_geometry(shape)
    except ApiError as exc:
        return {"valid": False, "reason": exc.message, "area_m2": None}
    return {"valid": g.valid, "reason": g.reason, "area_m2": g.area_m2}


def _area_out(base: Path, name: str) -> StudyAreaOut:
    found = next((a for a in list_study_areas_at(base) if a.name == name), None)
    if found is None:
        raise not_found("study area", name)
    return found


@router.post("/proposal", response_model=AreaProposalOut)
def propose_study_area(body: AreaProposalIn, request: Request) -> AreaProposalOut:
    """What creating this area would write: the enclosing local rectangle (the simulated area), refusals and
    warnings (live validation, A6). Writes nothing."""
    shape = body.shape.model_dump()
    return AreaProposalOut(**svc.proposal(root(request), shape, margin_m=body.margin_m, name=body.name,
                                          description=body.description, outline_check=_outline_check(body.shape)))


@router.post("", status_code=201, response_model=AreaCreatedOut)
def create_study_area(body: AreaCreateIn, request: Request) -> AreaCreatedOut:
    """Append a new provisional study area (the outline's enclosing rectangle) to configs/study_area.yaml. 422 or
    409 (`area_refused`, details.proposal) when refused; 500 `config_write_failed` (the file is restored)."""
    base = root(request)
    db = request.app.state.db
    if body.project_id is not None:
        with db.session() as s:
            project = s.get(Project, body.project_id)             # checked before anything is written
            if project is None:
                raise ApiError(404, "not_found", f"No project {body.project_id!r}")
            projects_svc.require_active(project)
    display_name = projects_svc.clean_name(body.display_name) if body.display_name else None
    record = svc.create_area(base, body.shape.model_dump(), name=body.name, margin_m=body.margin_m,
                             description=body.description, outline_check=_outline_check(body.shape),
                             db=db, copied_from=body.copied_from)
    if body.project_id is not None:
        projects_svc.attach_area(db, base, body.project_id, body.name, display_name=display_name)
    return AreaCreatedOut(**{k: record[k] for k in ("name", "created_utc", "kind", "rectangle", "margin_m",
                                                    "description", "warnings", "config")},
                          area=_area_out(base, body.name))


# ------------------------------------------------------------------ scene builds (listed before /{area}/... routes)
class BuildOptionsOut(BaseModel):
    height_model: str | None
    seed: int | None
    height_datasets: list[str]
    add_footprints: list[str]
    observations: str | None = Field(description="the observation file (data/raw/heights/<area>/studio-*.csv)")
    observations_sha256: str | None
    observation_count: int


class BuildImportOut(BaseModel):
    state: str
    resumed: bool = Field(False, description="run again at start-up after a stopped server left it running")
    migration_id: str | None = None
    error: str | None = None
    started_utc: str | None = None
    finished_utc: str | None = None


class BuildOut(BaseModel):
    id: str
    area: str
    origin: str = Field(description="build | observations")
    variant: str = Field(description="the variant the build makes (scripts/build_dataset.py naming)")
    built_variant: str | None = Field(description="the variant the script reported")
    options: BuildOptionsOut
    command: list[str]
    state: Literal["queued", "running", "completed", "failed", "interrupted", "cancelled"]
    fingerprint: str | None = None
    reused: bool = False
    created_utc: str
    started_utc: str | None
    finished_utc: str | None
    exit_code: int | None
    seconds: float | None
    error: str | None
    note: str | None = Field(None, description="how a build that a stopped server left running was settled")
    database_import: BuildImportOut | None = Field(None, description="the database import after a completed build")
    log_tail: list[str] = Field(default_factory=list)


def _builds(request: Request) -> DatasetBuilds:
    return request.app.state.dataset_builds


def _build_out(b: dict) -> BuildOut:
    return BuildOut(**{k: v for k, v in b.items() if k in BuildOut.model_fields}, database_import=b.get("import"))


@router.get("/builds", response_model=list[BuildOut])
def list_builds(request: Request, area: str | None = Query(None),
                limit: int = Query(20, ge=1, le=200)) -> list[BuildOut]:
    """Scene builds started from the studio, newest first (without log lines)."""
    if area is not None:
        checked(area, AREA_ID, "study area")
    return [_build_out(b) for b in _builds(request).list(area, limit)]


@router.post("/builds/{build_id}/cancel", response_model=BuildOut)
def cancel_build(build_id: str, request: Request) -> BuildOut:
    return _build_out(_builds(request).cancel(build_id))


@router.get("/builds/{build_id}", response_model=BuildOut)
def get_build(build_id: str, request: Request, tail: int = Query(40, ge=0, le=400)) -> BuildOut:
    """One build with the last `tail` lines of its log."""
    return _build_out(_builds(request).get(build_id, tail))


def _load(folder: Path) -> dict:
    """The slim collection (serialised once) and the records by id, for one buildings.geojson version."""
    def compute():
        # read here, not through read_json: this cache keeps the parsed records once
        data = json.loads((folder / "buildings.geojson").read_text(encoding="utf-8"))
        by_id, features, counts = {}, [], Counter()
        for f in data.get("features") or []:
            p = f.get("properties") or {}
            bid = str(p.get("building_id"))
            cat = display_category(p)
            counts[cat] += 1
            h = p.get("height_m")
            by_id[bid] = f
            features.append({"type": "Feature", "geometry": f.get("geometry"),
                             "properties": {"id": bid, "h": None if h is None else round(float(h), 1), "cat": cat,
                                            "src": p.get("height_source"), "area": p.get("footprint_area_m2")}})
        body = json_bytes({"type": "FeatureCollection", "area": folder.parent.name, "variant": folder.name,
                           "licence": data.get("licence"), "features": features})
        return {"body": body, "by_id": by_id, "counts": dict(counts)}

    return _BUILDINGS.get(stamp(folder / "buildings.geojson"), compute)


@router.get("/{area}/variants/{variant}/buildings", response_model=BuildingCollection)
def list_buildings(area: str, variant: str, request: Request) -> Response:
    """Footprints (WGS84) with slim properties. ETag + no-cache: a rebuilt scene is fetched again."""
    return etagged(request, _load(scene_dir(root(request), area, variant))["body"])


@router.get("/{area}/variants/{variant}/buildings/{building_id:path}", response_model=BuildingDetail)
def get_building(area: str, variant: str, building_id: str, request: Request) -> BuildingDetail:
    """One building's full record. Ids contain "/" (way/123, 3d_globfp/rec/585597): the rest of the path."""
    folder = scene_dir(root(request), area, variant)
    checked(building_id, BUILDING_ID, "building")
    f = _load(folder)["by_id"].get(building_id)
    if f is None:
        raise not_found("building", building_id)
    props = f.get("properties") or {}
    return BuildingDetail(id=building_id, area=area, variant=variant, display_category=display_category(props),
                          geometry=f.get("geometry") or {}, properties=finite(props)[0])


@router.get("/{area}/variants/{variant}/quality", response_model=QualityOut)
def get_quality(area: str, variant: str, request: Request) -> QualityOut:
    folder = scene_dir(root(request), area, variant)
    path = folder / "quality_report.json"
    if not path.is_file():
        raise not_found("quality report", f"{area}/{variant}")
    report, replaced = finite(read_json(path))
    counts = _load(folder)["counts"]
    return QualityOut(area=area, variant=variant, report=report, non_finite_replaced=replaced,
                      buildings=sum(counts.values()), display_category_counts=counts)


# ------------------------------------------------------------------ statistics (phase 4, legacy Study area page)
class ProvenanceCounts(BaseModel):
    buildings: int
    documented: int = Field(description="observed + estimated")
    synthetic: int = Field(description="Synthetic Urban Model draws (estimated building heights, never observations)")
    placeholder: int
    observed: int
    estimated: int
    shares: dict[str, float | None]
    seed: int | None


class TallBuilding(BaseModel):
    building_id: str
    height_m: float
    category: str
    source: str | None
    method: str | None
    alternatives: list[dict[str, Any]]


class ObservationGroup(BaseModel):
    priorities: list[str]
    accepted: list[str]
    preferred: list[str]
    required: int
    observed: int


class Gate(BaseModel):
    state: str = Field(description="as recorded (English)")
    state_key: str = Field(description="stable key of the state, for translation at display time")
    detail: str


class ExternalEvaluation(BaseModel):
    dataset: str
    title: str
    licence: str
    file: str
    values: dict[str, Any] | None = Field(description="aggregate values only; null: no evaluation was made")
    left_out: list[str] = Field(description="entries describing single buildings, left out")


class AreaStatistics(BaseModel):
    area: str
    variant: str
    role: str
    study_district: bool
    provenance: ProvenanceCounts
    display_category_counts: dict[str, int]
    tallest: list[TallBuilding] = Field(description="the 25 tallest buildings with their provenance (shown in the "
                                                    "local studio only; never part of an export)")
    tallest_restricted: bool = Field(False, description="the variant's heights include GlobalBuildingAtlas values "
                                                       "(by its recorded height provenance): shown here only")
    tallest_licence: str | None = Field(description="licence note when heights come from a restricted dataset "
                                                    "(English, recorded; the interface shows its own translation)")
    observations: list[ObservationGroup] | None = Field(description="study district: required observations per "
                                                                    "priority group (bns.analysis.readiness)")
    observations_state: str | None
    methodology: list[dict[str, str]] | None = Field(description="bns.app.configuration.study_area_rows as recorded "
                                                                 "(English), each with `key` and `configuration_key` "
                                                                 "for translation at display time")
    site_rule: list[dict[str, str]] | None = Field(description="bns.app.configuration.site_rule_rows as recorded, "
                                                               "with the same keys")
    candidates_gate: Gate | None
    external: list[ExternalEvaluation]


@router.get("/{area}/variants/{variant}/statistics", response_model=AreaStatistics)
def get_area_statistics(area: str, variant: str, request: Request) -> AreaStatistics:
    """The legacy Study area page's statistics, from the core: counts by provenance, the tallest buildings,
    observation progress, methodology, the site rule and candidate gate (study district), and the external
    height-dataset evaluations as aggregate values only (no per-building GlobalBuildingAtlas value)."""
    from bns.analysis import readiness
    from bns.app import area_statistics as st
    from bns.app import configuration
    from bns.reporting.report import gba_derived

    base = root(request)
    folder = scene_dir(base, area, variant)
    path = folder / "quality_report.json"
    quality = read_json(path) if path.is_file() else {}
    loaded = _load(folder)
    info = study_area(base, area)
    district = info.role == "study district"
    groups = state = methodology = rule = gate = None
    if district:
        gates = {g.id: g for g in readiness.indicators(base)}
        obs = gates.get("observations")
        if obs is not None:
            groups = [ObservationGroup(**{k: g.get(k) or ([] if k in ("accepted", "preferred") else 0)
                                          for k in ObservationGroup.model_fields})
                      for g in obs.data.get("groups") or []]
            state = obs.state
        methodology = st.keyed(configuration.study_area_rows(base, area))
        rule = st.keyed(configuration.site_rule_rows(base))
        cand = gates.get("candidates")
        gate = Gate(state=cand.state, state_key=st.row_key(cand.state), detail=cand.detail) if cand else None
    gba = gba_derived({"area": {"name": area, "variant": variant}}, base)     # the variant's height provenance
    return AreaStatistics(
        area=area, variant=variant, role=info.role, study_district=district,
        provenance=ProvenanceCounts(**st.provenance_counts(quality)), display_category_counts=loaded["counts"],
        tallest=[TallBuilding(**r) for r in st.tallest_buildings(list(loaded["by_id"].values()), 25)],
        tallest_restricted=gba,
        tallest_licence=("GlobalBuildingAtlas heights (CC BY-NC 4.0): shown on this computer only, never exported"
                         if gba else None),
        observations=groups, observations_state=state, methodology=methodology, site_rule=rule, candidates_gate=gate,
        external=[ExternalEvaluation(**e) for e in st.external_evaluations(base, area)])


# ------------------------------------------------------------------ OpenStreetMap snapshots (phase 3)
class SnapshotOut(BaseModel):
    name: str
    sha256: str | None
    bytes: int
    source: dict[str, Any] = Field(description="overpass (endpoint) or file (format, the file's own SHA-256, the "
                                               "original of a converted .osm file, the conversion report)")
    fetched_utc: str | None
    imported_utc: str | None
    osm_base_utc: str | None
    licence: str | None
    bbox_south_west_north_east: list[float] | None
    extent: dict[str, Any] | None = Field(None, description="building count and WGS84 bounds of the stored file")
    warnings: list[AreaIssue] = Field(default_factory=list)


class FetchIn(BaseModel):
    confirm: Literal[True] = Field(description="the user confirmed a download from the Overpass API")


def _area_name(area: str) -> str:
    checked(area, AREA_ID, "study area")
    return area


def _writable(request: Request, area: str) -> str:
    """The area's name for a write of building data or observations: an archived or deleted area keeps its records
    readable but takes nothing new (409 area_inactive, area_lifecycle.require_available), checked before any file is
    written. Legacy areas without a project record stay usable."""
    name = _area_name(area)
    with request.app.state.db.session() as s:
        require_available(s, name)
    return name


@router.get("/{area}/snapshot", response_model=SnapshotOut)
def get_snapshot(area: str, request: Request) -> SnapshotOut:
    """The area's stored OpenStreetMap snapshot (404 when it has none yet)."""
    base = root(request)
    info = svc.snapshot_details(base, study_area(base, _area_name(area)))
    if info is None:
        raise not_found("snapshot of", area)
    return SnapshotOut(**info)


@router.post("/{area}/snapshots", status_code=201, response_model=SnapshotOut)
async def upload_snapshot(area: str, request: Request, file: Annotated[UploadFile, File()],
                          format: Annotated[Literal["overpass_json", "osm_xml"], Query(
                              description="overpass_json (as data/raw/osm stores it) or osm_xml (.osm)")]
                          ) -> SnapshotOut:
    """Store a local OpenStreetMap file as the area's NEW snapshot (never overwrites; 409 when one exists). The
    file name is recorded as text only; an .osm file is converted (bns.geospatial.osm_xml) and kept beside it."""
    base = root(request)
    name = await run_in_threadpool(_writable, request, area)
    raw = await file.read(svc.OSM_MAX_BYTES + 1)
    info = await run_in_threadpool(svc.import_snapshot, base, name, raw, format, file.filename, request.app.state.db)
    return SnapshotOut(**info)


@router.post("/{area}/snapshots/fetch", status_code=201, response_model=SnapshotOut)
def fetch_snapshot(area: str, body: FetchIn, request: Request) -> SnapshotOut:
    """Download the area's buildings from the Overpass API (explicit user action, `confirm: true`) as its new
    snapshot. 502 `overpass_failed` when no endpoint answers."""
    return SnapshotOut(**svc.fetch_snapshot(root(request), _writable(request, area), request.app.state.db))


@router.get("/{area}/snapshots/fetch")
def download_status(area: str, request: Request) -> dict:
    return svc.download_status(root(request), _area_name(area))


@router.delete("/{area}/snapshots/fetch")
def cancel_download(area: str, request: Request) -> dict:
    return svc.cancel_download(root(request), _area_name(area))


class ReuseSnapshotIn(BaseModel):
    source: str = Field(min_length=3, max_length=48)


@router.get("/{area}/snapshots/compatible")
def compatible_snapshots(area: str, request: Request) -> list[dict]:
    return svc.compatible_snapshots(root(request), _area_name(area))


@router.post("/{area}/snapshots/reuse", status_code=201, response_model=SnapshotOut)
def reuse_snapshot(area: str, body: ReuseSnapshotIn, request: Request) -> SnapshotOut:
    return SnapshotOut(**svc.reuse_snapshot(root(request), _writable(request, area), body.source,
                                            request.app.state.db))


# ------------------------------------------------------------------ builds of one area
class HeightModelOption(BaseModel):
    name: str
    kind: str
    approved: bool
    rationale: str
    synthetic: bool = Field(description="Synthetic Urban Model: heights are synthetic, never observations")


class DatasetOption(BaseModel):
    key: str
    name: str
    licence: str | None
    available: bool = Field(description="an extract for this area exists (scripts/import_height_dataset.py)")


class BuildOptions(BaseModel):
    area: str
    default_seed: int
    snapshot: SnapshotOut | None
    height_models: list[HeightModelOption]
    height_datasets: list[DatasetOption]
    footprint_datasets: list[DatasetOption]
    worklist_required: bool
    running: BuildOut | None


class BuildIn(BaseModel):
    versioned: bool = False
    force_new: bool = False
    include_observations: bool = False
    height_model: str | None = Field(None, description="name in configs/height_models.yaml (none: OSM heights)")
    seed: int | None = Field(None, description="random seed of the height model (the script's default is 42)")
    height_datasets: list[str] = Field(default_factory=list, max_length=4)
    add_footprints: list[str] = Field(default_factory=list, max_length=4)


@router.get("/{area}/build-options", response_model=BuildOptions)
def get_build_options(area: str, request: Request) -> BuildOptions:
    """What a build of this area can use: height models, dataset extracts, the stored snapshot, a running build."""
    out = _builds(request).options(_area_name(area))
    running = out.pop("running")
    return BuildOptions(**out, running=_build_out(running) if running else None)


@router.post("/{area}/builds", status_code=202, response_model=BuildOut)
def start_build(area: str, body: BuildIn, request: Request) -> BuildOut:
    """Build the area's scene with scripts/build_dataset.py in the background. 409 `build_running`,
    `simulation_running` (they would share the CPU), `snapshot_missing`, `variant_exists`; follow it with
    GET /builds/{id} or the event stream (topic dataset)."""
    name = _area_name(area)
    with _db(request).session() as s:
        require_available(s, name)
    observations = None
    if body.include_observations:
        records = svc.list_observations(_db(request), root(request), name)
        if records:
            raw = svc_builds.ht.render_observations_csv(svc.export_rows(records), comment=(
                f"Observations recorded in the Local Web Studio for {name} ({len(records)} rows). "
                "method_class: measured | documented (observed), storey_count | visual_estimate (estimated)"))
            observations = (raw, [o["id"] for o in records])
    b = _builds(request).start(name, height_model=body.height_model, seed=body.seed,
                               height_datasets=body.height_datasets, add_footprints=body.add_footprints,
                               observations=observations, versioned=body.versioned or body.force_new,
                               force_new=body.force_new)
    return _build_out(b)


# ------------------------------------------------------------------ observations (A12) and the worklist
MethodClass = Literal["measured", "documented", "storey_count", "visual_estimate"]


class ObservationValues(BaseModel):
    method_class: MethodClass = Field(description="measured | documented (observed); storey_count | visual_estimate "
                                                  "(estimated)")
    height_m: float | None = Field(None, gt=0)
    storeys: int | None = Field(None, ge=1, le=200)
    uncertainty_m: float | None = Field(None, ge=0)
    method: str = Field("", max_length=500, description="how the height was obtained, in words (instrument, "
                                                        "drawing, count); written to the observations file")
    source: str = Field("", max_length=500)
    note: str = Field("", max_length=2000)
    observer: str = Field("", max_length=80)
    observed_at: str | None = Field(None, description="date of the observation, YYYY-MM-DD")


class ObservationCreate(ObservationValues):
    building_id: str
    variant: str = Field(description="the variant the building was selected in (it must hold the building)")


class ObservationUpdate(ObservationValues):
    revision: int = Field(description="the revision that was read (optimistic: 409 when it changed)")


class ObservationOut(ObservationValues):
    id: str
    area: str
    building_id: str
    priority: str | None = Field(description="worklist priority when the building is listed")
    status: str = Field(description="recorded | exported (in the latest observation file)")
    category: str | None = Field(description="the category the core gives it: observed or estimated")
    resulting_height_m: float | None = Field(description="the height a build takes (storeys x storey height for a "
                                                         "storey count without a height)")
    created_at: str
    revision: int
    photo_artifact_id: str | None


class WorklistItem(BaseModel):
    building_id: str
    priority: str | None
    map_no: int | None
    why: str
    accepted: list[str] = Field(description="method classes that satisfy this building")
    current_height_m: float | None
    current_category: str | None
    current_source: str | None
    state: Literal["done", "insufficient", "missing"]
    observation_id: str | None


class WorklistOut(BaseModel):
    area: str
    configured: bool = Field(description="the area has an observation requirement in configs/study_area.yaml")
    worklist: str | None
    required_priorities: list[str]
    method_requirements: dict[str, list[str]]
    preferred: dict[str, list[str]]
    stage: str | None
    listed: int
    observed: int
    missing: int
    insufficient: int
    items: list[WorklistItem]


class ApplyIn(BaseModel):
    versioned: bool = False
    base_variant: str = Field(description="the variant whose build options the new variant keeps (height model, "
                                          "seed, datasets); its observations are replaced by the area's")


def _db(request: Request):
    return request.app.state.db


@router.get("/{area}/observations", response_model=list[ObservationOut])
def list_observations(area: str, request: Request) -> list[ObservationOut]:
    """The area's building observations (one per building), oldest first."""
    return [ObservationOut(**o) for o in svc.list_observations(_db(request), root(request), _area_name(area))]


@router.post("/{area}/observations", status_code=201, response_model=ObservationOut)
def create_observation(area: str, body: ObservationCreate, request: Request) -> ObservationOut:
    """Record an observation of a building's height. The scene's recorded heights never change: an observation
    enters a dataset only through "apply" (a new observation file and a new variant)."""
    base, name = root(request), _writable(request, area)
    checked(body.variant, VARIANT_ID, "dataset variant")
    checked(body.building_id, BUILDING_ID, "building")
    if body.building_id not in _load(scene_dir(base, name, body.variant))["by_id"]:
        raise ApiError(422, "unknown_building", f"The variant {body.variant} has no building {body.building_id!r}",
                       {"building_id": body.building_id, "variant": body.variant})
    values = body.model_dump(exclude={"building_id", "variant"})
    return ObservationOut(**svc.create_observation(_db(request), base, name, body.building_id, values))


@router.put("/{area}/observations/{observation_id}", response_model=ObservationOut)
def update_observation(area: str, observation_id: str, body: ObservationUpdate, request: Request) -> ObservationOut:
    """Change an observation (409 `revision_conflict` with the current one when it changed since it was read)."""
    values = body.model_dump(exclude={"revision"})
    return ObservationOut(**svc.update_observation(_db(request), root(request), _writable(request, area),
                                                   observation_id, body.revision, values))


@router.delete("/{area}/observations/{observation_id}", status_code=204)
def delete_observation(area: str, observation_id: str, request: Request,
                       revision: int = Query(description="the revision that was read")) -> Response:
    """Remove an observation (its values stay in the audit log)."""
    svc.delete_observation(_db(request), root(request), _writable(request, area), observation_id, revision)
    return Response(status_code=204)


@router.post("/{area}/observations/{observation_id}/photo", response_model=ObservationOut)
async def attach_observation_photo(area: str, observation_id: str, request: Request,
                                   file: Annotated[UploadFile, File()],
                                   revision: Annotated[int, Form()]) -> ObservationOut:
    """A photograph of the observed building (A12): a JPEG or PNG recognised by its bytes, at most 15 MiB, its
    metadata (EXIF with GPS position, text chunks) stripped losslessly, stored as an artifact (download it from
    /api/v1/artifacts/{photo_artifact_id}) and linked to the observation. 409 when the observation changed."""
    from bns_studio.api.artifacts import store

    name = await run_in_threadpool(_writable, request, area)
    raw = await file.read(svc.MAX_PHOTO_BYTES + 1)
    out = await run_in_threadpool(svc.attach_photo, _db(request), root(request), store(request.app),
                                  name, observation_id, revision, raw, file.filename)
    return ObservationOut(**out)


@router.delete("/{area}/observations/{observation_id}/photo", response_model=ObservationOut)
def detach_observation_photo(area: str, observation_id: str, request: Request,
                             revision: int = Query(description="the revision that was read")) -> ObservationOut:
    """Unlink the photograph; its artifact stays (photographs are never deleted)."""
    return ObservationOut(**svc.detach_photo(_db(request), root(request), _writable(request, area), observation_id,
                                             revision))


@router.get("/{area}/worklist", response_model=WorklistOut)
def get_worklist(area: str, request: Request) -> WorklistOut:
    """The configured observation worklist (P0/P1/P2/S of configs/study_area.yaml) and what is still missing,
    by the core's rule (bns.geospatial.pipeline.observation_status with the accepted method classes)."""
    base, name = root(request), _area_name(area)
    return WorklistOut(**svc.worklist(base, name, svc.list_observations(_db(request), base, name)))


@router.post("/{area}/observations/apply", status_code=202, response_model=BuildOut)
def apply_observations(area: str, body: ApplyIn, request: Request) -> BuildOut:
    """Export the area's observations to a NEW file data/raw/heights/<area>/studio-<UTC>.csv (the fieldwork format
    scripts/build_dataset.py --observations reads; SHA-256 recorded) and build a new variant with it, keeping the
    base variant's height model, seed and datasets. 409 `variant_exists` when these observations are applied."""
    base, name = root(request), _area_name(area)
    with _db(request).session() as s:
        require_available(s, name)
    checked(body.base_variant, VARIANT_ID, "dataset variant")
    scene_dir(base, name, body.base_variant)
    try:
        options = svc_builds.parse_variant(body.base_variant)
    except ValueError as exc:
        raise ApiError(422, "unknown_variant_options", str(exc), {"variant": body.base_variant}) from exc
    observations = svc.list_observations(_db(request), base, name)
    if not observations:
        raise ApiError(422, "no_observations", "The area has no observation to apply")
    rows = svc.export_rows(observations)
    raw = svc_builds.ht.render_observations_csv(rows, comment=(
        f"Observations recorded in the Local Web Studio for {name} ({len(rows)} rows). method_class: measured | "
        "documented (observed), storey_count | visual_estimate (estimated)"))
    b = _builds(request).start(name, height_model=options["height_model"], seed=options["seed"],
                               height_datasets=options["height_datasets"], add_footprints=options["add_footprints"],
                               observations=(raw, [o["id"] for o in observations]), origin="observations",
                               versioned=body.versioned)
    return _build_out(b)


# ------------------------------------------------------------------ services
IMPORT_WAIT_SECONDS = 120.0       # how long a finished build waits for another process's import


def install(app: FastAPI) -> None:
    settings, db = app.state.settings, app.state.db

    def import_scenes() -> dict:
        """The legacy import after a completed build (idempotent: it adds the new scene build and its buildings),
        under the cross-process import lock. Another process importing (the command line, another server) is
        recorded on the build as `busy`: the scene is on disk and the next import adds it."""
        from bns_studio.migration import lock
        from bns_studio.migration.importer import run_import

        data = Path(settings.data_dir)
        try:
            with lock.import_lock(db.path, wait=IMPORT_WAIT_SECONDS):
                report = run_import(Path(settings.root), db, data / "migrations", backup_dir=data / "backups")
        except lock.ImportBusy as exc:
            return {"state": "busy", "error": f"{exc}; the scene is built and the next import adds it"}
        return {"state": report.state, "migration_id": report.migration_id, "error": report.error}

    app.state.dataset_builds = DatasetBuilds(Path(settings.root), db, import_scenes)
    app.state.on_start.append(lambda app: app.state.dataset_builds.reconcile())
