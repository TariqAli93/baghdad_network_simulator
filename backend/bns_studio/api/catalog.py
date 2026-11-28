"""Display constants, carrier presets, the 6G roadmap and the parameter sources: what every page needs first.

Colours come from bns.reporting.plotstyle (one colour per scenario everywhere). The height-category,
site and layer tables duplicate app/ui.py until the Streamlit application is removed
(docs/web-studio/legacy-parity.md, "Logic in UI to move into bns").

Phase 4: the student's roadmap notes are written through bns.app.roadmap_notes (the legacy page's file), the 5G
site-reuse indicator comes from bns.app.evidence.site_reuse (recorded runs only, docs/assumptions.md section 14,
provisional), and every radio parameter, rate mapping and scenario is served with its sources
(bns.app.sources; P17), with the migrated references / parameter_sources tables compared against the files.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Literal

from fastapi import APIRouter, Request
from matplotlib.colors import to_hex
from pydantic import BaseModel, Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from bns.app import carriers as ca
from bns.app import configuration, evidence, roadmap_notes, sources
from bns.app import workspace as ws
from bns.reporting import plotstyle
from bns_studio.api.common import read_yaml, root
from bns_studio.errors import ApiError

router = APIRouter(prefix="/api/v1", tags=["catalog"])

# --- duplicates app/ui.py (CATEGORY_COLOURS, SITE_COLOURS, LAYERS) until Streamlit is removed ---
CATEGORY_COLOURS = {"observed": "#1b7f5b", "estimated": "#d08c2b", "synthetic": "#7b8fb5", "placeholder": "#b9b8b0"}
SITE_COLOURS = ["#2a6f97", "#c0504d", "#5b8c3a", "#8064a2", "#d08c2b", "#4b9b9b", "#7a6a53", "#b5527a"]
# name in the saved arrays -> (display unit, colour range, kind), as app/ui.py LAYERS; serving_station added
# (the generation layers of mixed networks name their serving index so)
LAYERS = {
    "path_gain_db": ("dB", (-160, -60), "seq"),
    "rx_power_dbm": ("dBm", (-120, -20), "seq"),
    "sinr_db": ("dB", (-10, 40), "seq"),
    "rate_bps": ("Mbit/s", None, "rate"),
    "rate_3gpp_bps": ("Mbit/s", None, "rate"),
    "covered": ("", (0, 1), "binary"),
    "serving_site": ("", None, "site"),
    "serving_station": ("", None, "site"),
    "interference_dbm": ("dBm", (-130, -50), "seq"),
}
# unit of the stored values (SI), and the factor app/ui.py applies for display (rates: bit/s -> Mbit/s)
RAW_UNITS = {"path_gain_db": "dB", "rx_power_dbm": "dBm", "sinr_db": "dB", "rate_bps": "bit/s",
             "rate_3gpp_bps": "bit/s", "covered": "", "serving_site": "", "serving_station": "",
             "serving_sector": "", "serving_carrier": "", "interference_dbm": "dBm", "uncovered": ""}
DISPLAY_SCALE = {"rate_bps": 1e-6, "rate_3gpp_bps": 1e-6}


def raw_unit(layer: str) -> str:
    if re.fullmatch(r"alone\d+_sinr_db", layer):
        return "dB"
    return RAW_UNITS.get(layer, "")


class LayerSpec(BaseModel):
    name: str
    unit: str = Field(description="display unit (app/ui.py LAYERS)")
    raw_unit: str = Field(description="unit of the values in the run's arrays and the binary grids")
    display_scale: float = Field(description="display value = raw value x display_scale")
    default_range: list[float] | None = Field(
        description="colour range in display units; null: from the data (the studio uses 0 to the recorded "
                    "maximum; the legacy page used the 99th percentile of positive outdoor values)")
    kind: Literal["seq", "rate", "binary", "site"]


class Colormaps(BaseModel):
    sequential: list[str] = Field(description="256 hex colours sampled from plotstyle.SEQUENTIAL at i/255")
    diverging: list[str] = Field(description="256 hex colours sampled from plotstyle.DIVERGING at i/255")
    sequential_bad: str
    diverging_bad: str


class AntennaDisplay(BaseModel):
    pattern: str
    half_power_beamwidth_deg: float | None
    source: str


class Presentation(BaseModel):
    scenario_colors: dict[str, str]
    height_category_colors: dict[str, str]
    site_colors: list[str]
    layers: list[LayerSpec]
    colormaps: Colormaps
    antenna: AntennaDisplay
    surface: str
    ink: str


class Technology(BaseModel):
    id: str
    label: str
    preset: str
    frequency_hz: float
    bandwidth_hz: float
    status: str
    generation: str
    colour: str | None
    gas: str
    gas_db_per_km: float | None


class RoadmapItem(BaseModel):
    kind: Literal["verified", "result", "question"]
    text: str
    sources: list[str] = []
    metric: str | None = None


class RoadmapStage(BaseModel):
    id: str
    title: str
    purpose: str
    items: list[RoadmapItem]


class StudentNote(BaseModel):
    text: str
    saved_utc: str | None = None
    token: str | None = Field(None, description="version of the stored note (SHA-256 of its entry): send it back as "
                                                "base_token so a save never overwrites a newer note, even in the same "
                                                "second")


def _note(v: dict) -> StudentNote:
    return StudentNote(text=str(v.get("text", "")), saved_utc=v.get("saved_utc"), token=roadmap_notes.token(v))


class Roadmap(BaseModel):
    stages: list[RoadmapStage]
    student_notes: dict[str, StudentNote] = Field(
        description="outputs/roadmap/student_recommendations.json (the student's own text; PUT /roadmap/notes/{stage})")
    notes_problem: str | None = Field(None, description="why the notes file could not be read (it is not overwritten)")
    note: str


@lru_cache(maxsize=4)
def _lut(name: str) -> tuple[str, ...]:
    cmap = getattr(plotstyle, name)
    return tuple(to_hex(cmap(i / 255.0)) for i in range(256))


def _beamwidth(base) -> AntennaDisplay:
    """The TR 38.901 sector element's beamwidth as configs/radio_system.yaml states it (in the justification of
    tx_antenna_pattern: the file has no separate numeric field for it)."""
    entry = ((read_yaml(base / "configs" / "radio_system.yaml") or {}).get("parameters") or {}).get(
        "tx_antenna_pattern") or {}
    text = " ".join(str(entry.get("justification", "")).split())
    m = re.search(r"(\d+(?:\.\d+)?)\s*degree beamwidth", text)
    return AntennaDisplay(pattern=str(entry.get("value", "")),
                          half_power_beamwidth_deg=float(m.group(1)) if m else None,
                          source="configs/radio_system.yaml parameters.tx_antenna_pattern.justification"
                          + ("" if m else " (no beamwidth stated)"))


@router.get("/presentation", response_model=Presentation)
def get_presentation(request: Request) -> Presentation:
    base = root(request)
    return Presentation(
        scenario_colors=dict(plotstyle.SCENARIO_COLORS), height_category_colors=dict(CATEGORY_COLOURS),
        site_colors=list(SITE_COLOURS),
        layers=[LayerSpec(name=k, unit=u, raw_unit=raw_unit(k), display_scale=DISPLAY_SCALE.get(k, 1.0),
                          default_range=list(r) if r else None, kind=kind) for k, (u, r, kind) in LAYERS.items()],
        colormaps=Colormaps(sequential=list(_lut("SEQUENTIAL")), diverging=list(_lut("DIVERGING")),
                            sequential_bad=to_hex(plotstyle.SEQUENTIAL.get_bad()),
                            diverging_bad=to_hex(plotstyle.DIVERGING.get_bad())),
        antenna=_beamwidth(base), surface=plotstyle.SURFACE, ink=plotstyle.INK)


@router.get("/technologies", response_model=list[Technology])
def list_technologies(request: Request) -> list[Technology]:
    """The five carrier presets of configs/scenarios.yaml (bns.app.carriers.presets), by frequency."""
    out = []
    for c in ca.presets(root(request)):
        try:
            gas = ca.gas_db_per_km(c)
        except ca.CarrierError:
            gas = None
        out.append(Technology(id=c["id"], label=c["label"], preset=c["preset"], frequency_hz=c["frequency_hz"],
                              bandwidth_hz=c["bandwidth_hz"], status=c["status"], generation=ws.generation(c),
                              colour=plotstyle.SCENARIO_COLORS.get(c["id"]), gas=c["gas"], gas_db_per_km=gas))
    return out


def _stages(base) -> list[RoadmapStage]:
    data = read_yaml(base / "configs" / "roadmap.yaml") or {}
    return [RoadmapStage(id=s["id"], title=" ".join(str(s.get("title", "")).split()),
                         purpose=" ".join(str(s.get("purpose", "")).split()),
                         items=[RoadmapItem(kind=i["kind"], text=" ".join(str(i.get("text", "")).split()),
                                            sources=[str(x) for x in i.get("sources") or []], metric=i.get("metric"))
                                for i in s.get("items") or []])
            for s in data.get("stages") or []]


@router.get("/roadmap", response_model=Roadmap)
def get_roadmap(request: Request) -> Roadmap:
    """configs/roadmap.yaml as structured data (as app/views/roadmap.py reads it). "result" items name a
    metric the page fills from saved runs (band_comparison, site_density, validation, capacity_tradeoff)."""
    base = root(request)
    raw, problem = roadmap_notes.read(base)
    notes = {k: _note(v) for k, v in raw.items()}
    return Roadmap(stages=_stages(base), student_notes=notes, notes_problem=problem,
                   note="No date in the roadmap is a confirmed deployment date; conclusions are the student's.")


class StudentNoteIn(BaseModel):
    text: str = Field(max_length=roadmap_notes.MAX_CHARS)
    base_token: str | None = Field(description="token of the note the editor started from (null: none yet)")


@router.put("/roadmap/notes/{stage}", response_model=StudentNote)
async def save_roadmap_note(stage: str, body: StudentNoteIn, request: Request) -> StudentNote:
    """The student's recommendation for one stage, written to outputs/roadmap/student_recommendations.json exactly as
    the legacy Roadmap page writes it (the other stages are kept). 409 `note_conflict` with the current note when it
    was saved again after the editor opened it."""
    base = root(request)
    stages = [s.id for s in _stages(base)]
    if stage not in stages:
        raise ApiError(404, "not_found", f"No roadmap stage {stage!r}")
    try:
        note = await run_in_threadpool(lambda: roadmap_notes.save(base, stage, body.text, stages=stages,
                                                                  base_token=body.base_token))
    except roadmap_notes.NoteConflict as exc:
        raise ApiError(409, "note_conflict", str(exc),
                       {"current": _note(exc.current).model_dump() if exc.current else None}) from exc
    except roadmap_notes.NoteError as exc:
        raise ApiError(422, "invalid_note", str(exc), {"stage": stage}) from exc
    return _note(note)


# ---------------------------------------------------------------- 5G site reuse at the upper mid-band (P13)
class ReuseCarrier(BaseModel):
    id: str
    preset: str
    label: str | None
    frequency_hz: float
    bandwidth_hz: float
    custom: bool


class SiteReuseRow(BaseModel):
    run: str
    kind: str
    created_utc: str | None
    area: str | None
    variant: str | None
    classification: str = Field(description="result class of the run (bns.analysis.classification)")
    label: str
    sites: list[str]
    site_count: int
    carrier_5g: ReuseCarrier
    carrier_6g: ReuseCarrier
    coverage_5g: float | None
    coverage_6g: float | None = Field(description="the indicator: 6G coverage reached from the 5G site set")
    coverage_change: float | None = Field(description="coverage_6g - coverage_5g (fraction)")
    rate_p5_5g_bps: float | None
    rate_p5_6g_bps: float | None = Field(description="the indicator: 6G 5th-percentile Shannon rate (upper bound)")
    rate_3gpp_p5_5g_bps: float | None
    rate_3gpp_p5_6g_bps: float | None = Field(description="NR-based approximation for candidate 6G (labelled)")
    coverage_threshold_db: float | None
    coverage_definition: str | None
    same_threshold: bool
    outdoor_cells: int | None
    same_antenna_settings: bool = Field(description="false: the 6G carrier used other bearings, tilt or power")
    area_role: str | None = Field(description="the area's recorded role (study district, provisional study area, ...)")
    dataset_class: str = Field(description="the classification's dataset class (bns.analysis.classification)")
    study_district: bool = Field(description="false: a development dataset, shown after every study-district run")


class SiteReuse(BaseModel):
    available: bool
    reason: str | None
    definition: str
    assumption: str = "docs/assumptions.md section 14 (provisional)"
    rows: list[SiteReuseRow] = Field(description="best scientific class first, then newest")


@router.get("/roadmap/site-reuse", response_model=SiteReuse)
def get_site_reuse(request: Request) -> SiteReuse:
    """5G site reuse at the upper mid-band (bns.app.evidence.site_reuse): for every recorded run in which the same
    stations carry the 3.5 GHz carrier and a candidate 6G carrier, the 6G coverage and 5th-percentile rate from the
    5G site set. Recorded values only; none when no such run exists."""
    rows = [SiteReuseRow(**r) for r in evidence.site_reuse(root(request))]
    return SiteReuse(available=bool(rows), definition=evidence.SITE_REUSE_DEFINITION, rows=rows,
                     reason=None if rows else "no run with both carriers on the same sites")


# ---------------------------------------------------------------- parameter sources (P17)
class SourceRef(BaseModel):
    id: str
    title: str | None
    url: str | None
    used_for: str | None
    check: str | None
    licence: str | None
    known: bool = Field(description="the id is in the registry")


class ParameterSourceOut(BaseModel):
    entity: Literal["radio_system", "rate_mapping", "scenario"]
    field: str
    value: Any
    unit: str
    status: str
    approved_by: str | None
    definition: str | None
    justification: str
    validity: str
    impact: str
    configuration: str | None = Field(description="research baseline | modified (custom); null where not tracked")
    file: str
    sources: list[SourceRef]
    extra: dict[str, Any] = Field(description="entity-specific fields (bandwidth, rate-mapping constants, caveat)")


class ParameterSources(BaseModel):
    rows: list[ParameterSourceOut]
    origin: str = "configs/radio_system.yaml, configs/scenarios.yaml and docs/references.md (bns.app.sources)"
    database: dict[str, Any] = Field(description="the migrated references / parameter_sources tables: row counts and "
                                                 "whether their links match the files")


_ROW_KEYS = set(ParameterSourceOut.model_fields) - {"extra"}


def _row_out(r: dict) -> ParameterSourceOut:
    return ParameterSourceOut(**{k: r.get(k) for k in _ROW_KEYS},
                              extra={k: v for k, v in r.items() if k not in _ROW_KEYS})


def _database_state(request: Request, rows: list[dict]) -> dict:
    from bns_studio.database import models as m

    try:
        with request.app.state.db.session() as s:
            refs = s.scalars(select(m.Reference.key)).all()
            links = {(p.entity, p.field, p.reference_key) for p in s.scalars(select(m.ParameterSource))}
    except Exception as exc:                          # the database is optional for this read
        return {"available": False, "error": str(exc)}
    files = {(r["entity"], r["field"], src["id"]) for r in rows for src in r["sources"]}
    return {"available": True, "references": len(refs), "parameter_sources": len(links),
            "links_match_files": links == files if links else None,
            "note": "the files are read; the tables are the migrated copy (bns_studio.migration.importer)"}


@router.get("/parameters", response_model=ParameterSources)
def list_parameter_sources(request: Request) -> ParameterSources:
    """Every radio-system parameter, rate mapping and scenario: value, unit, status, research-baseline state and
    the registry entries it cites."""
    rows = sources.parameter_rows(root(request))
    return ParameterSources(rows=[_row_out(r) for r in rows], database=_database_state(request, rows))


@router.get("/parameters/{entity}/{field}", response_model=ParameterSourceOut)
def get_parameter_source(entity: str, field: str, request: Request) -> ParameterSourceOut:
    """One parameter with its sources (the link target of a parameter anywhere in the studio)."""
    try:
        return _row_out(sources.parameter(root(request), entity, field))
    except KeyError as exc:
        raise ApiError(404, "not_found", f"No parameter {entity}.{field}") from exc


class ScenarioRadio(BaseModel):
    id: str
    label: str | None
    frequency_hz: float
    bandwidth_hz: float
    status: str
    noise_power_dbm: float = Field(description="thermal noise over the bandwidth incl. the noise figure")
    noise_figure_db: float
    noise_temperature_k: float
    peak_eirp_dbm: float = Field(description="conducted power + the traced pattern's peak gain")
    basis: str
    sources: list[SourceRef]


class RadioOverview(BaseModel):
    scenarios: list[ScenarioRadio]
    rate_mappings: list[dict[str, Any]] = Field(description="bns.app.configuration.rate_rows (English, as recorded)")
    note: str = "Shannon is reported for every band; the practical mapping is beside it, never instead."


@router.get("/radio", response_model=RadioOverview)
def get_radio_overview(request: Request) -> RadioOverview:
    """The legacy Radio page: scenarios with noise power and peak EIRP, and the rate mappings with their sources."""
    base = root(request)
    scen = (read_yaml(base / "configs" / "scenarios.yaml") or {}).get("scenarios") or []
    return RadioOverview(scenarios=[ScenarioRadio(**r) for r in sources.scenario_rows(base)],
                         rate_mappings=configuration.rate_rows(base, scen))


@router.get("/references", response_model=list[SourceRef])
def list_references(request: Request) -> list[SourceRef]:
    """The source registry (docs/references.md) as rows."""
    return [SourceRef(**r, known=True) for r in sources.registry(root(request)).values()]
