"""Stop tracking the study areas created in the studio (raw snapshots and dataset reports), keeping every file on disk.

  uv run python scripts/untrack_studio_data.py            # list what would be untracked (nothing changes)
  uv run python scripts/untrack_studio_data.py --apply    # git rm --cached those files only

Studio-created areas are workspace data (bns.storage): their definitions live in the git-ignored
outputs/studio/areas/study_area.yaml, so their committed snapshots (data/raw/osm/<snapshot>.*) and dataset reports
(outputs/datasets/<area>/) are orphans in any other checkout. Only files of areas that are NOT in the research
configuration (configs/study_area.yaml) are selected; committed research runs, research snapshots and research dataset
reports are never touched. `git rm --cached` removes the files from the index only: they stay in this working tree.
Note for other checkouts: when they pull the commit that untracks these files, Git removes them from that working tree
(they stay recoverable from history, e.g. `git restore --source=c122a7e -- <path>`).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True, text=True,
                          encoding="utf-8").stdout


def selected() -> list[str]:
    research = yaml.safe_load((ROOT / "configs" / "study_area.yaml").read_text(encoding="utf-8"))["areas"]
    keep = set(research) | {e.get("snapshot") or a for a, e in research.items()}
    out = []
    for path in git("ls-files", "-z", "--", "data/raw/osm", "outputs/datasets").split("\0"):
        m = re.fullmatch(r"data/raw/osm/([^/]+?)(?:\.meta)?\.json|outputs/datasets/([^/]+)/.+", path)
        if m and (m.group(1) or m.group(2)) not in keep:
            out.append(path)
    return sorted(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="untrack the listed files (they stay on disk)")
    args = ap.parse_args()
    files = selected()
    for f in files:
        print(f)
    print(f"{len(files)} tracked file(s) of studio-created areas", file=sys.stderr)
    if not args.apply or not files:
        print("dry run: nothing changed (use --apply)" if files else "nothing to untrack", file=sys.stderr)
        return 0
    missing = [f for f in files if not (ROOT / f).is_file()]
    if missing:
        print(f"refused: {len(missing)} listed file(s) are not on disk, untracking would lose them: {missing[:5]}",
              file=sys.stderr)
        return 1
    subprocess.run(["git", "-C", str(ROOT), "rm", "--cached", "--quiet", "--", *files], check=True)
    still = [f for f in files if not (ROOT / f).is_file()]
    print(f"untracked {len(files)} file(s); all still on disk: {not still}", file=sys.stderr)
    return 0 if not still else 1


if __name__ == "__main__":
    sys.exit(main())
