"""Phase 4 evidence, "open a saved run as an experiment" (read-only): nothing in the repository is written but the
output file.

For every run folder of the repository that has a manifest (outputs/runs/*/*/manifest.json, all four manifest
generations as the importer reads them: bns.app.results.Run, bns_studio.migration.discover.generation), the core's
bns.app.reopen.from_run either rebuilds an experiment configuration whose propagation job keys equal the run's recorded
job keys exactly, or refuses with the reason. Never approximated. For each rebuilt configuration the tool also checks,
on the configuration as the Studio would save it (bns_studio.services.experiments.normalized, read back through
bns.app.experiments):

- the job keys again (bns.app.reopen.reproduced_jobs in the context the configuration loads itself);
- the Studio's validation of the design (bns_studio.services.design.parse): errors and warning codes;
- for workspace runs, whether bns.app.workspace.evaluation_from_run accepts the reopened design for every carrier the
  run simulated (the Studio then shows the run's recorded arrays as the design's current result without traces).

    uv run python backend/tools/phase4_reopen_check.py [--out docs/web-studio/phase4-reopen-check.json]
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def check(root: Path) -> dict:
    from bns.app import experiments as xp
    from bns.app import reopen as ro
    from bns.app import results
    from bns.app import workspace as ws
    from bns_studio.migration.discover import generation
    from bns_studio.services import design as dz
    from bns_studio.services import experiments as store

    invalid = results.invalidated(root)
    rows = []
    for mpath in sorted(root.glob("outputs/runs/*/*/manifest.json")):
        folder = mpath.parent
        t0 = time.perf_counter()
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        summary_path = folder / "summary.json"
        summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {}
        run = results.Run(folder, manifest, summary, invalid.get(manifest.get("run_id", folder.name)))
        row = {"run_id": folder.name, "mode_folder": folder.parent.name, "generation": generation(manifest),
               "kind": run.kind, "invalid": run.invalid is not None,
               "recorded_jobs": sum(1 for j in manifest.get("jobs") or [] if isinstance(j, dict) and j.get("key"))}
        try:
            e, found = ro.from_run(root, run, f"Opened from {folder.name[-24:]}", context=dz.context)
        except ro.Refused as exc:
            row.update(outcome="refused", code=exc.code, reason=dz.relative(root, str(exc)),
                       values={k: v for k, v in exc.values.items()})
            row["seconds"] = round(time.perf_counter() - t0, 3)
            rows.append(row)
            continue
        # the configuration as the Studio saves it, read back
        saved = xp.Experiment.from_dict(json.loads(json.dumps(store.normalized(e.to_dict()), ensure_ascii=False)))
        ctx = dz.context(root, saved)
        again = ro.reproduced_jobs(ctx, saved, manifest)
        recorded = [j["key"] for j in manifest["jobs"] if isinstance(j, dict) and j.get("key")]
        design, errors, notes = dz.parse(root, saved.to_dict())
        row.update(outcome="reopened", exact=sorted(again) == sorted(recorded), reproduced_jobs=len(again),
                   identical=len(set(again) & set(recorded)), requested=found["requested"], rule=found["rule"],
                   radio_sources=found["radio"]["sources"],
                   radio_differs_from_baseline=found["radio"]["differs_from_baseline"],
                   radio_from_today=found["radio"]["from_today"],
                   stations=len(saved.stations), enabled_stations=sum(1 for s in saved.stations if s.get("enabled")),
                   carriers=[c["id"] for c in saved.carriers if c.get("selected", True)],
                   profile=saved.profile, backend=saved.backend,
                   studio_errors=[i.code for i in errors], studio_notes=[i.code for i in notes])
        if manifest.get("source") == "workspace" and design is not None:
            ok = 0
            for cid in found["requested"]:
                c = design.carrier(cid)
                ev = ws.evaluation_from_run(ctx, design.stations, c, design.radio, folder, design.network(cid)) \
                    if c is not None else None
                ok += ev is not None
            row["evaluation_from_run"] = {"carriers": len(found["requested"]), "accepted": ok}
        row["seconds"] = round(time.perf_counter() - t0, 3)
        rows.append(row)

    by_generation: dict[str, dict] = {}
    for r in rows:
        g = by_generation.setdefault(r["generation"], {"runs": 0, "reopened_exact": 0, "refused": 0,
                                                       "refusals": Counter(), "kinds": Counter()})
        g["runs"] += 1
        g["kinds"][r["kind"]] += 1
        if r["outcome"] == "reopened" and r["exact"]:
            g["reopened_exact"] += 1
        elif r["outcome"] == "refused":
            g["refused"] += 1
            g["refusals"][r["code"]] += 1
    for g in by_generation.values():
        g["refusals"], g["kinds"] = dict(g["refusals"]), dict(g["kinds"])
    reopened = [r for r in rows if r["outcome"] == "reopened"]
    workspace = [r for r in reopened if "evaluation_from_run" in r]
    return {
        "check": "phase 4: open a saved run as an experiment (read-only)",
        "rule": "bns.app.reopen.from_run rebuilds a configuration whose job keys equal the run's recorded job keys "
                "exactly, or refuses with the reason; never approximated",
        "recorded_utc": datetime.now(UTC).isoformat(), "commit": commit(), "python": platform.python_version(),
        "platform": platform.platform(),
        "totals": {"runs_with_manifest": len(rows), "reopened_exact": sum(1 for r in reopened if r["exact"]),
                   "reopened_not_exact": sum(1 for r in reopened if not r["exact"]),
                   "refused": sum(1 for r in rows if r["outcome"] == "refused"),
                   "job_keys_compared": sum(r["recorded_jobs"] for r in reopened),
                   "studio_valid": sum(1 for r in reopened if not r["studio_errors"]),
                   "workspace_runs_shown_from_their_arrays": sum(
                       1 for r in workspace
                       if r["evaluation_from_run"]["accepted"] == r["evaluation_from_run"]["carriers"]),
                   "workspace_runs_reopened": len(workspace),
                   "radio_values_from_todays_baseline": sum(len(r["radio_from_today"]) for r in reopened),
                   "runs_with_radio_differing_from_todays_baseline": sum(
                       1 for r in reopened if r["radio_differs_from_baseline"])},
        "by_generation": by_generation,
        "refusal_reasons": sorted({(r["code"], r["reason"]) for r in rows if r["outcome"] == "refused"}),
        "runs": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "web-studio" / "phase4-reopen-check.json")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "backend"))
    t0 = time.perf_counter()
    out = check(ROOT)
    out["seconds"] = round(time.perf_counter() - t0, 1)
    out["refusal_reasons"] = [list(x) for x in out["refusal_reasons"]]
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    t = out["totals"]
    print(f"{t['runs_with_manifest']} runs: {t['reopened_exact']} reopened exactly, {t['refused']} refused, "
          f"{t['reopened_not_exact']} not exact ({out['seconds']} s) -> {args.out}")
    return 0 if t["reopened_not_exact"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
