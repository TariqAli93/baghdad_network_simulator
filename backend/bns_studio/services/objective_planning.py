"""Objective-driven planning requests, scoped to the active project and scene."""
from __future__ import annotations

import random
import re
import threading
from dataclasses import replace

from bns.app import distribution, objective_planning, workspace as ws
from bns.optimization import objectives
from bns_studio.errors import ApiError
from bns_studio.services import design as dz, experiments, planning

_LOCK = threading.Lock()
_ACTIVE: dict[tuple[str, str], threading.Event] = {}


def cancel(project_id, token):
    with _LOCK:
        event = _ACTIVE.get((project_id, token))
        if event:
            event.set()
        return {"cancel_requested": event is not None}


def prepare(base, db, project_id, config, carrier_ids, limit, seed):
    d = dz.design(base, config)
    experiments.require_plan_scope(db, d.experiment.area, project_id=project_id,
                                   experiment_id=d.experiment.experiment_id)
    known = {c["id"] for c in d.selected}
    if not carrier_ids or not set(carrier_ids) <= known or len(set(carrier_ids)) != len(carrier_ids):
        raise ApiError(422, "unknown_carrier", "Choose distinct enabled carriers")
    stations = list(d.stations)
    if len(stations) > 128:
        raise ApiError(422, "candidate_limit", "At most 128 stations per objective search")
    used = {s.building_id for s in stations}
    roofs = [c for c in distribution.eligible_roofs(d.ctx) if c.building_id not in used]
    # Sample only unused roofs, so a draw of occupied buildings cannot exhaust the candidate pool.
    count = min(limit, len(roofs), 128 - len(stations))
    picked = sorted(random.Random(seed).sample(range(len(roofs)), count))
    template = planning._template(d)
    added = []
    for i in picked:
        c = roofs[i]
        c = replace(c, z=c.roof_height_m + template.mast_height_m)
        s = ws.from_candidate(d.ctx, c, template, ws.next_id(stations))
        s = ws.with_carriers(s, carrier_ids)
        stations.append(s)
        added.append(s)
    if not stations:
        raise ApiError(422, "no_eligible_candidates",
                       "No suitable rooftop candidates in this scene. Check building heights and the site rule, "
                       "or provide explicitly configured manual stations.")
    # Dataclass carrier memberships are tuples; the configuration validator expects JSON lists.
    proposal = {**config, "stations": dz.station_dicts(stations)}
    _, errors, _ = dz.parse(base, proposal)
    if errors:
        raise dz.DesignError(errors)
    positions = planning._lonlat(d, [s.x for s in added], [s.y for s in added]) if added else []
    return dz.plain({"stations": dz.station_dicts(added), "eligible_roofs": len(roofs),
                     "positions": [{"id": s.station_id, "lon": lon, "lat": lat}
                                   for s, (lon, lat) in zip(added, positions, strict=True)],
                     "note": "Unscored candidate sites. Trace all candidates before objective search."})


def failed_trace_stations(ctx, candidates, carriers, keys, cache):
    """Resolve failed worker keys against this exact candidate design, not client-supplied station IDs.

    Exclusion is a search constraint, not a modification of the original plan or a replacement
    for a missing propagation map. A now-valid trace must not exclude its station.
    """
    if not keys:
        return {}
    if len(keys) != len(set(keys)) or any(not re.fullmatch(r"[0-9a-f]{64}", k) for k in keys):
        raise ApiError(422, "invalid_failed_trace", "Invalid or duplicate failed trace keys")
    by_key = {}
    for jobs in ws.jobs(ctx, candidates, carriers).values():
        for sj in jobs:
            by_key.setdefault(sj.job.key(), set()).add(candidates[sj.station].station_id)
    if not set(keys) <= set(by_key):
        raise ApiError(422, "invalid_failed_trace", "A failed trace does not belong to this candidate design")
    out = {}
    for key in keys:
        if not cache.has(key):
            for sid in sorted(by_key[key]):
                out.setdefault(sid, []).append(key)
    return out


def run(base, db, project_id, token, config, settings):
    event = threading.Event()
    with _LOCK:
        if _ACTIVE:
            raise ApiError(409, "planning_busy", "Another objective search is running")
        _ACTIVE[(project_id, token)] = event
    try:
        d = dz.design(base, config)
        experiments.require_plan_scope(db, d.experiment.area, project_id=project_id,
                                       experiment_id=d.experiment.experiment_id)
        if not d.selected:
            raise ApiError(422, "unknown_carrier", "Enable at least one network carrier")
        if not d.stations:
            raise ApiError(422, "no_eligible_candidates", "No candidate stations; prepare the scene candidate pool")
        if len(d.stations) > 128 or len(d.selected) > 12:
            raise ApiError(422, "candidate_limit", "At most 128 candidates and 12 enabled carriers per search")
        locked = settings.get('locked_ids', [])
        originals = {s.station_id: s for s in d.stations}
        if len(set(locked)) != len(locked) or not set(locked) <= set(originals):
            raise ApiError(422, 'unknown_locked_station', 'Choose distinct existing stations to lock')
        if any(not originals[sid].enabled for sid in locked):
            raise ApiError(422, 'locked_station_disabled', 'Only enabled stations can be locked into a proposal')
        stations = [replace(s, enabled=True) for s in d.stations]
        eligible = []
        exclusions = []
        for s in stations:
            reasons = []
            building = d.ctx.building(s.building_id) if s.mount == ws.ROOFTOP else None
            if settings["suitable_roofs"] and (building is None or not ws.meets_rule(d.ctx, building)):
                reasons.append("rooftop_rule")
            tx = [ws.on_carrier(s, c["id"]) for c in d.selected]
            tx = [v for v in tx if v is not None]
            if not tx:
                reasons.append("no_enabled_carrier")
            power = settings["max_power_dbm"]
            if power is not None and any(v.tx_power_dbm > power for v in tx):
                reasons.append("power_limit")
            eligible.append(not reasons)
            if reasons:
                exclusions.append({"station": s.station_id, "reasons": reasons})
        invalid_locked = [e for e in exclusions if e['station'] in locked]
        if invalid_locked:
            raise ApiError(422, 'locked_station_constraints', 'Locked stations violate the requested constraints',
                           {'excluded': invalid_locked})
        if not any(eligible):
            raise ApiError(422, "no_eligible_candidates", "No station satisfies the constraints",
                           {"excluded": exclusions})
        # Only eligible stations need cached path gains; preserve their original IDs and settings.
        candidates = [s for s, ok in zip(stations, eligible, strict=True) if ok]
        cache = dz.trace_cache(base)
        rejected = failed_trace_stations(d.ctx, candidates, d.selected, settings.get("failed_trace_keys", []), cache)
        blocked_locked = sorted(set(locked).intersection(rejected))
        if blocked_locked:
            raise ApiError(422, "locked_station_trace_failed",
                           "A locked station has invalid propagation data; unlock it or correct its location/engine",
                           {"stations": blocked_locked, "failed_traces": rejected})
        for sid, keys in rejected.items():
            exclusions.append({"station": sid, "reasons": ["invalid_path_gain"], "trace_keys": keys})
        candidates = [s for s in candidates if s.station_id not in rejected]
        carriers = [c["id"] for c in d.selected]
        missing_carriers = [cid for cid in carriers if not ws.transmitting(candidates, cid)]
        if missing_carriers:
            raise ApiError(422, "no_transmitter", "Some selected carriers have no eligible transmitting candidate",
                           {"carriers": missing_carriers, "excluded": exclusions})
        if len(candidates) < settings["min_sites"]:
            raise ApiError(422, "no_eligible_candidates", "Fewer eligible candidates than the minimum site count",
                           {"eligible": len(candidates), "minimum": settings["min_sites"], "excluded": exclusions})
        if event.is_set():
            raise objectives.Cancelled()
        try:
            preliminary, full, traces = objective_planning.evaluate_factory(
                d.ctx, candidates, d.selected, d.radio, cache, settings["stride"], event.is_set)
        except objective_planning.CacheMissing as exc:
            # A trace-only queued job uses exactly the eligible network and the same scientific inputs.
            # Never save this candidate configuration over the original experiment.
            trace_config = {**config, "carriers": d.carriers, "stations": dz.station_dicts(candidates)}
            raise ApiError(409, "traces_missing", str(exc), {
                "missing": exc.missing, "jobs": exc.jobs, "trace_config": dz.plain(trace_config),
                "carriers": carriers, "excluded": exclusions,
            }) from exc
        opts = {k: settings[k] for k in ("objective", "min_sites", "max_sites", "spacing", "target",
                                         "budget", "finalists", "seed", "weights")}
        result = objectives.search([(s.x, s.y) for s in candidates], [True] * len(candidates),
                                   **opts, preliminary=preliminary, full=full, cancelled=event.is_set,
                                   required=[i for i, s in enumerate(candidates) if s.station_id in locked])
        for p in result["proposals"]:
            selected = {candidates[i].station_id for i in p.pop("selection")}
            p["selected"] = sorted(selected)
            raw = {s["station_id"]: s for s in config["stations"]}
            p["stations"] = [raw[s.station_id] if s.station_id in locked else
                             dz.station_dicts([replace(s, enabled=s.station_id in selected)])[0] for s in stations]
            p["locked_ids"] = list(locked)
        if event.is_set():
            raise objectives.Cancelled()
        return dz.plain({**result, "excluded": exclusions, "settings": settings, "trace_keys": traces,
                         "area": d.experiment.area, "variant": d.experiment.variant,
                         "scene_fingerprint": d.ctx.scene_fingerprint,
                         "preliminary_source": "subsampled cached ray-traced path gains",
                         "full_source": "full recorded grid, cached ray-traced path gains; no new tracing",
                         "constraints_note": "Coverage is worst selected carrier; SINR is worst outdoor P5; "
                                             "rate is worst median Shannon bound. No global optimality guarantee."})
    except objectives.Cancelled as exc:
        raise ApiError(409, "planning_cancelled", "Optimization cancelled") from exc
    except ws.MissingTraces as exc:
        raise ApiError(409, "traces_missing", str(exc)) from exc
    except ValueError as exc:
        raise ApiError(422, "invalid_planning_constraints", str(exc)) from exc
    finally:
        with _LOCK:
            _ACTIVE.pop((project_id, token), None)
