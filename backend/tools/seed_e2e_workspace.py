"""A seeded workspace for the browser suite: the committed research data, never the user's own records.

  uv run python backend/tools/seed_e2e_workspace.py --workspace DIR

DIR (outside the repository, new or empty) becomes a BNS_WORKSPACE holding copies of:
- the committed run folders (git ls-files outputs/runs) and validation records (outputs/validation);
- the valid site plans of the research areas on this computer (git-ignored; every committed one is invalidated);
- the committed dataset reports of the research areas (outputs/datasets);
- the built scenes those runs and the pinned experiments use (data/scenes/<area>/<variant>), when built here;
- the path-gain cache entries the runs and the TR 38.901 comparison recorded, and those the pinned experiments'
  designs need (so they evaluate from the cache and the MATLAB package exports, never re-traced);
- the pinned experiments (tests/fixtures: the demonstration and the two acceptance experiments).
Then the legacy import builds the studio database (one project per research area with data). Start the studio on it
with BNS_WORKSPACE=DIR (and BNS_STUDIO_TILES=<repo>/data/tiles for the offline basemap). The user's outputs/,
database and experiments are only read; nothing is written into the repository.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from bns.runtime import PROJECT_ROOT
from bns.storage import open_workspace

PINNED = ("demo-research-baseline-network", "exp-20261127T200551-acceptance-mixed-generation-netw-43a0",
          "exp-20261127T201127-acceptance-variant-bs-02-on-3-55-6662")
LEGACY = PROJECT_ROOT


def tracked(prefix: str) -> list[str]:
    out = subprocess.run(["git", "-C", str(LEGACY), "ls-files", "-z", "--", prefix], capture_output=True,
                         check=True).stdout.decode("utf-8")
    return [p for p in out.split("\0") if p]


def copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workspace", type=Path, required=True)
    args = ap.parse_args()
    target = args.workspace.resolve()
    if target.exists() and any(target.iterdir()):
        print(f"{target} is not empty: a seeded workspace starts from nothing", file=sys.stderr)
        return 2
    ws = open_workspace(target).ensure()                 # refuses a folder inside the application

    runs = tracked("outputs/runs")
    for rel in [*runs, *tracked("outputs/validation")]:
        kind, rest = rel.split("/", 2)[1], rel.split("/", 2)[2]
        copy(LEGACY / rel, (ws.runs if kind == "runs" else ws.validation) / rest)
    research = {"tahrir_bab_al_sharqi", "tahrir_bab_al_sharqi_study", "tahrir_bab_al_sharqi_v2"}
    # every committed site plan is invalidated (configs/invalidated_runs.yaml): the valid site plans of the research
    # areas on this computer (git-ignored development runs) are copied too, when present, for the Planning screens
    from bns.app import results

    manifests = [LEGACY / rel for rel in runs if rel.endswith("/manifest.json")]
    plans = [r for r in results.list_runs(LEGACY) if r.kind == "site_plan" and not r.invalid
             and (r.manifest.get("area") or {}).get("name") in research]
    for r in plans:
        copy(r.path, ws.runs / r.path.parent.name / r.path.name)
        manifests.append(r.path / "manifest.json")
    for rel in tracked("outputs/datasets"):
        rest = rel.split("/", 2)[2]
        if rest.split("/")[0] in research or "/" not in rest:
            copy(LEGACY / rel, ws.datasets / rest)

    scenes, keys = set(), set()
    for path in manifests:
        m = json.loads(path.read_text(encoding="utf-8"))
        area = m.get("area") or {}
        if isinstance(area, dict) and area.get("name") and area.get("variant"):
            scenes.add((area["name"], area["variant"]))
        keys |= {j["key"] for j in m.get("jobs") or [] if isinstance(j, dict) and j.get("key")}
    for rel in tracked("outputs/validation"):
        if rel.endswith("/manifest.json"):      # a TR 38.901 comparison: {model: {bands: {band: key}, los_only: key}}
            jobs = json.loads((LEGACY / rel).read_text(encoding="utf-8")).get("jobs")
            keys |= set(re.findall(r'"([0-9a-f]{64})"', json.dumps(jobs)))
    from bns.app import experiments as xp
    from bns.app import workspace as wsp
    from bns.storage import Workspace

    legacy = Workspace(root=LEGACY, app_root=LEGACY)     # the repository's own layout, read only
    for eid in PINNED:
        src = PROJECT_ROOT / "tests" / "fixtures" / f"{eid}.json"
        copy(src, ws.experiments / src.name)
        e = json.loads(src.read_text(encoding="utf-8"))
        scenes.add((e["area"], e["variant"]))
        # the traces its design needs (the job key names the scene's content, never its folder), when cached here
        if (legacy.scene_dir(e["area"], e["variant"]) / "scene.xml").is_file():
            exp = xp.Experiment.from_dict(e)
            selected = [c for c in exp.carriers if c.get("selected", True)]
            design = wsp.jobs(xp.context(LEGACY, exp), xp.stations(exp), selected)
            keys |= {sj.job.key() for js in design.values() for sj in js}
    copied_scenes = []
    for area, variant in sorted(scenes):
        src = LEGACY / "data" / "scenes" / area / variant
        if (src / "scene.xml").is_file():
            copy(src, ws.scene_dir(area, variant))
            copied_scenes.append(f"{area}/{variant}")
    cache = LEGACY / "data" / "cache" / "pathgain"
    entries = 0
    for k in sorted(keys):
        for suffix in (".json", ".npz"):
            src = cache / k[:2] / f"{k}{suffix}"
            if src.is_file():
                copy(src, ws.pathgain_cache / k[:2] / src.name)
                entries += suffix == ".npz"

    env = {**os.environ, "BNS_WORKSPACE": str(target)}
    env.pop("BNS_STUDIO_DATA", None)
    done = subprocess.run([sys.executable, "-m", "bns_studio.migration", "import"], env=env, cwd=PROJECT_ROOT,
                          check=False)
    print(f"seeded {target}: {len(runs)} run files, {len(plans)} local site plans, scenes {copied_scenes}, "
          f"{entries} cache entries, {len(PINNED)} experiments; legacy import exit {done.returncode}")
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
