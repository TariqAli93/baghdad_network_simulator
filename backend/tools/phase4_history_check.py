"""Phase 4 gate evidence, "history preserved" (read-only): nothing in the repository is written.

Independence: summary values are read from summary.json by this tool and arrays from network.npz with numpy,
never through the functions the API uses (bns.app.results), so the API is not compared with itself.

1. Legacy files: every file of the verified Phase 2 backup (outputs/studio/backups/legacy-*.manifest.json, SHA-256
   per file) is still present with the same bytes, or the difference is listed: changed, missing, or new since
   (new files are classified: test runs of the studio's gates, new experiments, cache entries, ...).
2. Runs: every run folder with a manifest (bns.app.results.list_runs) is listed by the studio API, its recorded
   summary values equal the API's (the same numbers, nothing recomputed), and every layer of every carrier the API
   serves is bit-identical to the run's recorded array after the float32 cast (masked cells NaN outside the
   outdoor mask, as the API documents).
3. The database: a full import of the current tree into a temporary database (the importer, idempotent and
   non-destructive) lists every run and experiment; a second import imports nothing.

    uv run python backend/tools/phase4_history_check.py [--out docs/web-studio/phase4-history-check.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def legacy_files() -> dict:
    from bns_studio.backup import LEGACY

    manifests = sorted((ROOT / "outputs" / "studio" / "backups").glob("legacy-*.manifest.json"))
    if not manifests:
        return {"error": "no legacy backup manifest"}
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    recorded = {f["path"]: f["sha256"] for f in manifest["files"]}
    changed, missing = [], []
    for rel, digest in recorded.items():
        p = ROOT / rel
        if not p.is_file():
            missing.append(rel)
        elif sha256(p) != digest:
            changed.append(rel)
    now = set()
    for folder in LEGACY:
        base = ROOT / folder
        if base.is_dir():
            now |= {p.relative_to(ROOT).as_posix() for p in base.rglob("*")
                    if p.is_file() and "__pycache__" not in p.parts}
    new = sorted(now - set(recorded))

    def kind(rel: str) -> str:
        if rel.startswith("outputs/runs/") and "-ws-20261128T0" in rel:
            return "workspace runs of 2026-11-28 (studio gate tests and the Phase 2 integration run)"
        if rel.startswith("outputs/app_runs/workspace/20261128T"):
            return "run-control folders of those runs"
        if rel.startswith("data/cache/pathgain/"):
            return "path-gain cache entries traced by those runs"
        if rel.startswith("outputs/experiments/.deleted/"):
            return "experiments created and deleted by e2e tests (recoverable)"
        if rel.startswith("outputs/experiments/"):
            return "experiments"
        return "other"
    return {"manifest": manifests[0].name, "recorded_files": len(recorded), "unchanged": len(recorded) - len(changed)
            - len(missing), "changed": changed, "missing": missing, "new_files": len(new),
            "new_by_kind": dict(Counter(kind(r) for r in new)), "new_other": [r for r in new if kind(r) == "other"]}


def recorded_values(folder: Path, kind: str, carrier: str) -> dict:
    """A carrier's recorded network values straight from the run's summary.json (independent of the code the API
    uses): results[carrier].network for a multi-site run, .final for a site plan, the result itself otherwise."""
    try:
        r = json.loads((folder / "summary.json").read_text(encoding="utf-8"))["results"][carrier]
    except (OSError, KeyError, TypeError, ValueError):
        return {}
    if kind == "multi_site":
        return r.get("network") or {}
    if kind == "site_plan":
        return r.get("final") or {}
    return r


def runs_through_the_api() -> dict:
    from fastapi.testclient import TestClient

    from bns.app import results
    from bns_studio.main import create_app
    from bns_studio.settings import Settings

    runs = results.list_runs(ROOT)
    tmp = Path(tempfile.mkdtemp(prefix="bns-history-"))
    settings = Settings(root=ROOT, data_dir=tmp / "studio", static_dir=tmp / "dist", session_token="t" * 32)
    out = {"runs_with_manifest": len(runs), "listed": 0, "not_listed": [], "summary_mismatches": [],
           "grids_compared": 0, "grid_mismatches": [], "grid_errors": []}
    import os
    os.environ["BNS_STUDIO_AUTO_IMPORT"] = "0"
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as client:
        listed = {r["run_id"]: r for r in client.get("/api/v1/runs").json()}
        for run in runs:
            run_id = run.path.name
            if run_id not in listed:
                out["not_listed"].append(run_id)
                continue
            out["listed"] += 1
            detail = client.get(f"/api/v1/runs/{run_id}").json()
            arrays_file = run.path / results.ARRAYS[run.kind]
            with np.load(arrays_file) as z:                       # read here, apart from the API's own reader
                recorded_arrays = {k: z[k] for k in z.files}
            for carrier in detail.get("carriers") or []:
                key = carrier["id"]
                recorded = recorded_values(run.path, run.kind, key)     # summary.json read here, not by bns
                for name, value in (carrier.get("network") or {}).items():
                    want = recorded.get(name)
                    numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
                    if numeric and isinstance(want, (int, float)):
                        if not (value == want or (np.isnan(value) and np.isnan(want))):
                            out["summary_mismatches"].append(f"{run_id}/{key}/{name}: {want} vs {value}")
                        out["summary_values_compared"] = out.get("summary_values_compared", 0) + 1
                for name in [*(carrier.get("layers") or []), *(carrier.get("alone_layers") or [])]:
                    try:
                        meta = client.get(f"/api/v1/runs/{run_id}/grids/{key}/{name}/meta").json()
                        raw = client.get(f"/api/v1/runs/{run_id}/grids/{key}/{name}").content
                        served = np.frombuffer(raw, dtype="<f4").reshape(meta["shape"])
                        expected = np.asarray(recorded_arrays[meta["key"]]).astype("<f4")
                    except Exception as exc:                      # noqa: BLE001 - recorded, not hidden
                        out["grid_errors"].append(f"{run_id}/{key}/{name}: {type(exc).__name__}: {exc}")
                        continue
                    if meta.get("masked") and "outdoor" in recorded_arrays:
                        outdoor = np.asarray(recorded_arrays["outdoor"], dtype=bool)
                        expected = np.where(outdoor, expected, np.float32(np.nan)).astype("<f4")
                    out["grids_compared"] += 1
                    if not (expected.shape == served.shape and np.array_equal(expected, served, equal_nan=True)):
                        out["grid_mismatches"].append(f"{run_id}/{key}/{name}")
    return out


def database_import() -> dict:
    from bns_studio.database import Database, upgrade
    from bns_studio.migration.importer import run_import

    tmp = Path(tempfile.mkdtemp(prefix="bns-history-db-"))
    db = Database(tmp / "bns.sqlite")
    upgrade(db)
    t0 = time.perf_counter()
    first = run_import(ROOT, db, tmp / "migrations")
    t1 = time.perf_counter()
    second = run_import(ROOT, db, tmp / "migrations")
    t2 = time.perf_counter()
    db.dispose()
    a, b = first.snapshot(checksums=False), second.snapshot(checksums=False)
    return {"first": {"state": a["state"], "seconds": round(t1 - t0, 2), "imported": dict(a["imported"]),
                      "conflicts": len(a["conflicts"]), "errors": len(a["errors"]),
                      "missing_artifacts": len(a["missing_artifacts"])},
            "second": {"state": b["state"], "seconds": round(t2 - t1, 2), "imported": sum(b["imported"].values()),
                       "conflicts": len(b["conflicts"]), "errors": len(b["errors"])}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "web-studio" / "phase4-history-check.json")
    args = ap.parse_args()
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                            text=True, check=False).stdout.strip()
    record = {"check": "phase 4: history preserved (read-only)", "recorded_utc": datetime.now(UTC).isoformat(),
              "commit": commit, "python": platform.python_version(), "platform": platform.platform(),
              "legacy_files": legacy_files(), "runs": runs_through_the_api(), "database": database_import()}
    args.out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    lf, r, d = record["legacy_files"], record["runs"], record["database"]
    print(f"legacy files: {lf.get('unchanged')} of {lf.get('recorded_files')} unchanged, {len(lf.get('changed', []))} "
          f"changed, {len(lf.get('missing', []))} missing, {lf.get('new_files')} new {lf.get('new_by_kind')}")
    print(f"runs: {r['listed']} of {r['runs_with_manifest']} listed; {r['grids_compared']} grids compared, "
          f"{len(r['grid_mismatches'])} mismatches, {len(r['grid_errors'])} errors; "
          f"{len(r['summary_mismatches'])} summary mismatches")
    print(f"database: first {d['first']}; second {d['second']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
