"""Display constants, carrier presets and the 6G roadmap: what every page of the browser needs first.

Colours come from bns.reporting.plotstyle (one colour per scenario everywhere). The height-category,
site and layer tables duplicate app/ui.py until the Streamlit application is removed
(docs/web-studio/legacy-parity.md, "Logic in UI to move into bns").
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Request
from matplotlib.colors import to_hex
from pydantic import BaseModel, Field

from bns.app import carriers as ca
from bns.app import workspace as ws
from bns.reporting import plotstyle
from bns_studio.api.common import read_json, read_yaml, root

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


class Roadmap(BaseModel):
    stages: list[RoadmapStage]
    student_notes: dict[str, StudentNote] = Field(
        description="outputs/roadmap/student_recommendations.json, read-only (the student's own text)")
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


@router.get("/roadmap", response_model=Roadmap)
def get_roadmap(request: Request) -> Roadmap:
    """configs/roadmap.yaml as structured data (as app/views/roadmap.py reads it). "result" items name a
    metric the page fills from saved runs (band_comparison, site_density, validation, capacity_tradeoff)."""
    base = root(request)
    data = read_yaml(base / "configs" / "roadmap.yaml") or {}
    stages = [RoadmapStage(id=s["id"], title=" ".join(str(s.get("title", "")).split()),
                           purpose=" ".join(str(s.get("purpose", "")).split()),
                           items=[RoadmapItem(kind=i["kind"], text=" ".join(str(i.get("text", "")).split()),
                                              sources=[str(x) for x in i.get("sources") or []], metric=i.get("metric"))
                                  for i in s.get("items") or []])
              for s in data.get("stages") or []]
    notes_path = base / "outputs" / "roadmap" / "student_recommendations.json"
    try:
        raw = read_json(notes_path) if notes_path.exists() else {}
    except ValueError:
        raw = {}
    notes = {k: StudentNote(text=str(v.get("text", "")), saved_utc=v.get("saved_utc"))
             for k, v in (raw or {}).items() if isinstance(v, dict)}
    return Roadmap(stages=stages, student_notes=notes,
                   note="No date in the roadmap is a confirmed deployment date; conclusions are the student's.")
