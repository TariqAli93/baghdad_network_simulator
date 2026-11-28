"""Projects from the studio database: the project register the legacy import created (one per study area with data).

Read-only here. A project lists its study areas and counts its experiments, runs and scene builds as the
database holds them; `last_activity` is the newest recorded time of its experiments (their own modification
time, legacy_modified_utc) and runs (created_utc), i.e. when the user last worked on it, not when it was
imported. When the database holds no project yet (no import ran), the list is empty and the Projects screen
falls back to the study areas of configs/study_area.yaml.

The research status (legacy Research status page) and the background runs of the former Run Simulation page are read
from the core (bns_studio.services.history); workspace runs are the job API's (/api/v1/jobs).
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bns_studio.api.common import RUN_ID, checked, root
from bns_studio.database.models import Building, Experiment, Project, Run, SceneBuild, Station, StudyArea
from bns_studio.errors import ApiError
from bns_studio.services import history

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


class ProjectStudyArea(BaseModel):
    id: str
    name: str = Field(description="configs/study_area.yaml key")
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


def _area(a: StudyArea) -> dict:
    return {"id": a.id, "name": a.name, "role": a.role, "approved": a.approved, "source": a.source,
            "snapshot": a.snapshot, "primary_variant": a.primary_variant, "center_lat": a.center_lat,
            "center_lon": a.center_lon, "area_m2": a.area_m2, "margin_m": a.margin_m}


def _grouped(s: Session, stmt) -> dict:
    return {k: int(v) for k, v in s.execute(stmt)}


def _summaries(s: Session, projects: list[Project]) -> list[tuple[Project, list[StudyArea], ProjectCounts, str | None]]:
    ids = [p.id for p in projects]
    if not ids:
        return []
    areas: dict[str, list[StudyArea]] = {}
    for a in s.scalars(select(StudyArea).where(StudyArea.project_id.in_(ids)).order_by(StudyArea.id)):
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


@router.get("", response_model=list[ProjectSummary])
def list_projects(request: Request) -> list[ProjectSummary]:
    """Every project of the database, in the order they were created (the import follows configs/study_area.yaml)."""
    with request.app.state.db.session() as s:
        projects = list(s.scalars(select(Project).order_by(Project.created_at, Project.id)))
        return [ProjectSummary(id=p.id, name=p.name, description=p.description, legacy_area=p.legacy_area,
                               created_at=p.created_at, updated_at=p.updated_at, revision=p.revision,
                               study_areas=[ProjectStudyArea(**_area(a)) for a in areas], counts=counts,
                               last_activity=last)
                for p, areas, counts, last in _summaries(s, projects)]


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
                             experiments=experiments, runs=runs)
