"""Project-local area lifecycle. Scientific configuration keys are never renamed or rewritten.

Deletion is a tombstone, not a SQL DELETE: the importer cannot resurrect it and no foreign keys cascade.
A geographic revision always creates a fresh configuration key, with no inherited scene or snapshot.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm.exc import StaleDataError

from bns.storage import for_root
from bns_studio.database import models as m
from bns_studio.database.events import publish
from bns_studio.errors import ApiError
from bns_studio.services import areas, projects

LOCK = threading.RLock()


def state(row: m.StudyArea) -> str:
    return "deleted" if row.deleted_at else "archived" if row.archived_at else "active"


def get(s, project_id: str, area_id: str, *, write: bool = False) -> m.StudyArea:
    project = projects._get(s, project_id)
    if write:
        projects.require_active(project)
    row = s.get(m.StudyArea, area_id)
    if row is None or row.project_id != project_id or row.deleted_at:
        raise ApiError(404, "not_found", "No study area in this project")
    return row


def show(row: m.StudyArea, root: Path) -> dict:
    config = areas.area_of(root, row.name)
    return {"id": row.id, "name": row.name, "display_name": row.display_name or row.name,
            "description": row.description if row.description is not None else config.description,
            "lifecycle": state(row), "revision": row.revision, "revised_from": row.revised_from,
            "duplicated_from": row.duplicated_from, "center_lat": config.center_lat,
            "center_lon": config.center_lon, "receiver_area_m": list(config.receiver_size_m),
            "margin_m": config.margin_m}


def require_revision(row: m.StudyArea, revision: int) -> None:
    if row.revision != revision:
        raise ApiError(409, "changed_elsewhere", "The area changed elsewhere; reload it")


def _event(s, row, action: str) -> None:
    s.flush()
    publish(s, "project", "project.area." + action, row.id, revision=row.revision,
            payload={"area": row.name, "project_id": row.project_id},
            journal="study_area", audit={"area": row.name, "lifecycle": state(row),
                                         "revised_from": row.revised_from, "duplicated_from": row.duplicated_from},
            action=action)


def _clear_selection(s, row) -> None:
    project = projects._get(s, row.project_id)
    if (project.state or {}).get("area") == row.name:
        project.state = {**project.state, "area": None, "experiment": None}


def _dependencies(s, root: Path, row: m.StudyArea, running_build: dict | None) -> dict:
    """Conservative across projects and the filesystem; unindexed files are also protected."""
    ws = for_root(root)
    name = row.name
    ids = list(s.scalars(select(m.StudyArea.id).where(m.StudyArea.name == name)))
    scenes = list(s.scalars(select(m.SceneBuild.variant).where(m.SceneBuild.study_area_id.in_(ids))))
    scenes += [p.parent.name for p in (ws.scenes / name).glob("*/scene.xml")]
    experiments = list(s.scalars(select(m.Experiment).where(
        or_(m.Experiment.area == name, m.Experiment.study_area_id.in_(ids)))))
    runs = list(s.scalars(select(m.Run).where(m.Run.area == name)))
    exp_files, run_files, unreadable = [], [], []
    # Inspect disk too, including deleted experiment configurations and validation manifests.
    def read(path):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            unreadable.append(ws.rel(path))
            return {}
    for folder in (ws.experiments, ws.experiments / ".deleted"):
        for path in folder.glob("*.json"):
            data = read(path)
            if isinstance(data, dict) and data.get("area") == name:
                exp_files.append(ws.rel(path))
    for path in [*ws.runs.glob("*/*/manifest.json"), *ws.validation.glob("*/manifest.json")]:
        data = read(path)
        if not isinstance(data, dict):
            unreadable.append(ws.rel(path))
            continue
        area = data.get("area")
        if (area.get("name") if isinstance(area, dict) else area) == name:
            run_files.append(ws.rel(path))
    jobs = [j.id for j in s.scalars(select(m.Job).where(m.Job.state.in_(projects.ACTIVE_JOB_STATES)))
            if (j.request.get("experiment") or {}).get("area") == name
            or j.experiment_id in {e.id for e in experiments}]
    if running_build and running_build.get("area") == name:
        jobs.append(running_build["id"])
    if areas.download_status(root, name)["phase"] != "idle":
        jobs.append("snapshot-download")
    observations = list(s.scalars(select(m.BuildingObservation.id).where(
        m.BuildingObservation.study_area_id.in_(ids))))
    snapshot = areas.snapshot_exists(root, areas.area_of(root, name).snapshot)
    datasets = [p.name for p in (ws.datasets / name).iterdir()] if (ws.datasets / name).is_dir() else []
    revisions = list(s.scalars(select(m.StudyArea.name).where(
        or_(m.StudyArea.revised_from == row.id, m.StudyArea.duplicated_from == row.id))))
    result = {"scenes": sorted(set(scenes)), "datasets": datasets, "snapshot": snapshot,
              "experiments": [{"id": e.id, "name": e.name, "deleted": e.deleted} for e in experiments],
              "results": [{"id": r.id, "name": r.run_key} for r in runs],
              "experiment_files": exp_files, "result_files": run_files, "jobs": jobs,
              "observations": len(observations), "related_areas": revisions, "unreadable": unreadable,
              "shared": len(ids) > 1}
    result["can_delete"] = not any(result.values())
    return result


def listing(db, root, project_id):
    with db.session() as s:
        projects._get(s, project_id)
        return [show(row, root) for row in s.scalars(select(m.StudyArea).where(
            m.StudyArea.project_id == project_id, m.StudyArea.deleted_at.is_(None)).order_by(m.StudyArea.name))]


def dependencies(db, root, project_id, area_id, running_build=None):
    with db.session() as s:
        return _dependencies(s, root, get(s, project_id, area_id), running_build)


def edit(db, root, project_id, area_id, revision, display_name, description):
    try:
        with LOCK, db.session() as s:
            row = get(s, project_id, area_id, write=True)
            require_revision(row, revision)
            if state(row) != "active":
                raise ApiError(409, "area_archived", "Restore the area before editing")
            row.display_name = projects.clean_name(display_name)
            row.description = projects.clean_description(description)
            _event(s, row, "update")
            return show(row, root)
    except StaleDataError as exc:
        raise ApiError(409, "changed_elsewhere", "The area changed elsewhere; reload it") from exc


def lifecycle(db, root, project_id, area_id, revision, action, running_build=None, confirm=None):
    with LOCK, db.session() as s:
        row = get(s, project_id, area_id, write=True)
        require_revision(row, revision)
        deps = _dependencies(s, root, row, running_build)
        if action != "restore" and deps["jobs"]:
            raise ApiError(409, "area_busy", "Finish or cancel the area's active work first", deps)
        if action == "delete":
            if confirm != row.name or not deps["can_delete"]:
                raise ApiError(409, "area_protected", "Only an unused area with exact key confirmation can be deleted",
                               deps)
            row.deleted_at = m.utcnow()
            _clear_selection(s, row)
        elif action == "archive":
            row.archived_at = m.utcnow()
            _clear_selection(s, row)
        else:
            row.archived_at = None
        _event(s, row, action)
        return show(row, root)


def copy_or_revise(db, root, project_id, area_id, revision, name, display_name, description, shape, margin,
                   *, revise: bool, running_build=None):
    """Create a distinct scientific key even if geometry was not built yet. A revision archives the old key;
    a duplicate leaves it active. Existing datasets and experiments remain linked to the old key."""
    from bns_studio.api.common import area_config
    from bns_studio.migration.importer import area_values

    label = projects.clean_name(display_name)
    desc = projects.clean_description(description)
    with LOCK, db.session() as s:
        old = get(s, project_id, area_id, write=True)
        require_revision(old, revision)
        if state(old) != "active":
            raise ApiError(409, "area_archived", "Restore the area before editing")
        deps = _dependencies(s, root, old, running_build)
        if revise and deps["jobs"]:
            raise ApiError(409, "area_busy", "Finish or cancel the area's active work first", deps)
        source = areas.area_of(root, old.name)
        if not revise:
            shape = {"kind": "rectangle", "center": [source.center_lon, source.center_lat],
                     "width_m": source.receiver_size_m[0], "height_m": source.receiver_size_m[1]}
            margin = source.margin_m
        areas.create_area(root, shape, name=name, margin_m=margin, description=desc,
                          copied_from=None if revise else old.name)
        configured = areas.area_of(root, name)
        row = m.StudyArea(project_id=project_id, **{**area_values(name, configured, area_config(root, name)),
                                                  "source": "drawn"},
                          display_name=label, description=desc,
                          revised_from=old.id if revise else None, duplicated_from=None if revise else old.id)
        s.add(row)
        if revise:
            old.archived_at = m.utcnow()
            _event(s, old, "archive")
        project = projects._get(s, project_id)
        project.state = {**(project.state or {}), "area": name, "experiment": None}
        _event(s, row, "revise" if revise else "duplicate")
        return show(row, root)


def require_available(s, name: str, project_id: str | None = None) -> None:
    """Legacy unowned areas remain usable. A known project must own an active area."""
    rows = list(s.scalars(select(m.StudyArea).where(m.StudyArea.name == name)))
    if project_id is not None:
        rows = [row for row in rows if row.project_id == project_id]
        if not rows:
            raise ApiError(409, "area_not_in_project", "Select a study area in the experiment's project")
    if rows and not any(state(row) == "active" for row in rows):
        raise ApiError(409, "area_inactive",
                       "Select or restore an active study area; historical results remain readable")
