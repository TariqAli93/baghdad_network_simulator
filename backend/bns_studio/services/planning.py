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
from bns.storage import for_root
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
                       "added": [ids[k] for k in g.added],
                       "pruned": [{**x, "candidate": ids[x["candidate"]],
                                   "coverage_without": {ids[k]: v for k, v in x["coverage_without"].items()}}
                                  for x in g.pruned],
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



# ---------------------------------------------------------------- Phase 5: the genetic algorithm (P11)
GA_NOTE = "heuristic, no optimality guarantee"
# upper caps on the work of one request (the studio's own limits); every other constraint is the core's
GA_CAPS = {"population": 400, "generations": 1000, "patience": 1000, "seed": 2**32 - 1, "penalty_per_point": 1e6}


def ga_params(params: dict) -> dict:
    """The genetic algorithm's settings: the module's provisional defaults (bns.optimization.genetic), each changed
    value under the request cap, then the whole set through the core's own checks (genetic.check_settings: population
    at least min_population(), penalty greater than 0, ...): 422 value_range with the core's message."""
    from bns.optimization import genetic as gen

    out = {"seed": gen.SEED, "population": gen.POPULATION, "generations": gen.GENERATIONS,
           "patience": gen.PATIENCE, "penalty_per_point": gen.PENALTY_PER_POINT}
    for k, v in (params or {}).items():
        if v is None:
            continue
        if v > GA_CAPS[k]:
            raise ApiError(422, "value_range", f"{k} = {v} is outside the limit of one request ({GA_CAPS[k]:g}).",
                           {"field": k})
        out[k] = v
    try:
        gen.check_settings(population=int(out["population"]), generations=int(out["generations"]),
                           patience=int(out["patience"]), seed=int(out["seed"]),
                           weight=float(out["penalty_per_point"]))
    except gen.SettingsError as exc:
        raise ApiError(422, "value_range", str(exc), {"field": exc.field}) from exc
    return out


def _ga_kwargs(p: dict) -> dict:
    return {"seed": int(p["seed"]), "population": int(p["population"]), "generations": int(p["generations"]),
            "patience": int(p["patience"]), "weight": float(p["penalty_per_point"])}


def _ga_answer(g_selected, g_coverage, r, ids, seconds: dict) -> dict:
    from bns.optimization.genetic import better, fitness

    greedy_fit = fitness(len(g_selected), g_coverage, r.params["target"], r.params["penalty_per_point"])
    # better is lexicographic (bns.optimization.genetic.better): meeting the target with fewer sites (or as many and
    # higher coverage), or higher coverage when the greedy misses it; never a smaller selection that misses it
    return {
        "greedy": {"selected": [ids[i] for i in g_selected], "sites": len(g_selected), "coverage": g_coverage,
                   "fitness": greedy_fit, "method": GREEDY_NOTE, "seconds": seconds["greedy"]},
        "genetic": {"selected": [ids[i] for i in r.selected], "sites": r.sites, "coverage": r.coverage,
                    "fitness": r.fitness, "target_reached": r.target_reached, "generations": r.generations,
                    "evaluations": r.evaluations, "history": r.history, "stopped_because": r.stopped_because,
                    "params": r.params, "method": r.method, "seconds": seconds["genetic"],
                    "lowest_fitness": r.lowest_fitness, "selection_rule": r.selection_rule},
        "better": better(len(g_selected), g_coverage, r.sites, r.coverage, r.params["target"]),
        "note": f"Both are heuristics ({GA_NOTE}); the genetic algorithm starts from the greedy solution and keeps "
                "it unless it finds a selection that meets the target with fewer sites (or as many sites and higher "
                "coverage), or, when the greedy misses the target, higher coverage.",
        "fitness_rule": "sites + penalty_per_point x coverage shortfall in percentage points (drives the evolution; "
                        "the returned selection is ranked by target met, then sites, then coverage)"}


def genetic_plan(base: Path, run_id: str, scenario: str, *, target: float | None, interference_activity: float | None,
                 coverage_threshold: float | None, params: dict) -> dict:
    """The greedy and the genetic algorithm seeded with it on a saved plan's cached stacks (nothing traced); values
    other than the recorded ones are a sensitivity case; the genetic selection is a custom experiment."""
    import time

    run = run_for_reevaluation(base, run_id)
    d = _defaults(run, scenario)
    tgt = d.target if target is None else float(target)
    load = d.interference_activity if interference_activity is None else float(interference_activity)
    thr = d.coverage_threshold if coverage_threshold is None else float(coverage_threshold)
    _check({"interference_activity": load, "coverage_threshold": thr, "coverage_target": tgt})
    p = ga_params(params)
    s = stacks(base, run, scenario)
    t0 = time.perf_counter()
    g = planning.greedy(s, tgt, interference_activity=load, coverage_threshold=thr)
    t1 = time.perf_counter()
    from bns.optimization.genetic import genetic_site_selection

    def coverage_of(sel):
        return planning.evaluate(s, sel, interference_activity=load,
                                 coverage_threshold=thr).radio.summary["coverage_fraction"]

    r = genetic_site_selection(coverage_of, int(s.sector_site.max()) + 1, tgt, greedy_selection=g.selected,
                               **_ga_kwargs(p))
    t2 = time.perf_counter()
    overrides = planning.overrides_of(d, interference_activity=load, coverage_threshold=thr, target=tgt)
    recorded = run.manifest.get("radio_parameters") or {}
    today = planning.todays_values(recorded, s.experiment.system.status_report(list(recorded)))
    base_class = planning.reevaluation_classification(run, d, overrides, tuple(r.selected), today)
    ids = d.candidate_ids
    out = _ga_answer(g.selected, g.coverage_after[-1] if g.coverage_after else 0.0, r, ids,
                     {"greedy": round(t1 - t0, 3), "genetic": round(t2 - t1, 3)})
    return {"run_id": run.path.name, "scenario": scenario, "target": tgt, "interference_activity": load,
            "coverage_threshold": thr, "overrides": overrides, "todays_values": dz.plain(today),
            "candidates": len(ids), "label": CACHE_LABEL,
            "classification": classification_out(planning.genetic_classification(base_class, r.params)).model_dump(),
            **out}


def genetic_auto(base: Path, config: dict, carrier_id: str, target: float, params: dict) -> dict:
    """The greedy and the genetic algorithm over a design's stations from the cache (409 traces_missing with the
    counts; nothing traced), with the patch that keeps the genetic selection (planned carrier only)."""
    import time

    d = dz.design(base, config)
    c = _design_carrier(d, carrier_id)
    _check({"coverage_target": target})
    p = ga_params(params)
    t0 = time.perf_counter()
    try:
        plan, r = planning.genetic_design(d.ctx, d.stations, c, d.radio, dz.trace_cache(base), target=target,
                                          carriers=d.network(carrier_id), **_ga_kwargs(p))
    except planning.TracesMissing as exc:
        raise ApiError(409, "traces_missing", str(exc), {"carrier": carrier_id, "jobs": exc.jobs,
                                                         "missing": exc.missing}) from exc
    except planning.PlanningError as exc:
        raise ApiError(409, "plan_unavailable", str(exc), {"carrier": carrier_id}) from exc
    t1 = time.perf_counter()
    candidates = plan.candidates
    by_id = {sid: k for k, sid in enumerate(candidates)}
    out = _ga_answer([by_id[i] for i in plan.selected], plan.coverage_after[-1] if plan.coverage_after else 0.0, r,
                     candidates, {"greedy": None, "genetic": round(t1 - t0, 3)})
    selected = [candidates[i] for i in r.selected]
    patch = planning.plan_patch(d.stations, carrier_id, selected)
    kept = planning.apply_plan(d.stations, patch, d.carriers)
    network = d.network(carrier_id)
    simulated = [x for x in network if x["id"] == carrier_id]
    rec = ws.classify(d.ctx, kept, d.radio, simulated, network)
    return {"carrier": carrier_id, "target": target, "candidates": len(candidates), "label": CACHE_LABEL,
            "patch": patch, "classification": classification_out(planning.genetic_classification(rec, r.params))
            .model_dump(), **out}


# ---------------------------------------------------------------- Phase 5: distribution and candidates (§5.1 steps 2-3)
DISTRIBUTION_NOTE = ("a suggestion to edit: stations on the eligible roofs nearest a hexagonal grid of the carrier's "
                     "estimated cell radius; not an optimised or minimal set")


def _template(d: dz.Design) -> ws.StationTemplate:
    from dataclasses import fields as dc_fields

    names = {f.name for f in dc_fields(ws.StationTemplate)}
    own = {k: v for k, v in (d.experiment.template or {}).items() if k in names}
    return ws.StationTemplate(**{**asdict(ws.StationTemplate.baseline(d.ctx)), **own})


def _lonlat(d: dz.Design, xs, ys) -> list[tuple[float, float]]:
    from bns_studio.api.common import to_wgs84

    return to_wgs84(d.ctx.exp.area, xs, ys)


def distribute(base: Path, config: dict, carrier_id: str, *, model: str, los: bool) -> dict:
    """New stations from the hexagonal distribution of the carrier (bns.app.distribution); the design is not changed:
    the stations are returned for the Studio to add as one edit."""
    from bns.app import distribution as dist

    if model not in ("UMa", "UMi"):
        raise ApiError(422, "value_range", "model must be UMa or UMi.", {"field": "model"})
    d = dz.design(base, config)
    c = _design_carrier(d, carrier_id)
    try:
        out = dist.distribute(d.ctx, c, _template(d), d.stations, model=model, los=los)
    except ws.PlacementError as exc:
        raise ApiError(422, f"placement_{exc.code}", str(exc), dict(exc.values)) from exc
    pts = out.points
    ll = _lonlat(d, [p["point"][0] for p in pts], [p["point"][1] for p in pts]) if pts else []
    st_ll = _lonlat(d, [s.x for s in out.stations], [s.y for s in out.stations]) if out.stations else []
    roofs = dist.eligible_roofs(d.ctx)
    return {"carrier": carrier_id, "radius": dz.plain(asdict(out.radius)), "radius_m": out.radius_m,
            "spacing_m": out.spacing_m, "max_snap_m": out.max_snap_m,
            "points": [{"x": p["point"][0], "y": p["point"][1], "lon": lo, "lat": la, "station_id": p["station_id"],
                        "building_id": p["roof"].building_id if p["roof"] else None, "distance_m": p["distance_m"],
                        "reason": p["reason"], "inside_area": p["inside_area"]}
                       for p, (lo, la) in zip(pts, ll, strict=True)],
            "stations": [dz.plain(asdict(s)) for s in out.stations],
            "positions": [{"station_id": s.station_id, "lon": lo, "lat": la, "building_id": s.building_id}
                          for s, (lo, la) in zip(out.stations, st_ll, strict=True)],
            "added": len(out.stations), "unplaced": sum(1 for p in pts if p["roof"] is None),
            "eligible_roofs": len(roofs), "note": DISTRIBUTION_NOTE,
            "rule": "hexagonal grid sqrt(3) R apart through the area centre; each point to the nearest free eligible "
                    "roof within sqrt(3)/2 R (R-tree), closest pairs first, no two stations closer than the site "
                    "rule's spacing; existing stations and their roofs are kept"}


def candidates(base: Path, config: dict, min_spacing_m: float | None) -> dict:
    """The Poisson-disk candidate pool of a design's dataset (eligible roofs by the site rule, thinned at the
    spacing; the site rule's spacing when none is given) and whether it lies in the 20-40 target range."""
    from bns.app import distribution as dist

    d = dz.design(base, config)
    spacing = float(min_spacing_m if min_spacing_m is not None else d.ctx.exp.candidate_rule["min_spacing_m"])
    if not 1.0 <= spacing <= 2000.0:
        raise ApiError(422, "value_range", "min_spacing_m must be between 1 and 2000 m.", {"field": "min_spacing_m"})
    pool = dist.candidate_pool(dist.eligible_roofs(d.ctx), spacing)
    cs = pool["candidates"]
    ll = _lonlat(d, [c.x for c in cs], [c.y for c in cs]) if cs else []
    return {**{k: v for k, v in pool.items() if k != "candidates"},
            "rule_spacing_m": float(d.ctx.exp.candidate_rule["min_spacing_m"]),
            "candidates": [{"candidate_id": c.candidate_id, "building_id": c.building_id, "x": c.x, "y": c.y,
                            "lon": lo, "lat": la, "roof_height_m": c.roof_height_m,
                            "height_category": c.height_category}
                           for c, (lo, la) in zip(cs, ll, strict=True)],
            "method": "Poisson-disk thinning over a grid hash, tallest roof first (site rule order)"}


# ---------------------------------------------------------------- Phase 5: elevation and line-of-sight profile (A11)
_BUILDINGS = KeyedCache(size=4)


def scene_buildings(base: Path, area: str, variant: str):
    from bns.geospatial import pipeline

    issues = dz.dataset_issues(base, area, variant)
    if issues:
        raise ApiError(404, issues[0].code, issues[0].message, issues[0].values)
    folder = for_root(base).scenes / area / variant
    key = (str(base), area, variant, stamp(folder / "buildings.geojson"))
    return _BUILDINGS.get(key, lambda: pipeline.load_buildings(folder, study_area(base, area)))


def los_profile(base: Path, *, area: str, variant: str, station: dict, point: dict, rx_height_m: float | None,
                frequency_hz: float, samples: int) -> dict:
    """The profile from a station's antenna to a point (bns.geospatial.profile), on the dataset's buildings."""
    from bns.geospatial import profile as pf

    buildings = scene_buildings(base, area, variant)
    a = study_area(base, area)

    def xy(p: dict, what: str) -> tuple[float, float]:
        if p.get("x") is not None and p.get("y") is not None:
            return float(p["x"]), float(p["y"])
        if p.get("lon") is not None and p.get("lat") is not None:
            x, y = a.transformer().transform(float(p["lon"]), float(p["lat"]))
            return float(x), float(y)
        raise ApiError(422, "point_invalid", f"Give the {what} as x, y (scene metres) or lon, lat.", {"field": what})

    px, py = xy(point, "point")
    sx, sy = xy(station, "station")
    if rx_height_m is None:
        rx_height_m = float(ex.baseline_values(base, "standard")["rx_height_m"])
    try:
        p = pf.los_profile(buildings, (sx, sy, float(station["antenna_height_m"])),
                           (px, py, float(rx_height_m)), float(frequency_hz), samples=samples)
    except ValueError as exc:
        raise ApiError(422, "profile_invalid", str(exc)) from exc
    return {"station_id": station.get("station_id"), "area": area, "variant": variant,
            **dz.plain({k: v for k, v in asdict(p).items()}), "point_xy": [px, py],
            "rx_height_m": float(rx_height_m),
            "method": "straight line over the dataset's buildings (exact entry and exit), first Fresnel zone, "
                      "60 % clearance criterion; geometry only"}
