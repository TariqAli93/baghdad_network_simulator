"""Content identity and integrity checks for immutable studio scene versions.

This is build identity, not a change to the scientific path-gain cache or height policy.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import yaml

from bns.geospatial import osm_source
from bns.geospatial.study_area import area_entries, load_area_configs
from bns.storage import for_root


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def identity(inputs: dict) -> str:
    return hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":"),
                                     default=str).encode("utf-8")).hexdigest()


def build_inputs(root: Path, name: str, model: str | None, seed: int | None,
                 height_datasets: list[str], footprints: list[str],
                 observations_sha: str | None) -> dict:
    ws = for_root(root)
    area = load_area_configs(root)[name]
    entry = area_entries(ws.area_configs)[name]
    raw = ws.find_raw("osm", f"{area.snapshot}.json")
    _, meta = osm_source.load_snapshot(raw.parent, area.snapshot)
    config = yaml.safe_load(ws.research_config("study_area.yaml").read_text(encoding="utf-8"))
    models = yaml.safe_load(ws.research_config("height_models.yaml").read_text(encoding="utf-8")) if model else {}
    specs = (yaml.safe_load(ws.research_config("height_datasets.yaml").read_text(encoding="utf-8"))["datasets"]
             if height_datasets or footprints else {})
    extracts = []
    for kind, keys in (("height", height_datasets), ("footprint", footprints)):
        for key in keys:
            names = (area.name,) if kind == "height" else (area.name, area.snapshot)
            suffixes = (".geojson", ".json") if kind == "height" else (".geojson",)
            path = next((p for n in names for suffix in suffixes
                         if (p := ws.find_raw("heights", key, f"{n}{suffix}")).is_file()), None)
            if path is None:
                raise FileNotFoundError(f"No {key} extract")
            extracts.append({"kind": kind, "key": key, "sha256": sha(path), "spec": specs[key]})
    requirement = entry.get("observations") or {}
    worklist = sha(root / requirement["worklist"]) if requirement else None
    packages = {}
    for package in ("numpy", "scipy", "shapely", "pyproj", "mapbox-earcut", "trimesh", "PyYAML"):
        try:
            packages[package] = version(package)
        except PackageNotFoundError:
            packages[package] = None
    return {"schema": 1, "geometry": asdict(area), "snapshot": meta["sha256"],
            "snapshot_metadata": sha(raw.with_name(f"{area.snapshot}.meta.json")),
            "height_policy": config["height_policy"], "height_model": model,
            "model_configuration": models.get("height_models", {}).get(model) if model else None,
            "seed": (42 if seed is None else seed) if model else None,
            "observations_sha256": observations_sha, "observation_requirement": requirement,
            "worklist_sha256": worklist, "extracts": extracts, "packages": packages,
            "builder": sha(root / "scripts" / "build_dataset.py"),
            "geospatial_code": {p.name: sha(p) for p in sorted(Path(__file__).parent.glob("*.py"))}}


def scene_files(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): sha(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def verified_manifest(root: Path, area: str, variant: str, fingerprint: str) -> dict | None:
    """Never accept a legacy, incomplete, modified or mismatched output as a cache hit."""
    ws = for_root(root)
    scene = ws.scenes / area / variant
    report = ws.datasets / area / variant
    try:
        manifest = json.loads((report / "dataset_manifest.json").read_text(encoding="utf-8"))
        if (manifest.get("dataset") != f"{area}/{variant}"
                or manifest.get("build_fingerprint") != fingerprint
                or identity(manifest["build_inputs"]) != fingerprint):
            return None
        if not (scene / "scene.xml").is_file():
            return None
        if manifest["scene_files"] != scene_files(scene):
            return None
        for name in ("quality_report.json", "quality_report.md"):
            if sha(report / name) != manifest["scene_files"][name]:
                return None
        from bns.simulation.cache import scene_fingerprint
        if manifest["outputs"]["scene_fingerprint"] != scene_fingerprint(scene):
            return None
        return manifest
    except (OSError, ValueError, KeyError, TypeError):
        return None
