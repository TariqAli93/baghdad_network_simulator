"""Conservative comparison identity for full-grid cached planning evaluations.

The same scientific inputs must be resolved for both plans. Station configuration is
the experimental variable, not a reason to reject a comparison.
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict

import numpy as np

from bns.app import workspace as ws


def scope(ctx, area, variant, carriers, radio, config_hashes):
    exp = ctx.exp
    mask = np.asarray(exp.outdoor, dtype=np.uint8)
    return {
        "area_revision": [area, variant, ctx.scene_fingerprint],
        "grid": asdict(exp.grid),
        "outdoor_mask": [list(mask.shape), hashlib.sha256(mask.tobytes()).hexdigest()],
        "profile": [exp.profile.name, exp.profile.rays_per_site],
        "engine": ctx.engine,
        "mode": exp.mode,
        "radio": asdict(radio),
        "carriers": sorted(carriers, key=lambda c: c["id"]),
        "research_configuration": config_hashes,
        "metric": "worst selected carrier: outdoor coverage, P5 SINR, median Shannon rate",
    }


def differences(a, b):
    return sorted(k for k in set(a) | set(b) if k not in a or k not in b or a[k] != b[k])


def constraints(ctx, stations, carriers, settings):
    """Report actual violations for the plan, without altering a station or changing research rules."""
    from itertools import combinations
    from math import hypot

    enabled = [s for s in stations if s.enabled]
    out = []
    if not settings:
        return None
    if len(enabled) < settings["min_sites"] or len(enabled) > settings["max_sites"]:
        out.append("station_count")
    if any(hypot(a.x - b.x, a.y - b.y) < settings["spacing"] for a, b in combinations(enabled, 2)):
        out.append("minimum_spacing")
    if settings["suitable_roofs"] and any(s.mount != ws.ROOFTOP or not ws.meets_rule(ctx, ctx.building(s.building_id))
                                         for s in enabled):
        out.append("rooftop_rule")
    cap = settings.get("max_power_dbm")
    if cap is not None and any(v.tx_power_dbm > cap for s in enabled for c in carriers
                               if (v := ws.on_carrier(s, c["id"])) is not None):
        out.append("power_limit")
    return out
