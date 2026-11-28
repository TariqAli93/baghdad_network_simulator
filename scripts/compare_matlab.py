"""Compare MATLAB results of a cross-check case with the Sionna values it was exported with.

    uv run python scripts/compare_matlab.py validation/matlab/<case>

Needs matlab_results.csv (written by run_case.m on a machine with MATLAB). Writes
comparison.md and comparison.json into the case folder.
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
    rows = mc.read_results(results.read_text(encoding="utf-8"), spec, rx)
    out, lines = mc.compare(spec, rx, rows)
    (args.case / "comparison.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    (args.case / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
