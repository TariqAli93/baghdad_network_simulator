"""Phase 5 planning benchmark on this PC (read-only: cached path gain and saved plans only, nothing traced or written
into the repository except the record below).

1. GA vs greedy on the saved site plans: every valid plan (and, labelled, the invalidated ones: an algorithm
   comparison only), bands nr_3500 and nr_28000, at the recorded target and at 1.0: sites, coverage, fitness,
   generations, evaluations, seconds. The GA is seeded with the greedy (seed 42).
2. Scaling: the greedy and the GA on 20, 40 and 80 candidates (time and peak memory, tracemalloc). 80 candidates
   exceed one plan, so the candidates of the three valid plans (three height variants of one area, same grid) are
   pooled: a timing workload, never a planning result. GA with 1 and 4 evaluation threads.
3. Distribution: the eligible roofs, the Poisson-disk pool and the hexagonal distribution of the study district's
   primary dataset (nr_3500 and nr_28000, UMa NLOS, timed), and the cell radius with the suggestion's counts for
   every preset carrier, UMa and UMi, NLOS and LOS (cell_radius).
4. Profile: 50 line-of-sight profiles between eligible roofs and points 100-600 m away.

    uv run python backend/tools/phase5_planning_bench.py [--out docs/web-studio/phase5-planning-bench.json]
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def measured(fn):
    tracemalloc.start()
    t0 = time.perf_counter()
    out = fn()
    seconds = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return out, round(seconds, 3), round(peak / 2**20, 2)


def ga_vs_greedy(runs) -> list[dict]:
    from bns.app import planning

    rows = []
    for run in runs:
        for sid in ("nr_3500", "nr_28000"):
            s = planning.load_stacks(ROOT, run, sid)
            d = planning.defaults(run, sid)
            for target in sorted({d.target, 1.0}):
                (pair, seconds, peak) = measured(lambda s=s, d=d, target=target: planning.genetic(
                    s, target, interference_activity=d.interference_activity,
                    coverage_threshold=d.coverage_threshold, seed=42))
                g, r = pair
                rows.append({"run": run.path.name, "invalid": bool(run.invalid), "band": sid, "target": target,
                             "candidates": len(d.candidate_ids),
                             "greedy": {"sites": len(g.selected), "coverage": g.coverage_after[-1],
                                        "fitness": r.greedy_fitness, "stopped_because": g.stopped_because},
                             "genetic": {"sites": r.sites, "coverage": r.coverage, "fitness": r.fitness,
                                         "generations": r.generations, "evaluations": r.evaluations,
                                         "stopped_because": r.stopped_because},
                             "ga_better": r.fitness < r.greedy_fitness - 1e-12, "seconds_both": seconds,
                             "peak_mib": peak})
    return rows


def pooled(runs, sid: str):
    from bns.app import planning

    parts = [planning.load_stacks(ROOT, r, sid) for r in runs]
    shapes = {p.stack.shape[1:] for p in parts}
    if len(shapes) != 1:
        raise SystemExit(f"the plans' grids differ: {shapes}")
    offset, stack, site, loss = 0, [], [], []
    for p in parts:
        stack.append(p.stack)
        site.append(p.sector_site + offset)
        loss.append(p.loss_db)
        offset += int(p.sector_site.max()) + 1
    return planning.Stacks(parts[0].experiment, parts[0].scenario, np.concatenate(stack), np.concatenate(site),
                           np.concatenate(loss), []), offset


def subset(s, n: int):
    from bns.app import planning

    keep = s.sector_site < n
    return planning.Stacks(s.experiment, s.scenario, s.stack[keep], s.sector_site[keep], s.loss_db[keep], [])


def scaling(runs) -> list[dict]:
    from bns.app import planning
    from bns.optimization.genetic import genetic_site_selection

    rows = []
    for sid in ("nr_3500", "nr_28000"):
        big, total = pooled(runs, sid)
        for n in (20, 40, 80):
            if n > total:
                continue
            s = subset(big, n)
            for target in (0.95, 1.0):
                g, g_s, g_mem = measured(lambda s=s, target=target: planning.greedy(s, target))

                def cov(sel, s=s):
                    return planning.evaluate(s, sel).radio.summary["coverage_fraction"]

                row = {"band": sid, "candidates": n, "target": target, "cells": int(s.experiment.outdoor.sum()),
                       "stack_mib": round(s.stack.nbytes / 2**20, 2),
                       "greedy": {"seconds": g_s, "peak_mib": g_mem, "sites": len(g.selected),
                                  "coverage": g.coverage_after[-1], "evaluations": sum(len(e["coverage_with"])
                                                                                       for e in g.evaluations)}}
                for workers in (1, 4):
                    def run_ga(g=g, target=target, workers=workers, n=n, cov=cov):
                        return genetic_site_selection(cov, n, target, greedy_selection=g.selected, seed=42,
                                                      workers=workers)

                    r, r_s, r_mem = measured(run_ga)
                    row[f"genetic_{workers}_threads"] = {"seconds": r_s, "peak_mib": r_mem, "sites": r.sites,
                                                         "coverage": r.coverage, "fitness": r.fitness,
                                                         "greedy_fitness": r.greedy_fitness,
                                                         "generations": r.generations, "evaluations": r.evaluations}
                rows.append(row)
    return rows


def distribution_and_profile() -> dict:
    from bns.app import distribution as dist
    from bns.geospatial import profile as pf
    from bns_studio.services import design as dz

    sys.path.insert(0, str(ROOT / "backend" / "tests"))
    from studio_data import STUDY_AREA, VARIANT

    e = dz.baseline_config(ROOT, "phase5 bench", STUDY_AREA, VARIANT)
    d = dz.design(ROOT, e.to_dict())
    roofs, roofs_s, roofs_mem = measured(lambda: dist.eligible_roofs(d.ctx))
    pool, pool_s, _ = measured(lambda: dist.candidate_pool(roofs, d.ctx.exp.candidate_rule["min_spacing_m"]))
    out = {"dataset": f"{STUDY_AREA}/{VARIANT}", "eligible_roofs": len(roofs), "eligible_seconds": roofs_s,
           "eligible_peak_mib": roofs_mem, "pool": {"count": pool["count"], "in_range": pool["in_range"],
                                                    "spacing_m": pool["min_spacing_m"], "seconds": pool_s},
           "distribution": []}
    from bns.app import workspace as ws

    template = ws.StationTemplate.baseline(d.ctx)
    for cid in ("nr_3500", "nr_28000"):
        res, sec, mem = measured(lambda cid=cid: dist.distribute(d.ctx, d.carrier(cid), template, [], model="UMa",
                                                                 los=False))
        out["distribution"].append({"carrier": cid, "radius_m": res.radius_m, "spacing_m": res.spacing_m,
                                    "max_path_loss_db": res.radius.max_path_loss_db, "points": len(res.points),
                                    "stations": len(res.stations), "seconds": sec, "peak_mib": mem})
    # the cell radius and the suggestion of every preset carrier, both models, NLOS and LOS (configured radio values)
    out["cell_radius"] = []
    for carrier in ws.preset_carriers(d.ctx):
        for model in ("UMa", "UMi"):
            for los in (False, True):
                res = dist.distribute(d.ctx, carrier, template, [], model=model, los=los)
                open_points = [p for p in res.points if p["roof"] is None]
                out["cell_radius"].append({
                    "carrier": carrier["id"], "frequency_hz": carrier["frequency_hz"], "model": model, "los": los,
                    "radius_m": res.radius_m, "limited": res.radius.limited, "h_bs_m": res.radius.h_bs_m,
                    "max_path_loss_db": res.radius.max_path_loss_db, "eirp_dbm": res.radius.eirp_dbm,
                    "noise_dbm": res.radius.noise_dbm, "threshold_db": res.radius.threshold_db,
                    "points": len(res.points), "stations": len(res.stations), "unplaced": len(open_points),
                    "unplaced_inside_area": sum(1 for p in open_points if p["inside_area"])})
    rng = np.random.default_rng(0)
    buildings = d.ctx.exp.buildings
    times, blocked = [], 0
    for k in range(50):
        r = roofs[k % len(roofs)]
        ang, dist_m = rng.uniform(0, 2 * np.pi), rng.uniform(100, 600)
        t0 = time.perf_counter()
        p = pf.los_profile(buildings, (r.x, r.y, r.z), (r.x + dist_m * np.cos(ang), r.y + dist_m * np.sin(ang), 1.5),
                           3.5e9)
        times.append(time.perf_counter() - t0)
        blocked += not p.los
    out["profile"] = {"profiles": len(times), "buildings_in_scene": len(buildings),
                      "median_ms": round(1000 * float(np.median(times)), 2),
                      "max_ms": round(1000 * float(np.max(times)), 2), "blocked": blocked}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "web-studio" / "phase5-planning-bench.json")
    args = ap.parse_args()
    from bns.app import results

    t0 = time.perf_counter()
    plans = [r for r in results.list_runs(ROOT) if r.kind == "site_plan"]
    valid = [r for r in plans if not r.invalid]
    record = {"check": "phase5-planning-bench", "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
              "commit": subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                                       text=True, check=False).stdout.strip(),
              "python": platform.python_version(), "platform": platform.platform(), "cpu_count": os.cpu_count(),
              "processor": platform.processor(),
              "read_only": "cached path gain and saved plans only; nothing traced",
              "ga_vs_greedy": ga_vs_greedy(plans),
              "scaling": scaling(valid),
              "scaling_note": "40 and 80 candidates pool the three valid plans' candidates (three height variants of "
                              "one area on one grid): a timing workload, not a planning result",
              "distribution_and_profile": distribution_and_profile()}
    record["wall_seconds"] = round(time.perf_counter() - t0, 1)
    args.out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    rows = record["ga_vs_greedy"]
    print(f"GA vs greedy: {len(rows)} cases, GA better in {sum(r['ga_better'] for r in rows)}, never worse: "
          f"{all(r['genetic']['fitness'] <= r['greedy']['fitness'] + 1e-12 for r in rows)}; scaling "
          f"{len(record['scaling'])} rows; {record['wall_seconds']} s -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
