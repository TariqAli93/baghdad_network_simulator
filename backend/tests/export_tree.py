"""Temporary roots for the Phase 4 export and roadmap tests (the repository's outputs are never written).

gba_root(base): copies of configs/*.yaml, the local GlobalBuildingAtlas extract (git-ignored, stays in the
temporary folder) and one real run made into a "GBA run": its dataset variant is osm+gba and its site's roof
height is the building's GBA height, in every file that names it. That is the positive control of the GBA scan:
the run folder holds the value, no export of it may.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from bns.runtime import PROJECT_ROOT

SOURCE_RUN = "multi_site-tahrir_bab_al_sharqi_v2-osm-preview-1sites-20261127T001247Z"
GBA_RUN = "multi_site-tahrir_bab_al_sharqi_v2-osm+gba-preview-1sites-20261127T001247Z"
GBA_RAW = PROJECT_ROOT / "data" / "raw" / "heights" / "gba" / "tahrir_bab_al_sharqi_v2.json"


def config_root(base: Path) -> Path:
    root = base / "repo"
    (root / "configs").mkdir(parents=True)
    for path in (PROJECT_ROOT / "configs").glob("*.yaml"):
        shutil.copyfile(path, root / "configs" / path.name)
    (root / "configs" / "invalidated_runs.yaml").write_text("runs: {}\n", encoding="utf-8")
    (root / "docs").mkdir()
    shutil.copyfile(PROJECT_ROOT / "docs" / "references.md", root / "docs" / "references.md")
    return root


def gba_root(base: Path) -> tuple[Path, float]:
    """(root, the GBA height planted in the run)."""
    src = PROJECT_ROOT / "outputs" / "runs" / "development" / SOURCE_RUN
    if not src.is_dir() or not GBA_RAW.is_file():
        pytest.skip("the GBA fixture needs the local run and the GlobalBuildingAtlas extract")
    root = config_root(base)
    raw = root / "data" / "raw" / "heights" / "gba"
    raw.mkdir(parents=True)
    shutil.copyfile(GBA_RAW, raw / GBA_RAW.name)
    run = root / "outputs" / "runs" / "development" / GBA_RUN
    shutil.copytree(src, run)
    m = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    site = m["sites"][0]
    gba = json.loads(GBA_RAW.read_text(encoding="utf-8"))[site["building_id"]][0]["height"]
    planted = round(float(gba), 2)
    m["run_id"] = GBA_RUN
    m["area"]["variant"] = "osm+gba"
    site["roof_height_m"], site["z"] = planted, round(planted + 3.0, 2)
    (run / "manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    sites = json.loads((run / "sites.geojson").read_text(encoding="utf-8"))
    for f in sites["features"]:
        f["properties"]["roof_height_m"], f["properties"]["antenna_height_m"] = planted, round(planted + 3.0, 2)
    (run / "sites.geojson").write_text(json.dumps(sites, indent=1), encoding="utf-8")
    md = (run / "summary.md").read_text(encoding="utf-8").replace("roof 55 m", f"roof {planted:g} m")
    (run / "summary.md").write_text(md, encoding="utf-8")
    return root, planted
