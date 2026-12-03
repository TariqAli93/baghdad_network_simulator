"""Projects from the studio database: the user's projects (project-driven Task 04) and those the legacy import created
(one per study area with data).

A project is created with a name only (POST); it is renamed and described (PATCH, optimistic revision), opened
(POST /{id}/open: last_opened_at) and remembers what was open in it (PUT /{id}/state). A project lists its study
areas and counts its experiments, runs and scene builds as the database holds them; `last_activity` is the newest
recorded time of its experiments (their own modification time, legacy_modified_utc) and runs (created_utc), i.e.
when the user last worked on it, not when it was imported. An empty database lists no project: the Projects screen
then offers to create one (no study area is chosen for the user).

The research status (legacy Research status page) and the background runs of the former Run Simulation page are read
from the core (bns_studio.services.history); workspace runs are the job API's (/api/v1/jobs).
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bns_studio.api.common import RUN_ID, checked, root
from bns_studio.database.models import Building, Experiment, Project, Run, SceneBuild, Station, StudyArea
from bns_studio.errors import ApiError
from bns_studio.services import area_lifecycle as als
from bns_studio.services import history
from bns_studio.services import projects as svc

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


class ProjectStudyArea(BaseModel):
    id: str
    name: str = Field(description="immutable scientific key")
    display_name: str | None = None
    lifecycle: Literal["active", "archived", "deleted"] = "active"
    role: str
    approved: bool
    source: str = Field(description="config | drawn")
    snapshot: str | None
    primary_variant: str | None
    center_lat: float
    center_lon: float
    area_m2: float = Field(description="receiver area")
    margin_m: float


class ProjectStudyAreaDetail(ProjectStudyArea):
    geometry_geojson: dict[str, Any] = Field(description="receiver area, WGS84 polygon")
    clip_geojson: dict[str, Any] | None = Field(description="receiver area plus the building margin, WGS84")
    shape_kind: str
    shape_params: dict[str, Any]
    local_crs: str = Field(description="PROJ string of the scene frame (local transverse Mercator)")
    config_sha256: str | None
    revision: int


class ProjectCounts(BaseModel):
    experiments: int = Field(description="saved experiments (deleted ones not counted)")
    deleted_experiments: int
    runs: int
    invalid_runs: int
    scene_builds: int
    buildings: int


class ProjectSummary(BaseModel):
    id: str
    name: str
    description: str
    legacy_area: str | None = Field(description="the study area the project was imported from")
    created_at: str
    updated_at: str
    revision: int
    study_areas: list[ProjectStudyArea]
    counts: ProjectCounts
    last_activity: str | None = Field(description="newest experiment modification or run creation (recorded times)")
    last_opened_at: str | None = Field(None, description="when the project was last opened in the studio")
    state: dict[str, str | None] = Field(default_factory=dict, description="what was open (screen, area, ...)")
    status: Literal["empty", "areas", "scenes", "results"] = Field(
        "empty", description="empty: no study area yet; areas: no scene; scenes: no run; results: runs exist")
    lifecycle: Literal["active", "archived", "trash"] = Field("active", description="archived and trashed projects "
                                                                                     "are read-only (restore first)")
    archived_at: str | None = None
    deleted_at: str | None = Field(None, description="moved to the trash (restorable)")
    duplicated_from: str | None = Field(None, description="the project this one was duplicated from")


class ProjectSceneBuild(BaseModel):
    id: str
    study_area: str
    variant: str
    scene_path: str
    scene_fingerprint: str | None
    building_count: int = Field(description="footprints in the scene's buildings.geojson")
    buildings_indexed: int = Field(description="footprints in the database (see the import report for the rest)")


class ProjectExperiment(BaseModel):
    id: str
    legacy_id: str
    name: str
    variant: str
    profile: str
    backend: str
    stations: int
    deleted: bool
    legacy_modified_utc: str | None
    revision: int


class ProjectRun(BaseModel):
    id: str
    run_key: str
    kind: str
    source: str
    manifest_generation: str
    created_utc: str | None
    variant: str | None
    profile: str | None
    backend: str | None
    classification_result: str | None
    status: str
    invalid_reason: str | None
    experiment_id: str | None
    legacy_experiment_id: str | None


class ProjectDetail(BaseModel):
    id: str
    name: str
    description: str
    legacy_area: str | None
    created_at: str
    updated_at: str
    revision: int
    study_areas: list[ProjectStudyAreaDetail]
    counts: ProjectCounts
    last_activity: str | None
    scene_builds: list[ProjectSceneBuild]
    experiments: list[ProjectExperiment]
    runs: list[ProjectRun] = Field(description="newest first")
    last_opened_at: str | None = None
    state: dict[str, str | None] = Field(default_factory=dict)
    status: Literal["empty", "areas", "scenes", "results"] = "empty"
    lifecycle: Literal["active", "archived", "trash"] = "active"
    archived_at: str | None = None
    deleted_at: str | None = None
    duplicated_from: str | None = None


def _area(a: StudyArea) -> dict:
    return {"id": a.id, "name": a.name, "display_name": a.display_name, "lifecycle": als.state(a),
            "role": a.role, "approved": a.approved, "source": a.source,
            "snapshot": a.snapshot, "primary_variant": a.primary_variant, "center_lat": a.center_lat,
            "center_lon": a.center_lon, "area_m2": a.area_m2, "margin_m": a.margin_m}


def _grouped(s: Session, stmt) -> dict:
    return {k: int(v) for k, v in s.execute(stmt)}


def _summaries(s: Session, projects: list[Project]) -> list[tuple[Project, list[StudyArea], ProjectCounts, str | None]]:
    ids = [p.id for p in projects]
    if not ids:
        return []
    areas: dict[str, list[StudyArea]] = {}
    for a in s.scalars(select(StudyArea).where(StudyArea.project_id.in_(ids), StudyArea.deleted_at.is_(None))
                       .order_by(StudyArea.id)):
        areas.setdefault(a.project_id, []).append(a)
    exp = _grouped(s, select(Experiment.project_id, func.count()).where(
        Experiment.project_id.in_(ids), Experiment.deleted.is_(False)).group_by(Experiment.project_id))
    deleted = _grouped(s, select(Experiment.project_id, func.count()).where(
        Experiment.project_id.in_(ids), Experiment.deleted.is_(True)).group_by(Experiment.project_id))
    runs = _grouped(s, select(Run.project_id, func.count()).where(Run.project_id.in_(ids)).group_by(Run.project_id))
    invalid = _grouped(s, select(Run.project_id, func.count()).where(
        Run.project_id.in_(ids), Run.status == "invalid").group_by(Run.project_id))
    scenes = _grouped(s, select(StudyArea.project_id, func.count(SceneBuild.id)).join(
        SceneBuild, SceneBuild.study_area_id == StudyArea.id).where(StudyArea.project_id.in_(ids))
        .group_by(StudyArea.project_id))
    buildings = _grouped(s, select(StudyArea.project_id, func.count(Building.id)).join(
        SceneBuild, SceneBuild.study_area_id == StudyArea.id).join(Building, Building.scene_build_id == SceneBuild.id)
        .where(StudyArea.project_id.in_(ids)).group_by(StudyArea.project_id))
    last_exp = dict(s.execute(select(Experiment.project_id, func.max(Experiment.legacy_modified_utc))
                              .where(Experiment.project_id.in_(ids)).group_by(Experiment.project_id)).all())
    last_run = dict(s.execute(select(Run.project_id, func.max(Run.created_utc))
                              .where(Run.project_id.in_(ids)).group_by(Run.project_id)).all())
    out = []
    for p in projects:
        times = [t for t in (last_exp.get(p.id), last_run.get(p.id)) if t]
        counts = ProjectCounts(experiments=exp.get(p.id, 0), deleted_experiments=deleted.get(p.id, 0),
                               runs=runs.get(p.id, 0), invalid_runs=invalid.get(p.id, 0),
                               scene_builds=scenes.get(p.id, 0), buildings=buildings.get(p.id, 0))
        out.append((p, areas.get(p.id, []), counts, max(times) if times else None))
    return out


def _summary(p: Project, areas: list[StudyArea], counts: ProjectCounts, last: str | None) -> ProjectSummary:
    return ProjectSummary(id=p.id, name=p.name, description=p.description, legacy_area=p.legacy_area,
                          created_at=p.created_at, updated_at=p.updated_at, revision=p.revision,
                          study_areas=[ProjectStudyArea(**_area(a)) for a in areas], counts=counts,
                          last_activity=last, last_opened_at=p.last_opened_at, state=p.state or {},
                          status=svc.status(areas, counts.scene_builds, counts.runs), lifecycle=svc.lifecycle(p),
                          archived_at=p.archived_at, deleted_at=p.deleted_at, duplicated_from=p.duplicated_from)


def _one(request: Request, project_id: str) -> ProjectSummary:
    with request.app.state.db.session() as s:
        p = s.get(Project, project_id)
        if p is None:
            raise ApiError(404, "not_found", f"No project {project_id!r}")
        [row] = _summaries(s, [p])
        return _summary(*row)


@router.get("", response_model=list[ProjectSummary])
def list_projects(request: Request, q: str | None = Query(None, max_length=200, description=(
        "case-insensitive text in the name, the description or a study area's name")),
        sort: Literal["created", "recent", "name"] = "created",
        state: Literal["active", "archived", "trash", "all"] = "active") -> list[ProjectSummary]:
    """The projects of the database: in the order they were created, most recently opened first (`recent`), or by
    name; `q` filters; `state` shows the active ones (default), the archive, the trash or all."""
    with request.app.state.db.session() as s:
        projects = [p for p in s.scalars(select(Project).order_by(Project.created_at, Project.id))
                    if state == "all" or svc.lifecycle(p) == state]
        rows = [r for r in _summaries(s, projects) if svc.matches(r[0], [a.name for a in r[1]], q or "")]
        if sort == "recent":
            rows.sort(key=lambda r: r[0].last_opened_at or "", reverse=True)
        elif sort == "name":
            rows.sort(key=lambda r: r[0].name.casefold())
        return [_summary(*r) for r in rows]


class ProjectCreateIn(BaseModel):
    name: str = Field(max_length=400, description="1-200 characters; unique (ignoring case)")
    description: str = Field("", max_length=8000)


class ProjectEditIn(BaseModel):
    revision: int = Field(description="the revision the client read (409 changed_elsewhere when it moved on)")
    name: str | None = Field(None, max_length=400)
    description: str | None = Field(None, max_length=8000)


class ProjectStateIn(BaseModel):
    state: dict[str, str | None] = Field(description="screen, area, experiment, run, view (names or null)")


class ProjectStateOut(BaseModel):
    state: dict[str, str | None]


class ProjectActivity(BaseModel):
    ts: str
    entity: Literal["project", "study_area", "experiment", "run"]
    entity_id: str
    label: str | None = Field(description="the study area, experiment or run name (null for the project itself)")
    action: str
    actor: str


@router.post("", status_code=201, response_model=ProjectSummary)
def create_project(body: ProjectCreateIn, request: Request) -> ProjectSummary:
    """A new, empty project: a name and an optional description; no study area, dataset, scene or station."""
    return _one(request, svc.create(request.app.state.db, body.name, body.description))


@router.patch("/{project_id}", response_model=ProjectSummary)
def edit_project(project_id: str, body: ProjectEditIn, request: Request) -> ProjectSummary:
    svc.edit(request.app.state.db, project_id, revision=body.revision, name=body.name, description=body.description)
    return _one(request, project_id)


@router.post("/{project_id}/open", response_model=ProjectSummary)
def open_project(project_id: str, request: Request) -> ProjectSummary:
    """Record that the project was opened (the recent-projects order); returns it with its saved state."""
    svc.mark_opened(request.app.state.db, project_id)
    return _one(request, project_id)


@router.put("/{project_id}/state", response_model=ProjectStateOut)
def save_project_state(project_id: str, body: ProjectStateIn, request: Request) -> ProjectStateOut:
    return ProjectStateOut(state=svc.save_state(request.app.state.db, project_id, body.state))


class ProjectDependencies(BaseModel):
    project: dict[str, str]
    removed_records: dict[str, int] = Field(description="database records a permanent deletion removes")
    kept_records: dict[str, int] = Field(description="records never deleted (runs and their results: project link "
                                                     "cleared)")
    files_untouched: dict[str, Any] = Field(description="files are never deleted by removing a project")
    shared_areas: list[dict[str, str]] = Field(description="its study areas that other projects also use")
    observations: int = Field(description="field observations of its areas (only in the database)")
    blockers: list[dict[str, Any]] = Field(description="what prevents moving it to the trash")
    purge_blockers: list[dict[str, Any]] = Field(description="what prevents a permanent deletion")
    can_trash: bool
    can_delete_permanently: bool


class ProjectDeleteIn(BaseModel):
    confirm: str = Field(description="the project's exact name")


class ProjectTrashPurgeIn(BaseModel):
    project_ids: list[str] = Field(min_length=1, description="exact project IDs from the trash preview")
    confirm_count: int = Field(ge=1, description="type the number of projects shown in the preview")


class ProjectDuplicateIn(BaseModel):
    name: str | None = Field(None, max_length=400, description="default: '<name> (copy)'")


class ProjectDuplicated(BaseModel):
    project: ProjectSummary
    copied: dict[str, list[Any]] = Field(description="study_areas (references) and experiments ({from, to, name})")
    referenced: dict[str, int] = Field(description="results of the source referenced, not copied (runs, scene builds)")
    skipped: list[dict[str, str]]


def _running_build(request: Request) -> dict | None:
    builds = getattr(request.app.state, "dataset_builds", None)
    return builds.running() if builds is not None else None


class AreaMetadataIn(BaseModel):
    revision: int
    display_name: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=2000)


class AreaCopyIn(AreaMetadataIn):
    name: str = Field(min_length=3, max_length=48)
    shape: dict[str, Any] | None = None
    margin_m: float = 150.0


class AreaLifecycleIn(BaseModel):
    revision: int
    confirm: str | None = None


@router.get("/{project_id}/areas")
def list_managed_areas(project_id: str, request: Request) -> list[dict]:
    return als.listing(request.app.state.db, root(request), project_id)


@router.get("/{project_id}/areas/{area_id}/dependencies")
def area_dependencies(project_id: str, area_id: str, request: Request) -> dict:
    return als.dependencies(request.app.state.db, root(request), project_id, area_id, _running_build(request))


@router.patch("/{project_id}/areas/{area_id}")
def edit_area_metadata(project_id: str, area_id: str, body: AreaMetadataIn, request: Request) -> dict:
    return als.edit(request.app.state.db, root(request), project_id, area_id, body.revision,
                    body.display_name, body.description)


@router.post("/{project_id}/areas/{area_id}/lifecycle/{action}")
def change_area_lifecycle(project_id: str, area_id: str, action: Literal["archive", "restore", "delete"],
                          body: AreaLifecycleIn, request: Request) -> dict:
    return als.lifecycle(request.app.state.db, root(request), project_id, area_id, body.revision, action,
                         _running_build(request), body.confirm)


@router.post("/{project_id}/areas/{area_id}/{action}", status_code=201)
def copy_area(project_id: str, area_id: str, action: Literal["duplicate", "revise"],
              body: AreaCopyIn, request: Request) -> dict:
    if action == "revise" and not body.shape:
        raise ApiError(422, "geometry_required", "A revision requires a new geometry")
    return als.copy_or_revise(request.app.state.db, root(request), project_id, area_id, body.revision,
                              body.name, body.display_name, body.description, body.shape, body.margin_m,
                              revise=action == "revise", running_build=_running_build(request))


@router.get("/{project_id}/dependencies", response_model=ProjectDependencies)
def get_project_dependencies(project_id: str, request: Request) -> ProjectDependencies:
    """What archiving, trashing or permanently deleting the project would do, before doing it (reads only)."""
    return ProjectDependencies(**svc.dependencies(request.app.state.db, root(request), project_id,
                                                  _running_build(request)))


@router.get("/trash/purge", response_model=list[ProjectDependencies])
def trash_purge_preview(request: Request) -> list[ProjectDependencies]:
    """Preview the database records and blockers for every project currently in the trash."""
    return [ProjectDependencies(**item) for item in
            svc.trash_purge_preview(request.app.state.db, root(request), _running_build(request))]


@router.delete("/trash/purge", response_model=list[ProjectDependencies])
def purge_trash(body: ProjectTrashPurgeIn, request: Request) -> list[ProjectDependencies]:
    """Permanently remove every project from the exact trash snapshot after typed count confirmation.

    The operation is atomic: if any project is blocked, none are deleted. Runs and files are never deleted.
    """
    return [ProjectDependencies(**item) for item in svc.delete_trash_permanently(
        request.app.state.db, root(request), body.project_ids, body.confirm_count, _running_build(request))]


@router.post("/{project_id}/archive", response_model=ProjectSummary)
def archive_project(project_id: str, request: Request) -> ProjectSummary:
    """Archive: read-only and hidden from the register (state=archived lists it); nothing is removed."""
    svc.archive(request.app.state.db, project_id)
    return _one(request, project_id)


@router.post("/{project_id}/restore", response_model=ProjectSummary)
def restore_project(project_id: str, request: Request) -> ProjectSummary:
    """Back to active from the archive or the trash."""
    svc.restore(request.app.state.db, project_id)
    return _one(request, project_id)


@router.post("/{project_id}/trash", response_model=ProjectSummary)
def trash_project(project_id: str, request: Request) -> ProjectSummary:
    """Move to the trash (soft deletion, restorable): 409 active_jobs while its jobs run. Nothing is removed."""
    svc.trash(request.app.state.db, project_id, _running_build(request))
    return _one(request, project_id)


@router.delete("/{project_id}", response_model=ProjectDependencies)
def delete_project(project_id: str, body: ProjectDeleteIn, request: Request) -> ProjectDependencies:
    """Permanently remove the project's database records, from the trash, with its exact name as confirmation;
    refused while jobs run or field observations exist. Run records and every file stay. Returns what was removed."""
    return ProjectDependencies(**svc.delete_permanently(request.app.state.db, root(request), project_id,
                                                        body.confirm, _running_build(request)))


@router.post("/{project_id}/duplicate", status_code=201, response_model=ProjectDuplicated)
def duplicate_project(project_id: str, body: ProjectDuplicateIn, request: Request) -> ProjectDuplicated:
    """A new project with the source's configuration (description, study areas as references, copies of its saved
    experiments); its runs and datasets are referenced, not copied."""
    out = svc.duplicate(request.app.state.db, root(request), project_id, body.name)
    return ProjectDuplicated(project=_one(request, out["project_id"]), copied=out["copied"],
                             referenced=out["referenced"], skipped=out["skipped"])


@router.get("/{project_id}/activity", response_model=list[ProjectActivity])
def get_project_activity(project_id: str, request: Request,
                         limit: int = Query(30, ge=1, le=200)) -> list[ProjectActivity]:
    """The newest changes of the project and of its study areas, experiments and runs (the audit log)."""
    return [ProjectActivity(**a) for a in svc.activity(request.app.state.db, project_id, limit)]


class StatusText(BaseModel):
    state: str
    text: str = Field(description="the legacy wording (bns.i18n) in the requested language")


class ResearchArea(BaseModel):
    name: str
    label: str = Field(description="the area's display name (bns.i18n study_area.names), else its key")
    role: str | None
    variant: str | None = Field(description="its primary dataset (configs/study_area.yaml)")
    receiver_area_m: list[float] | None


class ResearchDataset(BaseModel):
    state: Literal["missing", "synthetic", "plain"]
    text: str
    available: bool | None
    buildings: int | None = None
    documented: int | None = None
    synthetic: int | None = None
    synthetic_percent: float | None = None
    plain_placeholders: int | None = None
    fit_for_research: bool | None = None
    model: str | None = None


class ResearchConfiguration(StatusText):
    baseline: bool = Field(description="the configuration files hold the recorded research baseline")


class ResearchValidation(BaseModel):
    done: bool = Field(description="final-scene convergence and the MATLAB comparison both completed")
    text: str


class ReadinessIndicator(BaseModel):
    id: str
    title: str
    state: str = Field(description="bns.analysis.readiness state (Ready, Completed, Incomplete data, ...)")
    state_text: str
    detail: str = Field(description="recorded English detail (shown as recorded)")


class Limitation(BaseModel):
    key: str
    text: str


class ResearchStatus(BaseModel):
    area: ResearchArea
    dataset: ResearchDataset
    configuration: ResearchConfiguration
    validation: ResearchValidation
    classification_text: str
    note: str
    indicators: list[ReadinessIndicator]
    limitations: list[Limitation]
    lang: str


@router.get("/research-status", response_model=ResearchStatus)
def get_research_status(request: Request, lang: Literal["ar", "en"] = "ar") -> ResearchStatus:
    """The study district's dataset, configuration and validation state, the readiness indicators
    (bns.analysis.readiness) and the general limitations (bns.app.research_status), worded by bns.i18n. Information
    only: none of it blocks a simulation; a run's standing is its own classification."""
    return ResearchStatus(**history.research_status(root(request), lang))


class ScriptRun(BaseModel):
    id: str = Field(description="the run-control folder (outputs/app_runs/<id>)")
    kind: Literal["script"] = "script"
    execution: str = Field(description="Running, Completed, Cancelled, Failed (bns.app.control), or Unreadable")
    running: bool
    title: str
    started_utc: str | None
    progress: list[int] | None = Field(description="[traced, to trace] from the log")
    output_run: str | None
    error: str | None
    cancelled: bool
    log_tail: list[str]


@router.get("/script-runs", response_model=list[ScriptRun])
def list_script_runs(request: Request) -> list[ScriptRun]:
    """Background runs of the former Run Simulation page (scripts/run_multi_site.py, bns.app.control), the newest five
    as the legacy History lists them. Workspace runs are jobs (/api/v1/jobs)."""
    return [ScriptRun(**r) for r in history.script_runs(root(request))]


@router.post("/script-runs/{run_id}/cancel", response_model=ScriptRun)
def cancel_script_run(run_id: str, request: Request) -> ScriptRun:
    """Stop a running script run (its cancel file, bns.app.control.cancel); 409 when it is not running."""
    checked(run_id, RUN_ID, "background run")
    return ScriptRun(**history.cancel_script_run(root(request), run_id))


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str, request: Request) -> ProjectDetail:
    with request.app.state.db.session() as s:
        p = s.get(Project, project_id)
        if p is None:
            raise ApiError(404, "not_found", f"No project {project_id!r}")
        [(_, areas, counts, last)] = _summaries(s, [p])
        area_ids = [a.id for a in areas]
        names = {a.id: a.name for a in areas}
        indexed = _grouped(s, select(Building.scene_build_id, func.count()).join(
            SceneBuild, SceneBuild.id == Building.scene_build_id).where(SceneBuild.study_area_id.in_(area_ids))
            .group_by(Building.scene_build_id)) if area_ids else {}
        scenes = [ProjectSceneBuild(id=b.id, study_area=names.get(b.study_area_id, ""), variant=b.variant,
                                    scene_path=b.scene_path, scene_fingerprint=b.scene_fingerprint,
                                    building_count=b.building_count, buildings_indexed=indexed.get(b.id, 0))
                  for b in s.scalars(select(SceneBuild).where(SceneBuild.study_area_id.in_(area_ids))
                                     .order_by(SceneBuild.variant))] if area_ids else []
        stations = _grouped(s, select(Station.experiment_id, func.count()).join(
            Experiment, Experiment.id == Station.experiment_id).where(Experiment.project_id == p.id)
            .group_by(Station.experiment_id))
        experiments = [ProjectExperiment(id=e.id, legacy_id=e.legacy_id, name=e.name, variant=e.variant,
                                         profile=e.profile, backend=e.backend, stations=stations.get(e.id, 0),
                                         deleted=e.deleted, legacy_modified_utc=e.legacy_modified_utc,
                                         revision=e.revision)
                       for e in s.scalars(select(Experiment).where(Experiment.project_id == p.id)
                                          .order_by(Experiment.legacy_modified_utc.desc()))]
        runs = [ProjectRun(id=r.id, run_key=r.run_key, kind=r.kind, source=r.source,
                           manifest_generation=r.manifest_generation, created_utc=r.created_utc, variant=r.variant,
                           profile=r.profile, backend=r.backend, classification_result=r.classification_result,
                           status=r.status, invalid_reason=r.invalid_reason, experiment_id=r.experiment_id,
                           legacy_experiment_id=r.legacy_experiment_id)
                for r in s.scalars(select(Run).where(Run.project_id == p.id).order_by(Run.created_utc.desc()))]
        detail_areas = [ProjectStudyAreaDetail(**_area(a), geometry_geojson=a.geometry_geojson,
                                               clip_geojson=a.clip_geojson, shape_kind=a.shape_kind,
                                               shape_params=a.shape_params, local_crs=a.local_crs,
                                               config_sha256=a.config_sha256, revision=a.revision) for a in areas]
        return ProjectDetail(id=p.id, name=p.name, description=p.description, legacy_area=p.legacy_area,
                             created_at=p.created_at, updated_at=p.updated_at, revision=p.revision,
                             study_areas=detail_areas, counts=counts, last_activity=last, scene_builds=scenes,
                             experiments=experiments, runs=runs, last_opened_at=p.last_opened_at,
                             state=p.state or {}, status=svc.status(areas, counts.scene_builds, counts.runs),
                             lifecycle=svc.lifecycle(p), archived_at=p.archived_at, deleted_at=p.deleted_at,
                             duplicated_from=p.duplicated_from)
