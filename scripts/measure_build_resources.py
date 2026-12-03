"""Measure what a scene build needs: peak memory, time and disk of scripts/build_dataset.py on existing snapshots.

  uv run python scripts/measure_build_resources.py --out FILE.json AREA [AREA ...]

Each AREA (a configured study area whose snapshot is on this computer) is built into its own temporary workspace
(BNS_WORKSPACE under the system temp folder: a copy of the snapshot and the area's entry), never into the repository
or the user's workspace. The build runs as its own process; its peak resident memory (with any child process) is
sampled every 50 ms with psutil, and the snapshot's size and building count are recorded beside it. Scene builds have
no resource check yet (bns.app.resources covers runs only); these measurements are what one would be based on.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]

from bns.geospatial.study_area import area_entries  # noqa: E402
from bns.storage import for_root  # noqa: E402


def peak_rss(proc: subprocess.Popen) -> tuple[int, float]:
    p = psutil.Process(proc.pid)
    peak, t0 = 0, time.perf_counter()
    while proc.poll() is None:
        try:
            rss = p.memory_info().rss + sum(c.memory_info().rss for c in p.children(recursive=True))
            peak = max(peak, rss)
        except psutil.Error:
            pass
        time.sleep(0.05)
    return peak, time.perf_counter() - t0


def folder_bytes(folder: Path) -> int:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())


def measure(area: str, entries: dict) -> dict:
    entry = entries[area]
    snap = entry.get("snapshot") or area
    legacy = for_root(ROOT)
    src = legacy.find_raw("osm", f"{snap}.json")
    with tempfile.TemporaryDirectory(prefix="bns-build-measure-") as tmp:
        ws = Path(tmp) / "workspace"
        (ws / "raw" / "osm").mkdir(parents=True)
        (ws / "study_areas").mkdir(parents=True)
        for suffix in (".json", ".meta.json"):
            shutil.copy2(src.parent / f"{snap}{suffix}", ws / "raw" / "osm" / f"{snap}{suffix}")
        research = yaml.safe_load((ROOT / "configs" / "study_area.yaml").read_text(encoding="utf-8"))["areas"]
        if area not in research:
            (ws / "study_areas" / "study_area.yaml").write_text(
                yaml.safe_dump({"areas": {area: entry}}, sort_keys=False), encoding="utf-8")
        env = {**os.environ, "BNS_WORKSPACE": str(ws)}
        proc = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "build_dataset.py"), "--area", area],
                                cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        peak, seconds = peak_rss(proc)
        err = proc.stderr.read().decode("utf-8", "replace")[-500:] if proc.stderr else ""
        elements = json.loads(src.read_text(encoding="utf-8")).get("elements", [])
        return {"area": area, "exit_code": proc.returncode, "snapshot_bytes": src.stat().st_size,
                "osm_buildings": sum(1 for e in elements if "building" in (e.get("tags") or {})),
                "receiver_area_m": entry.get("receiver_area_m"), "margin_m": entry.get("margin_m"),
                "peak_rss_bytes": peak, "seconds": round(seconds, 2),
                "output_bytes": folder_bytes(ws / "scenes") + folder_bytes(ws / "datasets") if proc.returncode == 0
                else None, "stderr_tail": err if proc.returncode else None}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("areas", nargs="+")
    args = ap.parse_args()
    entries = area_entries(for_root(ROOT).area_configs)
    results = []
    for area in args.areas:
        r = measure(area, entries)
        print(json.dumps(r), flush=True)
        results.append(r)
    machine = {"cpu": os.cpu_count(), "memory_total_bytes": psutil.virtual_memory().total}
    args.out.write_text(json.dumps({"machine": machine, "builds": results}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
