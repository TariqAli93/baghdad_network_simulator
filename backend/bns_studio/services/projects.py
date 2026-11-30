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
        _get(s, project_id)
        s.execute(update(m.Project).where(m.Project.id == project_id).values(state=clean)
                  .execution_options(synchronize_session=False))
    return clean


def mark_opened(db: Database, project_id: str) -> str:
    now = utcnow()
    with db.session() as s:
        _get(s, project_id)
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


def attach_area(db: Database, root: Path, project_id: str, area_name: str) -> str:
    """Make a configured study area (just created by the user) one of the project's: its database row. An area
    already in another project is refused (409 `area_in_other_project`): areas are not shared between projects."""
    from bns.geospatial.study_area import load_area_configs
    from bns_studio.api.common import area_config
    from bns_studio.migration.importer import area_values

    configured = load_area_configs(root).get(area_name)
    if configured is None:
        raise ApiError(404, "not_found", f"No study area {area_name!r}")
    with db.session() as s:
        _get(s, project_id)
        existing = s.scalar(select(m.StudyArea).where(m.StudyArea.name == area_name).limit(1))
        if existing is not None:
            if existing.project_id == project_id:
                return existing.id
            raise ApiError(409, "area_in_other_project", f"The study area {area_name!r} belongs to another project",
                           {"area": area_name, "project_id": existing.project_id})
        row = m.StudyArea(project_id=project_id, **{**area_values(area_name, configured,
                                                                  area_config(root, area_name)), "source": "drawn"})
        s.add(row)
        s.flush()
        publish(s, "project", "project.area.attached", row.id, payload={"area": area_name, "project_id": project_id},
                journal="study_area", audit={"area": area_name, "project_id": project_id}, action="create")
        return row.id
