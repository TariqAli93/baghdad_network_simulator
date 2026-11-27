"""Study areas, their dataset variants, building footprints with height provenance, and quality reports.

Areas come from configs/study_area.yaml (bns.geospatial.study_area); variants are the built scenes
data/scenes/<area>/<variant>/scene.xml; buildings are the scene's buildings.geojson (already WGS84). A
building's display category follows app/ui.py height_display_category: "synthetic" when the category is
placeholder and the source a height model ("model:..."), else the recorded category. A synthetic height is
never an observation.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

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

router = APIRouter(prefix="/api/v1/study-areas", tags=["study-areas"])
_BUILDINGS = KeyedCache(size=4)      # parsed footprints: a few MB per variant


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


def display_category(props: dict) -> str:
    """app/ui.py height_display_category on a buildings.geojson record."""
    if props.get("height_category") == "placeholder" and str(props.get("height_source") or "").startswith("model:"):
        return "synthetic"
    return str(props.get("height_category"))


def variants(base: Path, area: str) -> list[str]:
    folder = base / "data" / "scenes" / area
    return sorted(d.name for d in folder.iterdir() if (d / "scene.xml").exists()) if folder.is_dir() else []


def scene_dir(base: Path, area: str, variant: str) -> Path:
    checked(area, AREA_ID, "study area")
    checked(variant, VARIANT_ID, "dataset variant")
    study_area(base, area)
    scenes = base / "data" / "scenes"
    folder = child(child(scenes, area, "study area"), variant, "dataset variant")
    if not (folder / "buildings.geojson").is_file():
        raise not_found("dataset variant", f"{area}/{variant}")
    return folder


def _polygon(area, minx, miny, maxx, maxy) -> GeoJsonPolygon:
    xs, ys = densified_box(minx, miny, maxx, maxy)
    return GeoJsonPolygon(coordinates=[[list(p) for p in to_wgs84(area, xs, ys)]])


@router.get("", response_model=list[StudyAreaOut])
def list_study_areas(request: Request) -> list[StudyAreaOut]:
    base = root(request)
    out = []
    for name, a in study_areas(base).items():
        sx, sy = a.receiver_size_m
        hx, hy = a.half_extent_m
        out.append(StudyAreaOut(
            name=name, role=a.role, approved=a.approved, research_dataset=a.is_research_dataset,
            description=" ".join(a.description.split()), center_lat=a.center_lat, center_lon=a.center_lon,
            receiver_area_m=[sx, sy], margin_m=a.margin_m, snapshot=a.snapshot,
            primary_variant=area_config(base, name).get("primary_variant"), variants=variants(base, name),
            receiver_box=_polygon(a, -sx / 2, -sy / 2, sx / 2, sy / 2), clip_box=_polygon(a, -hx, -hy, hx, hy)))
    return out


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
