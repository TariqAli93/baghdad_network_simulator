"""Project-owned job readiness checks and execution input capture."""
from __future__ import annotations

import json

from sqlalchemy import select

from bns.app import run_snapshot
from bns.app import workspace as ws
from bns.geospatial.scene_versions import verified_manifest
from bns.storage import for_root
from bns_studio.database import models as m
from bns_studio.errors import ApiError
from bns_studio.services import area_lifecycle, projects
from bns_studio.services import design as dz


def require_resources(base, stored) -> dict:
    """The pre-execution resource check of every queued job (bns.app.resources): refused (422 insufficient_resources)
    only for what this computer cannot provide (memory it does not have, disk that is not free); warnings pass. A
    study area of any size can still be created and edited: the check applies to running it."""
    d = dz.design(base, stored["experiment"])
    resources = dz.run_resources(base, d, list(stored["carriers"]))
    refused = [i for i in resources["issues"] if i["severity"] == "error"]
    if refused:          # a technical limit of this computer, never a scientific one
        raise ApiError(422, "insufficient_resources", "; ".join(i["message"] for i in refused), resources)
    return resources


def prepare(base, db, stored, project_id=None, area_name=None, variant=None):
    config = stored["experiment"]
    eid = config["experiment_id"]
    with db.session() as s:
        row = s.scalar(select(m.Experiment).where(m.Experiment.legacy_id == eid))
        owner = row.project_id if row else None
        if project_id and owner != project_id:
            raise ApiError(409, "experiment_not_in_project", "Save a network plan in the active project first")
        project_id = project_id or owner
        if not project_id:
            return stored
        projects.require_active(projects._get(s, project_id))
        area_lifecycle.require_available(s, config["area"], project_id)
        area = s.scalar(select(m.StudyArea).where(m.StudyArea.project_id == project_id,
                                                 m.StudyArea.name == config["area"],
                                                 m.StudyArea.deleted_at.is_(None)))
        if row.deleted or (area_name is not None and area_name != config["area"]):
            raise ApiError(409, "area_mismatch", "Open a saved plan for the active study area")
        if variant is not None and variant != config["variant"]:
            raise ApiError(409, "scene_mismatch", "Select the plan's scene version or rebind the plan and save")
        ownership = {"project_id": project_id, "study_area_id": area.id, "area_key": area.name,
                     "scene_version": config["variant"], "experiment_id": eid}
    d = dz.design(base, config)
    requested = stored["carriers"]
    if not requested or len(set(requested)) != len(requested):
        raise ApiError(422, "invalid_carriers", "Choose distinct carriers to simulate")
    missing = [cid for cid in requested if not ws.transmitting(d.stations, cid)]
    if missing:
        raise ApiError(422, "no_transmitter",
                       "Enable a transmitting station for each requested carrier, or deselect it",
                       {"carriers": missing})
    if not d.ctx.exp.outdoor.any():
        raise ApiError(422, "no_outdoor_cells", "Choose a compatible receiver grid with outdoor cells")
    if "-v-" in config["variant"]:
        path = for_root(base).datasets / config["area"] / config["variant"] / "dataset_manifest.json"
        try:
            fingerprint = json.loads(path.read_text(encoding="utf-8"))["build_fingerprint"]
            valid = verified_manifest(base, config["area"], config["variant"], fingerprint)
        except (OSError, ValueError, KeyError, TypeError):
            valid = None
        if not valid:
            raise ApiError(409, "scene_integrity", "Build or select a verified immutable scene version")
        ownership["build_fingerprint"] = fingerprint
    target = stored.get("coverage_target")
    if target is None:
        target = float(d.ctx.exp.system.require("coverage_target", mode="development"))
    try:
        snapshot = run_snapshot.capture(base, d.ctx, config, requested, target, ownership)
    except (OSError, ValueError) as exc:
        raise ApiError(409, "snapshot_failed", "Cannot capture simulation inputs: " + str(exc)) from exc
    return {**stored, "coverage_target": target, "execution_snapshot": snapshot}
