"""A temporary repository root for the Study Area write tests: copies of the configuration files and of
scripts/build_dataset.py (so the CLI builds into the temporary root, never into the repository), an empty
data/raw/osm, and a tiny OpenStreetMap snapshot made in code (no network, no real data needed).

The real configs/study_area.yaml is never written by a test: the studio's services take the root from the
settings, and the tests point it here.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns.geospatial.study_area import local_transformer
from bns.runtime import PROJECT_ROOT
from bns_studio.main import create_app
from bns_studio.settings import Settings

# a place in Baghdad away from the configured areas (about 4 km south-west of Tahrir Square)
TINY_CENTRE = (44.3700, 33.3000)          # lon, lat
TINY_SIZE = (600.0, 500.0)


def make_root(base: Path) -> Path:
    root = base / "repo"
    (root / "configs").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "data" / "raw" / "osm").mkdir(parents=True)
    for path in (PROJECT_ROOT / "configs").glob("*.yaml"):      # all of them: the database import reads several
        shutil.copyfile(path, root / "configs" / path.name)
    shutil.copyfile(PROJECT_ROOT / "scripts" / "build_dataset.py", root / "scripts" / "build_dataset.py")
    return root


def copy_snapshot(root: Path, name: str) -> None:
    """A snapshot of the repository (data/raw/osm/<name>.json and .meta.json), copied byte for byte."""
    for suffix in (".json", ".meta.json"):
        shutil.copyfile(PROJECT_ROOT / "data" / "raw" / "osm" / f"{name}{suffix}",
                        root / "data" / "raw" / "osm" / f"{name}{suffix}")


def copy_worklist(root: Path, rel: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PROJECT_ROOT / rel, target)


# (x, y, side, tags) in metres around TINY_CENTRE
TINY_BUILDINGS = [
    (0.0, 0.0, 20.0, {"building": "yes", "height": "12"}),
    (60.0, 0.0, 16.0, {"building": "apartments", "building:levels": "4"}),
    (-80.0, 40.0, 24.0, {"building": "yes"}),
    (120.0, -90.0, 30.0, {"building": "commercial"}),
    (-150.0, -120.0, 18.0, {"building": "yes"}),
]


def tiny_snapshot(centre=TINY_CENTRE, buildings=TINY_BUILDINGS) -> bytes:
    """Overpass JSON ("out geom") of a few square buildings, as osm_source.fetch_snapshot stores a download."""
    lon0, lat0 = centre
    t = local_transformer(lat0, lon0)
    elements = []
    for i, (x, y, side, tags) in enumerate(buildings, start=1):
        h = side / 2
        ring = [(x - h, y - h), (x + h, y - h), (x + h, y + h), (x - h, y + h), (x - h, y - h)]
        lon, lat = t.transform([p[0] for p in ring], [p[1] for p in ring], direction="INVERSE")
        elements.append({"type": "way", "id": 900000 + i, "tags": tags,
                         "geometry": [{"lat": round(b, 7), "lon": round(a, 7)} for a, b in zip(lon, lat, strict=True)]})
    elements.append({"type": "way", "id": 800001, "tags": {"highway": "residential"},
                     "geometry": [{"lat": lat0, "lon": lon0}, {"lat": lat0 + 0.001, "lon": lon0}]})
    return json.dumps({"version": 0.6, "generator": "test", "elements": elements}, indent=1).encode()


def tiny_osm_xml(centre=TINY_CENTRE, buildings=TINY_BUILDINGS) -> bytes:
    """The same buildings as an .osm XML file (nodes, ways), as JOSM saves it."""
    lon0, lat0 = centre
    t = local_transformer(lat0, lon0)
    nodes, ways, nid = [], [], 1
    for i, (x, y, side, tags) in enumerate(buildings, start=1):
        h = side / 2
        corners = [(x - h, y - h), (x + h, y - h), (x + h, y + h), (x - h, y + h)]
        refs = []
        for cx, cy in corners:
            lon, lat = t.transform(cx, cy, direction="INVERSE")
            nodes.append(f'  <node id="{nid}" lat="{lat:.7f}" lon="{lon:.7f}" version="1"/>')
            refs.append(nid)
            nid += 1
        refs.append(refs[0])
        body = "".join(f'<nd ref="{r}"/>' for r in refs) + "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items())
        ways.append(f'  <way id="{900000 + i}" version="1">{body}</way>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6" generator="JOSM">\n'
            + "\n".join(nodes + ways) + "\n</osm>\n").encode()


def tiny_area_body(name: str, **extra) -> dict:
    lon, lat = TINY_CENTRE
    body = {"name": name, "margin_m": 150.0, "description": "test area",
            "shape": {"kind": "rectangle", "center": [lon, lat], "width_m": TINY_SIZE[0], "height_m": TINY_SIZE[1]}}
    return {**body, **extra}


# ------------------------------------------------------------------ fixtures (imported by the test modules)
H = {"X-CSRF-Token": TOKEN}


@pytest.fixture
def area_root(tmp_path) -> Path:
    return make_root(tmp_path)


@pytest.fixture
def studio(tmp_path, area_root):
    settings = Settings(root=area_root, data_dir=tmp_path / "studio", static_dir=tmp_path / "dist",
                        session_token=TOKEN)
    with TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as c:
        yield c
