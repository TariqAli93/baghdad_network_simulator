"""Phase 4 closure: independent ray-tracing reproducibility (real tracing into a TEMPORARY cache; nothing in the
repository is written).

The regression check (phase4_regression_check.py) evaluates recorded runs again from the STORED path gain: it shows
the evaluation code reproduces the results, not that tracing again gives the same path gain. This tool traces a
sample of recorded jobs again with the real engine (bns.simulation.propagation.compute, isolated workers, CPU) into a
temporary cache and compares each new path-gain map with the stored one: bit-identical, or the largest difference in
dB over cells where both have a path. Rays start on a deterministic lattice and only diffraction is random (seeded by
the profile), so on the same machine and engine versions the maps are expected to be identical.

    uv run python backend/tools/phase4_retrace_check.py [--run RUN_ID] [--jobs 3]
        [--out docs/web-studio/phase4-retrace-check.json]
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RUN = ("multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-1sites-ws-"
               "20261128T031824Z")


def main() -> int:
    from bns import runtime

    runtime.init()
    from bns.app import experiments as xp
    from bns.app import results
    from bns.app import workspace as ws
    from bns.simulation import propagation as prop
    from bns.simulation.cache import PathGainCache

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", default=DEFAULT_RUN, help="a workspace run whose traces are cached")
    ap.add_argument("--jobs", type=int, default=3, help="how many of its jobs to trace again")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "web-studio" / "phase4-retrace-check.json")
    args = ap.parse_args()

    run = next(r for r in results.list_runs(ROOT) if r.path.name == args.run)
    experiment = xp.Experiment.from_dict(run.manifest["experiment"]["config"])
    ctx = xp.context(ROOT, experiment)
    stations = xp.stations(experiment)
    requested = [sc["id"] for sc in run.manifest.get("scenarios") or []]
    carriers = [c for c in experiment.carriers if c["id"] in set(requested)]
    jobs = [sj.job for js in ws.jobs(ctx, stations, carriers).values() for sj in js]
    recorded = {j["key"] for j in run.manifest.get("jobs") or []}
    if not {j.key() for j in jobs} <= recorded:
        print("the rebuilt jobs are not the run's recorded jobs", file=sys.stderr)
        return 1
    sample = jobs[: args.jobs]
    stored = PathGainCache(ROOT / "data" / "cache" / "pathgain")
    tmp = Path(tempfile.mkdtemp(prefix="bns-retrace-"))
    fresh_cache = PathGainCache(tmp / "pathgain")
    t0 = time.perf_counter()
    attempts: list[dict] = []
    prop.compute(sample, fresh_cache, work_dir=tmp / "work", batch_size=1, on_attempt=attempts.append)
    seconds = time.perf_counter() - t0
    rows = []
    for job in sample:
        old, old_meta = stored.get(job.key())
        new, new_meta = fresh_cache.get(job.key())
        old, new = np.asarray(old), np.asarray(new)
        identical = old.shape == new.shape and old.dtype == new.dtype and np.array_equal(old, new, equal_nan=True)
        both = (old > 0) & (new > 0)
        diff_db = (np.abs(10 * np.log10(new[both]) - 10 * np.log10(old[both])) if both.any() else np.zeros(0))
        rows.append({"key": job.key(), "shape": list(old.shape), "identical": bool(identical),
                     "cells_with_path_stored": int((old > 0).sum()), "cells_with_path_traced": int((new > 0).sum()),
                     "max_abs_diff_db": float(diff_db.max()) if diff_db.size else 0.0,
                     "median_abs_diff_db": float(np.median(diff_db)) if diff_db.size else 0.0,
                     "p95_abs_diff_db": float(np.percentile(diff_db, 95)) if diff_db.size else 0.0,
                     "p99_abs_diff_db": float(np.percentile(diff_db, 99)) if diff_db.size else 0.0,
                     "share_cells_over_0_1_db": float((diff_db > 0.1).mean()) if diff_db.size else 0.0,
                     "share_cells_over_1_db": float((diff_db > 1.0).mean()) if diff_db.size else 0.0,
                     "cells_path_only_in_one": int(((old > 0) != (new > 0)).sum()),
                     "stored_versions": old_meta.get("versions") or old_meta.get("engine"),
                     "traced_versions": new_meta.get("versions") or new_meta.get("engine"),
                     "trace_seconds": new_meta.get("seconds")})
    # what the differences do to the run's results: the same evaluation (ws.evaluate, as run_workspace.py) on the
    # stored and on the newly traced path gain, when the sample holds every job of the run
    impact = None
    if len(sample) == len(jobs):
        radio = xp.radio(experiment)
        network = [c for c in experiment.carriers if c.get("selected", True) or c["id"] in set(requested)]

        def summary(cache):
            memo = {}

            def load(key):
                if key not in memo:
                    memo[key] = cache.get(key)
                return memo[key]
            return {c["id"]: ws.evaluate(ctx, stations, c, radio, load, network).summary for c in carriers}

        a, b = summary(stored), summary(fresh_cache)
        impact = {cid: {k: {"stored": a[cid][k], "retraced": b[cid][k]}
                        for k in a[cid] if isinstance(a[cid][k], (int, float)) and not isinstance(a[cid][k], bool)
                        and a[cid][k] != b[cid].get(k)} for cid in a}
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                            text=True, check=False).stdout.strip()
    record = {"check": "phase 4 closure: independent ray-tracing reproducibility (re-trace vs stored path gain)",
              "distinction": "phase4-regression-check re-evaluates stored path gain (evaluation code); this check "
                             "traces again (engine and job definition): different evidence",
              "recorded_utc": datetime.now(UTC).isoformat(), "commit": commit, "python": platform.python_version(),
              "platform": platform.platform(), "run": args.run, "jobs_traced": len(sample),
              "wall_seconds": round(seconds, 1), "attempts": attempts, "jobs": rows,
              "result_impact": impact,
              "all_identical": all(r["identical"] for r in rows)}
    args.out.write_text(json.dumps(record, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    for r in rows:
        print(f"{r['key'][:16]}  identical {r['identical']}  |diff| median {r['median_abs_diff_db']:.2g} "
              f"p95 {r['p95_abs_diff_db']:.2g} p99 {r['p99_abs_diff_db']:.2g} max {r['max_abs_diff_db']:.3g} dB; "
              f">1 dB {100 * r['share_cells_over_1_db']:.2f} % of cells; "
              f"path in one only {r['cells_path_only_in_one']}")
    print("result impact (values that differ):", json.dumps(impact, default=str)[:900])
    print(f"{len(sample)} jobs traced again in {seconds:.1f} s; all identical: {record['all_identical']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
