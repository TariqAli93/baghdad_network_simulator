"""Environment diagnostics: can this machine install, run and trace? (no changes made)

    uv run python scripts/doctor.py [--quick] [--save]

Checks Python and package versions, LLVM, memory, CPU, disk, the CPU ray-tracing variant (in
a separate process), the optional GPU, the optional prepared research datasets and the raw-data checksums,
the package files against SHA256SUMS.txt (delivery packages only), the kernel and path-gain
caches, the radio-configuration approval state, and studio frontend, port, database and offline maps.
Each line is PASS, WARN or FAIL. --quick skips the engine smoke test. --save writes the
result to outputs/acceptance/doctor-<UTC time>.json (local only).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from bns.storage import for_root

ROOT = Path(__file__).resolve().parents[1]
PINS = {"sionna-rt": "2.2.0", "mitsuba": "3.9.1", "drjit": "1.5.0", "itur": "0.4.0"}   # itur: P.676 gas loss
# the prepared research datasets (development area, and the study district with the Synthetic Urban Model);
# optional: the studio starts without them, and they are built explicitly (scripts/build_dataset.py, Study Area)
DATASETS = (("tahrir_bab_al_sharqi_v2", "osm"),
            ("tahrir_bab_al_sharqi_study", "osm+fp_3d_globfp"),
            ("tahrir_bab_al_sharqi_study", "synthetic_urban-seed42+fp_3d_globfp"),
            ("tahrir_bab_al_sharqi_study", "synthetic_urban_low-seed42+fp_3d_globfp"),
            ("tahrir_bab_al_sharqi_study", "synthetic_urban_high-seed42+fp_3d_globfp"))
SMOKE = ("import json, time\nfrom bns import runtime\ninfo = runtime.init()\nimport drjit as dr\n"
         "t = time.perf_counter()\nx = dr.llvm.Float(list(range(1000)))\ny = dr.sum(x * 2)\ndr.eval(y)\n"
         "print(json.dumps({'variant': info['variant'], 'threads': info['threads'], "
         "'seconds': round(time.perf_counter() - t, 2)}))\n")
results: list[dict] = []


def check(name: str, status: str, detail: str) -> None:
    results.append({"check": name, "status": status, "detail": detail})
    print(f"{status:4}  {name}: {detail}", flush=True)


def check_studio(*, quick: bool = False) -> None:
    """Readiness checks for the production web application; never create or migrate a database."""
    from contextlib import closing

    try:
        from bns_studio.__main__ import _port_available, _studio_running
        from bns_studio.database.engine import head_revision
        from bns_studio.settings import Settings
        from bns_studio.tiles.archive import read_header, read_metadata

        settings = Settings.from_env()
        head = head_revision()
        if head is None:
            raise RuntimeError("the studio migration revisions are missing")
        for package in ("fastapi", "sqlalchemy", "alembic", "uvicorn"):
            check(f"studio package {package}", "PASS", version(package))
    except Exception as exc:
        check("studio backend", "FAIL", str(exc))
        return

    index = settings.static_dir / "index.html"
    check("studio frontend", "PASS" if index.is_file() else "FAIL",
          str(index) if index.is_file() else "not built: run the BAT launcher --build")
    if _port_available(settings.port):
        check(f"studio port {settings.port}", "PASS", "free")
    elif _studio_running(settings.port):
        check(f"studio port {settings.port}", "PASS", "studio is already answering")
    else:
        check(f"studio port {settings.port}", "WARN", "occupied by another process; close it or use -Port")

    path = settings.database_path
    if not path.is_file():
        check("studio database", "WARN", "not initialized; the first startup creates and imports it safely")
    else:
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as conn:
                conn.execute("PRAGMA query_only=ON")
                result = conn.execute("PRAGMA quick_check" if quick else "PRAGMA integrity_check").fetchall()
                check("studio database integrity", "PASS" if result == [("ok",)] else "FAIL", str(result[:5]))
                fk = conn.execute("PRAGMA foreign_key_check").fetchmany(5)
                check("studio database foreign keys", "PASS" if not fk else "FAIL", str(fk))
                row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
                current = row[0] if row else None
                check("studio database schema", "PASS" if current == head else "WARN",
                      f"{current} (expected {head}); normal startup handles supported upgrades with backup")
        except (OSError, sqlite3.Error) as exc:
            check("studio database", "FAIL", str(exc))

    archives = sorted(settings.tiles_dir.glob("*.pmtiles"))
    if not archives:
        check("offline basemap", "WARN", "no PMTiles archive; prepare it from the Studio's basemap panel while online")
    for archive in archives:
        try:
            header = read_header(archive)
            read_metadata(archive, header)
            check("offline basemap", "PASS", f"{archive.name}: readable header and metadata")
        except (OSError, ValueError) as exc:
            check("offline basemap", "WARN", f"{archive.name}: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    import psutil

    from bns import runtime

    v = sys.version_info
    check("Python", "PASS" if (v.major, v.minor) == (3, 13) else "FAIL", platform.python_version())
    for pkg, pin in PINS.items():
        try:
            got = version(pkg)
            check(f"package {pkg}", "PASS" if got == pin else "FAIL", f"{got} (required {pin})")
        except PackageNotFoundError:
            check(f"package {pkg}", "FAIL", "not installed: run the BAT launcher --setup")
    try:
        check("LLVM", "PASS", str(runtime.find_llvm()))
    except FileNotFoundError as exc:
        check("LLVM", "FAIL", str(exc))
    mem = psutil.virtual_memory()
    total = mem.total / 2**30
    check("memory", "PASS" if total >= 15.0 else "WARN",
          f"{total:.1f} GB total, {mem.available / 2**30:.1f} GB available (target laptop: 16 GB)")
    cpus = runtime.cpu_topology()
    perf = runtime.performance_cpus(one_thread_per_core=True)
    check("CPU", "PASS", f"{platform.processor()}; {os.cpu_count()} logical CPUs; {len(perf)} performance cores"
          + (f" (hybrid: {len(cpus)} CPU sets)" if cpus else ""))
    free = shutil.disk_usage(ROOT).free / 2**30
    check("disk", "PASS" if free >= 5 else "WARN", f"{free:.0f} GB free on the project drive (5 GB recommended)")
    power = psutil.sensors_battery()
    if power is not None:
        check("power", "PASS" if power.power_plugged else "WARN",
              "on AC power" if power.power_plugged else "on battery: benchmarks will be slower and unrepresentative")
    plan = runtime.power_plan()
    if plan is not None:
        check("power plan", "WARN" if plan["power_saver"] else "PASS",
              plan["name"] + (": ray tracing runs about 2x slower (docs/benchmarks.md, section 12)"
                              if plan["power_saver"] else ""))
    if not args.quick:
        proc = subprocess.run([sys.executable, "-c", SMOKE], capture_output=True, text=True, cwd=ROOT, timeout=600,
                              check=False)
        line = proc.stdout.strip().splitlines()[-1:] if proc.returncode == 0 else []
        check("CPU ray-tracing variant", "PASS" if line else "FAIL",
              line[0] if line else (proc.stderr.strip().splitlines() or ["no output"])[-1][:300])
    ok, message = runtime.probe_gpu() if not args.quick else (False, "skipped (--quick)")
    check("GPU (optional)", "PASS" if ok else "INFO", message)
    for name in ("tahrir_bab_al_sharqi", "tahrir_bab_al_sharqi_v2"):
        data, meta = ROOT / "data" / "raw" / "osm" / f"{name}.json", ROOT / "data" / "raw" / "osm" / f"{name}.meta.json"
        if not data.exists():
            check(f"OSM snapshot {name}", "FAIL", "missing")
            continue
        same = hashlib.sha256(data.read_bytes()).hexdigest() == json.loads(meta.read_text(encoding="utf-8"))["sha256"]
        check(f"OSM snapshot {name}", "PASS" if same else "FAIL",
              "SHA-256 matches" if same else "SHA-256 mismatch: git may have converted line endings; "
                                             "check out data/raw again (see README)")
    for area, variant in DATASETS:
        scene = for_root(ROOT).scenes / area / variant / "scene.xml"
        check(f"dataset {area}/{variant}", "PASS" if scene.exists() else "WARN",
              "built" if scene.exists()
              else "not built (optional): prepare it under Study Area or with scripts/build_dataset.py")
    from bns import integrity
    files = integrity.verify(ROOT)
    if files is not None:                           # a delivery package (make_distribution.py) lists its files
        broken = files["missing"] + files["changed"]
        check("package files", "FAIL" if files["missing"] else "WARN" if files["changed"] else "PASS",
              f"{files['checked']} files match SHA256SUMS.txt" if not broken else
              f"{len(files['missing'])} missing, {len(files['changed'])} changed since delivery: "
              + ", ".join(broken[:5]) + (" ..." if len(broken) > 5 else ""))
    kernels = runtime.KERNEL_CACHE_DIR
    n_kernels = len(list(kernels.glob("*"))) if kernels.exists() else 0
    check("kernel cache", "PASS", f"{kernels} ({n_kernels} files; empty means first traces compile, slower)")
    n_maps = len(list((for_root(ROOT).pathgain_cache).glob("*/*.json")))
    check("path-gain cache", "PASS", f"{n_maps} cached maps")
    try:
        from bns.analysis.radio_system import RadioSystem
        system = RadioSystem.load(ROOT / "configs" / "radio_system.yaml")
        approved = system.approved_parameters()
        check("radio configuration", "PASS", f"loads; {len(approved)} research-baseline parameter(s); other "
              "values run as custom experiments")
    except Exception as exc:                        # noqa: BLE001 - report, do not crash
        check("radio configuration", "FAIL", str(exc))
    check_studio(quick=args.quick)

    failed = [r for r in results if r["status"] == "FAIL"]
    print(f"\n{len(failed)} failure(s), {sum(r['status'] == 'WARN' for r in results)} warning(s).")
    if args.save:
        out = ROOT / "outputs" / "acceptance"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"doctor-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
        path.write_text(json.dumps({"machine": {"processor": platform.processor(), "platform": platform.platform(),
                                                "memory_gb": round(total, 1), "logical_cpus": os.cpu_count()},
                                    "time_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                                    "results": results}, indent=2), encoding="utf-8")
        print(f"Saved {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
