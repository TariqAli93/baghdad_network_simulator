"""Temporary repository roots with one real project (the demonstration network of the study district) for the
Phase 5 archive, storage and backup tests: copies of configs, the run folder with its arrays, the experiment file,
the OpenStreetMap snapshot, the 3D-GloBFP extract, the scene build and the path-gain cache entries the run
recorded; a studio database imported from them. Nothing is written to the repository."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pinned
import pytest
from export_tree import config_root

from bns.runtime import PROJECT_ROOT
from bns_studio.artifacts import ArtifactStore
from bns_studio.database import Database, upgrade
from bns_studio.migration.importer import run_import

AREA = "tahrir_bab_al_sharqi_study"
VARIANT = "synthetic_urban-seed42+fp_3d_globfp"
DEMO_RUN = ("multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-"
            "20261127T162816Z")
DEMO_EXPERIMENT = "demo-research-baseline-network"
SNAPSHOT = "tahrir_bab_al_sharqi_v2"


def _copy(rel: str, root: Path) -> None:
    src, dst = pinned.source(PROJECT_ROOT / rel), root / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst)
    else:
        shutil.copyfile(src, dst)


def project_root(base: Path, *, with_project: bool = True) -> tuple[Path, Database, ArtifactStore]:
    """(root, database, artifact store) under `base`; with_project: the demonstration project, imported."""
    run = PROJECT_ROOT / "outputs" / "runs" / "development" / DEMO_RUN
    if not run.is_dir() or not (PROJECT_ROOT / "data" / "scenes" / AREA / VARIANT / "scene.xml").is_file():
        pytest.skip("the demonstration run and its scene are not on this computer")
    root = config_root(base)
    (root / "outputs" / "experiments").mkdir(parents=True)
    if with_project:
        _copy(f"outputs/runs/development/{DEMO_RUN}", root)
        _copy(f"outputs/experiments/{DEMO_EXPERIMENT}.json", root)
        for name in (f"{SNAPSHOT}.json", f"{SNAPSHOT}.meta.json"):
            _copy(f"data/raw/osm/{name}", root)
        for name in (f"{SNAPSHOT}.geojson", f"{SNAPSHOT}.manifest.json"):
            _copy(f"data/raw/heights/3d_globfp/{name}", root)
        _copy(f"data/scenes/{AREA}/{VARIANT}", root)
        manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
        for job in manifest.get("jobs") or []:
            k = job["key"]
            for suffix in (".json", ".npz"):
                rel = f"data/cache/pathgain/{k[:2]}/{k}{suffix}"
                if (PROJECT_ROOT / rel).is_file():
                    _copy(rel, root)
    data = base / "studio"
    db = Database(data / "bns.sqlite")
    upgrade(db)
    if with_project:
        run_import(root, db, data / "migrations")
    return root, db, ArtifactStore(data)
