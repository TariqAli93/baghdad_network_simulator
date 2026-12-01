"""Execution input identity, separate from the scientific propagation cache."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from bns.geospatial.scene_versions import sha, scene_files
from bns.storage import for_root


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                     allow_nan=False).encode("utf-8")).hexdigest()


def capture(root, ctx, experiment, carriers, target, ownership):
    exp = ctx.exp
    configs = {}
    for p in sorted((Path(root) / "configs").glob("*.yaml")):
        if p.name not in ("study_area.yaml", "invalidated_runs.yaml"):
            raw = p.read_bytes()
            configs[p.name] = {"sha256": hashlib.sha256(raw).hexdigest(), "content": raw.decode("utf-8")}
    report = for_root(root).datasets / experiment["area"] / experiment["variant"] / "dataset_manifest.json"
    data = {"schema": 1, "ownership": ownership, "experiment_sha256": digest(experiment),
            "requested_carriers": list(carriers), "coverage_target": target,
            "area_geometry": asdict(exp.area), "scene_fingerprint": ctx.scene_fingerprint,
            "scene_files": scene_files(Path(exp.scene_dir)),
            "dataset_manifest_sha256": sha(report) if report.is_file() else None,
            "grid": asdict(exp.grid), "profile": asdict(exp.profile), "engine": ctx.engine,
            "mechanisms": asdict(exp.config.mechanisms), "seeds": list(exp.config.seeds),
            "research_configuration": configs}
    return json.loads(json.dumps(data, allow_nan=False))


def verify(root, ctx, experiment, carriers, target, recorded):
    if recorded is None:
        return
    current = capture(root, ctx, experiment, carriers, target, recorded["ownership"])
    changed = sorted(k for k in set(recorded) | set(current) if recorded.get(k) != current.get(k))
    if changed:
        raise ValueError("Simulation inputs changed after queueing (" + ", ".join(changed)
                         + "). Create a new run from the current plan; original request is preserved.")


def recorded_area(manifest):
    from bns.geospatial.study_area import StudyArea

    geometry = (manifest.get("execution_snapshot") or {}).get("area_geometry")
    return StudyArea(**{**geometry, "receiver_size_m": tuple(geometry["receiver_size_m"])}) if geometry else None
