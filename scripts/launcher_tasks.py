"""Maintenance tasks executed only by the project's Python environment."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def migrate(args):
    from bns_studio.backup import database_backup
    from bns_studio.migration.__main__ import main
    from bns_studio.settings import Settings

    path = Path(args.database) if args.database else Settings.from_env().database_path
    path = path.resolve()
    # Preserve the old wrapper's online backup even for databases with no previous imports.
    # The importer itself refuses an active Studio and serializes imports.
    if path.exists() and not args.dry_run:
        print(f"Backup: {database_backup(path, path.parent / 'backups')}")
    return main(["import", "--db", str(path), *(["--dry-run"] if args.dry_run else [])])


def benchmark(args):
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    output = ROOT / "outputs/acceptance" / stamp
    output.mkdir(parents=True, exist_ok=False)
    steps = [
        ("01-doctor", ["scripts/doctor.py", "--save"]),
        ("02-unit-tests", ["-m", "pytest", "-q"]),
        ("03-engine-tests", ["-m", "pytest", "-m", "engine", "-q"]),
        ("04-trace-cold-preview", ["scripts/diagnose_trace_time.py", "--profile", "preview", "--antenna",
                                  "tr38901", "--cold", "--repeats", "2"]),
        ("05-trace-standard", ["scripts/diagnose_trace_time.py", "--profile", "standard", "--antenna",
                               "tr38901", "--repeats", "2"]),
        ("06-single-site-uncached", ["scripts/run_multi_site.py", "--area", "tahrir_bab_al_sharqi_v2",
                                    "--mode", "development", "--profile", "preview", "--buildings",
                                    "way/939812415", "--backend", "cpu"]),
        ("07-single-site-cached", ["scripts/run_multi_site.py", "--area", "tahrir_bab_al_sharqi_v2",
                                  "--mode", "development", "--profile", "preview", "--buildings",
                                  "way/939812415", "--backend", "cpu"]),
    ]
    if args.full:
        steps.append(("08-phase0-gate", ["scripts/poc_benchmark.py", "gate", "stability", "sustained"]))
    import platform

    import psutil
    summary = {"started_utc": stamp, "steps": {}, "machine": platform.processor(),
               "memory_gb": round(psutil.virtual_memory().total / 2**30, 1)}
    for name, argv in steps:
        print(f"\n== {name} ==", flush=True)
        start = time.perf_counter()
        log = output / f"{name}.log"
        retries = 0
        with log.open("w", encoding="utf-8") as stream:
            with subprocess.Popen([sys.executable, *argv], cwd=ROOT, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                  env={**os.environ, "PYTHONIOENCODING": "utf-8"}) as process:
                assert process.stdout is not None
                for line in process.stdout:
                    stream.write(line)
                    if "JIT session error" in line:
                        retries += 1
                    else:
                        print(line, end="", flush=True)
                code = process.wait()
        summary["steps"][name] = {"exit_code": code, "seconds": round(time.perf_counter() - start, 1),
                                  "jit_error_lines": retries, "log": log.name}
        (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"Exit {code}: {summary['steps'][name]['seconds']} s")
    print(f"Results: {output}")
    return int(any(step["exit_code"] for step in summary["steps"].values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("migrate")
    imp.add_argument("--dry-run", action="store_true")
    imp.add_argument("--database")
    bench = sub.add_parser("benchmark")
    bench.add_argument("--full", action="store_true")
    args = parser.parse_args()
    return migrate(args) if args.command == "migrate" else benchmark(args)


if __name__ == "__main__":
    raise SystemExit(main())
