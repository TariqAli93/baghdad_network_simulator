"""A studio server on a TEMPORARY repository root for the Phase 5 end-to-end tests (data management).

  uv run python backend/tools/serve_phase5_root.py --base DIR [--port 8651] [--static frontend/dist]

DIR/repo is a copy of the demonstration project of the study district (backend/tests/archive_tree.py: configs, the
run with its arrays, the experiment, the snapshot, the 3D-GloBFP extract, the scene and the run's path-gain cache
entries) plus one planted unreferenced cache entry and one abandoned work folder, so the cleanup, recycle, backup,
archive and photograph flows act on the temporary root only. DIR/studio is the database and the artifact store; no
legacy import runs at start (the project is imported once when the root is made). Ctrl+C stops it.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from bns.runtime import PROJECT_ROOT

sys.path.insert(0, str(PROJECT_ROOT / "backend" / "tests"))

from archive_tree import project_root  # noqa: E402


def plant(root: Path) -> None:
    key = "ef" + "0" * 62
    folder = root / "data" / "cache" / "pathgain" / "ef"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{key}.json").write_text("{}", encoding="utf-8")
    (folder / f"{key}.npz").write_bytes(b"0" * 4096)
    work = root / "data" / "cache" / "work" / "run-999999-0badf00d"
    work.mkdir(parents=True, exist_ok=True)
    (work / "batch-001.json").write_text("{}", encoding="utf-8")
    old = time.time() - 7200
    os.utime(work / "batch-001.json", (old, old))
    os.utime(work, (old, old))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--port", type=int, default=8651)
    ap.add_argument("--static", type=Path, default=PROJECT_ROOT / "frontend" / "dist")
    args = ap.parse_args()
    base = args.base.resolve()
    if base == PROJECT_ROOT.resolve() or PROJECT_ROOT.resolve() in [base, *base.parents]:
        print("The base folder must be outside the repository", file=sys.stderr)
        return 2
    os.environ.pop("BNS_EXPERIMENTS_DIR", None)
    os.environ["BNS_STUDIO_AUTO_IMPORT"] = "0"
    root = base / "repo"
    if not root.exists():
        root, db, _ = project_root(base)
        db.dispose()
        plant(root)

    import uvicorn

    from bns_studio.main import create_app
    from bns_studio.settings import Settings

    settings = Settings(root=root, data_dir=base / "studio", static_dir=args.static.resolve(), port=args.port,
                        tiles_dir=base / "tiles")
    print(f"studio on a temporary root {root}: http://127.0.0.1:{args.port}/", flush=True)
    uvicorn.run(create_app(settings), host="127.0.0.1", port=args.port, workers=1, log_level="warning",
                timeout_graceful_shutdown=3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
