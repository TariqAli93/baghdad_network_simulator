"""A job's input: validated and resolved once, stored verbatim, hashed canonically.

A request names a saved experiment (outputs/experiments, resolved to its configuration now) or carries an unsaved
configuration that may only name things that exist (they reach the run process and its file paths). The stored
request holds the resolved configuration, so a resumed job runs exactly the same input even if the saved experiment
was edited since.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from bns.app import experiments as xp
from bns.storage import for_root

KIND = "workspace_run"
HASHED = ("kind", "experiment", "carriers", "coverage_target")     # what the run process receives


class RequestError(ValueError):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details or {}


def canonical(request: dict) -> str:
    """Key-sorted compact JSON of the effective input (the source of the configuration is not part of it)."""
    effective = {k: request.get(k) for k in HASHED}
    if request.get('trace_only'):
        effective['trace_only'] = True
    if request.get('execution_snapshot') is not None:
        effective['execution_snapshot'] = request['execution_snapshot']
    return json.dumps(effective, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def input_hash(request: dict) -> str:
    return hashlib.sha256(canonical(request).encode("utf-8")).hexdigest()


def check_inline(root: Path, experiment: dict) -> None:
    from bns_studio.api.common import AREA_ID, EXPERIMENT_ID, VARIANT_ID, study_areas
    area, variant = str(experiment.get("area", "")), str(experiment.get("variant", ""))
    problems = []
    if not AREA_ID.fullmatch(area) or area not in study_areas(root):
        problems.append("area")
    if not VARIANT_ID.fullmatch(variant) or not (for_root(root).scenes / area / variant / "scene.xml").is_file():
        problems.append("variant")
    if experiment.get("profile") not in ("preview", "standard", "custom"):
        problems.append("profile")
    if experiment.get("backend") not in ("cpu", "gpu"):
        problems.append("backend")
    if not EXPERIMENT_ID.fullmatch(str(experiment.get("experiment_id", ""))):
        problems.append("experiment_id")
    if problems:
        raise RequestError(422, "invalid_experiment", "Unknown or invalid values in the configuration",
                           {"fields": problems})


def resolve(root: Path, *, experiment_id: str | None, experiment: dict | None, carriers: list[str],
            coverage_target: float | None, kind: str = KIND) -> dict:
    """The stored request: {kind, experiment_id (the saved one, or None), experiment, carriers, coverage_target}."""
    root = Path(root)
    if (experiment_id is None) == (experiment is None):
        raise RequestError(422, "invalid_request", "Give either experiment_id or experiment")
    if experiment_id is not None:
        try:
            config = xp.load(root, experiment_id).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise RequestError(404, "not_found", f"No experiment {experiment_id!r}") from exc
    else:
        try:
            config = xp.Experiment.from_dict(experiment or {}).to_dict()
        except (TypeError, ValueError, KeyError) as exc:      # a required field is missing, unknown or invalid
            raise RequestError(422, "invalid_experiment", str(exc)) from exc
        check_inline(root, config)
    known = {c["id"] for c in config.get("carriers", [])}
    unknown = [c for c in carriers if c not in known]
    if unknown:
        raise RequestError(422, "unknown_carrier", "Carriers not in the experiment", {"carriers": unknown})
    return {"kind": kind, "experiment_id": experiment_id, "experiment": config, "carriers": list(carriers),
            "coverage_target": coverage_target}


def from_legacy(folder: Path) -> dict:
    """The request of a run started outside the studio's table (run.json, written by workspace_runs.start)."""
    folder = Path(folder)
    run = folder / "run.json"
    if run.exists():
        data = json.loads(run.read_text(encoding="utf-8"))
        experiment = data.get("experiment") or {}
        return {"kind": KIND, "experiment_id": experiment.get("experiment_id"), "experiment": experiment,
                "carriers": list(data.get("carriers") or []), "coverage_target": data.get("coverage_target"),
                **({"execution_snapshot": data["execution_snapshot"]} if data.get("execution_snapshot") else {}),
                **({"trace_only": True} if data.get("trace_only") else {})}
    summary = json.loads((folder / "request.json").read_text(encoding="utf-8"))
    return {"kind": KIND, "experiment_id": (summary.get("experiment") or {}).get("id"), "experiment": None,
            "carriers": list(summary.get("carriers") or []), "coverage_target": None}


def complete(request: dict) -> bool:
    """A request that can be started again (a full configuration is recorded)."""
    exp = request.get("experiment") or {}
    return bool(request.get("carriers")) and all(k in exp for k in ("area", "variant", "stations", "carriers"))


def experiment_summary(request: dict) -> dict:
    """{id, name}: what the earlier API (and the run's request.json) called `experiment`."""
    exp = request.get("experiment") or {}
    return {"id": exp.get("experiment_id") or request.get("experiment_id"), "name": exp.get("name")}
