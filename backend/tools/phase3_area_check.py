"""Phase 3 gate for the Study Area screen: a scene built through the studio equals the CLI's build.

  uv run python backend/tools/phase3_area_check.py [--out docs/web-studio/phase3-area-check.json]

On a temporary repository root (copies of configs/*.yaml and scripts/build_dataset.py; the repository is never
written), the snapshot of tahrir_bab_al_sharqi_v2 is imported through the API under a new area name with the same
centre and size, built by the studio, and compared with scripts/build_dataset.py's build of the original area: every
scene file byte for byte, the buildings feature by feature, the quality report and scene metadata key by key, and
the repository's own built scene of the original area (read-only). The procedure is backend/tests/area_build_check.py
(the same code the test test_areas_equivalence.py asserts on). No network, no ray tracing.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from bns.runtime import PROJECT_ROOT

sys.path.insert(0, str(PROJECT_ROOT / "backend" / "tests"))

from area_build_check import run_check  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "docs" / "web-studio" / "phase3-area-check.json")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="bns-area-check-", ignore_cleanup_errors=True) as tmp:
        record = run_check(Path(tmp))
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], check=False, capture_output=True, text=True,
                            cwd=PROJECT_ROOT).stdout.strip()
    record = {"check": "phase 3 study area: studio build vs scripts/build_dataset.py",
              "recorded_utc": datetime.now(UTC).isoformat(timespec="seconds"), "commit": commit or "unknown",
              "working_tree": "uncommitted changes of the Phase 3 study-area work", "python": sys.version.split()[0],
              "platform": platform.platform(), **record}
    cmp = record["studio_vs_cli"]
    record["verdict"] = {
        "scene_fingerprint_equal": cmp["scene_fingerprint"]["studio"] == cmp["scene_fingerprint"]["cli"],
        "identical_files": [f for f, v in cmp["files"].items() if v["identical"]],
        "differing_files": [f for f, v in cmp["files"].items() if not v["identical"]],
        "buildings_equal": cmp["buildings"]["features_equal"]}
    args.out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(record["verdict"], indent=2))
    print(f"written: {args.out}")
    return 0 if record["verdict"]["scene_fingerprint_equal"] and record["verdict"]["buildings_equal"] else 1


if __name__ == "__main__":
    sys.exit(main())
