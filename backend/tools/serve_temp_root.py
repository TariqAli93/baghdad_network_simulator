"""A studio server on a TEMPORARY repository root, for end-to-end tests of writes (Study Area screen).

  uv run python backend/tools/serve_temp_root.py --base DIR [--port 8631] [--static frontend/dist]

DIR/repo gets copies of configs/*.yaml and scripts/build_dataset.py and an empty data/raw/osm, so a study area
created, imported and built through the interface is written there, never into the repository. DIR/studio is the
database; DIR/fixtures holds a tiny OpenStreetMap file (tiny.json, tiny.osm) for the test to upload. The server
binds to the loopback interface; no legacy import runs at start. Ctrl+C stops it.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from bns.runtime import PROJECT_ROOT

sys.path.insert(0, str(PROJECT_ROOT / "backend" / "tests"))

from area_tree import make_root, tiny_osm_xml, tiny_snapshot  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--port", type=int, default=8631)
    ap.add_argument("--static", type=Path, default=PROJECT_ROOT / "frontend" / "dist")
    args = ap.parse_args()
    base = args.base.resolve()
    if base == PROJECT_ROOT.resolve() or PROJECT_ROOT.resolve() in [base, *base.parents]:
        print("The base folder must be outside the repository", file=sys.stderr)
        return 2
    root = base / "repo"
    if not root.exists():
        make_root(base)
    fixtures = base / "fixtures"
    fixtures.mkdir(parents=True, exist_ok=True)
    (fixtures / "tiny.json").write_bytes(tiny_snapshot())
    (fixtures / "tiny.osm").write_bytes(tiny_osm_xml())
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
