"""A studio server on a TEMPORARY repository root for the Phase 4 end-to-end tests (Reports & Export, 6G Roadmap).

  uv run python backend/tools/serve_phase4_root.py --base DIR [--port 8641] [--static frontend/dist]

DIR/repo gets copies of configs/*.yaml and docs/references.md, the demonstration run and the GlobalBuildingAtlas
fixture run (backend/tests/export_tree.py: a real run whose roof height is planted from the local GBA extract), so
roadmap notes and exports are written there and never into the repository. DIR/studio is the database and the
artifact store; no legacy import runs. Ctrl+C stops it.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from bns.runtime import PROJECT_ROOT

sys.path.insert(0, str(PROJECT_ROOT / "backend" / "tests"))

from export_tree import gba_root  # noqa: E402

DEMO = "multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-20261127T162816Z"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--port", type=int, default=8641)
    ap.add_argument("--static", type=Path, default=PROJECT_ROOT / "frontend" / "dist")
    args = ap.parse_args()
    base = args.base.resolve()
    if base == PROJECT_ROOT.resolve() or PROJECT_ROOT.resolve() in [base, *base.parents]:
        print("The base folder must be outside the repository", file=sys.stderr)
        return 2
    root = base / "repo"
    if not root.exists():
        root, _ = gba_root(base)
        src = PROJECT_ROOT / "outputs" / "runs" / "development" / DEMO
        if src.is_dir():
            shutil.copytree(src, root / "outputs" / "runs" / "development" / DEMO)
    # one project per area with data, imported once (its report in studio/migrations says it ran; a root made before
    # this import gets it at its next start): every screen works inside an open project since project-driven Task 04
    if not (base / "studio" / "migrations").is_dir():
        from bns_studio.database import Database, upgrade
        from bns_studio.migration.importer import run_import

        db = Database(base / "studio" / "bns.sqlite")
        upgrade(db)
        run_import(root, db, base / "studio" / "migrations")
        db.dispose()
    os.environ["BNS_STUDIO_AUTO_IMPORT"] = "0"

    import uvicorn

    from bns_studio.main import create_app
    from bns_studio.settings import Settings

    settings = Settings(root=root, data_dir=base / "studio", static_dir=args.static.resolve(), port=args.port)
    print(f"studio on a temporary root {root}: http://127.0.0.1:{args.port}/", flush=True)
    uvicorn.run(create_app(settings), host="127.0.0.1", port=args.port, workers=1, log_level="warning",
                timeout_graceful_shutdown=3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
