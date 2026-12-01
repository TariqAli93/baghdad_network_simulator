"""Objective planning on the current scene's verified path-gain cache.

No new traces are generated here. Preliminary metrics use a deterministic subset of the same
outdoor receiver grid; finalist metrics use every cell at the experiment's recorded fidelity.
The existing radio/network functions account for co-channel and overlapping-carrier interference.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from bns.analysis import link_budget as lb
from bns.app import workspace as ws
from bns.core.units import dbm_to_watt
from bns.optimization import objectives
from bns.simulation.network import network


class CacheMissing(RuntimeError):
    def __init__(self, missing, jobs):
        super().__init__(f"{missing} of {jobs} candidate path gains missing; trace the candidate network first")
        self.missing, self.jobs = missing, jobs


def evaluate_factory(ctx, stations, carriers, radio, cache, stride, cancelled):
    every = [replace(s, enabled=True) for s in stations]
    all_jobs = ws.jobs(ctx, every, carriers)
    keys = sorted({sj.job.key() for js in all_jobs.values() for sj in js})
    missing = 0
    for key in keys:
        if cancelled():
            raise objectives.Cancelled()
        missing += not cache.has(key)
    if missing:
        raise CacheMissing(missing, len(keys))

    tables = {}
    for c in carriers:
        if cancelled():
            raise objectives.Cancelled()
        if not ws.transmitting(every, c["id"]):
            continue
        _, _, stack, sites, loss, inputs, station_of = ws._network_inputs(ctx, every, c, radio, cache.get)
        indices = np.asarray(station_of)[sites]
        tables[c["id"]] = (stack, indices, loss, inputs)

    mask = np.asarray(ctx.exp.outdoor, dtype=bool)
    if not mask.any():
        raise ValueError("The receiver grid has no outdoor cells")
    flat = np.flatnonzero(mask.ravel())
    sample = flat[::stride]

    def evaluate(selection, coarse):
        cells = sample if coarse else flat
        outdoor = np.ones((1, len(cells)), dtype=bool)
        chosen = {}
        powers = {}
        for c in carriers:
            cid = c["id"]
            if cid not in tables:
                continue
            stack, indices, loss, inputs = tables[cid]
            keep = np.isin(indices, selection)
            if not keep.any():
                continue
            gain = stack[keep].reshape(int(keep.sum()), -1)[:, cells][:, None, :]
            extra = loss[keep].reshape(int(keep.sum()), -1)[:, cells][:, None, :]
            sub = replace(inputs, tx_power_dbm=inputs.tx_power_dbm[keep])
            _, remap = np.unique(indices[keep], return_inverse=True)
            dbm = lb.received_power_dbm(sub.tx_power_dbm, gain, rx_gain_dbi=sub.rx_gain_dbi, extra_loss_db=extra)
            finite = np.isfinite(dbm)
            powers[cid] = np.where(finite, dbm_to_watt(np.where(finite, dbm, 0.0)), 0.0).sum(axis=0)
            chosen[cid] = gain, remap, extra, sub
        bands = []
        for c in carriers:
            cid = c["id"]
            if cid not in chosen:
                bands.append({"carrier": cid, "coverage": 0.0, "sinr_p5_db": None,
                              "rate_median_bps": 0.0, "spectral_efficiency": 0.0})
                continue
            gain, remap, extra, sub = chosen[cid]
            external = np.zeros(outdoor.shape)
            for other in carriers:
                if other["id"] != cid and other["id"] in powers:
                    external += ws.overlap(c, other) * powers[other["id"]]
            result = network(gain, remap, outdoor, sub, extra, external)
            s = result.summary
            bands.append({"carrier": cid, "coverage": s["coverage_fraction"],
                          "sinr_p5_db": s["sinr_db_p5"], "rate_median_bps": s["rate_median_bps"],
                          "spectral_efficiency": s["rate_median_bps"] / c["bandwidth_hz"]})
        # Require all selected carriers to be served: worst-carrier metrics are explicit, not an average hiding a gap.
        return {"coverage": min(b["coverage"] for b in bands),
                "sinr_p5_db": (None if any(b["sinr_p5_db"] is None for b in bands) else
                               min(b["sinr_p5_db"] for b in bands)),
                "rate_median_bps": min(b["rate_median_bps"] for b in bands),
                "spectral_efficiency": min(b["spectral_efficiency"] for b in bands),
                "outdoor_cells": len(cells), "per_carrier": bands}

    return lambda sel: evaluate(sel, True), lambda sel: evaluate(sel, False), len(keys)
