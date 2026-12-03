"""One studio server of the browser suite, on its own isolated workspace (started by frontend/playwright.config.ts).

  uv run python backend/tools/e2e_server.py --kind KIND --base DIR --port PORT [--fresh]

Kinds (every workspace lives in DIR, outside the repository; the user's data, database and experiments are only read):
  seeded    BNS_WORKSPACE built by seed_e2e_workspace.py from the committed research data (the study district's
            project, the pinned experiments, the committed runs and their cached traces); seeded once into
            DIR/template, copied to DIR/workspace at every start
  work      an empty BNS_WORKSPACE where the workflow specs create projects, areas and runs; kept between runs, so a
            second run meets its own earlier projects and cached traces (DIR/fixtures/tiny.json: an OSM file)
  pristine  an empty BNS_WORKSPACE recreated at every start (the specs that check the first-launch state)
  phase4 / phase5 / temp   the temporary repository roots of serve_phase4_root.py, serve_phase5_root.py and
            serve_temp_root.py (their own fixtures; kept between runs)

--fresh (or kind pristine) removes DIR first, only when DIR carries this harness's marker file: a folder the
harness did not create is never deleted.
"""

from __future__ import annotations

import argparse
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

from bns.runtime import PROJECT_ROOT

MARKER = ".bns-e2e-workspace"
TOOLS = PROJECT_ROOT / "backend" / "tools"


def prepare(base: Path, fresh: bool) -> None:
    if PROJECT_ROOT.resolve() in [base, *base.parents]:
        raise SystemExit("The workspace must be outside the repository")
    if fresh and base.exists():
        if not (base / MARKER).is_file():
            raise SystemExit(f"{base} was not created by the browser harness ({MARKER} missing): not removed")
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)
    (base / MARKER).write_text("browser test workspace (backend/tools/e2e_server.py)\n", encoding="utf-8")


def serve_workspace(workspace: Path, port: int) -> None:
    os.environ.update(BNS_WORKSPACE=str(workspace), BNS_STUDIO_PORT=str(port),
                      BNS_STUDIO_STATIC=str(PROJECT_ROOT / "frontend" / "dist"),
                      BNS_STUDIO_TILES=str(PROJECT_ROOT / "data" / "tiles"), BNS_STUDIO_AUTO_IMPORT="0")
    os.environ.pop("BNS_STUDIO_DATA", None)
    os.environ.pop("BNS_EXPERIMENTS_DIR", None)
    sys.argv = ["bns_studio", "--no-browser"]
    runpy.run_module("bns_studio", run_name="__main__")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", required=True, choices=["seeded", "work", "pristine", "phase4", "phase5", "temp"])
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--fresh", action="store_true")
    args = ap.parse_args()
    base = args.base.resolve()
    prepare(base, args.fresh or args.kind == "pristine")
    if args.kind in ("seeded", "work", "pristine"):
        workspace = base / "workspace"
        if args.kind == "seeded":
            template = base / "template"
            if not (template / "studio" / "bns.sqlite").is_file():
                shutil.rmtree(template, ignore_errors=True)   # an interrupted seeding starts again
                done = subprocess.run([sys.executable, str(TOOLS / "seed_e2e_workspace.py"), "--workspace",
                                       str(template)], cwd=PROJECT_ROOT, check=False)
                if done.returncode:
                    return done.returncode
            # every start works on a new copy: what one run's specs write (experiments, kept drafts) never reaches
            # the next run
            shutil.rmtree(workspace, ignore_errors=True)
            shutil.copytree(template, workspace)
        if args.kind == "work":
            sys.path.insert(0, str(PROJECT_ROOT / "backend" / "tests"))
            from area_tree import tiny_snapshot

            (base / "fixtures").mkdir(exist_ok=True)
            (base / "fixtures" / "tiny.json").write_bytes(tiny_snapshot())
        serve_workspace(workspace, args.port)
        return 0
    tool = {"phase4": "serve_phase4_root.py", "phase5": "serve_phase5_root.py", "temp": "serve_temp_root.py"}
    sys.argv = [str(TOOLS / tool[args.kind]), "--base", str(base), "--port", str(args.port)]
    runpy.run_path(sys.argv[0], run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main())
