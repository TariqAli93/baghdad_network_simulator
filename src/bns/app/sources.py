"""Where every parameter comes from (P17): the source registry and the cited parameters, read from the files.

    registry(root)          docs/references.md: registry id -> {title, url, used_for, check, licence}
    parameter_rows(root)    every radio-system parameter, rate mapping and scenario with its value, unit, status,
                            research-baseline state and cited registry entries
    parameter(root, e, f)   one of them (KeyError when unknown)
    scenario_rows(root)     the legacy Radio page table: scenarios with noise power and peak EIRP (computed by the
                            core: bns.core.units.noise_power_dbm, RadioSystem.peak_eirp_dbm)

The files are the source of truth; nothing here holds a value of its own. A cited id that the registry does not
list is returned with known = False (tests/unit/test_references.py keeps that from happening).
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROW = re.compile(r"^\| `([A-Z0-9][A-Z0-9-]+)` \|")
URL = re.compile(r"https?://[^\s|)>\]]+")
TITLE_COLUMNS = ("Document", "Reference", "Source", "Dataset", "Standard", "Study")


def _yaml(root: Path, name: str) -> dict:
    return yaml.safe_load((Path(root) / "configs" / name).read_text(encoding="utf-8")) or {}


def registry(root: Path) -> dict[str, dict]:
    """Rows of the registry tables of docs/references.md, mapped by each table's own header; first row wins."""
    out: dict[str, dict] = {}
    header: list[str] | None = None
    for line in (Path(root) / "docs" / "references.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("| ID |"):
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            continue
        m = ROW.match(line)
        if not m or header is None or m.group(1) in out:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != len(header):
            continue
        col = dict(zip(header, cells, strict=True))
        title = next((col[c] for c in TITLE_COLUMNS if c in col), cells[1] if len(cells) > 1 else "")
        url = URL.search(title)
        out[m.group(1)] = {"id": m.group(1), "title": title, "url": url.group(0).rstrip(".,;") if url else None,
                           "used_for": col.get("Used for"), "check": col.get("Check"), "licence": col.get("Licence")}
    return out


def _cited(ids, reg: dict[str, dict]) -> list[dict]:
    return [{**(reg.get(str(i)) or {"id": str(i), "title": None, "url": None, "used_for": None, "check": None,
                                    "licence": None}), "known": str(i) in reg} for i in ids or []]


def parameter_rows(root: Path) -> list[dict]:
    from bns.analysis import research_baseline
    from bns.app.configuration import baseline_state

    reg = registry(root)
    radio = _yaml(root, "radio_system.yaml")
    states = {i.name: i.state for i in research_baseline.check(root)}
    rows = []
    for name, e in (radio.get("parameters") or {}).items():
        rows.append({"entity": "radio_system", "field": name, "value": e.get("value"), "unit": e.get("unit", ""),
                     "status": e.get("status", "undecided"), "approved_by": e.get("approved_by"),
                     "definition": e.get("definition"),
                     "justification": " ".join(str(e.get("justification", "")).split()),
                     "validity": " ".join(str(e.get("validity", "")).split()),
                     "impact": " ".join(str(e.get("impact", "")).split()),
                     "configuration": baseline_state(states.get(f"radio.{name}")),
                     "file": "configs/radio_system.yaml", "sources": _cited(e.get("sources"), reg)})
    mapping = radio.get("rate_mappings") or {}
    used_by = {}
    for scenario, name in (radio.get("scenario_rate_mapping") or {}).items():
        used_by.setdefault(name, []).append(scenario)
    for name, e in mapping.items():
        base = mapping.get(e.get("based_on")) or {}
        rows.append({"entity": "rate_mapping", "field": name, "value": e.get("name"), "unit": "",
                     "status": radio.get("rate_mapping_status", "undecided"),
                     "approved_by": radio.get("rate_mapping_approved_by"), "definition": None,
                     "justification": " ".join(str(e.get("assumptions") or base.get("assumptions") or "").split()),
                     "validity": " ".join(str(e.get("verification") or base.get("verification") or "").split()),
                     "impact": "", "caveat": " ".join(str(e.get("caveat", "")).split()) or None,
                     "alpha": e.get("alpha", base.get("alpha")),
                     "sinr_min_db": e.get("sinr_min_db", base.get("sinr_min_db")),
                     "sinr_max_db": e.get("sinr_max_db", base.get("sinr_max_db")),
                     "thr_max_bps_hz": e.get("thr_max_bps_hz", base.get("thr_max_bps_hz")),
                     "scenarios": used_by.get(name, []), "configuration": None, "file": "configs/radio_system.yaml",
                     "sources": _cited(e.get("sources") or base.get("sources"), reg)})
    for sc in _yaml(root, "scenarios.yaml").get("scenarios") or []:
        rows.append({"entity": "scenario", "field": sc["id"], "value": float(sc["frequency_hz"]), "unit": "Hz",
                     "bandwidth_hz": float(sc["bandwidth_hz"]), "label": sc.get("label"),
                     "status": sc.get("status", ""), "approved_by": None, "definition": None,
                     "justification": " ".join(str(sc.get("basis", "")).split()), "validity": "", "impact": "",
                     "configuration": None, "file": "configs/scenarios.yaml",
                     "sources": _cited(sc.get("sources"), reg)})
    return rows


def parameter(root: Path, entity: str, field: str) -> dict:
    for r in parameter_rows(root):
        if r["entity"] == entity and r["field"] == field:
            return r
    raise KeyError(f"{entity}.{field}")


def scenario_rows(root: Path) -> list[dict]:
    """Scenarios with the thermal noise power over their bandwidth and the peak EIRP (legacy Radio page)."""
    from bns.analysis.radio_system import RadioSystem
    from bns.core.units import noise_power_dbm

    reg = registry(root)
    system = RadioSystem.load(Path(root) / "configs" / "radio_system.yaml")
    nf = system.require("noise_figure_db", mode="development")
    temp = system.require("noise_temperature_k", mode="development")
    return [{"id": s["id"], "label": s.get("label"), "frequency_hz": float(s["frequency_hz"]),
             "bandwidth_hz": float(s["bandwidth_hz"]), "status": s.get("status", ""),
             "noise_power_dbm": float(noise_power_dbm(float(s["bandwidth_hz"]), nf, temp)),
             "noise_figure_db": nf, "noise_temperature_k": temp,
             "peak_eirp_dbm": float(system.peak_eirp_dbm(s["id"], mode="development")),
             "basis": " ".join(str(s.get("basis", "")).split()), "sources": _cited(s.get("sources"), reg)}
            for s in _yaml(root, "scenarios.yaml").get("scenarios") or []]
