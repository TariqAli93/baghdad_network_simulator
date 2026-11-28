"""Prepare the MATLAB cross-check package from a saved TR 38.901 validation run (no MATLAB here).

    uv run python scripts/export_matlab_case.py VALIDATION_RUN_DIR [--scenario UMa] [--per-class 100]

Writes validation/matlab/<case>/ with:
  scene.stl            buildings + ground, scene coordinates in metres (x east, y north, z up)
  case.json            transmitter, frequencies, materials, mechanisms, engine settings
  receivers.csv        receiver points (cell centres) with the Sionna path gain per band and LOS class
  run_case.m           MATLAB script: SBR ray tracing at the same points, writes matlab_results.csv
  README.md            how to run it and what differs between the two engines
Compare afterwards with scripts/compare_matlab.py. Nothing is claimed verified until that has run.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bns.validation.matlab_case import export_case

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", type=Path)
    parser.add_argument("--scenario", default="UMa")
    parser.add_argument("--per-class", type=int, default=100)
    args = parser.parse_args()
    out = export_case(ROOT, args.run.resolve(), ROOT / "validation" / "matlab", args.scenario, args.per_class)
    count = json.loads((out / "case.json").read_text(encoding="utf-8"))["receivers"]["count"]
    print(f"OUTPUT {out} ({count} receivers)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
