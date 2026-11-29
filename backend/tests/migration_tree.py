"""A small legacy project tree for the migration tests: copies of real files of this repository (never the
originals: every test writes only into its own temporary folder).

Contents: every configuration file, the source registry, the OSM snapshot of the study district, one built scene
(the study district's default variant, ~2,500 buildings), three experiments (the two mixed-generation acceptance
experiments, the demonstration whose station has no "carriers" key), a deleted copy of a fourth one, a mixed
workspace run, a site plan, an invalidated pre-classification run, the antenna-placement run (no study area, backend
recorded as text), a run folder without a manifest (one of the real incomplete folders' cells file), the TR 38.901
validation folder and three path-gain cache entries plus one metadata file without its array.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pinned
import pytest

from bns.runtime import PROJECT_ROOT

AREA = "tahrir_bab_al_sharqi_study"
VARIANT = "synthetic_urban-seed42+fp_3d_globfp"
MIXED = "exp-20261127T200551-acceptance-mixed-generation-netw-43a0"
VARIANT_EXP = "exp-20261127T201127-acceptance-variant-bs-02-on-3-55-6662"
DEMO = "demo-research-baseline-network"
DELETED = "exp-20261127T154939-demonstration-network-0ffa"
DELETED_NAME = f"{DELETED}.20261127T184800.json"
MIXED_RUN = ("multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-4sites-ws-"
             "20261127T205522Z")
PLAN_RUN = ("site_plan-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-30cand-gpu-"
            "20261127T012216Z")
INVALID_RUN = "multi_site-tahrir_bab_al_sharqi_v2-osm-preview-4sites-20261126T113044Z"
PLACEMENT_RUN = "antenna_placement-tahrir_bab_al_sharqi_v2-standard-20261126T131314Z"
INCOMPLETE = ("multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-"
              "20261127T160224Z")
VALIDATION = "tr38901-tahrir_bab_al_sharqi_v2-osm-preview-20261126T130157Z"
DEV = Path("outputs") / "runs" / "development"

SOURCES = [Path("configs"), Path("docs") / "references.md",
           Path("data") / "raw" / "osm" / "tahrir_bab_al_sharqi_v2.json",
           Path("data") / "raw" / "osm" / "tahrir_bab_al_sharqi_v2.meta.json",
           Path("data") / "scenes" / AREA / VARIANT,
           *(Path("outputs") / "experiments" / f"{e}.json" for e in (MIXED, VARIANT_EXP, DEMO, DELETED)),
           *(DEV / r for r in (MIXED_RUN, PLAN_RUN, INVALID_RUN, PLACEMENT_RUN)),
           DEV / INCOMPLETE / "cells_lte_1800.csv",
           Path("outputs") / "validation" / VALIDATION / "summary.json",
           Path("outputs") / "validation" / VALIDATION / "manifest.json"]


def _copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.png", "*.csv", "figures", "report-*.html"))
    else:
        shutil.copy2(src, dst)


def build(tmp: Path) -> Path:
    """The tree under tmp/project (skips the test when this computer lacks the real data)."""
    for rel in SOURCES:
        if not (PROJECT_ROOT / rel).exists():
            pytest.skip(f"legacy data not on this computer: {rel}")
    root = tmp / "project"
    for rel in SOURCES:
        if rel.name == f"{DELETED}.json":                 # the "deleted" experiment lives in .deleted/
            _copy(PROJECT_ROOT / rel, root / "outputs" / "experiments" / ".deleted" / DELETED_NAME)
        else:
            _copy(pinned.source(PROJECT_ROOT / rel), root / rel)
    cache = sorted((PROJECT_ROOT / "data" / "cache" / "pathgain").glob("*/*.json"))
    if len(cache) < 4:
        pytest.skip("fewer than four path-gain cache entries on this computer")
    for meta in cache[:3]:
        _copy(meta, root / meta.relative_to(PROJECT_ROOT))
        _copy(meta.with_suffix(".npz"), root / meta.with_suffix(".npz").relative_to(PROJECT_ROOT))
    _copy(cache[3], root / cache[3].relative_to(PROJECT_ROOT))      # metadata whose array is not there
    return root


def orphan_metadata(root: Path) -> Path:
    found = [p for p in (root / "data" / "cache" / "pathgain").glob("*/*.json") if not p.with_suffix(".npz").exists()]
    assert len(found) == 1
    return found[0]


def hashes(root: Path) -> dict[str, str]:
    """SHA-256 of every file of the tree (to prove the import changed none of them)."""
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}
