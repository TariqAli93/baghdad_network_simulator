"""Phase 3 gate: the run started from the Vue interface against the same request run by the command line.

    uv run python backend/tools/phase3_gate_compare.py [--record outputs/studio/phase3-gate/vue-run.json]

Reads the record the Playwright gate test wrote (frontend/tests/e2e/studio-gate.spec.ts: the job and its run), copies
the job's stored request (outputs/app_runs/workspace/<id>/run.json, exactly what the run process received), runs
`scripts/run_workspace.py --request <copy>` and compares the two run folders: every array of network.npz (names,
dtypes, shapes, bytes), the summary values, and the recorded job keys. The CLI run finds the traces the Vue run
committed in the path-gain cache (0 to trace), so the arrays are expected to be bit-identical: same traces, same code
path. Writes compare.json next to the record.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def sha(a: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--record", type=Path, default=ROOT / "outputs" / "studio" / "phase3-gate" / "vue-run.json")
    args = parser.parse_args()
    record = json.loads(args.record.read_text(encoding="utf-8"))
    final = record["final"]
    folder = Path(final["legacy_folder"])
    folder = folder if folder.is_absolute() else ROOT / folder
    out_dir = args.record.parent
    request = out_dir / "cli-request.json"
    shutil.copyfile(folder / "run.json", request)

    t0 = time.perf_counter()
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_workspace.py"), "--request", str(request)],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    wall = time.perf_counter() - t0
    (out_dir / "cli-log.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    lines = proc.stdout.splitlines()
    output = next((ln.split(" ", 1)[1].strip() for ln in lines if ln.startswith("OUTPUT ")), None)
    workload = next((json.loads(ln.split(" ", 1)[1]) for ln in lines if ln.startswith("WORKLOAD ")), None)
    if proc.returncode != 0 or output is None:
        print(proc.stdout[-3000:], proc.stderr[-3000:])
        return 1
    vue_run = next((ROOT / "outputs" / "runs").glob(f"*/{final['output_run']}"))
    cli_run = Path(output)

    with np.load(vue_run / "network.npz") as a, np.load(cli_run / "network.npz") as b:
        names_a, names_b = sorted(a.files), sorted(b.files)
        arrays = []
        for name in names_a:
            x = a[name]
            y = b[name] if name in names_b else None
            arrays.append({"name": name, "dtype": str(x.dtype), "shape": list(x.shape), "sha256_vue": sha(x),
                           "sha256_cli": sha(y) if y is not None else None,
                           "identical": y is not None and x.dtype == y.dtype and x.shape == y.shape
                           and x.tobytes() == y.tobytes()})
    sa = json.loads((vue_run / "summary.json").read_text(encoding="utf-8"))
    sb = json.loads((cli_run / "summary.json").read_text(encoding="utf-8"))
    ma = json.loads((vue_run / "manifest.json").read_text(encoding="utf-8"))
    mb = json.loads((cli_run / "manifest.json").read_text(encoding="utf-8"))
    keys_a = sorted(j["key"] for j in ma["jobs"])
    keys_b = sorted(j["key"] for j in mb["jobs"])
    result = {
        "vue": {"job_id": final["job_id"], "run": vue_run.name, "created_at": final["created_at"],
                "started_at": final["started_at"], "finished_at": final["finished_at"],
                "elapsed_seconds": final["elapsed_seconds"], "attempts": final["attempts"],
                "checkpoints": final["checkpoints"], "ui_seconds_to_run_shown": record.get("ui_seconds_to_run_shown"),
                "bearing_deg": record["bearing_deg"], "experiment_id": record["experiment_id"]},
        "cli": {"run": cli_run.name, "wall_seconds": round(wall, 2), "workload": workload,
                "exit_code": proc.returncode},
        "arrays": arrays,
        "same_array_names": names_a == names_b,
        "all_arrays_identical": names_a == names_b and all(x["identical"] for x in arrays),
        "summary_identical": sa["results"] == sb["results"] and sa.get("generations") == sb.get("generations"),
        "job_keys_identical": keys_a == keys_b, "job_keys": keys_a,
        "classification_identical": ma["classification"] == mb["classification"],
    }
    (out_dir / "compare.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("arrays", "job_keys")}, indent=2))
    print(f"{sum(x['identical'] for x in arrays)} of {len(arrays)} arrays bit-identical")
    return 0 if result["all_arrays_identical"] and result["summary_identical"] else 2


if __name__ == "__main__":
    sys.exit(main())
