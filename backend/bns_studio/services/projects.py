"""Projects as the user's own records (project-driven Task 04): create, edit, open, save what was open, attach study
areas, and the project's recent activity.

A project needs nothing but a name: no study area, dataset, scene, station or technology. Its study areas are
database rows (study_areas.project_id); experiments and runs belong to it through the same key. Every change is
an event and an audit-log entry (bns_studio.database.events.publish), which is what "recent activity" reads.

The saved state (`projects.state`) and `last_opened_at` are written with a plain UPDATE, outside the optimistic
revision of the project's own fields: opening a project or switching screens never makes another tab's edit of the
name or description a conflict.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, or_, select, update

from bns_studio.database import Database
from bns_studio.database import models as m
from bns_studio.database.events import publish
from bns_studio.database.models import utcnow
from bns_studio.errors import ApiError

NAME_MAX = 200
DESCRIPTION_MAX = 4000
STATE_MAX_BYTES = 8192
STATE_KEYS = {"screen": str, "area": str, "experiment": str, "run": str, "view": str}


def clean_name(name: str | None) -> str:
    text = " ".join(str(name or "").split())
    if not text:
        raise ApiError(422, "name_required", "A project needs a name")
    if len(text) > NAME_MAX:
        raise ApiError(422, "name_too_long", f"Project names are at most {NAME_MAX} characters", {"max": NAME_MAX})
    if any(ord(c) < 32 for c in text):
        raise ApiError(422, "name_invalid", "The name contains a control character")
    return text


def clean_description(text: str | None) -> str:
    text = str(text or "").strip()
    if len(text) > DESCRIPTION_MAX:
        raise ApiError(422, "description_too_long", f"Descriptions are at most {DESCRIPTION_MAX} characters",
                       {"max": DESCRIPTION_MAX})
    return text


def _name_taken(s, name: str, own_id: str | None = None) -> bool:
    stmt = select(m.Project.id).where(func.lower(m.Project.name) == name.lower())
    if own_id is not None:
        stmt = stmt.where(m.Project.id != own_id)
    return s.scalar(stmt.limit(1)) is not None


def _get(s, project_id: str) -> m.Project:
    p = s.get(m.Project, project_id)
    if p is None:
        raise ApiError(404, "not_found", f"No project {project_id!r}")
    return p


def create(db: Database, name: str, description: str = "") -> str:
    name, description = clean_name(name), clean_description(description)
    with db.session() as s:
        if _name_taken(s, name):
            raise ApiError(409, "name_taken", f"A project named {name!r} exists; choose another name", {"name": name})
        p = m.Project(name=name, description=description)
        s.add(p)
        s.flush()
        publish(s, "project", "project.created", p.id, revision=p.revision, payload={"name": name},
                journal="project", audit={"name": name, "description": description}, action="create")
        return p.id


def edit(db: Database, project_id: str, *, revision: int, name: str | None = None,
         description: str | None = None) -> None:
    """Rename or describe; `revision` is the one the client read (409 `changed_elsewhere` when it moved on)."""
    with db.session() as s:
        p = _get(s, project_id)
        require_active(p)
        if p.revision != revision:
            raise ApiError(409, "changed_elsewhere", "The project was changed elsewhere; reload it and try again",
                           {"revision": p.revision})
        diff: dict[str, Any] = {}
        if name is not None:
            new = clean_name(name)
            if new != p.name:
                if _name_taken(s, new, p.id):
                    raise ApiError(409, "name_taken", f"A project named {new!r} exists; choose another name",
                                   {"name": new})
                diff["name"] = [p.name, new]
                p.name = new
        if description is not None:
            new = clean_description(description)
            if new != p.description:
                diff["description"] = [p.description, new]
                p.description = new
        if not diff:
            return
        s.flush()
        publish(s, "project", "project.updated", p.id, revision=p.revision, payload={"fields": sorted(diff)},
                journal="project", audit=diff, action="update")


def clean_state(state: dict | None) -> dict:
    """What the interface may save: a few names (screen, area, experiment, run, view), short strings or null."""
    out: dict[str, str | None] = {}
    for key, value in (state or {}).items():
        if key not in STATE_KEYS:
            raise ApiError(422, "state_invalid", f"Unknown project state field {key!r}", {"field": key})
        if value is not None and not isinstance(value, str):
            raise ApiError(422, "state_invalid", f"{key} must be text or null", {"field": key})
        out[key] = value
    if len(json.dumps(out)) > STATE_MAX_BYTES:
        raise ApiError(422, "state_too_large", "The project state is too large")
    return out


def save_state(db: Database, project_id: str, state: dict | None) -> dict:
    clean = clean_state(state)
    with db.session() as s:
        require_active(_get(s, project_id))
        if clean.get("area") and not s.scalar(select(m.StudyArea.id).where(
                m.StudyArea.project_id == project_id, m.StudyArea.name == clean["area"],
                m.StudyArea.archived_at.is_(None), m.StudyArea.deleted_at.is_(None))):
            raise ApiError(409, "area_inactive", "Choose an active area belonging to the project")
        s.execute(update(m.Project).where(m.Project.id == project_id).values(state=clean)
                  .execution_options(synchronize_session=False))
    return clean


def mark_opened(db: Database, project_id: str) -> str:
    now = utcnow()
    with db.session() as s:
        require_active(_get(s, project_id))
        s.execute(update(m.Project).where(m.Project.id == project_id).values(last_opened_at=now)
                  .execution_options(synchronize_session=False))
        publish(s, "project", "project.opened", project_id, payload={})
    return now


def status(areas: list, scene_builds: int, runs: int) -> str:
    """empty (no study area yet), areas (areas, no scene), scenes (scenes, no run), results (runs)."""
    if not areas:
        return "empty"
    if not scene_builds:
        return "areas"
    return "results" if runs else "scenes"


def matches(p: m.Project, area_names: list[str], q: str) -> bool:
    q = q.strip().lower()
    return not q or q in p.name.lower() or q in (p.description or "").lower() or any(q in a.lower()
                                                                                    for a in area_names)


def activity(db: Database, project_id: str, limit: int = 30) -> list[dict]:
    """The newest audit-log entries of the project and of its study areas, experiments and runs."""
    with db.session() as s:
        _get(s, project_id)
        areas = {a.id: ("study_area", a.name) for a in s.scalars(select(m.StudyArea)
                                                                 .where(m.StudyArea.project_id == project_id))}
        exps = {e.id: ("experiment", e.name) for e in s.scalars(select(m.Experiment)
                                                               .where(m.Experiment.project_id == project_id))}
        runs = {r.id: ("run", r.run_key) for r in s.scalars(select(m.Run).where(m.Run.project_id == project_id))}
        named = {**areas, **exps, **runs}
        ids = [project_id, *named]
        rows = s.scalars(select(m.AuditLog).where(or_(*(m.AuditLog.entity_id.in_(ids[i:i + 500])
                                                        for i in range(0, len(ids), 500))))
                         .order_by(m.AuditLog.ts.desc(), m.AuditLog.id.desc()).limit(limit))
        out = []
        for a in rows:
            kind, label = named.get(a.entity_id, ("project", None))
            out.append({"ts": a.ts, "entity": kind, "entity_id": a.entity_id, "label": label, "action": a.action,
                        "actor": a.actor})
        return out


def attach_area(db: Database, root: Path, project_id: str, area_name: str, *, display_name: str | None = None) -> str:
    """Make a configured study area (just created by the user) one of the project's: its database row. An area
    already in another project is refused (409 `area_in_other_project`): areas are not shared between projects."""
    from bns.geospatial.study_area import load_area_configs
    from bns_studio.api.common import area_config
    from bns_studio.migration.importer import area_values

    display_name = clean_name(display_name) if display_name else None
    configured = load_area_configs(root).get(area_name)
    if configured is None:
        raise ApiError(404, "not_found", f"No study area {area_name!r}")
    with db.session() as s:
        require_active(_get(s, project_id))
        existing = s.scalar(select(m.StudyArea).where(m.StudyArea.name == area_name).limit(1))
        if existing is not None:
            if existing.project_id == project_id:
                return existing.id
            raise ApiError(409, "area_in_other_project", f"The study area {area_name!r} belongs to another project",
                           {"area": area_name, "project_id": existing.project_id})
        row = m.StudyArea(project_id=project_id, display_name=display_name, **{**area_values(area_name, configured,
                                                                  area_config(root, area_name)), "source": "drawn"})
        s.add(row)
        s.flush()
        publish(s, "project", "project.area.attached", row.id, payload={"area": area_name, "project_id": project_id},
                journal="study_area", audit={"area": area_name, "project_id": project_id}, action="create")
        return row.id


# ------------------------------------------------------------------ lifecycle (project-driven Task 05)
# archive (read-only, hidden), trash (soft deletion, the default), restore, duplicate, and permanent deletion of the
# database records after the trash and a typed confirmation. Files are never deleted: run folders, scenes,
# snapshots, experiment files, caches and artifacts stay where they are. Runs are protected by the database itself
# (rows never deleted; a removed project only clears their project link).

ACTIVE_JOB_STATES = ("queued", "running", "cancelling")


def lifecycle(p: m.Project) -> str:
    return "trash" if p.deleted_at else "archived" if p.archived_at else "active"


def require_active(p: m.Project) -> None:
    """Opening, editing and saving state need an active project (archived and trashed ones are read-only)."""
    if p.deleted_at:
        raise ApiError(409, "project_in_trash", "The project is in the trash: restore it first", {"id": p.id})
    if p.archived_at:
        raise ApiError(409, "project_archived", "The project is archived: restore it first", {"id": p.id})


def _area_names(s, project_id: str) -> list[str]:
    return list(s.scalars(select(m.StudyArea.name).where(m.StudyArea.project_id == project_id)
                          .order_by(m.StudyArea.name)))


def active_jobs(s, project_id: str, running_build: dict | None = None) -> list[dict]:
    """Simulation jobs of the project's experiments that are queued or running, and a dataset build of one of its
    study areas that is running: while any exists the project cannot be trashed or deleted."""
    exp_ids = list(s.scalars(select(m.Experiment.id).where(m.Experiment.project_id == project_id)))
    legacy = [x for x in s.scalars(select(m.Experiment.legacy_id).where(m.Experiment.project_id == project_id)) if x]
    out = []
    cond = []
    if exp_ids:
        cond.append(m.Job.experiment_id.in_(exp_ids))
    if legacy:
        cond.append(m.Job.legacy_experiment_id.in_(legacy))
    if cond:
        for j in s.scalars(select(m.Job).where(m.Job.state.in_(ACTIVE_JOB_STATES), or_(*cond))):
            out.append({"kind": "simulation", "id": j.id, "state": j.state, "experiment": j.legacy_experiment_id})
    if running_build and running_build.get("area") in set(_area_names(s, project_id)):
        out.append({"kind": "dataset_build", "id": running_build.get("id"), "state": "running",
                    "area": running_build.get("area")})
    return out


def _project_dependencies_in_session(s, root: Path, p: m.Project, running_build: dict | None = None) -> dict:
    """What removing the project would do: the database records removed, the records kept (runs and their results,
    never deleted), the files left untouched, the study areas shared with other projects, and what blocks it."""
    from bns.storage import for_root

    ws = for_root(root)
    project_id = p.id
    areas = list(s.scalars(select(m.StudyArea).where(m.StudyArea.project_id == project_id)))
    area_ids = [a.id for a in areas]
    names = sorted({a.name for a in areas})
    scene_builds = list(s.scalars(select(m.SceneBuild).where(m.SceneBuild.study_area_id.in_(area_ids)))) \
        if area_ids else []
    buildings = s.scalar(select(func.count(m.Building.id)).where(
        m.Building.scene_build_id.in_([b.id for b in scene_builds]))) if scene_builds else 0
    observations = s.scalar(select(func.count(m.BuildingObservation.id)).where(
        m.BuildingObservation.study_area_id.in_(area_ids))) if area_ids else 0
    experiments = list(s.scalars(select(m.Experiment).where(m.Experiment.project_id == project_id)))
    runs = list(s.scalars(select(m.Run).where(m.Run.project_id == project_id)))
    shared = []
    if names:
        for other_id, other_name, area in s.execute(
                select(m.Project.id, m.Project.name, m.StudyArea.name)
                .join(m.StudyArea, m.StudyArea.project_id == m.Project.id)
                .where(m.StudyArea.name.in_(names), m.Project.id != project_id)):
            shared.append({"project_id": other_id, "project": other_name, "area": area})
    jobs = active_jobs(s, project_id, running_build)
    blockers = [{"code": "active_jobs", "count": len(jobs), "jobs": jobs}] if jobs else []
    purge_blockers = list(blockers)
    if observations:
        purge_blockers.append({"code": "observations", "count": int(observations)})
    if not p.deleted_at:
        purge_blockers.append({"code": "not_in_trash", "count": 0})
    return {
        "project": {"id": p.id, "name": p.name, "state": lifecycle(p)},
        "removed_records": {"project": 1, "study_areas": len(areas), "scene_builds": len(scene_builds),
                            "buildings": int(buildings or 0), "experiments": len(experiments)},
        "kept_records": {"runs": len(runs)},
        "files_untouched": {"scene_folders": sorted({ws.rel(ws.recorded(b.scene_path)) for b in scene_builds}),
                            "experiment_files": sum(1 for e in experiments if e.source_path),
                            "run_folders": len(runs)},
        "shared_areas": shared,
        "observations": int(observations or 0),
        "blockers": blockers,
        "purge_blockers": purge_blockers,
        "can_trash": not blockers and not p.deleted_at,
        "can_delete_permanently": not purge_blockers,
    }


def dependencies(db: Database, root: Path, project_id: str, running_build: dict | None = None) -> dict:
    with db.session() as s:
        return _project_dependencies_in_session(s, root, _get(s, project_id), running_build)


def trash_purge_preview(db: Database, root: Path, running_build: dict | None = None) -> list[dict]:
    with db.session() as s:
        projects = list(s.scalars(
            select(m.Project).where(m.Project.deleted_at.is_not(None)).order_by(m.Project.name, m.Project.id)))
        return [_project_dependencies_in_session(s, root, p, running_build) for p in projects]


def _set(db: Database, project_id: str, action: str, **values) -> None:
    with db.session() as s:
        p = _get(s, project_id)
        s.execute(update(m.Project).where(m.Project.id == project_id).values(**values)
                  .execution_options(synchronize_session=False))
        publish(s, "project", f"project.{action}", p.id, payload={"name": p.name}, journal="project",
                audit={"name": p.name, **values}, action=action)


def archive(db: Database, project_id: str) -> None:
    """Archive: read-only and hidden from the register; nothing is removed. Allowed while jobs run (their runs still
    arrive in the project)."""
    with db.session() as s:
        p = _get(s, project_id)
        if p.deleted_at:
            raise ApiError(409, "project_in_trash", "The project is in the trash: restore it first")
        if p.archived_at:
            return
    _set(db, project_id, "archive", archived_at=utcnow())


def restore(db: Database, project_id: str) -> None:
    """Back to active, from the archive or the trash."""
    with db.session() as s:
        p = _get(s, project_id)
        if not p.archived_at and not p.deleted_at:
            return
    _set(db, project_id, "restore", archived_at=None, deleted_at=None)


def trash(db: Database, project_id: str, running_build: dict | None = None) -> None:
    """Move to the trash (soft deletion, reversible); refused while its simulation or dataset-build jobs run."""
    with db.session() as s:
        p = _get(s, project_id)
        if p.deleted_at:
            return
        jobs = active_jobs(s, project_id, running_build)
        if jobs:
            raise ApiError(409, "active_jobs", "A simulation or dataset build of this project is running or queued: "
                           "wait for it or cancel it first", {"jobs": jobs})
    _set(db, project_id, "trash", deleted_at=utcnow())


def delete_permanently(db: Database, root: Path, project_id: str, confirm: str,
                       running_build: dict | None = None) -> dict:
    """Remove the project's database records (the project, its study-area, scene-build, building and experiment
    rows). Only from the trash, with the project's exact name typed as confirmation, with no running job and no field
    observation of its areas (they exist only in the database). Run records and their results stay (their project
    link is cleared); no file is deleted."""
    deps = dependencies(db, root, project_id, running_build)
    with db.session() as s:
        p = _get(s, project_id)
        if confirm != p.name:
            raise ApiError(422, "confirmation_mismatch", "Type the project's name exactly to delete it permanently")
        for b in deps["purge_blockers"]:
            if b["code"] == "not_in_trash":
                raise ApiError(409, "not_in_trash", "Move the project to the trash first")
            if b["code"] == "active_jobs":
                raise ApiError(409, "active_jobs", "A job of this project is running or queued", {"jobs": b["jobs"]})
            if b["code"] == "observations":
                raise ApiError(409, "observations", f"Its study areas hold {b['count']} field observation(s) that "
                               "exist only in the database: apply or export them first", {"count": b["count"]})
        publish(s, "project", "project.deleted", p.id, payload={"name": p.name}, journal="project",
                audit={"name": p.name, "removed_records": deps["removed_records"],
                       "kept_runs": deps["kept_records"]["runs"]}, action="delete")
        s.delete(p)
    return deps


def delete_trash_permanently(db: Database, root: Path, project_ids: list[str], confirm_count: int,
                             running_build: dict | None = None) -> list[dict]:
    """Purge one exact trash snapshot atomically. No project is removed if any one is blocked."""
    if len(set(project_ids)) != len(project_ids):
        raise ApiError(422, "project_ids_invalid", "The project list contains duplicates")
    if confirm_count != len(project_ids):
        raise ApiError(422, "bulk_confirmation_mismatch", "Type the number of projects shown to purge the trash")

    with db.session() as s:
        projects = list(s.scalars(
            select(m.Project).where(m.Project.deleted_at.is_not(None)).order_by(m.Project.name, m.Project.id)))
        if not projects:
            raise ApiError(409, "trash_empty", "There are no trashed projects to purge")
        current_ids = {p.id for p in projects}
        if len(project_ids) != len(current_ids) or set(project_ids) != current_ids:
            raise ApiError(409, "trash_changed", "The trash contents changed; review the preview and try again")
        if confirm_count != len(projects):
            raise ApiError(422, "bulk_confirmation_mismatch", "Type the number of projects shown to purge the trash")

        project_dependencies = [
            _project_dependencies_in_session(s, root, p, running_build) for p in projects
        ]
        blocked = [
            {"project": deps["project"], "purge_blockers": deps["purge_blockers"]}
            for deps in project_dependencies if deps["purge_blockers"]
        ]
        if blocked:
            raise ApiError(409, "bulk_purge_blocked", "One or more projects cannot be deleted permanently",
                           {"blocked_projects": blocked})

        for p, deps in zip(projects, project_dependencies, strict=True):
            publish(s, "project", "project.deleted", p.id, payload={"name": p.name}, journal="project",
                    audit={"name": p.name, "removed_records": deps["removed_records"],
                           "kept_runs": deps["kept_records"]["runs"]}, action="delete")
            s.delete(p)
        return project_dependencies


def _copy_name(s, name: str) -> str:
    candidate, n = f"{name} (copy)", 2
    while _name_taken(s, candidate[:NAME_MAX]):
        candidate = f"{name} (copy {n})"
        n += 1
    return clean_name(candidate[:NAME_MAX])


AREA_FIELDS = ("name", "role", "approved", "geometry_geojson", "clip_geojson", "shape_kind", "shape_params",
               "local_crs", "center_lat", "center_lon", "area_m2", "margin_m", "snapshot", "primary_variant", "source",
               "config_sha256")


def duplicate(db: Database, root: Path, project_id: str, name: str | None = None) -> dict:
    """A new project with the source's configuration: its name and description, its study areas as references (the
    configured areas, their snapshots and scenes are shared immutable datasets, not copied) and a copy of each of its
    saved experiments (new experiment files and ids, owned by the new project). Runs are not copied: they are listed
    as referenced results of the source."""
    from bns_studio.services import experiments as store

    with db.session() as s:
        src = _get(s, project_id)
        if src.deleted_at:
            raise ApiError(409, "project_in_trash", "Restore the project before duplicating it")
        new_name = clean_name(name) if name else _copy_name(s, src.name)
        if _name_taken(s, new_name):
            raise ApiError(409, "name_taken", f"A project named {new_name!r} exists; choose another name",
                           {"name": new_name})
        copy = m.Project(name=new_name, description=src.description, duplicated_from=src.id)
        s.add(copy)
        s.flush()
        areas = list(s.scalars(select(m.StudyArea).where(m.StudyArea.project_id == src.id,
                                                         m.StudyArea.deleted_at.is_(None),
                                                         m.StudyArea.archived_at.is_(None))))
        for a in areas:
            s.add(m.StudyArea(project_id=copy.id, **{k: getattr(a, k) for k in AREA_FIELDS}))
        experiments = [(e.legacy_id, e.name) for e in s.scalars(
            select(m.Experiment).where(m.Experiment.project_id == src.id, m.Experiment.deleted.is_(False))
            .order_by(m.Experiment.name)) if e.legacy_id]
        runs = s.scalar(select(func.count(m.Run.id)).where(m.Run.project_id == src.id)) or 0
        scenes = s.scalar(select(func.count(m.SceneBuild.id)).where(
            m.SceneBuild.study_area_id.in_([a.id for a in areas]))) if areas else 0
        area_names = sorted(a.name for a in areas)
        copy_id = copy.id
        publish(s, "project", "project.created", copy.id, revision=copy.revision,
                payload={"name": new_name, "duplicated_from": src.id}, journal="project",
                audit={"name": new_name, "duplicated_from": src.id}, action="create")
    copied, skipped = [], []
    for legacy_id, exp_name in experiments:
        try:
            out = store.create(root, db, name=exp_name, duplicate_of=legacy_id, project_id=copy_id)
            copied.append({"from": legacy_id, "to": out["experiment_id"], "name": exp_name})
        except ApiError as exc:
            skipped.append({"experiment": legacy_id, "reason": exc.code})
    return {"project_id": copy_id, "name": new_name, "duplicated_from": project_id,
            "copied": {"study_areas": area_names, "experiments": copied},
            "referenced": {"runs": int(runs), "scene_builds": int(scenes or 0)},
            "skipped": skipped}
