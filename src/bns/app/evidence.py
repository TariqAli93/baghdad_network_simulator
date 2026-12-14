"""Tables of saved evidence for the Comparison, Reports and Roadmap pages (no new calculation).

Every row carries the label and the identity of the run it comes from, so a page can never
show a number without its provenance.
"""

from __future__ import annotations

import json
from pathlib import Path

from bns.analysis import classification as cl
from bns.app import results
from bns.storage import for_root


def valid_runs(root: Path) -> list[results.Run]:
    """Saved runs that may be used as evidence (invalidated runs left out)."""
    return [r for r in results.list_runs(root) if not r.invalid]


def _mbps(value):
    return None if value is None else value / 1e6


def band_table(run: results.Run) -> list[dict]:
    """One row per carrier with the run's recorded summary values (None where the run did not record a value; older
    runs lack the three coverage criteria and the site density, which stay None and are never computed here). The
    density is Run.site_density: recorded, or for an older multi-site run derived from its recorded station count and
    receiver box (sites_per_km2_recorded False), always with its definition."""
    rows = []
    for sc in run.scenarios:
        s = run.scenario_summary(sc["id"]) or {}
        density = run.site_density(sc["id"]) or {}
        stations = s.get("sites")
        if stations is None and s.get("transmitting_stations") is not None:
            stations = len(s["transmitting_stations"])
        if stations is None and run.kind == "single_site":
            stations = 1
        rows.append({"scenario_id": sc["id"], "scenario": sc["label"], "frequency_ghz": sc["frequency_hz"] / 1e9,
                     "bandwidth_mhz": sc["bandwidth_hz"] / 1e6, "status": sc.get("status", ""),
                     "coverage": s.get("coverage_fraction"), "rx_power_median_dbm": s.get("rx_power_dbm_median"),
                     "sinr_median_db": s.get("sinr_db_median"), "sinr_p5_db": s.get("sinr_db_p5"),
                     "rate_p5_mbps": _mbps(s.get("rate_p5_bps")), "rate_median_mbps": _mbps(s.get("rate_median_bps")),
                     "rate_3gpp_p5_mbps": _mbps(s.get("rate_3gpp_p5_bps")),
                     "rate_3gpp_median_mbps": _mbps(s.get("rate_3gpp_median_bps")),
                     "stations": stations,
                     "interference_limited_share": s.get("interference_limited_share"),
                     "interference_over_noise_db_median": s.get("interference_over_noise_db_median"),
                     "coverage_definition": s.get("coverage_definition"),
                     "sinr_threshold_db": s.get("sinr_threshold_db"),
                     "rx_power_threshold_dbm": s.get("rx_power_threshold_dbm"),
                     "coverage_sinr": s.get("coverage_sinr_fraction"),
                     "coverage_rx_power": s.get("coverage_rx_power_fraction"),
                     "coverage_combined": s.get("coverage_combined_fraction"),
                     "sinr_threshold_below_interference_floor": s.get("sinr_threshold_below_interference_floor"),
                     "sites_per_km2": density.get("sites_per_km2"),
                     "sites_per_km2_definition": density.get("definition"),
                     "sites_per_km2_recorded": density.get("recorded"),
                     "run": run.run_id, "label": run.label})
    return rows


def site_plans(root: Path) -> list[dict]:
    """One row per saved site plan and scenario: sites selected, density, stop reason, assumptions."""
    rows = []
    for run in valid_runs(root):
        if run.kind != "site_plan":
            continue
        m = run.manifest
        params = m.get("radio_parameters", {})
        overrides = m.get("overrides_for_sensitivity") or {}
        threshold = overrides.get("coverage_threshold", (params.get("coverage_threshold") or {}).get("value"))
        load = overrides.get("interference_activity", (params.get("interference_activity") or {}).get("value"))
        for sc in run.scenarios:
            r = run.summary["results"][sc["id"]]
            rows.append({"run": run.run_id, "scenario_id": sc["id"], "scenario": sc["label"],
                         "area": (m.get("area") or {}).get("name"), "variant": (m.get("area") or {}).get("variant"),
                         "frequency_ghz": sc["frequency_hz"] / 1e9, "threshold_db": threshold, "load": load,
                         "overrides": bool(overrides), "candidates": len(run.sites), "sites": r["sites"],
                         "site_density_per_km2": r["site_density_per_km2"],
                         "coverage": (r["coverage_after"] or [None])[-1], "target": r["target"],
                         "stopped_because": r["stopped_because"], "profile": m["profile"]["name"],
                         "backend": run.backend, "label": run.label})
    return rows


# ---------------------------------------------------------------- 5G site reuse at the upper mid-band (§14)
MID_BAND_5G = ("nr_3500",)                   # presets of the 5G mid-band carrier
UPPER_MID_6G = ("c6g_8000", "c6g_15000")     # presets of the candidate 6G upper-mid-band carriers
CLASS_ORDER = (cl.VALIDATED_RESULTS, f"{cl.BASELINE} · {cl.PENDING}", cl.SIMULATION_RESULTS, cl.SENSITIVITY,
               cl.CUSTOM, cl.PRELIMINARY)                # best evidence first
SITE_REUSE_DEFINITION = (
    "For a recorded run (not invalidated) in which exactly the same stations transmit a 5G mid-band carrier "
    "(preset nr_3500) and a candidate 6G upper-mid-band carrier (preset c6g_8000 or c6g_15000): the 6G carrier's "
    "recorded coverage fraction and 5th-percentile Shannon rate over the outdoor cells, i.e. what the 5G site set "
    "reaches at the upper mid-band, beside the 5G carrier's recorded values. Nothing is recomputed; a value the run "
    "did not record stays empty. docs/assumptions.md section 14 (provisional).")


def _preset(sc: dict) -> str:
    return str(sc.get("preset") or sc["id"])


def _transmitting(run: results.Run, scenario_id: str) -> list[str]:
    """Stations transmitting on a carrier: the workspace record, else the run's sites (a plan: its selection)."""
    s = run.scenario_summary(scenario_id) or {}
    if s.get("transmitting_stations") is not None:
        return sorted(str(x) for x in s["transmitting_stations"])
    return sorted(str(x["candidate_id"]) for x in run.sites_for(scenario_id))


def _antenna_settings(run: results.Run, scenario_id: str, station: str):
    for s in run.manifest.get("stations") or []:
        if s.get("station_id") == station:
            per = s.get("carrier_antennas")
            if per is None:                                 # the station's own antennas on every carrier
                return None
            e = per.get(scenario_id) or {}
            return (e.get("tx_power_dbm"), [list(a.get("orientation_rad") or []) for a in e.get("antennas") or []])
    return None


def _carrier(sc: dict) -> dict:
    return {"id": sc["id"], "preset": _preset(sc), "label": sc.get("label"), "frequency_hz": float(sc["frequency_hz"]),
            "bandwidth_hz": float(sc["bandwidth_hz"]), "custom": bool(sc.get("custom", False))}


def site_reuse(root: Path, runs: list[results.Run] | None = None) -> list[dict]:
    """One row per (run, 5G mid-band carrier, candidate 6G carrier) carried by the same stations
    (SITE_REUSE_DEFINITION). Runs of the approved study district first, then runs of development datasets (marked:
    study_district False, with the area's recorded role and the classification's dataset class); within each, by
    scientific class (validated first), then newest first."""
    rows = []
    for run in (valid_runs(root) if runs is None else runs):
        if run.kind not in ("single_site", "multi_site", "site_plan"):
            continue
        scen = run.scenarios
        for c5 in (sc for sc in scen if _preset(sc) in MID_BAND_5G):
            for c6 in (sc for sc in scen if _preset(sc) in UPPER_MID_6G):
                try:
                    t5, t6 = _transmitting(run, c5["id"]), _transmitting(run, c6["id"])
                    s5, s6 = run.scenario_summary(c5["id"]) or {}, run.scenario_summary(c6["id"]) or {}
                except (KeyError, TypeError):
                    continue
                if not t5 or t5 != t6:
                    continue
                same = all(_antenna_settings(run, c5["id"], st) == _antenna_settings(run, c6["id"], st) for st in t5)
                cov5, cov6 = s5.get("coverage_fraction"), s6.get("coverage_fraction")
                c = run.classification
                area = run.manifest.get("area") or {}
                rows.append({
                    "run": run.path.name, "kind": run.kind, "created_utc": run.manifest.get("created_utc"),
                    "area": (run.manifest.get("area") or {}).get("name"),
                    "variant": (run.manifest.get("area") or {}).get("variant"),
                    "classification": c.result, "label": c.label, "sites": t5, "site_count": len(t5),
                    "carrier_5g": _carrier(c5), "carrier_6g": _carrier(c6),
                    "coverage_5g": cov5, "coverage_6g": cov6,
                    "coverage_change": None if cov5 is None or cov6 is None else cov6 - cov5,
                    "rate_p5_5g_bps": s5.get("rate_p5_bps"), "rate_p5_6g_bps": s6.get("rate_p5_bps"),
                    "rate_3gpp_p5_5g_bps": s5.get("rate_3gpp_p5_bps"),
                    "rate_3gpp_p5_6g_bps": s6.get("rate_3gpp_p5_bps"),
                    "coverage_threshold_db": s6.get("coverage_threshold"),
                    "coverage_definition": s6.get("coverage_definition"),
                    "same_threshold": s5.get("coverage_threshold") == s6.get("coverage_threshold")
                    and s5.get("coverage_definition") == s6.get("coverage_definition"),
                    "outdoor_cells": s6.get("outdoor_cells"), "same_antenna_settings": same,
                    "area_role": area.get("role"), "dataset_class": c.dataset,
                    "study_district": area.get("role") == "study district" and bool(area.get("approved"))})
    rank = {name: i for i, name in enumerate(CLASS_ORDER)}
    rows.sort(key=lambda r: r["created_utc"] or "", reverse=True)
    rows.sort(key=lambda r: rank.get(r["classification"], len(rank)))
    rows.sort(key=lambda r: not r["study_district"])
    return rows


GREEDY_NOTE = "SINR greedy over the saved candidates: a heuristic, not a minimum site count"


def sites_vs_frequency(rows: list[dict]) -> list[dict]:
    """Sites the greedy selected against frequency, one series per saved plan with its threshold, load and dataset
    variant (app/views/comparison.py:182-209); overridden values mark a sensitivity case."""
    out = {}
    for r in rows:
        s = out.setdefault(r["run"], {"run": r["run"], "area": r.get("area"), "variant": r.get("variant"),
                                      "threshold_db": r["threshold_db"], "load": r["load"],
                                      "sensitivity": bool(r["overrides"]), "candidates": r["candidates"],
                                      "profile": r["profile"], "backend": r["backend"], "label": r["label"],
                                      "method": GREEDY_NOTE, "points": []})
        s["points"].append({"scenario_id": r["scenario_id"], "frequency_ghz": r["frequency_ghz"], "sites": r["sites"],
                            "coverage": r["coverage"], "target": r["target"], "stopped_because": r["stopped_because"],
                            "site_density_per_km2": r["site_density_per_km2"]})
    for s in out.values():
        s["points"].sort(key=lambda p: p["frequency_ghz"])
    return sorted(out.values(), key=lambda s: (str(s["variant"]), s["threshold_db"] if s["threshold_db"] is not None
                                               else float("inf"), -(s["load"] or 0.0), s["run"]))


def sensitivity_analyses(root: Path) -> list[dict]:
    """Saved threshold x load sweeps (scripts/run_sensitivity.py: sensitivity.json in a run folder), newest first."""
    out = []
    for run in valid_runs(root):
        path = run.path / "sensitivity.json"
        if path.is_file():
            out.append({"run": run.run_id, "path": path, "markdown": run.path / "sensitivity.md",
                        "data": json.loads(path.read_text(encoding="utf-8")), "scenarios": run.scenarios})
    return out


def sensitivity_curves(data: dict, load: float) -> dict:
    """Coverage against the SINR threshold at one load, all sites and site 1 alone, per scenario; the reference
    thresholds are the sourced values the record names (the legacy chart drew a fixed -10 dB line)."""
    if load not in data["loads"]:
        raise ValueError(f"The analysis has no load {load}; it has {data['loads']}.")
    scenarios = []
    for sid, cases in data["results"].items():
        cs = sorted((c for c in cases if c["load"] == load), key=lambda c: c["threshold_db"])
        scenarios.append({"scenario": sid, "thresholds_db": [c["threshold_db"] for c in cs],
                          "all_sites": [c["all_sites"]["coverage"] for c in cs],
                          "site_1_alone": [c["site_1_alone"]["coverage"] for c in cs],
                          "greedy_sites": [(c.get("greedy") or {}).get("sites") for c in cs],
                          "sourced": [bool(c.get("sourced")) for c in cs]})
    sourced = data.get("sourced") or {}
    return {"load": load, "reference_thresholds_db": list(sourced.get("threshold") or []),
            "sourced_loads": list(sourced.get("load") or []), "label": data.get("label"), "scenarios": scenarios}


def height_sensitivity(root: Path) -> list[dict]:
    """Saved height-model comparisons (scripts/run_height_sensitivity.py), newest file first. Their coverage is a
    path-loss criterion recorded with the analysis (illustrative), not the radio system's SINR coverage."""
    base = for_root(root).runs / "height_sensitivity"
    paths = sorted(base.glob("*/*/summary.json"), key=lambda p: p.stat().st_mtime, reverse=True) if base.exists() \
        else []
    out = []
    for p in paths:
        d = json.loads(p.read_text(encoding="utf-8"))
        out.append({"name": f"{p.parent.parent.name}/{p.parent.name}", "path": p, "data": d})
    return out


ENGINE_EXPERIMENTS = ("e1", "e2", "e3", "e4", "e5")


def engine_experiments(root: Path) -> list[dict]:
    """The Phase 0 engine experiments E1-E5 as recorded (outputs/runs/phase0/eN/result.json); a missing record says
    so, its outcome is never assumed."""
    rows = []
    for e in ENGINE_EXPERIMENTS:
        rel = f"outputs/runs/phase0/{e}/result.json"
        path = Path(root) / rel
        if not path.is_file():
            rows.append({"id": e, "experiment": e.upper(), "recorded": False, "passed": None, "note": "",
                         "path": rel})
            continue
        r = json.loads(path.read_text(encoding="utf-8"))
        note = " ".join(str(r.get("note") or r.get("warning") or "").split())
        rows.append({"id": e, "experiment": r.get("experiment", e.upper()), "recorded": True,
                     "passed": r.get("passed"), "note": note, "path": rel})
    return rows


def recorded_notes(root: Path) -> dict:
    """The validation records the legacy page shows (app/views/validation.py:192-227), with where they are: the
    near-site diagnoses of a run, the latest antenna-placement experiment, the CPU/GPU agreement of a run, and every
    ray-count convergence summary."""
    root = Path(root)
    runs = valid_runs(root)
    near = next(([p for p in sorted(r.path.glob("near_site_*.md"))] for r in runs
                 if (r.path / "near_site_nr_28000.md").is_file()), [])
    placement = sorted((for_root(root).runs / "development").glob("antenna_placement-*/summary.md"),
                       reverse=True)[:1]
    backends = next(([r.path / "backend_agreement.md"] for r in runs if (r.path / "backend_agreement.md").is_file()),
                    [])
    convergence = sorted((for_root(root).runs / "convergence").glob("*/summary.md"))
    return {"near_site": near, "antenna_placement": placement, "backend_agreement": backends,
            "convergence": convergence}


def tr38901_cells(folder: Path) -> list[dict]:
    """Traced and TR 38.901 path loss against distance per model, band and LOS class (cells.csv of a saved
    comparison): the data of its path-loss figures."""
    import csv

    groups: dict = {}
    with open(Path(folder) / "cells.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(line for line in f if not line.startswith("#")):
            g = groups.setdefault((r["scenario"], r["band"], r["class"]),
                                  {"model": r["scenario"], "band": r["band"], "class": r["class"], "d2d_m": [],
                                   "traced_db": [], "model_db": []})
            g["d2d_m"].append(float(r["d2d_m"]))
            g["traced_db"].append(float(r["traced_pl_db"]) if r["traced_pl_db"] not in ("", "nan") else None)
            g["model_db"].append(float(r["tr38901_pl_db"]) if r["tr38901_pl_db"] not in ("", "nan") else None)
    return list(groups.values())


def validation_summary(root: Path) -> dict | None:
    """Latest TR 38.901 comparison: RMSE per scenario, band and LOS class."""
    folders = results.list_validations(root)
    if not folders:
        return None
    summary = json.loads((folders[0] / "summary.json").read_text(encoding="utf-8"))
    manifest = json.loads((folders[0] / "manifest.json").read_text(encoding="utf-8"))
    rows = []
    for scen, s in summary.items():
        for band, b in s["bands"].items():
            for cls in ("LOS", "NLOS"):
                st = b[cls]
                if st.get("n"):
                    rows.append({"model": scen, "scenario_id": band, "class": cls, "n": st["n"],
                                 "mean_error_db": st["mean_db"], "std_db": st["std_db"], "rmse_db": st["rmse_db"],
                                 "sigma_sf_db": st["sigma_sf_db"]})
    return {"folder": folders[0], "manifest": manifest, "summary": summary, "rows": rows}
