"""Compare MATLAB results of a cross-check case with the Sionna values it was exported with.

    uv run python scripts/compare_matlab.py validation/matlab/<case>

Needs matlab_results.csv (written by run_case.m on a machine with MATLAB). Writes
comparison.md and comparison.json into the case folder, only when the results are complete (one
finite value or an unreached mark per receiver and frequency), name this package (package_sha256,
written by run_case.m of packages exported since 2026-11-29) and no comparison exists yet: recorded
evidence is never overwritten. Results of an older package without the checksum are compared and
printed, never recorded.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bns.validation import matlab_case as mc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("case", type=Path)
    args = parser.parse_args()
    results = args.case / "matlab_results.csv"
    if not results.exists():
        print(f"No {results}: run run_case.m in MATLAB first. Nothing has been verified.")
        return 1
    spec = json.loads((args.case / "case.json").read_text(encoding="utf-8"))
    rx = mc.read_receivers(args.case)
    checksum = mc.package_checksum(args.case)
    try:
        rows = mc.read_results(results.read_text(encoding="utf-8"), spec, rx, package=checksum)
        out, lines = mc.compare(spec, rx, rows)
        body = json.dumps(out, indent=2, allow_nan=False)
    except ValueError as exc:
        print(f"REFUSED {exc} Nothing has been recorded.")
        return 1
    print("\n".join(lines))
    if mc.results_package(rows) != checksum:
        print("NOT RECORDED: the results do not name this package (package_sha256); compared only.")
        return 1
    existing = [n for n in ("comparison.md", "comparison.json") if (args.case / n).exists()]
    if existing:
        print(f"NOT RECORDED: {', '.join(existing)} exist; recorded evidence is never overwritten.")
        return 1
    with open(args.case / "comparison.md", "x", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(args.case / "comparison.json", "x", encoding="utf-8") as f:
        f.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
