"""Re-evaluate a saved multi-site run from the path-gain cache (no ray tracing).

The traced path gain of every sector is in the cache under the job keys the run
recorded. With them, the network can be re-evaluated for a subset of sites or a
different coverage target or interference activity, and the SINR-based greedy
selection rerun, in NumPy only. If a cache entry is missing, or the configuration
files changed since the run, this says so instead of guessing.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from bns.analysis import classification as cl
from bns.app import workspace as ws
from bns.optimization.greedy import SinrGreedyResult, greedy_sinr_site_selection
from bns.simulation import experiment as ex
from bns.simulation.cache import PathGainCache
from bns.simulation.network import NetworkResult, network
from bns.storage import for_root


class PlanningError(RuntimeError):
    pass


@dataclass
class Stacks:
    experiment: ex.Experiment
    scenario: dict
    stack: np.ndarray            # [sector, y, x] path gain
    sector_site: np.ndarray      # site index per sector
    loss_db: np.ndarray          # [sector, y, x] gas loss
    config_changed: list[str]    # radio parameters whose status or value differ from the run


def load_stacks(root, run, scenario_id: str) -> Stacks:
    if run.kind not in ("multi_site", "site_plan"):
        raise PlanningError("Re-evaluation needs a multi-site run or a site plan.")
    if run.manifest.get("source") == "workspace":
        # per-station values and custom carriers are evaluated by the workspace (bns.app.workspace)
        raise PlanningError("This run was made in the simulation workspace; open it there to re-evaluate it.")
    m = run.manifest
    exp = ex.load(root, m["area"]["name"], m["area"]["variant"], m["profile"]["name"], m["mode"],
                  backend="cpu")                    # nothing is traced here; cached maps carry their backend
    if exp.grid.__dict__ != {**m["grid"], "center_xy": tuple(m["grid"]["center_xy"]),
                             "size_xy": tuple(m["grid"]["size_xy"])}:
        raise PlanningError("The receiver grid of the current configuration differs from the run's.")
    now = exp.system.status_report(list(m["radio_parameters"]))
    changed = [k for k, v in m["radio_parameters"].items() if now.get(k) != v]
    cache = PathGainCache(for_root(root).pathgain_cache)
    site_index = {s["candidate_id"]: i for i, s in enumerate(m["sites"])}
    jobs = [j for j in m["jobs"] if j["scenario"] == scenario_id]
    maps = []
    for j in jobs:
        entry = cache.get(j["key"])
        if entry is None:
            raise PlanningError(f"Path gain {j['key'][:12]} is no longer in the cache; rerun the experiment.")
        maps.append(entry[0])
    scenario = next(s for s in exp.scenarios if s["id"] == scenario_id)
    sector_site = np.array([site_index[j["site"]] for j in jobs])
    sites = m["sites"]
    loss = np.stack([ex.gas_loss_db(exp, scenario, (sites[i]["x"], sites[i]["y"], sites[i]["z"]))
                     for i in sector_site])
    return Stacks(exp, scenario, np.stack(maps), sector_site, loss, changed)


def evaluate(s: Stacks, selection: tuple[int, ...], *, interference_activity: float | None = None,
             coverage_threshold: float | None = None) -> NetworkResult:
    if not selection:
        raise PlanningError("Select at least one site.")
    inputs = ex.radio_inputs(s.experiment, s.scenario)
    if interference_activity is not None:
        inputs = replace(inputs, interference_activity=float(interference_activity))
    if coverage_threshold is not None:
        inputs = replace(inputs, coverage_threshold=float(coverage_threshold))
    keep = np.isin(s.sector_site, selection)
    remap = {site: k for k, site in enumerate(sorted(selection))}
    return network(s.stack[keep], np.array([remap[i] for i in s.sector_site[keep]]), s.experiment.outdoor,
                   inputs, s.loss_db[keep])


def greedy(s: Stacks, target: float, *, interference_activity: float | None = None,
           coverage_threshold: float | None = None, max_sites: int | None = None) -> SinrGreedyResult:
    """The SINR greedy (additions, then the backward elimination of redundant sites) on a run's cached stacks: the
    smallest feasible count this heuristic found among the run's candidates, never a minimum."""
    n_sites = int(s.sector_site.max()) + 1
    return greedy_sinr_site_selection(
        lambda sel: evaluate(s, sel, interference_activity=interference_activity,
                             coverage_threshold=coverage_threshold).radio.summary["coverage_fraction"],
        n_sites, target, max_sites)


# ---------------------------------------------------------------- a saved plan as the planning screen reads it
FINAL_LAYERS = ("covered", "uncovered", "sinr_db", "serving_site")      # a plan's final maps (scripts/plan_sites.py)


def uncovered(covered: np.ndarray, outdoor: np.ndarray) -> np.ndarray:
    """Outdoor cells that are not covered (as scripts/plan_sites.py records `uncovered`)."""
    return np.asarray(outdoor, dtype=bool) & ~np.asarray(covered, dtype=bool)


def final_layer(run, scenario_id: str, name: str) -> np.ndarray | None:
    """A final map of a plan or network run: the recorded array; `uncovered` derived from `covered` where a run did
    not record it. (The legacy page inverted the recorded uncovered mask, which showed the covered cells again.)"""
    if name not in FINAL_LAYERS:
        return None
    z = run.layer(scenario_id, name)
    if z is None and name == "uncovered":
        covered = run.layer(scenario_id, "covered")
        return None if covered is None else uncovered(covered, run.outdoor)
    return z


@dataclass(frozen=True)
class Defaults:
    """Where a re-evaluation starts: the run's recorded selection, target, load and threshold."""

    scenario_id: str
    candidate_ids: list[str]
    selected: list[int]                 # indices into candidate_ids (the recorded selection; a network: every site)
    target: float
    interference_activity: float
    coverage_threshold: float
    coverage_after: list[float]
    stopped_because: str | None
    recorded_overrides: dict

    @property
    def selected_ids(self) -> list[str]:
        return [self.candidate_ids[i] for i in self.selected]


def _recorded(run, name: str) -> float:
    overrides = run.manifest.get("overrides_for_sensitivity") or {}
    if name in overrides:
        return float(overrides[name])
    value = ((run.manifest.get("radio_parameters") or {}).get(name) or {}).get("value")
    if value is None:
        raise PlanningError(f"The run records no {name}; it cannot be re-evaluated with its own values.")
    return float(value)


def defaults(run, scenario_id: str) -> Defaults:
    """The recorded values a re-evaluation starts from (app/views/planning.py:79-107, without its fallbacks: a
    value the run did not record is refused, never assumed)."""
    if run.kind not in ("multi_site", "site_plan"):
        raise PlanningError("Re-evaluation needs a multi-site run or a site plan.")
    r = (run.summary.get("results") or {}).get(scenario_id)
    if r is None:
        raise PlanningError(f"The run has no results for {scenario_id}.")
    ids = [s["candidate_id"] for s in run.sites]
    if run.kind == "site_plan":
        saved = {"target": r.get("target"), "coverage_after": r.get("coverage_after") or [],
                 "stopped_because": r.get("stopped_because")}
        selected = [ids.index(c) for c in r.get("selected") or []]
    else:
        saved = r.get("greedy_sinr") or {}
        selected = list(range(len(ids)))
    target = saved.get("target")
    if target is None:
        target = _recorded(run, "coverage_target")
    return Defaults(scenario_id, ids, selected, float(target), _recorded(run, "interference_activity"),
                    _recorded(run, "coverage_threshold"), [float(v) for v in saved.get("coverage_after") or []],
                    saved.get("stopped_because"), dict(run.manifest.get("overrides_for_sensitivity") or {}))


def overrides_of(d: Defaults, *, interference_activity: float, coverage_threshold: float, target: float) -> dict:
    """The values that differ from the recorded ones: a sensitivity case (threshold, target, load)."""
    chosen = {"interference_activity": float(interference_activity), "coverage_threshold": float(coverage_threshold),
              "coverage_target": float(target)}
    recorded = {"interference_activity": d.interference_activity, "coverage_threshold": d.coverage_threshold,
                "coverage_target": d.target}
    return {k: v for k, v in chosen.items() if v != recorded[k]}


def todays_values(recorded: dict, now: dict) -> dict:
    """Radio parameters whose value today (configs/) differs from the run's record: {name: {recorded, today}}.
    A re-evaluation computes with today's values (bns.simulation.experiment.radio_inputs), so these are named."""
    out = {}
    for k in parameter_changes(recorded, now)["values"]:
        out[k] = {"recorded": (recorded.get(k) or {}).get("value"), "today": (now.get(k) or {}).get("value")}
    return out


def reevaluation_classification(run, d: Defaults, overrides: dict, selection, today: dict | None = None
                                ) -> cl.Classification:
    """The classification of a re-evaluation: the run's own when nothing changed; a changed threshold, target or load
    makes it a sensitivity analysis (never better than the run: a custom or unrecorded configuration stays so); a
    selection other than the recorded one is manual placement among the run's candidates. Radio values that differ
    today from the run's record (`today`, todays_values) make it a custom experiment and are named as deviations."""
    rec = run.classification
    placement = rec.placement if sorted(selection) == sorted(d.selected) else cl.MANUAL_PLACEMENT
    if not overrides and not today:
        return replace(rec, placement=placement) if placement != rec.placement else rec
    if today:
        config = cl.NOT_RECORDED if rec.configuration == cl.NOT_RECORDED else cl.CUSTOM
    else:
        config = rec.configuration if rec.configuration in (cl.CUSTOM, cl.NOT_RECORDED) else cl.SENSITIVITY
    devs = tuple(rec.deviations) + tuple(f"{k} = {v:g}" for k, v in overrides.items()) + tuple(
        f"{k}: today's value {v['today']} (the run recorded {v['recorded']})" for k, v in (today or {}).items())
    return cl.Classification(config, rec.dataset, rec.validation, devs, rec.validation_scope, placement)


def parameter_changes(recorded: dict, now: dict) -> dict:
    """Radio parameters whose value changed since the run (its results may then not reproduce), apart from those
    whose approval state alone changed (the numbers stay the run's)."""
    values, states = [], []
    for k, v in recorded.items():
        n = now.get(k)
        if n is None or n.get("value") != v.get("value"):
            values.append(k)
        elif n != v:
            states.append(k)
    return {"values": sorted(values), "states": sorted(states)}


def compare_summaries(recorded: dict, reevaluated: dict) -> dict:
    """Every recorded number against the re-evaluated one, compared exactly (JSON keeps floats exactly)."""
    compared, differing = {}, []
    for k, v in recorded.items():
        if isinstance(v, bool) or not isinstance(v, (int, float, list)):
            continue
        now = reevaluated.get(k)
        compared[k] = {"recorded": v, "reevaluated": now}
        if now != v:
            differing.append(k)
    return {"exact": bool(compared) and not differing, "compared": compared, "differing": differing}


def reproduce(root, run, scenario_id: str, stacks: Stacks | None = None) -> dict:
    """Re-evaluate the recorded selection with the run's recorded values from the cache and compare it with the
    recorded final network (PlanningError when a trace is missing). `stacks`: already loaded for this scenario."""
    s = stacks if stacks is not None else load_stacks(root, run, scenario_id)
    d = defaults(run, scenario_id)
    net = evaluate(s, tuple(d.selected), interference_activity=d.interference_activity,
                   coverage_threshold=d.coverage_threshold)
    recorded = run.scenario_summary(scenario_id) or {}
    out = compare_summaries({k: v for k, v in recorded.items() if k in net.summary}, net.summary)
    params = run.manifest.get("radio_parameters") or {}
    return {"scenario": scenario_id, **out, "selected": d.selected_ids,
            "parameters": parameter_changes(params, s.experiment.system.status_report(list(params)))}


# ---------------------------------------------------------------- automatic planning of a design (workspace)
class TracesMissing(PlanningError):
    """Some path gains the planning needs are not in the cache: nothing is traced here."""

    def __init__(self, missing: int, jobs: int, carrier: str):
        super().__init__(f"{missing} of {jobs} path gains of {carrier} are not in the cache; simulate the stations "
                         "first (automatic planning reads the cache only).")
        self.missing, self.jobs, self.carrier = missing, jobs, carrier


@dataclass(frozen=True)
class DesignPlan:
    """The SINR greedy over a design's stations (bns.app.workspace.greedy): a heuristic over these stations only,
    never a minimum site count."""

    carrier_id: str
    candidates: list[str]               # station ids that transmit on the carrier (every station switched on)
    selected: list[str]                 # in selection order
    coverage_after: list[float]
    target: float
    target_reached: bool
    stopped_because: str
    steps: list[dict]                   # {step, before, coverage_with: {station id: coverage}}
    degrading_additions: list[dict]     # {step, candidate (station id), change}
    traces: int
    # the greedy path and its backward elimination (bns.optimization.greedy); `selected` is the pruned selection
    added: list[str] = field(default_factory=list)              # every addition, in order (station ids)
    coverage_added: list[float] = field(default_factory=list)   # network coverage after each addition
    stalls: list[dict] = field(default_factory=list)            # {step, candidate (station id), change}
    pruned: list[dict] = field(default_factory=list)            # {candidate, coverage_after_removal, coverage_without}


def _every(stations):
    return [replace(s, enabled=True) for s in stations]


def plan_available(stations, carrier_id: str) -> bool:
    """Automatic planning is offered when more than one station transmits on the carrier once all are switched on
    (app/views/workspace.py:1329)."""
    return len(ws.transmitting(_every(stations), carrier_id)) > 1


def design_trace_status(ctx, stations, carrier: dict, carriers, cache):
    """The traces the planning needs (a ws.TraceStatus): every station's sectors on the carrier and on the carriers
    overlapping it."""
    network_carriers = list(carriers or [])
    if not any(c["id"] == carrier["id"] for c in network_carriers):
        network_carriers.append(carrier)
    js = ws.evaluation_jobs(ws.jobs(ctx, _every(stations), network_carriers), network_carriers, carrier["id"])
    return ws.trace_status({carrier["id"]: js}, cache)[carrier["id"]]


def plan_design(ctx, stations, carrier: dict, radio, cache, *, target: float, carriers=None,
                max_sites: int | None = None) -> DesignPlan:
    """The workspace's automatic planning (app/views/workspace.py:1325-1351): the interference-aware greedy over every
    station of the design, from the path-gain cache only. TracesMissing when a trace is not cached."""
    cid = carrier["id"]
    if not plan_available(stations, cid):
        raise PlanningError("Automatic planning needs more than one station transmitting on the carrier.")
    status = design_trace_status(ctx, stations, carrier, carriers, cache)
    if not status.complete:
        raise TracesMissing(status.missing, status.jobs, cid)
    try:
        g = ws.greedy(ctx, stations, carrier, radio, cache.get, target=target, max_sites=max_sites, carriers=carriers)
    except ws.MissingTraces as exc:                 # an entry left the cache between the check and the reading
        raise TracesMissing(max(status.missing, 1), status.jobs, cid) from exc
    ids = [s.station_id for s in stations]
    site_station = [i for i, _ in ws.transmitting(_every(stations), cid)]   # network site -> station index
    steps = [{"step": e["step"], "before": e["before"],
              "coverage_with": {ids[site_station[k]]: v for k, v in e["coverage_with"].items()}}
             for e in g.evaluations]
    # ws.greedy maps `selected` and `degrading_additions` to station indices; the path fields (added, stalls,
    # pruned) keep the network's site numbering and are mapped here through site_station
    def station(k):
        return ids[site_station[k]]
    return DesignPlan(cid, [ids[i] for i in site_station], [ids[i] for i in g.selected], list(g.coverage_after),
                      float(target), g.target_reached, g.stopped_because, steps,
                      [{**d, "candidate": ids[d["candidate"]]} for d in g.degrading_additions], status.jobs,
                      [station(k) for k in g.added], list(g.coverage_added),
                      [{**x, "candidate": station(x["candidate"])} for x in g.stalls],
                      [{**x, "candidate": station(x["candidate"]),
                        "coverage_without": {station(k): v for k, v in x["coverage_without"].items()}}
                       for x in g.pruned])


def plan_patch(stations, carrier_id: str, selected_ids) -> dict[str, dict[str, bool]]:
    """What keeping a plan changes: {station id: {carrier id: on}} for every station that transmits the planned
    carrier once switched on (the plan's candidates), on exactly when selected. Nothing else is part of a plan."""
    candidates = [v.station_id for _, v in ws.transmitting(_every(stations), carrier_id)]
    unknown = [i for i in selected_ids if i not in candidates]
    if unknown:
        raise PlanningError(f"Not stations of the design on {carrier_id}: {', '.join(map(str, unknown))}.")
    keep = set(selected_ids)
    return {sid: {carrier_id: sid in keep} for sid in candidates}


def _switch(station, carrier_id: str, on: bool, carrier_ids: list[str]):
    """The station with only this carrier switched on or off (other carriers as they are)."""
    if (ws.on_carrier(station, carrier_id) is not None) == on:
        return station
    if station.carriers is None:
        # every selected carrier with the station's values: made explicit with exactly those values first
        station = ws.with_carriers(station, list(dict.fromkeys([*carrier_ids, carrier_id])))
        if not station.enabled:                       # it transmitted nothing: its other carriers stay off
            station = replace(station, carriers=tuple(replace(e, enabled=False) for e in station.carriers))
    elif not any(e.carrier_id == carrier_id for e in station.carriers):
        raise PlanningError(f"{station.station_id} has no carrier {carrier_id}.")
    elif not station.enabled:                         # a switched-off station: only the planned carrier comes on
        station = replace(station, carriers=tuple(replace(e, enabled=False) for e in station.carriers))
    carriers = tuple(replace(e, enabled=on) if e.carrier_id == carrier_id else e for e in station.carriers)
    return replace(station, enabled=station.enabled or on, carriers=carriers,
                   origin=ws.PLAN if station.origin != ws.MANUAL else station.origin)


def apply_plan(stations, patch: dict[str, dict[str, bool]], carriers) -> list:
    """The design's stations with a kept plan applied (app/views/workspace.py:1350-1351, per carrier): only the
    patched carriers' on/off change, on the patched stations; every other station and carrier is unchanged.
    `carriers` are the experiment's carriers (what an all-carrier station transmits when made explicit). Applied to
    the current design, so edits made after the plan are kept."""
    known = {s.station_id for s in stations}
    unknown = [sid for sid in patch if sid not in known]
    if unknown:
        raise PlanningError(f"Not stations of the design: {', '.join(map(str, unknown))}.")
    ids = [c["id"] for c in carriers or []]
    out = []
    for s in stations:
        for cid, on in (patch.get(s.station_id) or {}).items():
            s = _switch(s, cid, bool(on), ids)
        out.append(s)
    return out


# ---------------------------------------------------------------- the genetic algorithm (Phase 5, P11)
def genetic(s: Stacks, target: float, *, interference_activity: float | None = None,
            coverage_threshold: float | None = None, **params):
    """(greedy, genetic) on a plan's cached stacks: the SINR greedy (greedy()) and the genetic algorithm seeded with
    it (bns.optimization.genetic), both with exactly the coverage function of evaluate(). `params` go to
    genetic_site_selection (seed, population, generations, ...). Heuristics, no optimality guarantee."""
    from bns.optimization.genetic import genetic_site_selection

    def coverage_of(sel):
        return evaluate(s, sel, interference_activity=interference_activity,
                        coverage_threshold=coverage_threshold).radio.summary["coverage_fraction"]

    n_sites = int(s.sector_site.max()) + 1
    g = greedy(s, target, interference_activity=interference_activity, coverage_threshold=coverage_threshold)
    return g, genetic_site_selection(coverage_of, n_sites, target, greedy_selection=g.selected, **params)


def design_coverage(ctx, stations, carrier: dict, radio, cache, carriers):
    """(coverage_of, number of candidates, candidate -> station index) for a design's stations on a carrier: the
    network function bns.app.workspace.greedy evaluates (every station a candidate, switched-off ones included;
    the other carriers' overlapping power interferes). TracesMissing when a trace is not cached."""
    cid = carrier["id"]
    status = design_trace_status(ctx, stations, carrier, carriers, cache)
    if not status.complete:
        raise TracesMissing(status.missing, status.jobs, cid)
    every = _every(stations)
    _, _, stack, sector_site, loss, inputs, site_station = ws._network_inputs(ctx, every, carrier, radio, cache.get)
    _, external = ws.other_carriers(ctx, every, carrier, carriers, radio, cache.get)

    def coverage_of(selection):
        keep = np.isin(sector_site, selection)
        remap = {site: k for k, site in enumerate(sorted(selection))}
        sub = replace(inputs, tx_power_dbm=inputs.tx_power_dbm[keep])
        return network(stack[keep], np.array([remap[i] for i in sector_site[keep]]), ctx.exp.outdoor, sub,
                       loss[keep], external).radio.summary["coverage_fraction"]

    return coverage_of, len(site_station), list(site_station)


def genetic_design(ctx, stations, carrier: dict, radio, cache, *, target: float, carriers=None, **params):
    """(DesignPlan of the greedy, genetic result) over a design's stations from the cache only (plan_design, then the
    genetic algorithm seeded with its selection on the same coverage function). Indices of the genetic result are
    candidates (stations transmitting on the carrier once switched on, design_coverage)."""
    from bns.optimization.genetic import genetic_site_selection

    plan = plan_design(ctx, stations, carrier, radio, cache, target=target, carriers=carriers)
    coverage_of, n, site_station = design_coverage(ctx, stations, carrier, radio, cache, carriers)
    ids = [s.station_id for s in stations]
    candidate_of = {ids[site_station[k]]: k for k in range(n)}
    seed_sel = [candidate_of[i] for i in plan.selected]
    return plan, genetic_site_selection(coverage_of, n, target, greedy_selection=seed_sel, **params)


def genetic_classification(rec: cl.Classification, params: dict) -> cl.Classification:
    """A selection by the genetic algorithm departs from the approved site selection (the SINR greedy): a custom
    experiment with the algorithm and its seed as a deviation, never the research baseline (an unrecorded
    configuration stays unrecorded)."""
    config = cl.NOT_RECORDED if rec.configuration == cl.NOT_RECORDED else cl.CUSTOM
    shown = ", ".join(f"{k} {v}" for k, v in params.items() if k in ("seed", "population", "generations",
                                                                     "penalty_per_point"))
    devs = tuple(rec.deviations) + (f"site selection by a genetic algorithm ({shown})",)
    return cl.Classification(config, rec.dataset, rec.validation, devs, rec.validation_scope,
                             rec.placement or cl.AUTOMATIC_PLACEMENT)


def keep_plan(stations, carrier_id: str, selected_ids, carriers) -> list:
    """The stations with the plan kept: plan_patch applied by apply_plan."""
    return apply_plan(stations, plan_patch(stations, carrier_id, selected_ids), carriers)
