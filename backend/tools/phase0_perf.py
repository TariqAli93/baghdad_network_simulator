"""Phase 0 baseline timings of the data paths the studio API will call (development PC, warm file cache).

  uv run python backend/tools/phase0_perf.py [--out docs/web-studio/phase0-perf.json]

Each measurement is the median of 5 repetitions after one warm-up, in milliseconds. These are
measurements of the existing code, not targets for the new application.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import time
from pathlib import Path

from fastapi.testclient import TestClient

from bns.app import experiments as xp
from bns.app import results
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT
from bns.simulation.cache import PathGainCache
from bns_studio.main import create_app
from bns_studio.migration.discover import discover

ROOT = PROJECT_ROOT


def timed(fn, n=5) -> dict:
    fn()
    samples = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t) * 1000)
    return {"median_ms": round(statistics.median(samples), 2), "min_ms": round(min(samples), 2),
            "max_ms": round(max(samples), 2), "n": n}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    out: dict = {"date": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "machine": platform.processor(),
                 "python": platform.python_version()}

    runs = results.list_runs(ROOT)
    out["list_runs"] = {**timed(lambda: results.list_runs(ROOT)), "runs": len(runs)}
    ws_run = next(r for r in runs if r.is_workspace)
    sid = ws_run.scenarios[0]["id"] if isinstance(ws_run.scenarios[0], dict) else ws_run.scenarios[0]
    out["load_run_and_layer"] = {**timed(lambda: results.load_run(ws_run.path).layer(sid, "sinr_db")),
                                 "run": ws_run.path.name, "shape": list(ws_run.layer(sid, "sinr_db").shape)}

    exp = xp.load(ROOT, "demo-research-baseline-network")
    t = time.perf_counter()
    ctx = xp.context(ROOT, exp)
    out["experiment_context_cold_ms"] = round((time.perf_counter() - t) * 1000, 1)
    stations = xp.stations(exp)
    carrier = next(c for c in exp.carriers if c["id"] == "lte_1800")
    cache = PathGainCache(ROOT / "data" / "cache" / "pathgain")
    radio = xp.radio(exp)
    design = ws.jobs(ctx, stations, [carrier])
    out["trace_status"] = {**timed(lambda: ws.trace_status(design, cache)), "jobs": len(design["lte_1800"])}
    if ws.trace_status(design, cache)["lte_1800"].complete:
        out["re_evaluation_from_cache"] = {
            **timed(lambda: ws.evaluate(ctx, stations, carrier, radio, cache.get, carriers=exp.carriers)),
            "experiment": exp.experiment_id, "carrier": "lte_1800", "stations": len(stations),
            "outdoor_cells": int(ctx.exp.outdoor.sum())}
    else:
        out["re_evaluation_from_cache"] = "not measured: the demonstration's 1.8 GHz traces are not all cached"

    out["inventory"] = timed(lambda: discover(ROOT), n=3)
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8600") as c:
        out["api_health"] = timed(lambda: c.get("/api/v1/health"), n=20)
        out["api_jobs_list"] = timed(lambda: c.get("/api/v1/jobs"), n=10)
    print(json.dumps(out, indent=1))
    if args.out:
        args.out.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
