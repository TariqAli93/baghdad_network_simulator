"""Evidence pages: saved site plans and validation records (no new calculation).

Site plans are the SINR greedy over physical sites (scripts/plan_sites.py): a greedy selection, never a
claimed minimum site count. Validation categories stay separate: model-to-model (TR 38.901, executed),
MATLAB (case packages prepared; compared only where a comparison file exists), field measurements (none).
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from bns import i18n
from bns.analysis import readiness
from bns.app import evidence, results
from bns_studio.api.common import as_text, finite, read_json, read_yaml, root

# recorded English status texts are translated by the core's catalogue, never re-translated in the browser
_AR = i18n.translator("ar")

router = APIRouter(prefix="/api/v1", tags=["analysis"])


# ---------------------------------------------------------------- planning models
class SitePlanRow(BaseModel):
    """bns.app.evidence.site_plans: one row per saved plan and scenario."""

    run: str
    scenario_id: str
    scenario: str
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


class PlanningOut(BaseModel):
    rows: list[SitePlanRow]
    plans: list[SitePlan]
    note: str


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


# ---------------------------------------------------------------- planning
def _steps(path: Path) -> tuple[dict[str, list[SelectionStep]], str | None]:
    if not path.is_file():
        return {}, None
    with open(path, newline="", encoding="utf-8") as f:
        lines = f.read().splitlines()
    label = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("#")), None)
    out: dict[str, list[SelectionStep]] = {}
    for row in csv.DictReader(ln for ln in lines if not ln.startswith("#")):
        if str(row.get("selected", "")).strip() != "1":
            continue
        out.setdefault(row["scenario"], []).append(SelectionStep(
            step=int(row["step"]), candidate=row["candidate"], coverage_before=float(row["coverage_before"]),
            coverage_after=float(row["coverage_if_added"]), change=float(row["change"])))
    for steps in out.values():
        steps.sort(key=lambda s: s.step)
    return out, label


@router.get("/planning/plans", response_model=PlanningOut)
def list_site_plans(request: Request) -> PlanningOut:
    base = root(request)
    rows = [SitePlanRow(**r) for r in evidence.site_plans(base)]
    plans = []
    for run in evidence.valid_runs(base):
        if run.kind != "site_plan":
            continue
        steps, label = _steps(run.path / "selection_history.csv")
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
                all_candidates_reference=r.get("all_candidates_reference")))
        geo = run.path / "candidates.geojson"
        area = run.manifest.get("area") or {}
        plans.append(SitePlan(run_id=run.path.name, label=run.label, area=area.get("name"), variant=area.get("variant"),
                              profile=(run.manifest.get("profile") or {}).get("name"), backend=run.backend,
                              candidates=len(run.sites), created_utc=run.manifest.get("created_utc"), bands=bands,
                              candidate_roofs=finite(read_json(geo))[0] if geo.is_file() else None,
                              history_label=label))
    return PlanningOut(rows=rows, plans=plans,
                       note="greedy SINR selection over the candidate roofs: a sufficient set, never a minimum")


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
                         los_share=share, bs_position_m=position)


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
