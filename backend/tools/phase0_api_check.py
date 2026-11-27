"""Phase 0 gate: a real simulation started through the studio API, compared with the same request run
from the command line (scripts/run_workspace.py, the legacy path).

  uv run python backend/tools/phase0_api_check.py --port 8600 [--out docs/web-studio/phase0-api-check.json]

1. Builds a one-station configuration from the demonstration experiment (research-baseline radio values,
   preview profile, 1.8 GHz) with a sector bearing that the path-gain cache does not hold yet, so the run
   must trace (checked before starting; refuses if nothing is missing).
2. POST /api/v1/jobs with that configuration; follows GET /api/v1/jobs/{id} until it ends.
3. Runs the same request through scripts/run_workspace.py directly (now served from the cache) and
   compares both runs' summary.json and network.npz arrays: they must be identical.
Nothing is saved in outputs/experiments; both runs are ordinary immutable run folders.
"""

from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
import time
import urllib.request
from dataclasses import replace
from pathlib import Path

import numpy as np

from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT
from bns.simulation.cache import PathGainCache

ROOT = PROJECT_ROOT
CARRIER = "lte_1800"


def configuration() -> tuple[dict, int]:
    base = xp.load(ROOT, "demo-research-baseline-network")
    exp = copy.deepcopy(base.to_dict())
    exp.update(experiment_id="phase0-api-check", name="Phase 0 API integration check (2026-11-28)",
               profile="preview", cell_size_m=25.0, rays_per_site=100_000_000, origin={}, notes=(
                   "Web studio Phase 0: one station, preview profile; sector-1 bearing chosen so the run traces."))
    for c in exp["carriers"]:
        c["selected"] = c["id"] == CARRIER
    cache = PathGainCache(ROOT / "data" / "cache" / "pathgain")
    station = ws.Station.from_dict(exp["stations"][0])
    for bearing in (7.0, 11.0, 13.0, 17.0, 19.0, 23.0):        # the first one not traced yet
        candidate = replace(station, azimuth_deg=bearing)
        exp["stations"] = [{**exp["stations"][0], "azimuth_deg": bearing}]
        ctx = xp.context(ROOT, xp.Experiment.from_dict(exp))
        status = ws.trace_status(ws.jobs(ctx, [candidate], [c for c in exp["carriers"] if c["selected"]]), cache)
        missing = len(status[CARRIER].missing_keys)
        if missing:
            return exp, missing
    raise SystemExit("every candidate bearing is already cached; nothing would be traced")


def api(port: int, method: str, path: str, body: dict | None = None, token: str = "") -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"content-type": "application/json", "x-csrf-token": token})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def follow(port: int, job_id: str) -> dict:
    seen = None
    while True:
        job = api(port, "GET", f"/api/v1/jobs/{job_id}")
        line = (job["execution"], job["done"], job["total"], job["evaluating"])
        if line != seen:
            print(f"  {time.strftime('%H:%M:%S')} {job['execution']} {job['done']}/{job['total']} "
                  f"committed={job['committed']} retries={job['retries']} evaluating={job['evaluating']}", flush=True)
            seen = line
        if job["execution"] != "Running":
            return job
        time.sleep(1.0)


def compare(a: Path, b: Path) -> dict:
    sa, sb = (json.loads((p / "summary.json").read_text(encoding="utf-8")) for p in (a, b))
    na, nb = np.load(a / "network.npz"), np.load(b / "network.npz")
    arrays = {k: bool(np.array_equal(na[k], nb[k], equal_nan=True)) for k in na.files}
    net_a, net_b = sa["results"][CARRIER]["network"], sb["results"][CARRIER]["network"]
    return {"arrays_compared": len(arrays), "arrays_identical": all(arrays.values()) and set(na.files) == set(nb.files),
            "different_arrays": sorted(k for k, same in arrays.items() if not same),
            "network_summary_identical": net_a == net_b,
            "coverage_fraction": net_a["coverage_fraction"], "sinr_db_median": net_a["sinr_db_median"],
            "rate_p5_bps": net_a["rate_p5_bps"]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8600)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    exp, missing = configuration()
    print(f"configuration: bearing {exp['stations'][0]['azimuth_deg']}°, {missing} trace(s) missing from the cache")
    health = api(args.port, "GET", "/api/v1/health")
    token = api(args.port, "GET", "/api/v1/session")["csrf_token"]
    t0 = time.time()
    job = api(args.port, "POST", "/api/v1/jobs", {"experiment": exp, "carriers": [CARRIER]}, token)
    print(f"job {job['job_id']} accepted (HTTP 202)")
    job = follow(args.port, job["job_id"])
    api_seconds = time.time() - t0
    if job["execution"] != "Completed":
        print(json.dumps(job, indent=1)[:4000])
        return 1
    run_api = next(ROOT.glob(f"outputs/runs/*/{job['output_run']}"))

    folder = ROOT / "outputs" / "studio" / "phase0" / time.strftime("%Y%m%dT%H%M%S")
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps({"experiment": exp, "carriers": [CARRIER], "coverage_target": None},
                                                ensure_ascii=False), encoding="utf-8")
    t1 = time.time()
    argv = [sys.executable, str(ROOT / "scripts" / "run_workspace.py"), "--request", str(folder / "run.json"),
            "--cancel-file", str(folder / "cancel")]
    cli = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                         check=False)
    cli_seconds = time.time() - t1
    (folder / "log.txt").write_text(cli.stdout + cli.stderr, encoding="utf-8")
    out_line = [ln for ln in cli.stdout.splitlines() if ln.startswith("OUTPUT ")]
    if cli.returncode != 0 or not out_line:
        print(cli.stdout[-3000:], cli.stderr[-3000:])
        return 1
    run_cli = Path(out_line[-1][len("OUTPUT "):].strip())
    workload = [json.loads(ln[len("WORKLOAD "):]) for ln in cli.stdout.splitlines() if ln.startswith("WORKLOAD ")]
    result = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "engine": health["engine"], "carrier": CARRIER,
        "bearing_deg": exp["stations"][0]["azimuth_deg"], "missing_before": missing,
        "api": {"job_id": job["job_id"], "run": run_api.name, "attempts": job["attempts"],
                "seconds": round(api_seconds, 1)},
        "cli": {"run": run_cli.name, "workload": workload[-1] if workload else None, "seconds": round(cli_seconds, 1)},
        "comparison": compare(run_api, run_cli),
    }
    print(json.dumps(result, indent=1, ensure_ascii=False))
    if args.out:
        args.out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if result["comparison"]["arrays_identical"] and result["comparison"]["network_summary_identical"] else 1


if __name__ == "__main__":
    sys.exit(main())
