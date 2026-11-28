"""Phase 4 scientific regression (read-only for the repository): every workspace run evaluated again today from its
own recorded configuration and the path-gain cache, exactly as scripts/run_workspace.py evaluates (no tracing), and
written by bns.app.run_record into a TEMPORARY root; its arrays (network.npz) and summary values compared with the
recorded run's.

A run is compared only when today's code rebuilds exactly the job keys the run recorded (otherwise a convention it
predates, e.g. the sector yaw before 2026-11-27, would be reinterpreted: such runs are listed, never compared) and
every trace is in the cache (otherwise listed with the missing count: nothing is traced).

    uv run python backend/tools/phase4_regression_check.py [--out docs/web-studio/phase4-regression-check.json]
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def _numbers(a, b, path: str, out: list[str]) -> int:
    """Compare every number of two JSON values; a key or list length present on one side only is a mismatch
    (nothing is skipped silently); returns how many numbers were compared."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(a.keys() ^ b.keys()):
            out.append(f"{path}.{k}: only {'recorded' if k in a else 'today'}")
        return sum(_numbers(a[k], b[k], f"{path}.{k}", out) for k in a.keys() & b.keys())
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: {len(a)} recorded items vs {len(b)} today")
            return 0
        return sum(_numbers(x, y, f"{path}[{i}]", out) for i, (x, y) in enumerate(zip(a, b, strict=True)))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        if not (a == b or (isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b))):
            out.append(f"{path}: {a} vs {b}")
        return 1
    return 0


# summary fields today's run record writes that runs recorded before them lack (record format, not values)
FIELDS_ADDED = {"other_carriers": "836d031 (mixed-generation networks)",
                "transmitting_stations": "836d031 (mixed-generation networks)"}


def _structural(message: str) -> bool:
    """A key or list present on one side only (not a differing value)."""
    return message.endswith(("only today", "only recorded")) or " recorded items vs " in message


def check_run(run, tmp_root: Path) -> dict:
    from bns.app import experiments as xp
    from bns.app import run_record
    from bns.app import workspace as ws
    from bns.simulation.cache import PathGainCache

    m = run.manifest
    config = (m.get("experiment") or {}).get("config")
    if not config:
        return {"status": "no_recorded_configuration"}
    experiment = xp.Experiment.from_dict(config)
    ctx = xp.context(ROOT, experiment)
    stations, radio = xp.stations(experiment), xp.radio(experiment)
    requested = [sc["id"] for sc in m.get("scenarios") or []]
    network = [c for c in experiment.carriers if c.get("selected", True) or c["id"] in set(requested)]
    carriers = [c for c in network if c["id"] in set(requested) and ws.transmitting(stations, c["id"])]
    traced = [c for c in network if any(c["id"] == r["id"] or ws.overlap(r, c) > 0 for r in carriers)]
    design = ws.jobs(ctx, stations, traced)
    rebuilt = [sj.job.key() for js in design.values() for sj in js]
    recorded = [j["key"] for j in m.get("jobs") or [] if isinstance(j, dict) and j.get("key")]
    if sorted(rebuilt) != sorted(recorded):
        return {"status": "jobs_differ", "recorded": len(recorded), "rebuilt": len(rebuilt),
                "identical": len(set(rebuilt) & set(recorded))}
    cache = PathGainCache(ROOT / "data" / "cache" / "pathgain")
    missing = [k for k in set(rebuilt) if not cache.has(k)]
    if missing:
        return {"status": "traces_missing", "missing": len(missing), "jobs": len(set(rebuilt))}
    memo: dict = {}

    def load(key):
        if key not in memo:
            memo[key] = cache.get(key)
        return memo[key]

    summary = json.loads((run.path / "summary.json").read_text(encoding="utf-8"))
    targets = {cid: ((r or {}).get("greedy_sinr") or {}).get("target")
               for cid, r in (summary.get("results") or {}).items()}
    target = next((t for t in targets.values() if isinstance(t, (int, float))), None)
    if target is None:
        return {"status": "no_recorded_target"}
    evaluations = {c["id"]: ws.evaluate(ctx, stations, c, radio, load, network) for c in carriers}
    more = {c["id"]: run_record.extras(ctx, stations, c, radio, load, target, network) for c in carriers}
    out = run_record.write(tmp_root, ctx, experiment.to_dict(), stations, carriers, radio, evaluations, more,
                           network_carriers=network, job_records=[], workload={}, target=target, timing={},
                           versions={})
    with np.load(run.path / "network.npz") as z_old, np.load(Path(out) / "network.npz") as z_new:
        old, new = {k: z_old[k] for k in z_old.files}, {k: z_new[k] for k in z_new.files}
    differing = [k for k in old.keys() & new.keys()
                 if not (old[k].shape == new[k].shape and old[k].dtype == new[k].dtype
                         and np.array_equal(old[k], new[k], equal_nan=old[k].dtype.kind == "f"))]
    fresh = json.loads((Path(out) / "summary.json").read_text(encoding="utf-8"))
    mismatches: list[str] = []
    compared = _numbers(summary.get("results") or {}, fresh.get("results") or {}, "results", mismatches)
    return {"status": "compared", "arrays": len(old.keys() & new.keys()), "arrays_differing": differing,
            "arrays_only_recorded": sorted(old.keys() - new.keys()),
            "arrays_only_today": sorted(new.keys() - old.keys()),
            "summary_values": compared, "summary_mismatches": mismatches[:20]}


def main() -> int:
    from bns.app import results

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "web-studio" / "phase4-regression-check.json")
    args = ap.parse_args()
    rows = {}
    for run in results.list_runs(ROOT):
        if run.manifest.get("source") != "workspace":
            continue
        try:                                                # one temporary root per run: folders are named by second
            rows[run.path.name] = check_run(run, Path(tempfile.mkdtemp(prefix="bns-regression-")))
        except Exception as exc:                            # noqa: BLE001 - recorded, never hidden
            rows[run.path.name] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
    status = Counter(r["status"] for r in rows.values())
    compared = [r for r in rows.values() if r["status"] == "compared"]
    totals = {"workspace_runs": len(rows), "by_status": dict(status),
              "arrays_compared": sum(r["arrays"] for r in compared),
              "arrays_differing": sum(len(r["arrays_differing"]) for r in compared),
              "summary_values_compared": sum(r["summary_values"] for r in compared),
              "summary_value_mismatches": sum(1 for r in compared for m in r["summary_mismatches"]
                                              if not _structural(m)),
              "summary_fields_only_on_one_side": sum(1 for r in compared for m in r["summary_mismatches"]
                                                     if _structural(m)),
              "fields_added_since": FIELDS_ADDED}
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                            text=True, check=False).stdout.strip()
    record = {"check": "phase 4: scientific regression of workspace runs (evaluation today vs recorded)",
              "rule": "compared only when today's code rebuilds the recorded job keys exactly and every trace is "
                      "cached; written to a temporary root, never to outputs/runs",
              "recorded_utc": datetime.now(UTC).isoformat(), "commit": commit, "python": platform.python_version(),
              "platform": platform.platform(), "totals": totals, "runs": rows}
    args.out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(totals, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
