"""python -m bns_studio.openapi_dump OUT.json: the API contract for the frontend's Orval generation.

Builds the application with default settings (nothing is served, nothing is written except OUT) and writes
app.openapi() with sorted keys, so the file changes only when the contract does.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bns_studio.main import create_app


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bns_studio.openapi_dump", description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path, help="the JSON file to write")
    args = ap.parse_args(argv)
    spec = create_app().openapi()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{args.out}: {len(spec.get('paths', {}))} paths")
    return 0


if __name__ == "__main__":
    sys.exit(main())
