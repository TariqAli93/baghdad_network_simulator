"""Phase 4 closure (read-only): why each run the studio refuses to open as an experiment is refused, and what the
legacy Streamlit workspace did with the same run, so that no refusal is an unintended compatibility regression.

For every run bns.app.reopen.from_run refuses: its kind, whether configs/invalidated_runs.yaml invalidates it,
whether the legacy page offered it (app/views/workspace.py saved_runs: multi_site and site_plan runs that are not
invalid) and what the legacy core path (ws.stations_from_run with the same profile mapping) produces.

    uv run python backend/tools/phase4_refusal_check.py [--out docs/web-studio/phase4-refusal-check.json]
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    from bns.app import experiments as xp
    from bns.app import reopen, results
    from bns.app import workspace as ws

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "web-studio" / "phase4-refusal-check.json")
    args = ap.parse_args()
    listed = {r.path.name: r for r in results.list_runs(ROOT)}
    manifests = sorted(p.parent for p in ROOT.glob("outputs/runs/*/*/manifest.json"))
    rows = []
    for folder in manifests:
        run = listed.get(folder.name)
        if run is None:                                    # no summary.json: results cannot load it
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            rows.append({"run_id": folder.name, "kind": manifest.get("kind"), "studio": "refused",
                         "studio_code": "not_a_network" if manifest.get("kind") not in ("multi_site", "site_plan")
                         else "unreadable", "invalidated": None, "legacy_offered": False,
                         "legacy_core": "not listed by bns.app.results.list_runs (no summary.json)"})
            continue
        try:
            reopen.from_run(ROOT, run, "check")
            continue                                       # opens exactly: not a refusal
        except reopen.Refused as exc:
            code, message = exc.code, str(exc)
        offered = run.kind in ("multi_site", "site_plan") and not run.invalid
        try:
            p = reopen.run_profile(ROOT, run.manifest)
            e = xp.Experiment.new("check", **p, radio={}, carriers=[], stations=[])
            stations, check = ws.stations_from_run(xp.context(ROOT, e), run.manifest, run.summary)
            legacy = (f"{len(stations)} stations, job keys {check.get('identical')}/{check.get('recorded')}, "
                      f"exact {check.get('exact')}")
        except Exception as exc:                           # noqa: BLE001 - recorded
            legacy = f"raises {type(exc).__name__}: {exc}"
        rows.append({"run_id": run.path.name, "kind": run.kind, "studio": "refused", "studio_code": code,
                     "studio_reason": message, "invalidated": bool(run.invalid),
                     "invalid_reason": run.invalid if isinstance(run.invalid, str) else None,
                     "legacy_offered": offered, "legacy_core": legacy})
    regressions = [r for r in rows if r["legacy_offered"]]
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                            text=True, check=False).stdout.strip()
    record = {"check": "phase 4 closure: refused reopenings vs the legacy workspace (read-only)",
              "rule": "a refusal is a regression only if the legacy page offered the run for opening",
              "recorded_utc": datetime.now(UTC).isoformat(), "commit": commit, "python": platform.python_version(),
              "refused": len(rows), "offered_by_legacy": len(regressions),
              "by_code": {c: sum(1 for r in rows if r["studio_code"] == c)
                          for c in sorted({r["studio_code"] for r in rows})},
              "runs": rows}
    args.out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(rows)} refused; offered by the legacy page: {len(regressions)}; by code {record['by_code']}")
    for r in rows:
        print(f"  {r['run_id'][-46:]}: {r['studio_code']}; invalidated {r['invalidated']}; legacy offered "
              f"{r['legacy_offered']}; legacy core {r['legacy_core'][:70]}")
    return 1 if regressions else 0


if __name__ == "__main__":
    sys.exit(main())
