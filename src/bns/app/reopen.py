"""A saved run opened as an experiment (no UI code).

Moved out of the legacy page (app/views/workspace.py: from_run, the carrier merge of apply_experiment, the first-run
choice of init_state; docs/web-studio/legacy-parity.md, "Logic in UI to move into bns"):

    run_profile      the run -> experiment mapping: dataset, profile (custom when the run changed the cell size or
                     the ray count), backend, cell size, rays and receiver height
    run_radio        the radio values the run used, each with its source: a workspace run's design, the run's
                     overrides, the values it recorded, or (only where it recorded none) today's research baseline
    merged_carriers  the carrier list an experiment is opened with: one row per preset (its edited row if any, else
                     the preset itself, switched off when the experiment lists carriers and leaves it out), then the
                     added carriers
    run_request      the carriers a run of a configuration involves, exactly as scripts/run_workspace.py builds them:
                     the network (every selected carrier and the requested ones), the simulated carriers (requested and
                     with a transmitting station) and the traced carriers (simulated ones and those overlapping them)
    reproduced_jobs  the propagation job keys the configuration reproduces of a run
    from_run         the experiment of a run, or Refused with the reason
    first_run        the run the workspace opens on first start

The rule: an experiment opened from a run reproduces the run's recorded job keys exactly; otherwise the run is refused
with the reason, never approximated. Manifests are read as recorded (the four generations: workspace runs with their
exact design in experiment.config, script runs with sites and sector antennas): sector yaws are converted to compass
bearings (runs before 2026-11-27 recorded yaw 0/120/240, never reinterpreted), a recorded gas treatment ("omitted" in
runs before 2026-11-27) is kept as recorded, never recomputed.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from bns.analysis import classification
from bns.app import carriers as ca
from bns.app import experiments as xp
from bns.app import results
from bns.app import workspace as ws
from bns.geospatial import sites
from bns.propagation.engine_settings import before_diffracted_ray_correction
from bns.simulation import experiment as ex

REOPENABLE = ("multi_site", "site_plan")
GRID_OVERRIDES = ("rx_height_m", "cell_size_m", "rays_per_site")


class Refused(ValueError):
    """A run that cannot be opened as an experiment. `code` and `values` let an interface word the reason; the
    message is the English diagnostic.

    not_a_network         not a multi-site run or site plan (single-site and engine-experiment runs)
    no_area               the manifest records no study area
    dataset_unavailable   its dataset cannot be loaded here (area not configured, scene not built)
    sectors_unsupported   its sector antennas cannot be described by a station (none, or not evenly spaced)
    building_missing      a site's building is not in the dataset
    monument              a site stands on a monument, memorial or artwork (never a transmitter site)
    no_jobs               the manifest records no propagation job keys: nothing to verify the design against
    jobs_differ           the rebuilt configuration does not reproduce the recorded job keys
    """

    def __init__(self, code: str, message: str, **values):
        super().__init__(message)
        self.code, self.values = code, values


@dataclass(frozen=True)
class RunRequest:
    network: list[dict]
    simulated: list[dict]
    traced: list[dict]


RADIO_FIELDS = ("coverage_threshold", "interference_activity", "noise_figure_db", "rain_rate_mm_h")


# ---------------------------------------------------------------- mapping
def run_radio(ctx: ws.Context, manifest: dict) -> tuple[ws.RadioSettings, dict]:
    """The radio values a run used, and where each comes from (never relabelled: the run keeps its own classification):

        experiment        a workspace run's recorded design (experiment.config.radio)
        override          the run's overrides (or sensitivity overrides)
        recorded          the value the run recorded (radio_parameters; the rain rate of its atmosphere)
        baseline today    the run recorded none: today's research-baseline value (configs/), flagged

    with the fields that differ from today's research baseline (the reopened design is then classified by bns as a
    custom experiment or a sensitivity case) and those taken from today's baseline."""
    base = ws.RadioSettings.baseline(ctx)
    config_radio = ((manifest.get("experiment") or {}).get("config") or {}).get("radio") \
        if manifest.get("source") == "workspace" else None
    values, sources = {}, {}
    if isinstance(config_radio, dict) and all(k in config_radio for k in RADIO_FIELDS):
        values = {k: float(config_radio[k]) for k in RADIO_FIELDS}
        sources = {k: "experiment" for k in RADIO_FIELDS}
    else:
        overrides = {**(manifest.get("overrides_for_sensitivity") or {}), **(manifest.get("overrides") or {})}
        params = manifest.get("radio_parameters") or {}
        atm = manifest.get("atmosphere") if isinstance(manifest.get("atmosphere"), dict) else {}
        for k in RADIO_FIELDS:
            recorded = None
            if k == "rain_rate_mm_h":
                recorded = atm.get("rain_rate_mm_h", (atm.get("baseline") or {}).get("rain_rate_mm_h"))
            elif isinstance(params.get(k), dict):
                recorded = params[k].get("value")
            if k in overrides:
                values[k], sources[k] = float(overrides[k]), "override"
            elif recorded is not None:
                values[k], sources[k] = float(recorded), "recorded"
            else:
                values[k], sources[k] = float(getattr(base, k)), "baseline today"
    differs = [k for k in RADIO_FIELDS if not np.isclose(values[k], float(getattr(base, k)), rtol=0, atol=1e-9)]
    # optional received-power threshold: only what the run recorded; runs before it existed have none
    overrides = {**(manifest.get("overrides_for_sensitivity") or {}), **(manifest.get("overrides") or {})}
    rx = (config_radio or {}).get("rx_power_threshold_dbm") if isinstance(config_radio, dict) else None
    rx = overrides.get("rx_power_threshold_dbm", rx)
    if rx is not None:
        values["rx_power_threshold_dbm"] = float(rx)
        sources["rx_power_threshold_dbm"] = "experiment" if isinstance(config_radio, dict) else "override"
        if base.rx_power_threshold_dbm is None or not np.isclose(float(rx), base.rx_power_threshold_dbm,
                                                                  rtol=0, atol=1e-9):
            differs.append("rx_power_threshold_dbm")
    return ws.RadioSettings(**values), {"sources": sources, "differs_from_baseline": differs,
                                        "from_today": [k for k in RADIO_FIELDS if sources[k] == "baseline today"]}


def run_profile(root: Path, manifest: dict) -> dict:
    """Dataset and simulation settings of the experiment a run is opened as: its area and variant, its profile
    (custom when the run changed the cell size or the ray count), backend, and the cell size, rays and receiver height
    it used (the profile's research-baseline values where it changed none)."""
    s = ws.run_settings(manifest)
    base = ex.baseline_values(root, s["profile"])
    o = s["overrides"]
    custom = "cell_size_m" in o or "rays_per_site" in o
    return {"area": s["area"], "variant": s["variant"], "profile": "custom" if custom else s["profile"],
            "backend": s["backend"], "cell_size_m": float(o.get("cell_size_m", base["cell_size_m"])),
            "rays_per_site": int(o.get("rays_per_site", base["rays_per_site"])),
            "rx_height_m": float(o.get("rx_height_m", base["rx_height_m"]))}


def merged_carriers(saved: list[dict], presets: list[dict]) -> list[dict]:
    """The carriers an experiment is opened with: one row per preset, in the presets' order (its edited row when the
    experiment has one, else the preset, selected only when the experiment lists no carriers at all), then the added
    carriers in their order. A row without a selection flag is selected."""
    rows = [{**c, "selected": c.get("selected", True)} for c in saved or []]
    own: dict[str, dict] = {}
    for c in rows:
        if not c.get("added"):
            own.setdefault(c["preset"], c)
    return [own.get(p["id"], {**p, "selected": not saved}) for p in presets] + [c for c in rows if c.get("added")]


def run_request(carriers: list[dict], stations: list[ws.Station], requested: list[str]) -> RunRequest:
    """The carriers of a run of these carriers (scripts/run_workspace.py): the network transmits on every selected
    carrier and the requested ones; results for the requested carriers a station transmits on; traced are those and
    every network carrier overlapping one of them (its interference is part of the result)."""
    wanted = set(requested)
    network = [c for c in carriers if c.get("selected", True) or c["id"] in wanted]
    simulated = [c for c in network if c["id"] in wanted and ws.transmitting(stations, c["id"])]
    traced = [c for c in network if any(c["id"] == r["id"] or ws.overlap(r, c) > 0 for r in simulated)]
    return RunRequest(network, simulated, traced)


def _workspace(manifest: dict) -> bool:
    return manifest.get("source") == "workspace" and bool(((manifest.get("experiment") or {}).get("config") or {})
                                                         .get("stations"))


def requested(manifest: dict) -> list[str]:
    """The carriers a run simulated (its recorded scenarios)."""
    return [sc["id"] for sc in manifest.get("scenarios") or []]


def reproduced_jobs(ctx: ws.Context, experiment: xp.Experiment, manifest: dict) -> list[str]:
    """The job keys this configuration gives for what the run traced: for a workspace run, the run of the carriers it
    simulated (run_request: the stations as configured, interfering carriers included); for a script run, every
    selected carrier with every station switched on (a site plan traced every candidate)."""
    stations = xp.stations(experiment)
    carriers = experiment.carriers or []
    if _workspace(manifest):
        traced = run_request(carriers, stations, requested(manifest)).traced
    else:
        traced = [c for c in carriers if c.get("selected", True)]
        stations = [replace(s, enabled=True) for s in stations]
    return [sj.job.key() for js in ws.jobs(ctx, stations, traced).values() for sj in js]


def _hosts(manifest: dict) -> list[tuple[str, str]]:
    """(station id, building id) of every rooftop station of the run, in station order (ws.stations_from_run names a
    script run's sites S1..SN)."""
    if _workspace(manifest):
        return [(d.get("station_id", ""), d["building_id"]) for d in manifest["experiment"]["config"]["stations"]
                if d.get("mount", ws.ROOFTOP) == ws.ROOFTOP and d.get("building_id")]
    return [(f"S{n}", site.get("building_id")) for n, site in enumerate(manifest.get("sites") or [], start=1)]


def _rule(manifest: dict) -> str:
    if _workspace(manifest):
        return "the run's carriers as scripts/run_workspace.py traces them"
    return ("selected carriers, every candidate of the plan" if manifest.get("kind") == "site_plan"
            else "selected carriers, every station")


# ---------------------------------------------------------------- from a run
def from_run(root: Path, run: results.Run, name: str, context=xp.context) -> tuple[xp.Experiment, dict]:
    """A new experiment holding a saved run's design (its traces are reused): the run's dataset and settings
    (run_profile), its stations (ws.stations_from_run: a workspace run's exact design; a script run's sites with its
    recorded sector antennas; a site plan's candidates, those not selected for its first carrier switched off), its
    carriers (ws.design_carriers, merged_carriers), its radio values (run_radio, with their sources) and the
    research-baseline template;
    origin opened_from_run. Verified on the configuration as it is stored: refused (Refused) unless it reproduces the
    run's recorded job keys exactly. `context(root, experiment)` loads the dataset (bns.app.experiments.context)."""
    root = Path(root)
    m = run.manifest
    if run.kind not in REOPENABLE:
        raise Refused("not_a_network", f"Not a network design (kind {run.kind}): only multi-site runs and site plans "
                      "open as experiments.", kind=run.kind)
    if not isinstance(m.get("area"), dict) or not m["area"].get("name"):
        raise Refused("no_area", "The manifest records no study area.")
    recorded = [j.get("key") for j in m.get("jobs") or [] if isinstance(j, dict) and j.get("key")]
    if not recorded:
        raise Refused("no_jobs", "The manifest records no propagation job keys: the design cannot be verified.")
    p = run_profile(root, m)
    draft = xp.Experiment.new(name, **p, radio={}, carriers=[], stations=[], origin={"opened_from_run": run.run_id})
    try:
        ctx = context(root, draft)
    except (ex.ExperimentError, OSError, KeyError, ValueError) as exc:
        raise Refused("dataset_unavailable", f"The dataset {p['area']}/{p['variant']} cannot be loaded: {exc}",
                      area=p["area"], variant=p["variant"]) from exc
    for station_id, building_id in _hosts(m):
        b = ctx.building(building_id)
        if b is None:
            raise Refused("building_missing", f"{station_id}: building {building_id} is not in the dataset "
                          f"{p['variant']}.", station=station_id, building=building_id)
        if sites.is_structure_not_building(b.tags or {}):
            raise Refused("monument", f"{station_id} stands on {building_id}, a monument, memorial or artwork: "
                          "never a transmitter site.", station=station_id, building=building_id)
    try:
        stations, _ = ws.stations_from_run(ctx, m, run.summary)
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise Refused("sectors_unsupported", f"The run's stations cannot be described: {exc}") from exc
    presets = ca.presets(root)
    radio, radio_info = run_radio(ctx, m)
    e = replace(draft, radio=asdict(radio), stations=[asdict(s) for s in stations],
                carriers=merged_carriers(ws.design_carriers(m, presets), presets),
                template=asdict(ws.StationTemplate.baseline(ctx)))
    # verify the configuration as it is stored and read back (JSON), in the context it loads itself
    stored = xp.Experiment.from_dict(json.loads(json.dumps(e.to_dict(), ensure_ascii=False)))
    stored_ctx = context(root, stored)
    rebuilt = reproduced_jobs(stored_ctx, stored, m)
    if sorted(rebuilt) != sorted(recorded):
        # a run traced before the diffracted-ray correction (bns.propagation.engine_settings) has its keys under the
        # engine that traced it: the same design, whose maps are not reused (the experiment traces with today's engine)
        before = reproduced_jobs(replace(stored_ctx, engine=before_diffracted_ray_correction(stored_ctx.engine)),
                                 stored, m)
        if sorted(before) == sorted(recorded):
            rebuilt = before
    identical = len(set(rebuilt) & set(recorded))
    if sorted(rebuilt) != sorted(recorded):
        raise Refused("jobs_differ", f"The rebuilt design gives {len(rebuilt)} job keys, {identical} of the run's "
                      f"{len(recorded)} recorded ones: not the run's design.", recorded=len(recorded),
                      reproduced=len(rebuilt), identical=identical)
    return stored, {"recorded": len(recorded), "reproduced": len(rebuilt), "identical": identical, "exact": True,
                    "requested": requested(m), "rule": _rule(m), "radio": radio_info}


# ---------------------------------------------------------------- first start
def first_run(runs: list[results.Run], area: str, variant: str) -> results.Run | None:
    """The run the workspace opens on first start: the newest valid multi-site run of the dataset, a research-baseline
    run on the CPU preferred."""
    mine = [r for r in runs if not r.invalid and r.kind == "multi_site"
            and (r.manifest.get("area") or {}).get("name") == area
            and (r.manifest.get("area") or {}).get("variant") == variant]
    mine.sort(key=lambda r: (r.classification.configuration == classification.BASELINE, r.backend == "cpu",
                             r.manifest.get("created_utc", "")), reverse=True)
    return mine[0] if mine else None
