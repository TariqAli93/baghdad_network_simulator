"""Gate evidence of the Study Area screen: a scene built through the studio equals the CLI's.

On a temporary repository root (copies of the configuration files and of scripts/build_dataset.py), the snapshot
of tahrir_bab_al_sharqi_v2 is imported through the API under a NEW area name with the same centre and size
(numeric entry: 1000 m x 1000 m, margin 150 m), the studio builds it (POST .../builds), and the CLI builds the
original area (scripts/build_dataset.py --area tahrir_bab_al_sharqi_v2) in the same root. Every scene file is
compared byte for byte, the buildings feature by feature, the quality reports and scene metadata key by key.
The repository's own built scene of the original area, when present, is compared too (read-only).

Used by backend/tests/test_areas_equivalence.py and backend/tools/phase3_area_check.py (which records it).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from area_tree import copy_snapshot, make_root
from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns.runtime import PROJECT_ROOT
from bns.simulation.cache import scene_fingerprint
from bns_studio.main import create_app
from bns_studio.settings import Settings

ORIGINAL = "tahrir_bab_al_sharqi_v2"
COPY = "studio_v2_copy"
FILES = ("scene.xml", "meshes/buildings.ply", "meshes/ground.ply", "footprints.json", "buildings.geojson",
         "quality_report.json", "quality_report.md", "scene_meta.json")


def sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def differences(a: Any, b: Any, path: str = "$") -> list[str]:
    """JSON paths where two parsed documents differ."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                out.append(f"{path}.{k} (only in {'the studio build' if k in a else 'the CLI build'})")
            else:
                out += differences(a[k], b[k], f"{path}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path} (length {len(a)} vs {len(b)})"]
        return [d for i, (x, y) in enumerate(zip(a, b, strict=True)) for d in differences(x, y, f"{path}[{i}]")]
    return [] if a == b else [f"{path}: {a!r} vs {b!r}"[:300]]


def compare_scenes(studio_dir: Path, cli_dir: Path) -> dict:
    files = {f: {"studio": sha(studio_dir / f), "cli": sha(cli_dir / f)} for f in FILES}
    for f in files.values():
        f["identical"] = f["studio"] is not None and f["studio"] == f["cli"]
    a = json.loads((studio_dir / "buildings.geojson").read_text(encoding="utf-8"))["features"]
    b = json.loads((cli_dir / "buildings.geojson").read_text(encoding="utf-8"))["features"]
    key = [(f["properties"]["building_id"], f["properties"]["height_m"], f["properties"]["height_category"],
            f["properties"]["height_source"]) for f in a]
    key_b = [(f["properties"]["building_id"], f["properties"]["height_m"], f["properties"]["height_category"],
              f["properties"]["height_source"]) for f in b]
    qa = json.loads((studio_dir / "quality_report.json").read_text(encoding="utf-8"))
    qb = json.loads((cli_dir / "quality_report.json").read_text(encoding="utf-8"))
    ma = json.loads((studio_dir / "scene_meta.json").read_text(encoding="utf-8"))
    mb = json.loads((cli_dir / "scene_meta.json").read_text(encoding="utf-8"))
    return {
        "scene_fingerprint": {"studio": scene_fingerprint(studio_dir), "cli": scene_fingerprint(cli_dir)},
        "files": files,
        "buildings": {"studio": len(a), "cli": len(b), "ids_heights_categories_sources_equal": key == key_b,
                      "features_equal": a == b, "feature_differences": differences(a, b)[:20]},
        "quality_report_differences": differences(qa, qb),
        "scene_meta_differences": differences(ma, mb),
        "counts": {"studio": {k: qa.get(k) for k in ("buildings",)} | {"height_categories": qa["height_categories"]},
                   "cli": {k: qb.get(k) for k in ("buildings",)} | {"height_categories": qb["height_categories"]}},
    }


def run_check(base: Path) -> dict:
    root = make_root(base)
    copy_snapshot(root, ORIGINAL)
    snapshot = PROJECT_ROOT / "data" / "raw" / "osm" / f"{ORIGINAL}.json"
    h = {"X-CSRF-Token": TOKEN}
    settings = Settings(root=root, data_dir=base / "studio", static_dir=base / "dist", session_token=TOKEN)
    record: dict[str, Any] = {"root": "temporary copy (configs, scripts/build_dataset.py, the v2 snapshot)",
                              "original_area": ORIGINAL, "studio_area": COPY}
    with TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as c:
        r = c.post("/api/v1/study-areas", headers=h, json={
            "name": COPY, "margin_m": 150.0, "description": "gate evidence: the v2 snapshot under a new name",
            "shape": {"kind": "rectangle", "center": [44.4085, 33.3280], "width_m": 1000.0, "height_m": 1000.0}})
        assert r.status_code == 201, r.json()
        record["created"] = {"rectangle": r.json()["rectangle"], "warnings": [w["code"] for w in r.json()["warnings"]]}
        r = c.post(f"/api/v1/study-areas/{COPY}/snapshots", params={"format": "overpass_json"}, headers=h,
                   files={"file": (f"{ORIGINAL}.json", snapshot.read_bytes(), "application/json")})
        assert r.status_code == 201, r.json()
        record["snapshot"] = {"studio_sha256": r.json()["sha256"],
                              "original_sha256": json.loads(snapshot.with_suffix(".meta.json").read_text())["sha256"],
                              "warnings": [w["code"] for w in r.json()["warnings"]]}
        t0 = time.perf_counter()
        r = c.post(f"/api/v1/study-areas/{COPY}/builds", json={}, headers=h)
        assert r.status_code == 202, r.json()
        build = c.app.state.dataset_builds.wait(r.json()["id"], timeout=600)
        record["studio_build"] = {k: build.get(k) for k in ("state", "variant", "built_variant", "exit_code",
                                                            "seconds", "command")}
        record["studio_build"]["import"] = (build.get("import") or {}).get("state")
        record["studio_build"]["wall_seconds"] = round(time.perf_counter() - t0, 2)
    t0 = time.perf_counter()
    cli = subprocess.run([sys.executable, str(root / "scripts" / "build_dataset.py"), "--area", ORIGINAL], cwd=root,
                         check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")
    record["cli_build"] = {"exit_code": cli.returncode, "seconds": round(time.perf_counter() - t0, 2),
                           "command": ["python", "scripts/build_dataset.py", "--area", ORIGINAL],
                           "stdout_first_line": (cli.stdout.splitlines() or [""])[0]}
    studio_scene = root / "data" / "scenes" / COPY / "osm"
    cli_scene = root / "data" / "scenes" / ORIGINAL / "osm"
    record["studio_vs_cli"] = compare_scenes(studio_scene, cli_scene)
    manifests = [json.loads((root / "outputs" / "datasets" / a / "osm" / "dataset_manifest.json").read_text())
                 for a in (COPY, ORIGINAL)]
    record["dataset_manifest_differences"] = differences(*manifests)
    repo_scene = PROJECT_ROOT / "data" / "scenes" / ORIGINAL / "osm"
    if (repo_scene / "buildings.geojson").is_file():
        cmp = compare_scenes(cli_scene, repo_scene)
        record["cli_vs_repository_scene"] = {
            "scene_fingerprint_equal": cmp["scene_fingerprint"]["studio"] == cmp["scene_fingerprint"]["cli"],
            "files_identical": {f: v["identical"] for f, v in cmp["files"].items()},
            "buildings": cmp["buildings"], "quality_report_differences": cmp["quality_report_differences"][:20]}
    return record
