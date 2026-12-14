"""Network Planning and Analysis (Comparison, Scientific Validation): saved site plans, their re-evaluation from the
path-gain cache, automatic planning of a Studio design, comparison of runs and the validation records.

Every value is recorded by a run or computed by a `bns` function (services/planning.py, services/analysis.py); nothing
is traced. Site plans are the SINR greedy over physical sites (scripts/plan_sites.py): a greedy selection, never a
claimed minimum site count. Threshold, load and target overrides are labelled sensitivity cases. Validation categories
stay separate: model-to-model (TR 38.901, executed), engine experiments, MATLAB (case packages prepared; compared
only where a comparison file exists; an import marks nothing validated by itself), field measurements (none).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field

from bns import i18n
from bns.analysis import readiness
from bns.app import evidence, results
from bns_studio.api import runs as runs_api
from bns_studio.api.common import (
    AREA_ID,
    CARRIER_ID,
    LAYER_ID,
    RUN_ID,
    VARIANT_ID,
    ClassificationOut,
    as_text,
    checked,
    classification_out,
    etagged,
    finite,
    read_json,
    read_yaml,
    root,
)
from bns_studio.errors import ApiError
from bns_studio.services import analysis as an
from bns_studio.services import objective_planning as op
from bns_studio.services import plan_comparison as pc
from bns_studio.services import planning as pl

# recorded English status texts are translated by the core's catalogue, never re-translated in the browser
_AR = i18n.translator("ar")

router = APIRouter(prefix="/api/v1", tags=["analysis"])


# ---------------------------------------------------------------- planning models
class SitePlanRow(BaseModel):
    """bns.app.evidence.site_plans: one row per saved plan and scenario."""

    run: str
    scenario_id: str
    scenario: str
    area: str | None = None
    variant: str | None = None
    frequency_ghz: float
    threshold_db: float | None
    load: float | None
    overrides: bool
    candidates: int
    sites: int
    site_density_per_km2: float | None
    coverage: float | None
    target: float | None
    stopped_because: str | None
    profile: str
    backend: str
    label: str


class SelectionStep(BaseModel):
    step: int
    candidate: str
    coverage_before: float
    coverage_after: float = Field(description="coverage_if_added of the selected candidate")
    change: float


class PlanBand(BaseModel):
    scenario_id: str
    label: str | None
    frequency_hz: float
    target: float | None
    target_reached: bool | None
    stopped_because: str | None
    stop_explanation: str | None
    stopped_because_ar: str | None = Field(None, description="bns.i18n.recorded_text in Arabic (unchanged if unknown)")
    stop_explanation_ar: str | None = None
    sites: int | None
    site_density_per_km2: float | None
    selected: list[str]
    coverage_after: list[float]
    steps: list[SelectionStep] = Field(description="selection_history.csv rows with selected = 1, in order")
    evaluations: int | None
    degrading_additions: list[Any]
    all_candidates_reference: dict[str, Any] | None
    uncovered_outdoor_cells: int | None = None
    final: dict[str, Any] | None = Field(None, description="the recorded radio summary of the final selection")


class SitePlan(BaseModel):
    run_id: str
    label: str
    area: str | None
    variant: str | None
    profile: str | None
    backend: str
    candidates: int
    created_utc: str | None
    bands: list[PlanBand]
    candidate_roofs: dict[str, Any] | None = Field(description="candidates.geojson (WGS84 points) when present")
    history_label: str | None = Field(description="the label line selection_history.csv recorded")
    candidate_rule: dict[str, Any] | None = None
    objective: str | None = None
    overrides_for_sensitivity: dict[str, Any] = Field(default_factory=dict)
    threshold_db: float | None = None
    load: float | None = None
    timing: dict[str, Any] | None = None
    classification: ClassificationOut | None = None


class PlanningOut(BaseModel):
    rows: list[SitePlanRow]
    plans: list[SitePlan]
    note: str


class HistoryRow(BaseModel):
    scenario: str
    step: int
    candidate: str
    coverage_if_added: float
    coverage_before: float
    change: float
    selected: bool


class PlanHistory(BaseModel):
    run_id: str
    recorded_label: str | None
    rows: list[HistoryRow] = Field(description="every candidate evaluated at every step (selection_history.csv)")
    file: str | None


class FrequencyPoint(BaseModel):
    scenario_id: str
    frequency_ghz: float
    sites: int
    coverage: float | None
    target: float | None
    stopped_because: str | None
    stopped_because_ar: str | None
    site_density_per_km2: float | None


class FrequencySeries(BaseModel):
    run: str
    area: str | None
    variant: str | None
    threshold_db: float | None
    load: float | None
    sensitivity: bool = Field(description="the plan overrode threshold, target or load (a sensitivity case)")
    candidates: int
    profile: str
    backend: str
    label: str
    method: str
    points: list[FrequencyPoint]


class SitesVsFrequency(BaseModel):
    series: list[FrequencySeries]
    method: str = Field(description="greedy, not a minimum")
    note: str


class Candidate(BaseModel):
    candidate_id: str
    building_id: str | None
    roof_height_m: float | None
    height_category: str | None
    x: float | None
    y: float | None
    z: float | None


class Reproduction(BaseModel):
    exact: bool = Field(description="the recorded selection re-evaluated with the recorded values gives every recorded "
                                    "number of the final network exactly")
    differing: list[str]
    compared: list[str]
    error: str | None


class ReevaluationDefaults(BaseModel):
    run_id: str
    kind: str
    scenario: str
    candidates: list[Candidate]
    selected: list[str] = Field(description="the recorded selection (a network run: every site)")
    target: float
    interference_activity: float
    coverage_threshold: float
    coverage_after: list[float]
    stopped_because: str | None
    stopped_because_ar: str | None
    recorded_overrides: dict[str, Any]
    parameter_changes: dict[str, list[str]] = Field(description="values: changed since the run; states: approval "
                                                                "state only")
    ranges: dict[str, list[float]] = Field(description="the core's technical range of each value")
    reproduction: Reproduction
    todays_values: dict[str, Any] = Field(description="radio values that differ today (configs/) from the run's "
                                                      "record: a re-evaluation computes with today's values")
    classification: ClassificationOut
    method: str


class ReevaluateIn(BaseModel):
    run_id: str
    scenario: str
    sites: list[str] = Field(description="candidate ids that transmit")
    interference_activity: float
    coverage_threshold: float
    target: float


class GreedySteps(BaseModel):
    target: float
    selected: list[str]
    coverage_after: list[float]
    target_reached: bool
    stopped_because: str
    stopped_because_ar: str | None
    steps: list[dict[str, Any]]
    degrading_additions: list[dict[str, Any]]
    added: list[str] = Field(default_factory=list, description="every addition of the greedy path (before pruning)")
    pruned: list[dict[str, Any]] = Field(default_factory=list, description="sites removed after the target was met")
    method: str


class Reevaluation(BaseModel):
    evaluation_id: str = Field(description="grids: /planning/reevaluations/{id}/grids/{layer}")
    run_id: str
    scenario: str
    label: str
    todays_values: dict[str, Any] = Field(description="radio values used today that differ from the run's record "
                                                      "(named in the classification's deviations)")
    sites: list[str]
    overrides: dict[str, float] = Field(description="values other than the recorded ones (a sensitivity case)")
    sensitivity: bool
    classification: ClassificationOut
    network: dict[str, Any]
    layers: list[str]
    greedy: GreedySteps
    config_changed: list[str]
    method: str


class DesignCarrierIn(BaseModel):
    config: dict[str, Any] = Field(description="a Studio design (bns.app.experiments fields), saved or not")
    carrier: str


class AutoPlanIn(DesignCarrierIn):
    target: float = Field(description="coverage target (share of outdoor cells)")
    max_sites: int | None = Field(None, ge=1)


class AutoPlanStatus(BaseModel):
    carrier: str
    available: bool = Field(description="more than one station transmits on the carrier (all switched on)")
    candidates: list[str]
    jobs: int
    cached: int
    missing: int
    complete: bool
    baseline_target: float | None = Field(description="the research-baseline coverage target")
    ranges: dict[str, list[float]]
    method: str


class AutoPlan(BaseModel):
    carrier_id: str
    candidates: list[str]
    selected: list[str] = Field(description="station ids in selection order")
    coverage_after: list[float]
    target: float
    target_reached: bool
    stopped_because: str
    stopped_because_ar: str | None
    steps: list[dict[str, Any]]
    degrading_additions: list[dict[str, Any]]
    added: list[str] = Field(default_factory=list, description="every addition of the greedy path, in order (before "
                                                                 "pruning)")
    coverage_added: list[float] = Field(default_factory=list, description="network coverage after each addition")
    stalls: list[dict[str, Any]] = Field(default_factory=list, description="steps where no candidate raised coverage "
                                                                          "and the best one was still added")
    pruned: list[dict[str, Any]] = Field(default_factory=list, description="sites removed after the target was met "
                                                                          "(backward elimination)")
    traces: int
    method: str
    label: str
    radio: dict[str, Any]
    patch: dict[str, dict[str, bool]] = Field(
        description="what keeping the plan changes (bns.app.planning.plan_patch): {station id: {carrier id: on}} for "
                    "the planned carrier only; apply it to the current design with POST /planning/auto/apply")
    kept_stations: list[dict[str, Any]] = Field(description="the patch applied to the configuration this plan was made "
                                                            "for (bns.app.planning.apply_plan)")
    note: str


class AutoPlanApplyIn(BaseModel):
    config: dict[str, Any] = Field(description="the design as it is now (edits since the plan are kept)")
    patch: dict[str, dict[str, bool]]


class AutoPlanApplied(BaseModel):
    stations: list[dict[str, Any]] = Field(description="the design's stations with the patch applied")
    changed: list[str] = Field(description="station ids whose record changed")


# ---------------------------------------------------------------- comparison models
class BandRow(BaseModel):
    scenario_id: str
    scenario: str
    frequency_ghz: float
    bandwidth_mhz: float
    status: str
    coverage: float | None
    rx_power_median_dbm: float | None
    sinr_median_db: float | None
    sinr_p5_db: float | None
    rate_p5_mbps: float | None
    rate_median_mbps: float | None
    rate_3gpp_p5_mbps: float | None
    rate_3gpp_median_mbps: float | None
    stations: int | None = Field(None, description="stations transmitting on the carrier (recorded)")
    interference_limited_share: float | None = Field(None, description="outdoor cells where interference exceeds "
                                                                       "noise (recorded)")
    interference_over_noise_db_median: float | None = None
    coverage_definition: str | None = Field(None, description="the run's coverage criterion (snr_db, rx_power_dbm, "
                                                              "combined)")
    sinr_threshold_db: float | None = None
    rx_power_threshold_dbm: float | None = None
    coverage_sinr: float | None = Field(None, description="coverage by SINR; null when not recorded or not set")
    coverage_rx_power: float | None = Field(None, description="coverage by received power; null when not recorded "
                                                              "or not set")
    coverage_combined: float | None = Field(None, description="coverage by both criteria; null when not recorded "
                                                              "or not set")
    sinr_threshold_below_interference_floor: bool | None = None
    sites_per_km2: float | None = Field(None, description="bns.app.results.Run.site_density")
    sites_per_km2_definition: str | None = None
    sites_per_km2_recorded: bool | None = Field(None, description="false: derived from the recorded station count "
                                                                  "and receiver box of an older run")
    run: str
    label: str
    generation: str | None
    candidate_6g: bool
    custom: bool
    preset: str


class RunBands(BaseModel):
    run_id: str
    kind: str
    rows: list[BandRow]
    candidate_6g: bool
    classification: ClassificationOut
    note: str


class ComparisonCdf(BaseModel):
    run_id: str
    carrier: str
    metric: str
    unit: str
    x: list[float]
    f: list[float]
    outdoor_cells: int
    points: int
    floored: int = Field(description="cells without a value put at the SINR floor")
    dropped: int = Field(description="cells left out (rates of zero, for a logarithmic axis)")
    non_finite: int
    subsampled: bool
    rule: str
    method: str


class NetworkCarrier(BaseModel):
    carrier: str
    label: str | None
    frequency_hz: float
    network_coverage: float | None
    sites_alone: list[dict[str, Any]]
    additions_that_lowered_coverage: list[Any]
    growth: list[dict[str, Any]]


class RunNetwork(BaseModel):
    run_id: str
    kind: str
    available: bool = Field(description="a multi-site run with more than one site")
    sites: list[str]
    carriers: list[NetworkCarrier]
    note: str | None = None


class ComparePair(BaseModel):
    reference: str
    other: str
    differences: list[str] = Field(description="bns.app.results.differences (COMPARABLE fields)")
    comparable: bool
    same_sites: bool
    same_grid: bool


class CompareRun(BaseModel):
    run_id: str
    kind: str
    created_utc: str | None
    classification: ClassificationOut
    invalid: str | None
    bands: list[BandRow]


class Comparison(BaseModel):
    reference: str
    fields: list[str]
    pairs: list[ComparePair]
    comparable: bool
    runs: list[CompareRun]
    note: str


class DifferenceInfo(BaseModel):
    a: str
    b: str
    carrier_a: str
    carrier_b: str
    layer: str
    limit: float = Field(description="symmetric colour limit: the 99th percentile of |B - A|, at least 0.1")
    finite: int
    no_path: int
    only_one: int
    differences: list[str]
    same_sites: bool
    percentile: int
    min_limit: float
    method: str


class DifferenceMeta(BaseModel):
    meta: runs_api.GridMeta
    info: DifferenceInfo


class SensitivityAnalyses(BaseModel):
    analyses: list[dict[str, Any]]
    method: str


class HeightSensitivity(BaseModel):
    analyses: list[dict[str, Any]]


class Limitations(BaseModel):
    items: list[dict[str, str]]


# ---------------------------------------------------------------- validation models
class ErrorStats(BaseModel):
    n: int | None = None
    mean_db: float | None = None
    std_db: float | None = None
    rmse_db: float | None = None
    median_db: float | None = None
    sigma_sf_db: float | None = None
    pathloss_exponent: float | None = None


class ModelBand(BaseModel):
    model: str
    band: str
    cells: int | None
    unreached_cells: int | None
    los: ErrorStats
    nlos: ErrorStats
    all: ErrorStats


class Tr38901Folder(BaseModel):
    folder: str
    created_utc: str | None
    category: str | None
    area: dict[str, Any] | None
    profile: dict[str, Any] | None
    recorded_label: str | None
    bands: list[ModelBand]
    applicability_reasons: dict[str, list[str]]
    los_share: dict[str, float | None]
    bs_position_m: dict[str, list[float] | None]
    cells_available: bool = Field(False, description="its cells.csv is on this computer (git-ignored, so absent from "
                                                     "a clean checkout): GET .../cells answers only then")


class MatlabCase(BaseModel):
    case: str
    folder: str
    status: Literal["prepared, not executed", "compared"]
    bands: list[str]
    frequencies_hz: list[float]
    source_run: str | None
    receivers: dict[str, Any] | None
    comparison: dict[str, Any] | None = Field(description="comparison.json rows when the case was compared")
    meets_b1: bool | None = Field(description="bns.analysis.readiness.matlab_evidence; null when not compared")
    failing: list[str]


class B1Criterion(BaseModel):
    decision: str
    los_median_abs_tolerance_db: float | None
    status: str | None
    approved_on: list[str]
    source: str = "configs/approvals.yaml decisions.B1_validation"


class ValidationOut(BaseModel):
    latest_tr38901: str | None = Field(description="folder of bns.app.evidence.validation_summary")
    rows: list[dict[str, Any]] = Field(description="bns.app.evidence.validation_summary rows "
                                                   "(LOS/NLOS per model and band)")
    tr38901: list[Tr38901Folder]
    matlab: list[MatlabCase]
    b1: B1Criterion
    field_measurements: str = "none"


class EngineExperiment(BaseModel):
    id: str
    experiment: str
    recorded: bool
    passed: bool | None
    note: str
    path: str


class EngineExperiments(BaseModel):
    experiments: list[EngineExperiment]
    note: str


class RecordedNote(BaseModel):
    path: str
    folder: str
    file: str
    blocks: list[dict[str, Any]] = Field(description="the recorded Markdown as blocks (heading, paragraph, list, "
                                                     "table)")


class ValidationRecords(BaseModel):
    near_site: list[RecordedNote]
    antenna_placement: list[RecordedNote]
    backend_agreement: list[RecordedNote]
    convergence: list[RecordedNote]


class Tr38901Cells(BaseModel):
    folder: str
    groups: list[dict[str, Any]]
    note: str


class ScopeRow(BaseModel):
    run_id: str
    kind: str
    created_utc: str | None
    key: str = Field(description="bns.analysis.validation_scope.key of the run's propagation scope ('' when none)")
    has_scope: bool
    validation: str = Field(description="what the evidence gives now (classification.validation_class)")
    recorded_validation: str
    validated: bool = Field(description="the run's recorded result is Validated Research Results")
    result: str
    missing: list[str]
    matlab_same_scope: list[str]
    convergence_same_scope: bool
    profile: str | None


class Scopes(BaseModel):
    runs: list[ScopeRow]
    note: str


class RunScope(BaseModel):
    run_id: str
    scope: dict[str, Any] | None
    key: str
    matlab: list[dict[str, Any]]
    convergence: dict[str, Any]
    validation: str
    recorded_validation: str
    validated: bool
    missing: list[str]
    result: str
    classification: ClassificationOut


class MatlabExportIn(BaseModel):
    folder: str = Field(description="a TR 38.901 comparison folder (outputs/validation/tr38901-*)")
    scenario: Literal["UMa", "UMi"] = "UMa"
    per_class: int = Field(100, ge=1, le=1000)


class MatlabComparison(BaseModel):
    case: str
    rows: int
    comparison: dict[str, Any]
    markdown: list[dict[str, Any]]
    b1: dict[str, Any]
    source_run: str | None
    scope_key: str
    has_scope: bool
    package_verified: bool = Field(description="the results name this case's package (package_sha256 = SHA-256 of its "
                                               "receivers.csv and case.json); only verified results can be recorded")
    recorded: bool
    statement: str


# ---------------------------------------------------------------- planning: saved plans
def _steps(rows: list[dict]) -> dict[str, list[SelectionStep]]:
    out: dict[str, list[SelectionStep]] = {}
    for r in rows:
        if r["selected"]:
            out.setdefault(r["scenario"], []).append(SelectionStep(
                step=r["step"], candidate=r["candidate"], coverage_before=r["coverage_before"],
                coverage_after=r["coverage_if_added"], change=r["change"]))
    for steps in out.values():
        steps.sort(key=lambda s: s.step)
    return out


@router.get("/planning/plans", response_model=PlanningOut)
def list_site_plans(request: Request) -> PlanningOut:
    base = root(request)
    rows = evidence.site_plans(base)
    plans = []
    for run in evidence.valid_runs(base):
        if run.kind != "site_plan":
            continue
        history, label = pl.history_rows(run.path / "selection_history.csv")
        steps = _steps(history)
        bands = []
        for sc in run.scenarios:
            r = (run.summary.get("results") or {}).get(sc["id"]) or {}
            bands.append(PlanBand(
                scenario_id=sc["id"], label=sc.get("label"), frequency_hz=float(sc["frequency_hz"]),
                target=r.get("target"), target_reached=r.get("target_reached"),
                stopped_because=r.get("stopped_because"),
                stop_explanation=r.get("stop_explanation"),
                stopped_because_ar=i18n.recorded_text(_AR, r.get("stopped_because")),
                stop_explanation_ar=i18n.recorded_text(_AR, r.get("stop_explanation")), sites=r.get("sites"),
                site_density_per_km2=r.get("site_density_per_km2"), selected=list(r.get("selected") or []),
                coverage_after=[float(v) for v in r.get("coverage_after") or []], steps=steps.get(sc["id"], []),
                evaluations=r.get("evaluations"), degrading_additions=list(r.get("degrading_additions") or []),
                all_candidates_reference=r.get("all_candidates_reference"),
                uncovered_outdoor_cells=r.get("uncovered_outdoor_cells"),
                final=finite(r.get("final"))[0] if r.get("final") else None))
        geo = run.path / "candidates.geojson"
        m = run.manifest
        area = m.get("area") or {}
        own = next((x for x in rows if x["run"] == run.run_id), None)
        plans.append(SitePlan(run_id=run.path.name, label=run.label, area=area.get("name"), variant=area.get("variant"),
                              profile=(m.get("profile") or {}).get("name"), backend=run.backend,
                              candidates=len(run.sites), created_utc=m.get("created_utc"), bands=bands,
                              candidate_roofs=finite(read_json(geo))[0] if geo.is_file() else None,
                              history_label=label, candidate_rule=m.get("candidate_rule"), objective=m.get("objective"),
                              overrides_for_sensitivity=m.get("overrides_for_sensitivity") or {},
                              threshold_db=own["threshold_db"] if own else None, load=own["load"] if own else None,
                              timing=m.get("timing"),
                              classification=classification_out(run.classification)))
    return PlanningOut(rows=[SitePlanRow(**r) for r in rows], plans=plans,
                       note="greedy SINR selection over the candidate roofs: a sufficient set, never a minimum")


@router.get("/planning/plans/{run_id}/history", response_model=PlanHistory)
def get_plan_history(run_id: str, request: Request) -> PlanHistory:
    """Every candidate the greedy evaluated at every step (selection_history.csv), as recorded."""
    return PlanHistory(**pl.history(root(request), run_id))


@router.get("/planning/plans/{run_id}/history.csv", response_class=Response,
            responses={200: {"content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}},
                             "description": "selection_history.csv exactly as recorded"}})
def get_plan_history_file(run_id: str, request: Request) -> Response:
    body = pl.history_file(root(request), run_id)
    return Response(content=body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="selection_history.csv"'})


@router.get("/planning/sites-vs-frequency", response_model=SitesVsFrequency)
def get_sites_vs_frequency(request: Request) -> SitesVsFrequency:
    """Sites the SINR greedy selected against frequency, one series per saved plan (threshold, load, variant)."""
    return SitesVsFrequency(**pl.sites_vs_frequency(root(request)))


def _grid_response(request: Request, g: dict) -> Response:
    meta: runs_api.GridMeta = g["meta"]
    return etagged(request, g["payload"], media_type="application/octet-stream", cache_control="private, max-age=3600",
                   headers={"X-Grid-Shape": f"{meta.shape[0]},{meta.shape[1]}", "X-Grid-Sha256": meta.sha256,
                            "X-Grid-Dtype": "float32", "X-Grid-Row-Order": "south_to_north"})


_BINARY = runs_api._binary("raw float32 little-endian, [ny, nx], rows south to north", "X-Grid-Dtype",
                           "X-Grid-Row-Order")


def _final(request: Request, run_id: str, carrier: str, layer: str, masked: bool) -> dict:
    checked(run_id, RUN_ID, "run")
    checked(carrier, CARRIER_ID, "carrier")
    checked(layer, LAYER_ID, "layer")
    return pl.final_grid(root(request), run_id, carrier, layer, masked)


@router.get("/planning/plans/{run_id}/final/{carrier}/{layer}/meta", response_model=runs_api.GridMeta)
def get_plan_final_grid_meta(run_id: str, carrier: str, layer: str, request: Request,
                             masked: bool = runs_api.MASKED) -> runs_api.GridMeta:
    """A final map of a plan or network run: covered, uncovered (bns.app.planning.final_layer), sinr_db,
    serving_site (index into the selected sites in selection order)."""
    return _final(request, run_id, carrier, layer, masked)["meta"]


@router.get("/planning/plans/{run_id}/final/{carrier}/{layer}", response_class=Response, responses={200: _BINARY})
def get_plan_final_grid(run_id: str, carrier: str, layer: str, request: Request,
                        masked: bool = runs_api.MASKED) -> Response:
    return _grid_response(request, _final(request, run_id, carrier, layer, masked))


# ---------------------------------------------------------------- planning: re-evaluation from the cache
@router.get("/planning/runs/{run_id}/reevaluation/{carrier}", response_model=ReevaluationDefaults)
def get_reevaluation_defaults(run_id: str, carrier: str, request: Request) -> ReevaluationDefaults:
    """Where a re-evaluation starts (bns.app.planning.defaults: the recorded selection, target, load, threshold;
    nothing assumed), the candidates, parameter changes since the run, and whether the recorded selection reproduces
    the recorded final network exactly from the cache. 409 not_reevaluable when a trace is missing."""
    checked(carrier, CARRIER_ID, "carrier")
    return ReevaluationDefaults(**pl.reevaluation_defaults(root(request), run_id, carrier))


@router.post("/planning/reevaluate", response_model=Reevaluation)
def reevaluate_plan(body: ReevaluateIn, request: Request) -> Reevaluation:
    """The network of the chosen sites and the SINR greedy with these values (bns.app.planning.evaluate, greedy),
    from the cached path gain only. Values other than the recorded ones are a labelled sensitivity case."""
    checked(body.scenario, CARRIER_ID, "carrier")
    return Reevaluation(**pl.reevaluate(root(request), body.run_id, body.scenario, body.sites,
                                        interference_activity=body.interference_activity,
                                        coverage_threshold=body.coverage_threshold, target=body.target))


def _reevaluation(request: Request, evaluation_id: str, layer: str, masked: bool) -> dict:
    if not evaluation_id.isalnum() or len(evaluation_id) != 64:
        raise ApiError(404, "not_found", f"No re-evaluation {evaluation_id!r}")
    checked(layer, LAYER_ID, "layer")
    return pl.reevaluation_grid(root(request), evaluation_id, layer, masked)


@router.get("/planning/reevaluations/{evaluation_id}/grids/{layer}/meta", response_model=runs_api.GridMeta)
def get_reevaluation_grid_meta(evaluation_id: str, layer: str, request: Request,
                               masked: bool = runs_api.MASKED) -> runs_api.GridMeta:
    return _reevaluation(request, evaluation_id, layer, masked)["meta"]


@router.get("/planning/reevaluations/{evaluation_id}/grids/{layer}", response_class=Response,
            responses={200: _BINARY})
def get_reevaluation_grid(evaluation_id: str, layer: str, request: Request,
                          masked: bool = runs_api.MASKED) -> Response:
    return _grid_response(request, _reevaluation(request, evaluation_id, layer, masked))


# ---------------------------------------------------------------- planning: automatic planning of a design
class ObjectiveCandidatesIn(BaseModel):
    project_id: str
    config: dict[str, Any]
    carrier_ids: list[str] = Field(min_length=1, max_length=12)
    limit: int = Field(24, ge=1, le=128)
    seed: int = Field(42, ge=0, le=4294967295)


class ObjectiveSearchIn(BaseModel):
    project_id: str
    token: str = Field(min_length=8, max_length=100)
    config: dict[str, Any]
    objective: Literal["coverage", "sinr", "rate", "min_sites", "balanced"]
    locked_ids: list[str] = Field(default_factory=list, max_length=128)
    min_sites: int = Field(1, ge=1, le=128)
    max_sites: int = Field(12, ge=1, le=128)
    spacing: float = Field(ge=0, le=2000)
    target: float = Field(gt=0, le=1)
    suitable_roofs: bool = True
    max_power_dbm: float | None = Field(None, allow_inf_nan=False)
    budget: int = Field(150, ge=1, le=2000)
    finalists: int = Field(5, ge=1, le=20)
    stride: int = Field(4, ge=1, le=64)
    seed: int = Field(42, ge=0, le=4294967295)
    weights: list[float] = Field(default_factory=lambda: [1, 1, 1], min_length=3, max_length=3)


class PlanComparisonConstraints(BaseModel):
    min_sites: int = Field(ge=1, le=128)
    max_sites: int = Field(ge=1, le=128)
    spacing: float = Field(ge=0, le=2000)
    suitable_roofs: bool
    max_power_dbm: float | None = Field(None, allow_inf_nan=False)
    target: float | None = Field(None, gt=0, le=1)


class PlanComparisonIn(BaseModel):
    project_id: str
    experiment_ids: list[str] = Field(min_length=2, max_length=5)
    constraints: PlanComparisonConstraints | None = None


@router.post("/planning/compare-alternatives")
def compare_alternatives(body: PlanComparisonIn, request: Request) -> dict:
    settings = body.constraints.model_dump() if body.constraints else None
    if settings and settings["min_sites"] > settings["max_sites"]:
        raise ApiError(422, "invalid_constraints", "Minimum sites exceeds maximum sites")
    return pc.compare(root(request), request.app.state.db, body.project_id, body.experiment_ids, settings)


@router.post("/planning/objectives/candidates")
def objective_candidates(body: ObjectiveCandidatesIn, request: Request) -> dict:
    return op.prepare(root(request), request.app.state.db, body.project_id, body.config,
                      body.carrier_ids, body.limit, body.seed)


@router.post("/planning/objectives/search")
def objective_search(body: ObjectiveSearchIn, request: Request) -> dict:
    return op.run(root(request), request.app.state.db, body.project_id, body.token, body.config,
                  body.model_dump(exclude={"project_id", "token", "config"}))


@router.post("/planning/objectives/cancel")
def cancel_objective_search(project_id: str, token: str) -> dict:
    return op.cancel(project_id, token)


@router.post("/planning/auto/status", response_model=AutoPlanStatus)
def get_auto_plan_status(body: DesignCarrierIn, request: Request) -> AutoPlanStatus:
    """Whether the design can be planned on the carrier from the cache (more than one transmitter; every trace of
    every station, overlapping carriers included, cached) and the research-baseline coverage target."""
    checked(body.carrier, CARRIER_ID, "carrier")
    return AutoPlanStatus(**pl.auto_status(root(request), body.config, body.carrier))


@router.post("/planning/auto/apply", response_model=AutoPlanApplied)
def apply_auto_plan(body: AutoPlanApplyIn, request: Request) -> AutoPlanApplied:
    """A kept plan's patch applied to the design as it is now (bns.app.planning.apply_plan): only the planned carrier's
    on/off changes on the patched stations; 409 plan_not_applicable when a patched station no longer exists."""
    return AutoPlanApplied(**pl.auto_apply(root(request), body.config, body.patch))


@router.post("/planning/auto", response_model=AutoPlan)
def auto_plan_design(body: AutoPlanIn, request: Request) -> AutoPlan:
    """The workspace's automatic planning: the interference-aware SINR greedy over every station of the design
    (bns.app.planning.plan_design), from the path-gain cache only; 409 traces_missing with the counts otherwise (no
    tracing). patch is what keeping it changes (the planned carrier only); kept_stations is that patch applied to
    this configuration. Nothing is saved."""
    checked(body.carrier, CARRIER_ID, "carrier")
    return AutoPlan(**pl.auto_plan(root(request), body.config, body.carrier, body.target, body.max_sites))


# ---------------------------------------------------------------- comparison
@router.get("/analysis/runs/{run_id}/bands", response_model=RunBands)
def get_run_bands(run_id: str, request: Request) -> RunBands:
    """The band table of a run (bns.app.evidence.band_table: recorded summaries, never recomputed)."""
    return RunBands(**an.bands(root(request), run_id))


@router.get("/analysis/runs/{run_id}/cdf/{carrier}/{metric}", response_model=ComparisonCdf)
def get_comparison_cdf(run_id: str, carrier: str, metric: str, request: Request) -> ComparisonCdf:
    """The comparison CDF over the outdoor cells (bns.app.results.comparison_cdf): SINR with unreached cells at the
    floor, rates positive only for a logarithmic axis; at most 512 points at evenly spaced ranks."""
    return ComparisonCdf(**an.cdf(root(request), run_id, carrier, metric))


@router.get("/analysis/runs/{run_id}/network", response_model=RunNetwork)
def get_run_network(run_id: str, request: Request) -> RunNetwork:
    """The network against each site alone, the additions that lowered coverage and the coverage growth in the
    given order, as the multi-site run recorded them."""
    return RunNetwork(**an.network(root(request), run_id))


@router.get("/analysis/compare", response_model=Comparison)
def compare_runs(request: Request, runs: str = Query(..., description="comma-separated run ids; the first is the "
                                                                       "reference")) -> Comparison:
    """Whether runs are the same experiment (bns.app.results.differences over COMPARABLE), same sites and grid, and
    each run's band table for metric vs frequency."""
    ids = [r.strip() for r in runs.split(",") if r.strip()]
    for r in ids:
        checked(r, RUN_ID, "run")
    return Comparison(**an.compare(root(request), ids))


def _diff(request: Request, a: str, b: str, carrier_a: str, carrier_b: str, layer: str) -> dict:
    for c in (carrier_a, carrier_b):
        checked(c, CARRIER_ID, "carrier")
    checked(layer, LAYER_ID, "layer")
    return an.difference(root(request), a, carrier_a, b, carrier_b, layer)


@router.get("/analysis/difference/meta", response_model=DifferenceMeta)
def get_difference_meta(request: Request, a: str, b: str, carrier_a: str, carrier_b: str,
                        layer: str = "sinr_db") -> DifferenceMeta:
    """How to read the A/B difference grid B - A (bns.app.results.difference_map) and its symmetric colour limit;
    409 areas_differ for different study areas, grids_differ when the receiver grids are not recorded identically,
    422 for a layer that is not in dB."""
    g = _diff(request, a, b, carrier_a, carrier_b, layer)
    return DifferenceMeta(meta=g["meta"], info=DifferenceInfo(**g["info"]))


@router.get("/analysis/difference", response_class=Response, responses={200: _BINARY})
def get_difference_grid(request: Request, a: str, b: str, carrier_a: str, carrier_b: str,
                        layer: str = "sinr_db") -> Response:
    return _grid_response(request, _diff(request, a, b, carrier_a, carrier_b, layer))


@router.get("/analysis/sensitivity", response_model=SensitivityAnalyses)
def get_sensitivity(request: Request) -> SensitivityAnalyses:
    """Recorded threshold x load sweeps (scripts/run_sensitivity.py): coverage vs threshold per load, all sites and
    site 1 alone, the reference threshold from the record."""
    return SensitivityAnalyses(**finite(an.sensitivity(root(request)))[0])


@router.get("/analysis/height-sensitivity", response_model=HeightSensitivity)
def get_height_sensitivity(request: Request) -> HeightSensitivity:
    """Recorded height-model comparisons (scripts/run_height_sensitivity.py), with their own (path-loss) criterion."""
    return HeightSensitivity(**an.height_sensitivity(root(request)))


@router.get("/analysis/limitations", response_model=Limitations)
def get_limitations() -> Limitations:
    """The general limitations every comparison is read with (bns.i18n limitations.general, Arabic and English)."""
    return Limitations(**an.limitations())


# ---------------------------------------------------------------- validation
def _stats(d: dict | None) -> ErrorStats:
    return ErrorStats(**{k: v for k, v in (d or {}).items() if k in ErrorStats.model_fields})


def _tr38901(folder: Path) -> Tr38901Folder:
    summary = read_json(folder / "summary.json")
    manifest = read_json(folder / "manifest.json") if (folder / "manifest.json").is_file() else {}
    bands, reasons, share, position = [], {}, {}, {}
    for model, s in summary.items():
        reasons[model] = [str(x) for x in s.get("applicability_reasons") or []]
        share[model] = s.get("los_share")
        position[model] = s.get("bs_position_m")
        for band, b in (s.get("bands") or {}).items():
            bands.append(ModelBand(model=model, band=band, cells=b.get("cells"),
                                   unreached_cells=b.get("unreached_cells"),
                                   los=_stats(b.get("LOS")), nlos=_stats(b.get("NLOS")), all=_stats(b.get("all"))))
    return Tr38901Folder(folder=folder.name, created_utc=manifest.get("created_utc"), category=manifest.get("category"),
                         area=manifest.get("area"), profile=manifest.get("profile"),
                         recorded_label=manifest.get("label"), bands=bands, applicability_reasons=reasons,
                         los_share=share, bs_position_m=position, cells_available=(folder / "cells.csv").is_file())


@router.get("/validation", response_model=ValidationOut)
def get_validation(request: Request) -> ValidationOut:
    base = root(request)
    latest = evidence.validation_summary(base)
    evidence_by_case = {e["case"]: e for e in readiness.matlab_evidence(base)}
    cases = []
    for case in sorted((base / "validation" / "matlab").glob("*/case.json")):
        spec = read_json(case)
        folder = case.parent
        compared = (folder / "comparison.json").is_file()
        ev = evidence_by_case.get(folder.name) if compared else None
        cases.append(MatlabCase(
            case=spec.get("case", folder.name), folder=folder.relative_to(base).as_posix(),
            status="compared" if compared else "prepared, not executed", bands=list(spec.get("bands") or []),
            frequencies_hz=[float(f) for f in spec.get("frequencies_hz") or []],
            source_run=str(spec["source_run"]).replace("\\", "/") if spec.get("source_run") else None,
            receivers=spec.get("receivers"), comparison=finite(read_json(folder / "comparison.json"))[0] if compared
            else None, meets_b1=ev["passes"] if ev else None, failing=list(ev["failing"]) if ev else []))
    b1 = (((read_yaml(base / "configs" / "approvals.yaml") or {}).get("decisions") or {}).get("B1_validation") or {})
    approved = b1.get("approved_on")
    approved = approved if isinstance(approved, list) else [approved] if approved else []
    tol = b1.get("los_median_abs_tolerance_db")
    return ValidationOut(
        latest_tr38901=latest["folder"].name if latest else None,
        rows=[finite(r)[0] for r in (latest or {}).get("rows", [])],
        tr38901=[_tr38901(f) for f in results.list_validations(base)], matlab=cases,
        b1=B1Criterion(decision=" ".join(str(b1.get("decision", "")).split()),
                       los_median_abs_tolerance_db=float(tol) if tol is not None else None, status=b1.get("status"),
                       approved_on=[as_text(d) for d in approved]))


@router.get("/validation/engine", response_model=EngineExperiments)
def get_engine_experiments(request: Request) -> EngineExperiments:
    """The Phase 0 engine experiments E1-E5 as recorded (a missing record says so)."""
    return EngineExperiments(**an.engine(root(request)))


@router.get("/validation/records", response_model=ValidationRecords)
def get_validation_records(request: Request) -> ValidationRecords:
    """Recorded notes: near-site diagnosis, antenna placement, CPU/GPU agreement and ray-count convergence."""
    return ValidationRecords(**an.records(root(request)))


@router.get("/validation/tr38901/{folder}/cells", response_model=Tr38901Cells)
def get_tr38901_cells(folder: str, request: Request) -> Tr38901Cells:
    """Traced and TR 38.901 path loss against distance (cells.csv of a saved comparison): its figures' data."""
    checked(folder, RUN_ID, "comparison")
    return Tr38901Cells(**finite(an.tr38901_cells(root(request), folder))[0])


@router.get("/validation/scopes", response_model=Scopes)
def list_validation_scopes(request: Request) -> Scopes:
    """The propagation scope and validation evidence of every saved run (bns.analysis.validation_scope)."""
    return Scopes(**an.scopes(root(request)))


@router.get("/validation/scopes/{run_id}", response_model=RunScope)
def get_validation_scope(run_id: str, request: Request) -> RunScope:
    return RunScope(**an.scope(root(request), run_id))


@router.post("/validation/matlab/export", response_class=Response,
             responses={200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
                              "description": "the case package (scene.stl, case.json, receivers.csv, run_case.m, "
                                             "README.md), built in a temporary folder"}})
def export_matlab_case(body: MatlabExportIn, request: Request) -> Response:
    """The MATLAB cross-check package of a TR 38.901 comparison (bns.validation.matlab_case.export_case), as a ZIP
    download built in a temporary folder: nothing is written into the repository, MATLAB is not run here."""
    checked(body.folder, RUN_ID, "comparison")
    name, data = an.matlab_export(root(request), body.folder, body.scenario, body.per_class)
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})


@router.post("/validation/matlab/{case}/compare", response_model=MatlabComparison)
async def compare_matlab_results(case: str, request: Request, file: Annotated[UploadFile, File()],
                                 record: Annotated[bool, Form()] = False) -> MatlabComparison:
    """MATLAB results (matlab_results.csv from run_case.m) compared with the case's Sionna values
    (bns.validation.matlab_case.compare), the B1 check and the source run's scope. record=true writes the comparison
    into the case folder as scripts/compare_matlab.py does (409 when one exists). Marks nothing validated by itself."""
    limit = request.app.state.settings.max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise ApiError(413, "too_large", "The results file is too large.", {"limit_bytes": limit})
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ApiError(422, "results_invalid", "The results file is not UTF-8 text.") from exc
    return MatlabComparison(**an.matlab_compare(root(request), case, text, record))


# ---------------------------------------------------------------- Phase 5: genetic algorithm, distribution, profile
class GaSettings(BaseModel):
    seed: int | None = Field(None, description="fixed random seed (recorded in the result); default 42")
    population: int | None = None
    generations: int | None = None
    patience: int | None = Field(None, description="generations without improvement before stopping")
    penalty_per_point: float | None = Field(None, description="fitness penalty in sites per percentage point of "
                                                              "coverage shortfall")


class GeneticIn(GaSettings):
    run_id: str
    scenario: str
    target: float | None = Field(None, description="default: the plan's recorded target")
    interference_activity: float | None = None
    coverage_threshold: float | None = None


class AutoGeneticIn(GaSettings):
    config: dict[str, Any]
    carrier: str
    target: float


class GaArm(BaseModel):
    selected: list[str]
    sites: int
    coverage: float
    fitness: float
    method: str
    seconds: float | None
    target_reached: bool | None = None
    generations: int | None = None
    evaluations: int | None = None
    history: list[float] | None = None
    stopped_because: str | None = None
    params: dict[str, Any] | None = None
    lowest_fitness: float | None = Field(None, description="the lowest fitness of any evaluated selection (the "
                                                          "evolution's best); the returned selection is lexicographic")
    selection_rule: str | None = None


class GeneticComparison(BaseModel):
    run_id: str
    scenario: str
    target: float
    interference_activity: float
    coverage_threshold: float
    overrides: dict[str, float]
    todays_values: dict[str, Any]
    candidates: int
    label: str
    classification: ClassificationOut
    greedy: GaArm
    genetic: GaArm
    better: bool = Field(description="the genetic selection ranks before its greedy seed: target met, then fewer "
                                     "sites, then higher coverage (bns.optimization.genetic.better)")
    note: str
    fitness_rule: str


class AutoGenetic(BaseModel):
    carrier: str
    target: float
    candidates: int
    label: str
    patch: dict[str, dict[str, bool]] = Field(description="keeps the genetic selection (planned carrier only); "
                                                          "apply with POST /planning/auto/apply")
    classification: ClassificationOut
    greedy: GaArm
    genetic: GaArm
    better: bool
    note: str
    fitness_rule: str


class DistributeIn(BaseModel):
    config: dict[str, Any]
    carrier: str
    model: Literal["UMa", "UMi"] = Field(description="TR 38.901 scenario of the path loss")
    los: bool = Field(description="LOS or NLOS path loss (NLOS: the conservative urban choice)")


class DistributionOut(BaseModel):
    carrier: str
    radius: dict[str, Any] = Field(description="bns.app.distribution.CellRadius: R, model, LOS, link budget")
    radius_m: float
    spacing_m: float = Field(description="sqrt(3) R")
    max_snap_m: float
    points: list[dict[str, Any]]
    stations: list[dict[str, Any]] = Field(description="new stations (bns.app.workspace.Station records) for the "
                                                       "Studio to add as one edit")
    positions: list[dict[str, Any]] = Field(description="station id, lon, lat and roof of each new station")
    added: int
    unplaced: int
    eligible_roofs: int
    note: str
    rule: str


class CandidatesIn(BaseModel):
    config: dict[str, Any]
    min_spacing_m: float | None = Field(None, description="default: the site rule's spacing")


class CandidatePool(BaseModel):
    count: int
    eligible: int
    min_spacing_m: float
    rule_spacing_m: float
    target_range: list[int]
    in_range: bool
    candidates: list[dict[str, Any]]
    method: str


class ProfileStation(BaseModel):
    station_id: str | None = None
    x: float | None = Field(None, description="scene metres; or lon and lat")
    y: float | None = None
    lon: float | None = None
    lat: float | None = None
    antenna_height_m: float = Field(description="antenna height above ground")


class ProfilePoint(BaseModel):
    x: float | None = None
    y: float | None = None
    lon: float | None = None
    lat: float | None = None


class ProfileIn(BaseModel):
    area: str
    variant: str
    station: ProfileStation
    point: ProfilePoint
    frequency_hz: float = Field(gt=0)
    rx_height_m: float | None = Field(None, description="default: the configured receiver height")
    samples: int = Field(200, ge=2, le=2000)


class LosProfileOut(BaseModel):
    station_id: str | None
    area: str
    variant: str
    distance_m: float
    frequency_hz: float
    wavelength_m: float
    tx: list[float]
    rx: list[float]
    point_xy: list[float]
    rx_height_m: float
    los: bool
    fresnel_clear: bool
    min_clearance_m: float
    obstructions: list[dict[str, Any]]
    samples: list[dict[str, Any]]
    worst: dict[str, Any] | None
    point_inside: str | None
    station_inside: str | None
    assumptions: list[str]
    method: str


def _ga(body: GaSettings) -> dict:
    return {k: getattr(body, k) for k in ("seed", "population", "generations", "patience", "penalty_per_point")}


@router.post("/planning/genetic", response_model=GeneticComparison)
def genetic_plan(body: GeneticIn, request: Request) -> GeneticComparison:
    """The SINR greedy and the genetic algorithm seeded with it (bns.optimization.genetic) on a saved plan's cached
    stacks: sites, coverage, fitness and generations of both, the seed recorded; nothing traced (409 not_reevaluable
    when a trace is missing). Heuristics, no optimality guarantee; the genetic selection is a custom experiment."""
    checked(body.scenario, CARRIER_ID, "carrier")
    return GeneticComparison(**pl.genetic_plan(root(request), body.run_id, body.scenario, target=body.target,
                                               interference_activity=body.interference_activity,
                                               coverage_threshold=body.coverage_threshold, params=_ga(body)))


@router.post("/planning/auto/genetic", response_model=AutoGenetic)
def genetic_auto_plan(body: AutoGeneticIn, request: Request) -> AutoGenetic:
    """The greedy and the genetic algorithm over a Studio design's stations from the cache (409 traces_missing with
    the counts), with the patch that keeps the genetic selection."""
    checked(body.carrier, CARRIER_ID, "carrier")
    return AutoGenetic(**pl.genetic_auto(root(request), body.config, body.carrier, body.target, _ga(body)))


@router.post("/planning/distribute", response_model=DistributionOut)
def distribute_stations(body: DistributeIn, request: Request) -> DistributionOut:
    """Distribute stations: the carrier's cell radius from the TR 38.901 path loss and the configured radio values,
    a hexagonal grid at sqrt(3) R and each point snapped to the nearest eligible roof (bns.app.distribution). Nothing
    traced, nothing saved: the new stations are returned for the Studio to add."""
    checked(body.carrier, CARRIER_ID, "carrier")
    return DistributionOut(**pl.distribute(root(request), body.config, body.carrier, model=body.model, los=body.los))


@router.post("/planning/candidates", response_model=CandidatePool)
def candidate_pool(body: CandidatesIn, request: Request) -> CandidatePool:
    """The Poisson-disk candidate pool of the design's dataset (site rule eligibility) and whether it is 20-40."""
    return CandidatePool(**pl.candidates(root(request), body.config, body.min_spacing_m))


@router.post("/planning/profile", response_model=LosProfileOut)
def los_profile(body: ProfileIn, request: Request) -> LosProfileOut:
    """Elevation and line-of-sight profile from a station's antenna to a point (bns.geospatial.profile): buildings
    crossed with their heights and provenance, first Fresnel zone, clearance, knife-edge parameter. Geometry only."""
    checked(body.area, AREA_ID, "study area")
    checked(body.variant, VARIANT_ID, "variant")
    return LosProfileOut(**pl.los_profile(root(request), area=body.area, variant=body.variant,
                                          station=body.station.model_dump(), point=body.point.model_dump(),
                                          rx_height_m=body.rx_height_m, frequency_hz=body.frequency_hz,
                                          samples=body.samples))
