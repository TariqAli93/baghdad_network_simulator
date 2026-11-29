"""Phase 5 evidence for data management, measured on this computer (the figures in docs/web-studio/phase5-data.md).

  uv run python backend/tools/phase5_data_check.py [--area tahrir_bab_al_sharqi_study]
                                                   [--out docs/web-studio/phase5-data-check.json]

(a) export: the REAL repository root, read only; a temporary studio database built from it by the legacy importer
    (run_import) and a temporary artifact store; the area's .bnsproj exported (export_project, which also unpacks
    and checks it as an import would) and then checked again on its own (staged_archive, timed). Recorded: archive
    size, files, runs, experiments, cache entries, what was excluded (names only), seconds.
(b) start-up: a temporary artifact store of synthetic files (random bytes, --store-mb in --store-files files);
    the start-up reconcile as it is now (sizes only) and as it was (hashing every file), and the time a studio
    server needs to start on that store (TestClient lifespan) before the background check finishes.
(c) the process scan of a restore (Python processes holding the database open), timed on this computer.
Nothing is written outside the temporary folder and --out; GlobalBuildingAtlas values are never read or written.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from bns.runtime import PROJECT_ROOT


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def measure_export(root: Path, area: str, tmp: Path) -> dict:
    from bns_studio.artifacts import ArtifactStore
    from bns_studio.database import Database, upgrade
    from bns_studio.migration.importer import run_import
    from bns_studio.services import archive as ar

    data = tmp / "studio"
    db = Database(data / "bns.sqlite")
    upgrade(db)
    t = time.perf_counter()
    report = run_import(root, db, data / "migrations")
    import_s = time.perf_counter() - t
    store = ArtifactStore(data)
    t = time.perf_counter()
    artifact, record = ar.export_project(root, db, store, area)
    export_s = time.perf_counter() - t
    path = store.path_of(artifact)
    t = time.perf_counter()
    with ar.staged_archive(root, path, tmp / "check") as (archive, contents):
        files = len(archive.names) + 1
    check_s = time.perf_counter() - t
    db.dispose()
    return {"area": area, "archive_bytes": path.stat().st_size, "archive_mb": round(path.stat().st_size / 1e6, 1),
            "files": files, "uncompressed_bytes": record["total_bytes"], "runs": len(record["runs"]),
            "experiments": len(record["experiments"]), "cache": record["cache"],
            "scene_builds": [{k: s.get(k) for k in ("variant", "present", "included")} for s in record["scene_builds"]],
            "excluded": [x["item"] for x in record["excluded"]], "photos": len(contents.photos),
            "observations": len(contents.observations),
            "seconds": {"temporary_database_import": round(import_s, 2),
                        "export_including_its_import_check": round(export_s, 2),
                        "import_check_alone": round(check_s, 2)},
            "temporary_import_state": report.state}


def measure_start_up(tmp: Path, files: int, mb: int) -> dict:
    from fastapi.testclient import TestClient

    from bns_studio.artifacts import ArtifactStore
    from bns_studio.main import create_app
    from bns_studio.settings import Settings

    data = tmp / "startup"
    store = ArtifactStore(data)
    size = max(1, mb * 1024 * 1024 // files)
    for i in range(files):
        staged = store.stage("export", f"synthetic-{i:04d}.zip")
        staged.write_bytes(os.urandom(size))
        store.publish(staged)
    t = time.perf_counter()
    quick = store.reconcile()
    sizes_s = time.perf_counter() - t
    t = time.perf_counter()
    full = store.reconcile(verify=True)
    hashing_s = time.perf_counter() - t
    os.environ["BNS_STUDIO_AUTO_IMPORT"] = "0"
    settings = Settings(root=tmp / "empty-root", data_dir=data, static_dir=tmp / "dist", session_token="phase5-check")
    (tmp / "empty-root" / "configs").mkdir(parents=True, exist_ok=True)
    t = time.perf_counter()
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        started_s = time.perf_counter() - t
        while c.app.state.artifacts_verify["state"] == "running":
            time.sleep(0.02)
        background = dict(c.app.state.artifacts_verify)
    return {"store_files": files, "store_mb": round(files * size / 1e6, 1),
            "reconcile_sizes_only_s": round(sizes_s, 3), "reconcile_hashing_every_file_s": round(hashing_s, 3),
            "verified_by_the_hashing_reconcile": full.verified, "verified_by_the_quick_reconcile": quick.verified,
            "server_start_s": round(started_s, 3),
            "background_check": {k: background.get(k) for k in ("state", "checked", "ok", "seconds")}}


def measure_process_scan() -> dict:
    from bns_studio import backup as bk

    probe = Path(tempfile.gettempdir()) / "bns-phase5-scan-probe.sqlite"
    t = time.perf_counter()
    found = bk._processes_using(probe)
    return {"seconds": round(time.perf_counter() - t, 3), "processes_found_for_an_unused_path": len(found)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="phase5_data_check", description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=PROJECT_ROOT)
    ap.add_argument("--area", default="tahrir_bab_al_sharqi_study")
    ap.add_argument("--store-files", type=int, default=200)
    ap.add_argument("--store-mb", type=int, default=400)
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "docs" / "web-studio" / "phase5-data-check.json")
    args = ap.parse_args(argv)
    os.environ.pop("BNS_EXPERIMENTS_DIR", None)
    tmp = Path(tempfile.mkdtemp(prefix="bns-phase5-data-"))
    try:
        out = {"measured_utc": _now(), "tool": "backend/tools/phase5_data_check.py",
               "computer": {"platform": platform.platform(), "processor": platform.processor(),
                            "cpus": os.cpu_count(), "python": platform.python_version()},
               "export": measure_export(args.root.resolve(), args.area, tmp),
               "start_up": measure_start_up(tmp, args.store_files, args.store_mb),
               "restore_process_scan": measure_process_scan()}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    e, s = out["export"], out["start_up"]
    print(f"export {e['area']}: {e['archive_mb']} MB, {e['files']} files, {e['runs']} runs, {e['experiments']} "
          f"experiments, {e['cache']['entries']} cache entries, {e['seconds']}")
    print(f"start-up on {s['store_files']} artifacts / {s['store_mb']} MB: reconcile {s['reconcile_sizes_only_s']} s "
          f"(was {s['reconcile_hashing_every_file_s']} s hashing), server start {s['server_start_s']} s, background "
          f"check {s['background_check']}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
