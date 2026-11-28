"""Network Planning through the core: saved site plans, their re-evaluation from the path-gain cache, and the automatic
planning of a Studio design. Nothing scientific is computed here and nothing is traced.

    saved plans      scripts/plan_sites.py runs (SINR greedy over rooftop candidates): rule, per-band results with
                     stop reasons, selection_history.csv, final maps; sites vs frequency (bns.app.evidence)
    re-evaluation    bns.app.planning.load_stacks / evaluate / greedy for chosen sites, load, threshold and target;
                     values other than the recorded ones are a labelled sensitivity case
                     (bns.app.planning.reevaluation_classification); missing traces refuse (409), never guess
    automatic plan   bns.app.planning.plan_design over a design's stations (the workspace greedy), cache only;
                     the plan to keep is bns.app.planning.keep_plan

The greedy result is a heuristic over the given candidates: a sufficient set, never a minimum site count.
"""

from __future__ import annotations

import csv
import hashlib
import json
import threading
from collections import OrderedDict
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import numpy as np

from bns import i18n
from bns.app import evidence, planning, results
from bns.app import workspace as ws
from bns.simulation import experiment as ex
from bns_studio.api import runs as runs_api
from bns_studio.api.common import KeyedCache, classification_out, signature, stamp, study_area
from bns_studio.errors import ApiError
from bns_studio.services import design as dz

CACHE_LABEL = "evaluated from the cache (not a saved run)"
GREEDY_NOTE = evidence.GREEDY_NOTE
_AR = i18n.translator("ar")


def ar(text):
    """A recorded English text in Arabic by the core's catalogue (unchanged when it has none)."""
    return i18n.recorded_text(_AR, text)


# ---------------------------------------------------------------- saved plans
def plan_run(base: Path, run_id: str) -> results.Run:
    run = runs_api.load(base, run_id)
    if run.kind != "site_plan":
        raise ApiError(404, "not_found", f"Run {run_id!r} is not a site plan", {"run_id": run_id, "kind": run.kind})
    return run


def history_rows(path: Path) -> tuple[list[dict], str | None]:
    """Every row of selection_history.csv (each candidate evaluated at each step) and its label line."""
    if not path.is_file():
        return [], None
    lines = path.read_text(encoding="utf-8").splitlines()
    label = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("#")), None)
    rows = []
    for r in csv.DictReader(ln for ln in lines if not ln.startswith("#")):
        rows.append({"scenario": r["scenario"], "step": int(r["step"]), "candidate": r["candidate"],
                     "coverage_if_added": float(r["coverage_if_added"]), "coverage_before": float(r["coverage_before"]),
                     "change": float(r["change"]), "selected": str(r.get("selected", "")).strip() == "1"})
    return rows, label


def history(base: Path, run_id: str) -> dict:
    run = plan_run(base, run_id)
    rows, label = history_rows(run.path / "selection_history.csv")
    return {"run_id": run.path.name, "recorded_label": label, "rows": rows,
            "file": "selection_history.csv" if rows or (run.path / "selection_history.csv").is_file() else None}


def history_file(base: Path, run_id: str) -> bytes:
    run = plan_run(base, run_id)
    path = run.path / "selection_history.csv"
    if not path.is_file():
        raise ApiError(404, "not_found", "This plan has no selection_history.csv", {"run_id": run_id})
    return path.read_bytes()


def sites_vs_frequency(base: Path) -> dict:
    series = evidence.sites_vs_frequency(evidence.site_plans(base))
    for s in series:
        for p in s["points"]:
            p["stopped_because_ar"] = ar(p["stopped_because"])
    return {"series": series, "method": GREEDY_NOTE,
            "note": "Greedy over the saved candidates (heuristic, not a minimum). “no candidate raises coverage” "
                    "is a local stall, not proof that the target is unreachable. Density = sites per km² of the "
                    "receiver area."}


# ---------------------------------------------------------------- re-evaluation from the cache
_STACKS = KeyedCache(size=8)


def run_for_reevaluation(base: Path, run_id: str) -> results.Run:
    run = runs_api.load(base, run_id)
    if run.kind not in ("site_plan", "multi_site"):
        raise ApiError(422, "not_reevaluable", "Re-evaluation needs a site plan or a multi-site run.",
                       {"run_id": run_id, "kind": run.kind})
    return run


def stacks(base: Path, run: results.Run, scenario: str) -> planning.Stacks:
    if scenario not in [sc["id"] for sc in run.scenarios]:
        raise ApiError(404, "not_found", f"No carrier {scenario!r} in the run", {"carrier": scenario})
    key = (str(base), stamp(run.path / "manifest.json"), scenario, signature((Path(base) / "configs").glob("*.yaml")))

    def compute():
        try:
            return planning.load_stacks(base, run, scenario)
        except planning.PlanningError as exc:
            raise ApiError(409, "not_reevaluable", str(exc), {"run_id": run.path.name, "carrier": scenario}) from exc
        except ex.ExperimentError as exc:
            raise ApiError(409, "experiment_unavailable", dz.relative(base, str(exc)),
                           {"run_id": run.path.name}) from exc

    return _STACKS.get(key, compute)


def _defaults(run: results.Run, scenario: str) -> planning.Defaults:
    try:
        return planning.defaults(run, scenario)
    except planning.PlanningError as exc:
        raise ApiError(409, "not_reevaluable", str(exc), {"run_id": run.path.name, "carrier": scenario}) from exc


def candidate_rows(run: results.Run) -> list[dict]:
    return [{"candidate_id": s["candidate_id"], "building_id": s.get("building_id"),
             "roof_height_m": s.get("roof_height_m"), "height_category": s.get("height_category"),
             "x": s.get("x"), "y": s.get("y"), "z": s.get("z")} for s in run.sites]


def ranges() -> dict:
    """The core's technical ranges of what a re-evaluation may change (bns.simulation.experiment.RADIO_OVERRIDES)."""
    return {k: list(ex.RADIO_OVERRIDES[k]) for k in ("coverage_threshold", "interference_activity", "coverage_target")}


def reevaluation_defaults(base: Path, run_id: str, scenario: str) -> dict:
    run = run_for_reevaluation(base, run_id)
    d = _defaults(run, scenario)
    s = stacks(base, run, scenario)
    recorded = run.manifest.get("radio_parameters") or {}
    now = s.experiment.system.status_report(list(recorded))
    changes = planning.parameter_changes(recorded, now)
    try:
        repro = planning.reproduce(base, run, scenario, s)
    except planning.PlanningError as exc:
        repro = {"exact": False, "error": str(exc)}
    return {"run_id": run.path.name, "kind": run.kind, "scenario": scenario, "candidates": candidate_rows(run),
            "selected": d.selected_ids, "target": d.target, "interference_activity": d.interference_activity,
            "coverage_threshold": d.coverage_threshold, "coverage_after": d.coverage_after,
            "stopped_because": d.stopped_because, "stopped_because_ar": ar(d.stopped_because),
            "recorded_overrides": d.recorded_overrides, "parameter_changes": changes, "ranges": ranges(),
            "todays_values": dz.plain(planning.todays_values(recorded, now)),
            "reproduction": {"exact": bool(repro.get("exact")), "differing": list(repro.get("differing") or []),
                             "compared": sorted(repro.get("compared") or {}), "error": repro.get("error")},
            "classification": classification_out(run.classification).model_dump(),
            "method": "bns.app.planning.load_stacks + evaluate (cached path gain of the run's recorded jobs)"}


@dataclass
class Stored:
    evaluation_id: str
    run_id: str
    carrier: str
    area: str
    layers: dict
    labels: dict
    x: np.ndarray
    y: np.ndarray
    cell_size_m: float
    outdoor: np.ndarray
    encoded: dict = field(default_factory=dict)


class Store:
    def __init__(self, size: int = 24):
        self.size, self.items, self.lock = size, OrderedDict(), threading.Lock()

    def put(self, item: Stored) -> Stored:
        with self.lock:
            self.items[item.evaluation_id] = item
            self.items.move_to_end(item.evaluation_id)
            while len(self.items) > self.size:
                self.items.popitem(last=False)
        return item

    def get(self, key: str) -> Stored:
        with self.lock:
            hit = self.items.get(key)
        if hit is None:
            raise ApiError(404, "evaluation_expired", "No such re-evaluation in memory (re-evaluate again).",
                           {"evaluation_id": key})
        return hit


STORE = Store()
REEVALUATION_LAYERS = ("sinr_db", "covered", "uncovered", "rx_power_dbm", "rate_bps", "serving_site")


def _check(values: dict) -> dict:
    try:
        return ex.validate_overrides(values)
    except ex.ExperimentError as exc:
        raise ApiError(422, "value_range", str(exc), {"ranges": ranges()}) from exc


def reevaluate(base: Path, run_id: str, scenario: str, sites: list[str], *, interference_activity: float,
               coverage_threshold: float, target: float) -> dict:
    """The network of the chosen sites and the SINR greedy with these values, from the cache only."""
    run = run_for_reevaluation(base, run_id)
    d = _defaults(run, scenario)
    _check({"interference_activity": interference_activity, "coverage_threshold": coverage_threshold,
            "coverage_target": target})
    unknown = [c for c in sites if c not in d.candidate_ids]
    if unknown:
        raise ApiError(422, "unknown_site", f"Not candidates of the run: {', '.join(unknown)}.", {"sites": unknown})
    if not sites:
        raise ApiError(422, "no_site", "Select at least one site.")
    s = stacks(base, run, scenario)
    selection = tuple(sorted({d.candidate_ids.index(c) for c in sites}))
    net = planning.evaluate(s, selection, interference_activity=interference_activity,
                            coverage_threshold=coverage_threshold)
    g = planning.greedy(s, target, interference_activity=interference_activity, coverage_threshold=coverage_threshold)
    overrides = planning.overrides_of(d, interference_activity=interference_activity,
                                      coverage_threshold=coverage_threshold, target=target)
    recorded = run.manifest.get("radio_parameters") or {}
    today = planning.todays_values(recorded, s.experiment.system.status_report(list(recorded)))
    c = planning.reevaluation_classification(run, d, overrides, selection, today)
    exp = s.experiment
    order = [d.candidate_ids[i] for i in selection]          # serving_site indexes the selection in candidate order
    layers = {"sinr_db": net.radio.sinr_db, "covered": net.radio.covered,
              "uncovered": planning.uncovered(net.radio.covered, exp.outdoor), "rx_power_dbm": net.radio.rx_power_dbm,
              "rate_bps": net.radio.rate_bps, "serving_site": net.serving_site}
    key_src = {"run": run.path.name, "manifest": list(stamp(run.path / "manifest.json"))[1:], "scenario": scenario,
               "selection": list(selection), "load": interference_activity, "threshold": coverage_threshold}
    eid = hashlib.sha256(json.dumps(key_src, sort_keys=True).encode()).hexdigest()
    STORE.put(Stored(eid, run.path.name, scenario, exp.area.name, layers, {"serving_site": order},
                     exp.grid.x_centers, exp.grid.y_centers, float(exp.grid.cell_size_m), exp.outdoor))
    ids = d.candidate_ids
    summary = dz.plain(net.summary)
    label = CACHE_LABEL if not today else f"{CACHE_LABEL}; with today's values of {', '.join(today)}"
    return {"evaluation_id": eid, "run_id": run.path.name, "scenario": scenario, "label": label,
            "todays_values": dz.plain(today),
            "sites": order, "overrides": overrides, "sensitivity": bool(overrides),
            "classification": classification_out(c).model_dump(),
            "network": {"coverage_fraction": summary.get("coverage_fraction"),
                        "sinr_db_median": summary.get("sinr_db_median"), "sinr_db_p5": summary.get("sinr_db_p5"),
                        "rate_p5_bps": summary.get("rate_p5_bps"), "rate_median_bps": summary.get("rate_median_bps"),
                        "rx_power_dbm_median": summary.get("rx_power_dbm_median"),
                        "interference_limited_share": summary.get("interference_limited_share"),
                        "coverage_threshold": summary.get("coverage_threshold"),
                        "coverage_definition": summary.get("coverage_definition"),
                        "outdoor_cells": summary.get("outdoor_cells")},
            "layers": list(layers),
            "greedy": {"target": target, "selected": [ids[i] for i in g.selected],
                       "coverage_after": list(g.coverage_after), "target_reached": g.target_reached,
                       "stopped_because": g.stopped_because, "stopped_because_ar": ar(g.stopped_because),
                       "steps": [{"step": e["step"], "before": e["before"],
                                  "coverage_with": {ids[k]: v for k, v in e["coverage_with"].items()}}
                                 for e in g.evaluations],
                       "degrading_additions": [{**x, "candidate": ids[x["candidate"]]} for x in g.degrading_additions],
                       "method": GREEDY_NOTE},
            "config_changed": list(s.config_changed),
            "method": "bns.app.planning.evaluate and greedy on the run's cached path gain (nothing traced)"}


def reevaluation_grid(base: Path, evaluation_id: str, layer: str, masked: bool) -> dict:
    item = STORE.get(evaluation_id)
    if layer not in item.layers:
        raise ApiError(404, "not_found", f"No layer {layer!r}", {"layers": list(item.layers)})
    k = (layer, masked)
    if k not in item.encoded:
        item.encoded[k] = runs_api.encode_grid(
            study_area(base, item.area), item.layers[layer], item.outdoor, np.asarray(item.x), np.asarray(item.y),
            item.cell_size_m, source_id=f"reevaluation:{evaluation_id}", carrier=item.carrier, layer=layer,
            key=layer, masked=masked, index_labels=item.labels.get(layer))
    return item.encoded[k]


def final_grid(base: Path, run_id: str, carrier: str, layer: str, masked: bool) -> dict:
    """A plan's final map (bns.app.planning.final_layer: the recorded arrays; uncovered as the core defines it)."""
    run = run_for_reevaluation(base, run_id)
    if carrier not in [sc["id"] for sc in run.scenarios]:
        raise ApiError(404, "not_found", f"No carrier {carrier!r}", {"carrier": carrier})
    z = planning.final_layer(run, carrier, layer)
    if z is None:
        raise ApiError(404, "not_found", f"No final layer {layer!r} for {carrier}", {"layers": planning.FINAL_LAYERS})
    names = runs_api.array_names(run)
    xs = np.asarray(runs_api.array(run, "x")) if "x" in names else run.grid.x_centers
    ys = np.asarray(runs_api.array(run, "y")) if "y" in names else run.grid.y_centers
    area = study_area(base, run.manifest["area"]["name"])
    labels = [s["candidate_id"] for s in run.sites_for(carrier)] if layer == "serving_site" else None
    cell = float(run.manifest["grid"]["cell_size_m"])
    return runs_api.encode_grid(area, z, runs_api.array(run, "outdoor"), xs, ys, cell, source_id=run.path.name,
                                carrier=carrier, layer=layer, key=f"{carrier}_{layer}", masked=masked,
                                index_labels=labels)


# ---------------------------------------------------------------- automatic planning of a Studio design
def _design_carrier(d: dz.Design, carrier_id: str) -> dict:
    c = d.carrier(carrier_id)
    if c is None:
        raise ApiError(404, "not_found", f"No carrier {carrier_id!r} in the configuration", {"carrier": carrier_id})
    return c


def baseline_target(base: Path, d: dz.Design) -> float | None:
    value = ex.baseline_values(base, d.ctx.exp.profile.name.removesuffix("-custom")).get("coverage_target")
    return None if value is None else float(value)


def auto_status(base: Path, config: dict, carrier_id: str) -> dict:
    """Whether the design can be planned on the carrier from the cache (more than one transmitter, every trace
    cached), and the research-baseline coverage target."""
    d = dz.design(base, config)
    c = _design_carrier(d, carrier_id)
    network = d.network(carrier_id)
    st = planning.design_trace_status(d.ctx, d.stations, c, network, dz.trace_cache(base))
    tx = [v.station_id for _, v in ws.transmitting([replace(s, enabled=True) for s in d.stations], carrier_id)]
    return {"carrier": carrier_id, "available": planning.plan_available(d.stations, carrier_id),
            "candidates": tx, "jobs": st.jobs, "cached": st.cached, "missing": st.missing, "complete": st.complete,
            "baseline_target": baseline_target(base, d), "ranges": {"coverage_target": list(ex.RADIO_OVERRIDES
                                                                                          ["coverage_target"])},
            "method": GREEDY_NOTE}


def auto_plan(base: Path, config: dict, carrier_id: str, target: float, max_sites: int | None = None) -> dict:
    d = dz.design(base, config)
    c = _design_carrier(d, carrier_id)
    _check({"coverage_target": target})
    try:
        p = planning.plan_design(d.ctx, d.stations, c, d.radio, dz.trace_cache(base), target=target,
                                 carriers=d.network(carrier_id), max_sites=max_sites)
    except planning.TracesMissing as exc:
        raise ApiError(409, "traces_missing", str(exc), {"carrier": carrier_id, "jobs": exc.jobs,
                                                         "missing": exc.missing}) from exc
    except planning.PlanningError as exc:
        raise ApiError(409, "plan_unavailable", str(exc), {"carrier": carrier_id}) from exc
    except ValueError as exc:
        raise ApiError(422, "value_range", str(exc)) from exc
    patch = planning.plan_patch(d.stations, carrier_id, p.selected)
    kept = planning.apply_plan(d.stations, patch, d.carriers)
    return {**asdict(p), "stopped_because_ar": ar(p.stopped_because), "method": GREEDY_NOTE,
            "label": CACHE_LABEL, "radio": asdict(d.radio), "patch": patch,
            "kept_stations": dz.plain([asdict(s) for s in kept]),
            "note": "greedy heuristic over the design's stations only; never a minimum site count"}


def auto_apply(base: Path, config: dict, patch: dict) -> dict:
    """A kept plan's patch applied to a design as it is now (bns.app.planning.apply_plan): only the planned carrier's
    on/off on the patched stations change, so edits made since the plan are kept."""
    d = dz.design(base, config)
    try:
        kept = planning.apply_plan(d.stations, patch, d.carriers)
    except planning.PlanningError as exc:
        raise ApiError(409, "plan_not_applicable", str(exc), {"stations": sorted(patch)}) from exc
    changed = [a.station_id for a, b in zip(d.stations, kept, strict=True) if a != b]
    return {"stations": dz.plain([asdict(s) for s in kept]), "changed": changed}

