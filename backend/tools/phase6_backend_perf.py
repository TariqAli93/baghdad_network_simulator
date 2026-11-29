"""Phase 6 record of the backend's performance on this computer: start-up, API latency, database queries, the
path-gain cache, job cancellation, ray tracing, peak memory and GPU memory (docs/web-studio/phase6-backend.md).

  uv run python backend/tools/phase6_backend_perf.py --label before|after|before-2|after-2
      [--sections startup,api,db,cache,jobs,gpu,throttle,closed_port]
      [--base DIR] [--out docs/web-studio/phase6-backend-perf.json] [--lock DIR] [--standard]

The "before" runs measure the committed code: PYTHONPATH names an export of HEAD's backend/ (git archive HEAD
backend/bns_studio backend/migrations), which the measured processes import instead of the working tree (recorded as
machine.backend_code). Rounds were run back to back (before, after, before-2, after-2) so that both see the same
machine state.

Nothing in the repository is written except --out:
- api, db, cache run on a COPY of the real data under --base (configs, saved runs, experiments, workspace run
  folders, scenes, raw snapshots, the path-gain cache), with a studio database imported from that copy once and
  restored from its pristine copy before every session, so "before" and "after" read identical data;
- startup times `uv run python -m bns_studio --no-browser --port P` on the repository root (read only) with
  BNS_STUDIO_DATA under --base and no legacy import, and the start-up steps in a fresh process on the copy;
- jobs and gpu run real simulations on a second temporary root (the demonstration project of the study district,
  backend/tests/archive_tree.py) with their own kernel cache (DRJIT_CACHE_DIR), so no kernel, trace, run or job
  reaches data/cache/, outputs/ or the user's studio database.
Every timing series records the CPU load first (psutil, 2 s) and whether the user's studio listens on 8600 (from the
socket table; it is never contacted). With --lock (a directory created atomically, shared with other people
measuring on this computer) the lock is held only while a section measures. Numbers are measurements of this run,
never targets; --out keeps the other label's run.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import platform
import shutil
import signal
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import psutil

from bns.runtime import PROJECT_ROOT

sys.path.insert(0, str(PROJECT_ROOT / "backend" / "tests"))

ROOT = PROJECT_ROOT
SCRATCH = Path(tempfile.gettempdir()) / "bns-phase6-backend"
OUT = ROOT / "docs" / "web-studio" / "phase6-backend-perf.json"
USER_PORT = 8600
PORTS = {"startup": 8691, "api": 8692, "jobs": 8693, "gpu": 8694}
DEMO_RUN = ("multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-standard-1sites-ws-"
            "20261127T162816Z")
DEMO = "demo-research-baseline-network"
PINNED = ROOT / "tests" / "fixtures" / f"{DEMO}.json"       # the committed demonstration (the user edits the live one)
CARRIER = "lte_1800"
# the copy of the real data the API reads (paths relative to the repository root)
COPY = ("configs", "docs/references.md", "scripts/run_workspace.py", "outputs/runs", "outputs/experiments",
        "outputs/validation", "outputs/app_runs/workspace", "outputs/datasets", "outputs/roadmap", "outputs/atmosphere",
        "data/scenes", "data/raw", "data/cache/pathgain", "data/cache/drjit", "data/cache/work", "data/tiles")
# not copied: data/cache/datasets (two files, 557 MB: the storage walk stats them only)
UNTRACED_BEARING = 7.0       # a sector bearing no saved trace uses (checked: the trace status reports it missing)
LAUNCH = r"""
import sys
from pathlib import Path
from bns import runtime
runtime.disable_power_throttling()      # as the engine workers: Windows may confine a background process to E-cores
import uvicorn
from bns_studio.main import create_app
from bns_studio.settings import Settings
root, data, port, static = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
settings = Settings(root=root, data_dir=data, port=port, static_dir=static, tiles_dir=data / "tiles")
uvicorn.run(create_app(settings), host="127.0.0.1", port=port, workers=1, log_level="warning",
            timeout_graceful_shutdown=3)
"""


# ---------------------------------------------------------------- recording helpers
def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def stats(samples_ms: list[float]) -> dict:
    """median, p95 (nearest rank), min, max of millisecond samples."""
    s = sorted(samples_ms)
    if not s:
        return {"n": 0}
    return {"n": len(s), "median_ms": round(statistics.median(s), 2),
            "p95_ms": round(s[math.ceil(0.95 * len(s)) - 1], 2), "min_ms": round(s[0], 2), "max_ms": round(s[-1], 2)}


def user_studio_listening() -> bool:
    """Whether a process listens on the user's port (read from the socket table: nothing is sent to it)."""
    try:
        return any(c.laddr and c.laddr.port == USER_PORT and c.status == psutil.CONN_LISTEN
                   for c in psutil.net_connections(kind="tcp"))
    except (psutil.Error, OSError):
        return False


def load_note() -> dict:
    return {"cpu_percent_2s": psutil.cpu_percent(interval=2.0), "at": now(),
            "user_studio_on_8600": user_studio_listening()}


def cpu_brand() -> str | None:
    if os.name != "nt":
        return platform.processor() or None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
    except OSError:
        return None


def git(*args: str) -> str:
    try:
        r = subprocess.run(["git", *args], check=False, cwd=ROOT, capture_output=True, text=True, timeout=30)
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def machine() -> dict:
    import bns_studio
    from bns import runtime
    vm = psutil.virtual_memory()
    return {"platform": platform.platform(), "processor": platform.processor(), "cpu": cpu_brand(),
            "logical_cpus": psutil.cpu_count(), "physical_cpus": psutil.cpu_count(logical=False),
            "ram_gb": round(vm.total / 2**30, 1), "python": platform.python_version(),
            "gpu": runtime.gpu_description(), "power_plan": runtime.power_plan(), "commit": git("rev-parse", "--short",
                                                                                                "HEAD"),
            "uncommitted_backend_files": [ln[3:] for ln in git("status", "--porcelain", "backend").splitlines()],
            "backend_code": str(Path(bns_studio.__file__).parent),
            "backend_code_note": "the bns_studio package the measured processes import (PYTHONPATH may name an export "
                                 "of a commit: the before run measures the code of HEAD)"}


class Lock:
    """The shared measurement lock: a directory made atomically; waits 30 s between tries; a lock older than
    45 minutes is taken over (its owner is recorded)."""

    def __init__(self, path: Path | None, what: str):
        self.path, self.what, self.waited_s, self.took_over = (Path(path) if path else None), what, 0.0, None

    def __enter__(self):
        if self.path is None:
            return self
        t0 = time.monotonic()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        while True:
            try:
                self.path.mkdir()
                break
            except FileExistsError:
                try:
                    age = time.time() - self.path.stat().st_mtime
                except OSError:
                    continue
                if age > 45 * 60:
                    owner = next((p.read_text(encoding="utf-8", errors="replace") for p in self.path.glob("*")), "")
                    self.took_over = {"age_s": round(age), "owner": owner.strip()}
                    shutil.rmtree(self.path, ignore_errors=True)
                    continue
                print(f"measurement lock held ({age:.0f} s); waiting 30 s", flush=True)
                time.sleep(30)
        (self.path / "owner.txt").write_text(f"p6-backend {now()} {self.what}\n", encoding="utf-8")
        self.waited_s = round(time.monotonic() - t0, 1)
        return self

    def __exit__(self, *exc):
        if self.path is not None:
            shutil.rmtree(self.path, ignore_errors=True)


class Sampler(threading.Thread):
    """Resident memory of a process tree, sampled every `interval` seconds: peak of the sum and of each process."""

    def __init__(self, pid_fn, interval: float = 0.05):
        super().__init__(daemon=True)
        self.pid_fn, self.interval = pid_fn, interval
        self.stop_event = threading.Event()
        self.peak_total = 0
        self.peak: dict[int, int] = {}
        self.names: dict[int, str] = {}
        self.wset: dict[int, int] = {}
        self.samples = 0

    def run(self):
        while not self.stop_event.is_set():
            total = 0
            for pid in self.pid_fn() or []:
                try:
                    p = psutil.Process(pid)
                    mi = p.memory_info()
                    self.names.setdefault(pid, " ".join(p.cmdline()[1:4])[:120])
                except (psutil.Error, OSError):
                    continue
                total += mi.rss
                self.peak[pid] = max(self.peak.get(pid, 0), mi.rss)
                if hasattr(mi, "peak_wset"):
                    self.wset[pid] = max(self.wset.get(pid, 0), mi.peak_wset)
            self.peak_total = max(self.peak_total, total)
            self.samples += 1
            self.stop_event.wait(self.interval)

    def stop(self) -> dict:
        self.stop_event.set()
        self.join(5)
        mib = 2**20
        return {"samples": self.samples, "interval_s": self.interval,
                "peak_total_rss_mib": round(self.peak_total / mib, 1),
                "processes": [{"pid": pid, "cmd": self.names.get(pid), "peak_rss_mib": round(v / mib, 1),
                               "peak_working_set_mib": round(self.wset[pid] / mib, 1) if pid in self.wset else None}
                              for pid, v in sorted(self.peak.items(), key=lambda kv: -kv[1])]}


def tree(pid: int) -> list[int]:
    """The process and its descendants (a virtual environment's python.exe on Windows is a launcher whose child is
    the interpreter)."""
    try:
        p = psutil.Process(pid)
        return [p.pid, *(c.pid for c in p.children(recursive=True))]
    except psutil.Error:
        return []


# ---------------------------------------------------------------- temporary roots
def copy_rel(rel: str, root: Path) -> None:
    src, dst = ROOT / rel, root / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    elif src.is_file():
        shutil.copy2(src, dst)


def real_copy(base: Path) -> tuple[Path, Path, dict]:
    """(root, pristine data folder, what was copied): built once under base/real, reused by every session."""
    root, pristine = base / "real" / "repo", base / "real" / "studio-pristine"
    record = base / "real" / "copy.json"
    if record.is_file() and (pristine / "bns.sqlite").is_file():
        return root, pristine, json.loads(record.read_text(encoding="utf-8"))
    shutil.rmtree(base / "real", ignore_errors=True)
    t0 = time.perf_counter()
    for rel in COPY:
        copy_rel(rel, root)
    copied = time.perf_counter() - t0
    from bns_studio.database import Database, upgrade
    from bns_studio.migration.importer import run_import
    building = base / "real" / "studio-build"
    db = Database(building / "bns.sqlite")
    t1 = time.perf_counter()
    upgrade(db)
    report = run_import(root, db, building / "migrations", backup_dir=building / "backups")
    imported = time.perf_counter() - t1
    db.dispose()
    pristine.mkdir(parents=True)
    with sqlite3.connect(building / "bns.sqlite") as src, sqlite3.connect(pristine / "bns.sqlite") as dst:
        src.backup(dst)
    for sub in ("migrations",):
        if (building / sub).is_dir():
            shutil.copytree(building / sub, pristine / sub)
    files = sum(1 for _ in root.rglob("*") if _.is_file())
    size = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    info = {"made_utc": now(), "paths": list(COPY), "files": files, "mib": round(size / 2**20, 1),
            "copy_seconds": round(copied, 1), "import_seconds": round(imported, 1), "import_state": report.state,
            "runs": len(list((root / "outputs" / "runs").glob("*/*/manifest.json"))),
            "experiments": len(list((root / "outputs" / "experiments").glob("*.json"))),
            "pathgain_entries": len(list((root / "data" / "cache" / "pathgain").glob("*/*.npz"))),
            "workspace_run_folders": len(list((root / "outputs" / "app_runs" / "workspace").glob("*/request.json")))}
    record.write_text(json.dumps(info, indent=1), encoding="utf-8")
    return root, pristine, info


def session_data(base: Path, pristine: Path, name: str) -> Path:
    data = base / "sessions" / name
    shutil.rmtree(data, ignore_errors=True)
    shutil.copytree(pristine, data)
    return data


def job_root(base: Path, name: str) -> tuple[Path, Path]:
    """(root, data): the demonstration project of the study district with scripts/run_workspace.py, imported."""
    from archive_tree import project_root
    folder = base / "jobs" / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    root, db, _ = project_root(folder)
    db.dispose()
    (root / "scripts").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "scripts" / "run_workspace.py", root / "scripts" / "run_workspace.py")
    return root, folder / "studio"


def demo_config() -> dict:
    return json.loads(PINNED.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- a server in its own process
def wait_listening(port: int, deadline: float) -> float | None:
    """perf_counter() of the first accepted connection (50 ms connect timeouts: Windows needs about 2 s to refuse a
    connection to a closed loopback port)."""
    while time.perf_counter() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.05):
                return time.perf_counter()
        except OSError:
            time.sleep(0.005)
    return None


def port_bindable(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def stop_process(proc: subprocess.Popen, timeout: float = 20.0, port: int | None = None) -> dict:
    """Ctrl+Break to the process group (uvicorn shuts down gracefully), wait for the whole process tree (uv, the
    virtual environment's launcher and the interpreter), kill what is left, then wait until nothing holds `port`
    (the next start must not find this server still answering)."""
    procs = []
    for pid in tree(proc.pid):
        try:
            procs.append(psutil.Process(pid))
        except psutil.Error:
            pass
    t0 = time.perf_counter()
    if proc.poll() is None:
        try:
            os.kill(proc.pid, signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
        except OSError:
            pass
    _, alive = psutil.wait_procs(procs, timeout=timeout)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(alive, timeout=10)
    if port is not None:
        deadline = time.perf_counter() + 15
        while not port_bindable(port) and time.perf_counter() < deadline:
            time.sleep(0.05)
    return {"stop_seconds": round(time.perf_counter() - t0, 2), "killed": len(alive)}


class Server:
    def __init__(self, root: Path, data: Path, port: int, log: Path, env: dict | None = None):
        self.root, self.data, self.port, self.log = root, data, port, log
        self.env = {**os.environ, "BNS_STUDIO_AUTO_IMPORT": "0", "PYTHONIOENCODING": "utf-8", **(env or {})}
        self.env.pop("BNS_EXPERIMENTS_DIR", None)
        self.proc: subprocess.Popen | None = None
        self.token = ""

    def __enter__(self):
        self.log.parent.mkdir(parents=True, exist_ok=True)
        out = open(self.log, "w", encoding="utf-8")
        self.t_start = time.perf_counter()
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        self.proc = subprocess.Popen([sys.executable, "-c", LAUNCH, str(self.root), str(self.data), str(self.port),
                                      str(self.data / "no-static")], cwd=self.root, env=self.env, stdout=out,
                                     stderr=subprocess.STDOUT, creationflags=flags)
        if wait_listening(self.port, time.perf_counter() + 180) is None:
            raise RuntimeError(f"server on {self.port} did not start; see {self.log}")
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=600)
        self.ready_s = time.perf_counter() - self.t_start
        self.token = self.client.get("/api/v1/session").json()["csrf_token"]
        return self

    def __exit__(self, *exc):
        self.client.close()
        self.stopped = stop_process(self.proc, port=self.port)

    def get(self, url, **kw):
        return self.client.get(url, **kw)

    def post(self, url, body=None, **kw):
        return self.client.post(url, json=body, headers={"X-CSRF-Token": self.token, **kw.pop("headers", {})}, **kw)


def timed_requests(fn, n: int) -> dict:
    """First call (timed on its own) and n further calls; status codes and response size recorded."""
    t = time.perf_counter()
    r = fn(0)
    first = (time.perf_counter() - t) * 1000
    samples, codes = [], defaultdict(int)
    codes[r.status_code] += 1
    for i in range(1, n + 1):
        t = time.perf_counter()
        r = fn(i)
        samples.append((time.perf_counter() - t) * 1000)
        codes[r.status_code] += 1
    return {"first_ms": round(first, 2), **stats(samples), "status": dict(codes), "bytes": len(r.content)}


# ---------------------------------------------------------------- startup
def startup(base: Path, lock: Path) -> dict:
    out: dict = {}
    port = PORTS["startup"]
    env = {**os.environ, "BNS_STUDIO_AUTO_IMPORT": "0", "PYTHONIOENCODING": "utf-8"}
    env.pop("BNS_EXPERIMENTS_DIR", None)
    with Lock(lock, "startup") as lk:
        out["lock_waited_s"] = lk.waited_s
        out["load"] = load_note()
        samples = []
        for _ in range(5):
            t = time.perf_counter()
            subprocess.run(["uv", "run", "python", "-c", "pass"], check=False, cwd=ROOT, env=env, capture_output=True)
            samples.append((time.perf_counter() - t) * 1000)
        out["uv_run_python_pass"] = stats(samples)
        samples = []
        for _ in range(5):
            t = time.perf_counter()
            subprocess.run([sys.executable, "-c", "import bns_studio.main"], check=False, cwd=ROOT, env=env,
                           capture_output=True)
            samples.append((time.perf_counter() - t) * 1000)
        out["python_import_bns_studio_main"] = stats(samples)

        def start(data: Path) -> dict:
            log = data.parent / f"{data.name}.log"
            data.parent.mkdir(parents=True, exist_ok=True)
            deadline = time.perf_counter() + 30
            while not port_bindable(port) and time.perf_counter() < deadline:     # nothing left from the last start
                time.sleep(0.05)
            flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
            t0 = time.perf_counter()
            with open(log, "w", encoding="utf-8") as fh:
                cmd = ["uv", "run", "python", "-m", "bns_studio", "--no-browser", "--port", str(port)]
                proc = subprocess.Popen(cmd, cwd=ROOT, env={**env, "BNS_STUDIO_DATA": str(data)}, stdout=fh,
                                        stderr=subprocess.STDOUT, creationflags=flags)
                listening = wait_listening(port, t0 + 180)
                t1 = time.perf_counter()
                ok = httpx.get(f"http://127.0.0.1:{port}/api/v1/health", timeout=60)
                t2 = time.perf_counter()
                again = httpx.get(f"http://127.0.0.1:{port}/api/v1/health", timeout=60)
                t3 = time.perf_counter()
                own = proc.poll() is None            # still serving: the answer came from the server this start made
                stopped = stop_process(proc, port=port)
            return {"listening_s": round(listening - t0, 3) if listening else None,
                    "first_200_s": round(t2 - t0, 3) if ok.status_code == 200 else None,
                    "first_health_request_ms": round((t2 - t1) * 1000, 1),
                    "second_health_request_ms": round((t3 - t2) * 1000, 1),
                    "status": [ok.status_code, again.status_code], "own_server": own,
                    **stopped}

        runs = base / "startup"
        shutil.rmtree(runs, ignore_errors=True)
        out["first_run"] = [start(runs / f"fresh-{k}") for k in range(3)]        # no database yet: created at start
        out["repeat"] = [start(runs / "fresh-0") for _ in range(5)]               # database at head, same folder
        out["note"] = ("repository root (read only), BNS_STUDIO_DATA under the temporary base, no legacy import; "
                       "first_run: a new data folder each time (the schema is created); repeat: the same folder again. "
                       "A cold start after a reboot was not possible (the file cache is warm)")
        out["steps"] = steps(base)
    return out


STEPS = r"""
import json, sys, time
from pathlib import Path
import ctypes, os
if os.name == "nt":                      # bns.runtime.disable_power_throttling, without importing bns first
    class _S(ctypes.Structure):
        _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]
    _k = ctypes.WinDLL("kernel32")
    _k.GetCurrentProcess.restype = ctypes.c_void_p
    _st = _S(1, 1, 0)
    _k.SetProcessInformation(ctypes.c_void_p(_k.GetCurrentProcess()), 4, ctypes.byref(_st), ctypes.sizeof(_st))
t0 = time.perf_counter()
import bns_studio.main as main
t_import = time.perf_counter() - t0
t0 = time.perf_counter()
import uvicorn
t_uvicorn = time.perf_counter() - t0
from fastapi.testclient import TestClient
from bns_studio.settings import Settings
from bns_studio.database import engine as eng
from bns_studio.jobs import supervisor as sup
from bns_studio.artifacts import ArtifactStore
from bns_studio.api import system
timings = {"import_bns_studio_main_s": round(t_import, 3), "import_uvicorn_s": round(t_uvicorn, 3)}
def wrap(obj, name, label):
    fn = getattr(obj, name)
    def timed(*a, **k):
        t = time.perf_counter()
        try:
            return fn(*a, **k)
        finally:
            timings[label] = round(timings.get(label, 0.0) + time.perf_counter() - t, 4)
    setattr(obj, name, timed)
wrap(eng, "current_revision", "current_revision_s")
wrap(eng, "head_revision", "head_revision_s")
wrap(sup, "server_holding", "server_holding_s")
wrap(main, "upgrade", "upgrade_s")
wrap(ArtifactStore, "reconcile", "artifact_reconcile_s")
wrap(system, "_engine", "health_engine_info_s")
root, data = Path(sys.argv[1]), Path(sys.argv[2])
t = time.perf_counter()
app = main.create_app(Settings(root=root, data_dir=data, port=8699, static_dir=data / "no-static"))
timings["create_app_s"] = round(time.perf_counter() - t, 4)
names = {"first_import": "legacy_import_check_s", "_verify_after_start": "artifact_verify_thread_start_s",
         "start": "job_supervisor_thread_start_s"}
hooks = []
for fn in app.state.on_start:
    label = names.get(getattr(fn, "__name__", ""), None) or ("dataset_builds_reconcile_s" if "dataset_builds" in
                                                              fn.__code__.co_names else repr(fn))
    def timed(app, fn=fn, label=label):
        t = time.perf_counter()
        fn(app)
        timings[label] = round(time.perf_counter() - t, 4)
    hooks.append(timed)
app.state.on_start[:] = hooks
t = time.perf_counter()
with TestClient(app, base_url="http://127.0.0.1:8699") as c:
    timings["lifespan_startup_s"] = round(time.perf_counter() - t, 4)
    t = time.perf_counter()
    status = c.get("/api/v1/health").status_code
    timings["first_health_request_s"] = round(time.perf_counter() - t, 4)
    t = time.perf_counter()
    c.get("/api/v1/health")
    timings["second_health_request_s"] = round(time.perf_counter() - t, 4)
    timings["health_status"] = status
print(json.dumps(timings))
"""


def steps(base: Path) -> dict:
    """The start-up steps in a fresh process each: on a new data folder (schema created) and on an existing one,
    both on the real-data copy (sizes as on this computer); the job supervisor is not started (no adoption)."""
    root, pristine, _ = real_copy(base)
    out = {}
    env = {**os.environ, "BNS_STUDIO_AUTO_IMPORT": "0", "PYTHONIOENCODING": "utf-8"}
    for label, fresh in (("new_data_folder", True), ("existing_database", False)):
        rows = []
        for k in range(3):
            data = base / "steps" / f"{label}-{k}"
            shutil.rmtree(data, ignore_errors=True)
            if not fresh:
                shutil.copytree(pristine, data)
            r = subprocess.run([sys.executable, "-c", STEPS, str(root), str(data)], check=False, cwd=ROOT, env=env,
                               capture_output=True, text=True, encoding="utf-8")
            last = (r.stdout.strip().splitlines() or ["{}"])[-1]
            rows.append(json.loads(last) if r.returncode == 0 else {"error": r.stderr[-800:]})
        out[label] = rows
    imports = subprocess.run([sys.executable, "-X", "importtime", "-c", "import bns_studio.main"], check=False,
                             cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
    out["import_top_cumulative_ms"] = importtime(imports.stderr)
    return out


def importtime(text: str, top: int = 25) -> list[dict]:
    """The slowest imports below `import bns_studio.main` (python -X importtime: self and cumulative microseconds;
    depth 0 = imported by bns_studio.main or its package, as the tree prints them)."""
    rows = []
    for line in text.splitlines():
        if not line.startswith("import time:"):
            continue
        parts = line[len("import time:"):].split("|")
        if len(parts) != 3:
            continue
        try:
            self_us, cum_us = int(parts[0]), int(parts[1])
        except ValueError:                         # the header line
            continue
        name = parts[2]
        rows.append({"module": name.strip(), "cumulative_ms": round(cum_us / 1000, 1),
                     "self_ms": round(self_us / 1000, 1), "depth": (len(name) - len(name.lstrip()) - 1) // 2})
    return sorted((r for r in rows if r["depth"] <= 2), key=lambda r: -r["cumulative_ms"])[:top]


# ---------------------------------------------------------------- api
def configs() -> dict:
    """The demonstration as committed (fully cached), with a second station on an untraced bearing (partly cached),
    and with its station on that bearing (nothing cached)."""
    demo = demo_config()
    partial = copy.deepcopy(demo)
    partial["stations"].append({**partial["stations"][0], "station_id": "S2", "azimuth_deg": UNTRACED_BEARING})
    uncached = copy.deepcopy(demo)
    uncached["stations"][0]["azimuth_deg"] = UNTRACED_BEARING
    return {"cached": demo, "partial": partial, "uncached": uncached}


def api(base: Path, lock: Path, label: str) -> dict:
    root, pristine, info = real_copy(base)
    data = session_data(base, pristine, f"api-{label}")
    out: dict = {"data": info}
    with Lock(lock, "api") as lk, Server(root, data, PORTS["api"], base / "logs" / f"api-{label}.log",
                                         env={"DRJIT_CACHE_DIR": str(base / "kernels-api")}) as srv:
        out["lock_waited_s"] = lk.waited_s
        sampler = Sampler(lambda: tree(srv.proc.pid))
        sampler.start()
        # the supervisor adopts the copied workspace run folders and imports their runs at its first tick
        for _ in range(240):
            jobs = srv.get("/api/v1/jobs", params={"limit": 200}).json()
            if len(jobs) >= info["workspace_run_folders"]:
                break
            time.sleep(0.5)
        time.sleep(3.0)
        out["load"] = load_note()
        out["server_ready_s"] = round(srv.ready_s, 2)
        cfg = configs()
        demo = cfg["cached"]
        r: dict = {}
        n = 30
        r["health"] = timed_requests(lambda i: srv.get("/api/v1/health"), n)
        r["runs_list"] = timed_requests(lambda i: srv.get("/api/v1/runs"), n)
        r["run_detail"] = timed_requests(lambda i: srv.get(f"/api/v1/runs/{DEMO_RUN}"), n)
        grid = f"/api/v1/runs/{DEMO_RUN}/grids/{CARRIER}/sinr_db"
        r["run_grid_meta"] = timed_requests(lambda i: srv.get(grid + "/meta"), n)
        r["run_grid_binary"] = timed_requests(lambda i: srv.get(grid), n)
        tag = srv.get(grid).headers.get("etag")
        r["run_grid_binary_304"] = timed_requests(lambda i: srv.get(grid, headers={"If-None-Match": tag}), n)
        r["run_outdoor_mask"] = timed_requests(lambda i: srv.get(f"/api/v1/runs/{DEMO_RUN}/grids/outdoor"), n)
        r["experiments_list"] = timed_requests(lambda i: srv.get("/api/v1/experiments"), n)
        r["experiment_detail"] = timed_requests(lambda i: srv.get(f"/api/v1/experiments/{DEMO}"), n)
        for name, c in cfg.items():             # first request: the server's trace-cache memory is cold
            body = {"config": c}
            r[f"trace_status_{name}"] = timed_requests(lambda i, b=body: srv.post(
                "/api/v1/experiments/trace-status", b), n)
            res = srv.post("/api/v1/experiments/trace-status", body).json()
            r[f"trace_status_{name}"].update(jobs=res["all"]["jobs"], cached=res["all"]["cached"],
                                             missing=res["all"]["missing"])
        r["validate"] = timed_requests(lambda i: srv.post("/api/v1/experiments/validate", {"config": demo}), n)
        pv = {"config": demo, "carrier_id": CARRIER, "layer": "sinr_db"}
        r["preview_meta_same_body"] = timed_requests(lambda i: srv.post("/api/v1/preview", pv), n)
        station = demo["stations"][0]
        # drag targets: the roofs the site rule accepts (a station is placed only on a roof: no hypothetical ones)
        roofs = srv.post("/api/v1/experiments/rule-roofs", {"config": demo}).json()["candidates"]
        positions = [(c["lon"], c["lat"]) for c in roofs[1:]] * (1 + (n + 1) // max(1, len(roofs) - 1))

        def drag(i):
            lon, lat = positions[i]
            return srv.post("/api/v1/preview/grid", {**pv, "stations": [{"station": station, "lon": lon, "lat": lat}]})
        r["preview_grid_drag"] = {**timed_requests(drag, n),
                                  "note": "a new dragged position each request (no preview-cache hit)"}
        ev = {"config": demo, "carrier": CARRIER, "generations": True, "scope": "all"}
        r["evaluate_saved_from_cache"] = {**timed_requests(lambda i: srv.post("/api/v1/experiments/evaluate", ev),
                                                           20),
                                          "note": "first: computed; then the same request (answered from memory)"}
        eid = srv.post("/api/v1/experiments/evaluate", ev).json()["evaluation_id"]
        r["evaluation_grid_binary"] = timed_requests(
            lambda i: srv.get(f"/api/v1/experiments/evaluations/{eid}/grids/sinr_db"), n)

        def radio(i):
            c = copy.deepcopy(demo)
            c["radio"] = {**c["radio"], "noise_figure_db": 9.0 + 0.001 * (i + 1)}
            return srv.post("/api/v1/experiments/evaluate", {**ev, "config": c})
        r["evaluate_radio_change"] = {**timed_requests(radio, 20),
                                      "note": "a new noise figure each request: every carrier re-evaluated from the "
                                              "cached traces (radio-only change)"}
        r["comparison_cdf"] = timed_requests(
            lambda i: srv.get(f"/api/v1/analysis/runs/{DEMO_RUN}/cdf/{CARRIER}/sinr_db"), n)
        r["run_distribution"] = timed_requests(
            lambda i: srv.get(f"/api/v1/runs/{DEMO_RUN}/distributions/{CARRIER}/sinr_db"), n)
        r["jobs_list"] = timed_requests(lambda i: srv.get("/api/v1/jobs"), n)
        r["projects_list"] = timed_requests(lambda i: srv.get("/api/v1/projects"), n)
        r["study_areas"] = timed_requests(lambda i: srv.get("/api/v1/study-areas"), n)
        buildings = f"/api/v1/study-areas/{demo['area']}/variants/{demo['variant']}/buildings"
        r["buildings_layer"] = timed_requests(lambda i: srv.get(buildings), n)
        r["presentation"] = timed_requests(lambda i: srv.get("/api/v1/presentation"), n)
        r["technologies"] = timed_requests(lambda i: srv.get("/api/v1/technologies"), n)
        r["tile_archives"] = timed_requests(lambda i: srv.get("/api/v1/tiles"), n)
        r["validation_overview"] = timed_requests(lambda i: srv.get("/api/v1/validation"), n)
        r["site_plans"] = timed_requests(lambda i: srv.get("/api/v1/planning/plans"), n)
        r["research_status"] = timed_requests(lambda i: srv.get("/api/v1/projects/research-status"), n)
        r["incomplete_runs"] = timed_requests(lambda i: srv.get("/api/v1/runs/incomplete"), 20)
        r["storage_inventory"] = timed_requests(lambda i: srv.get("/api/v1/storage"), 20)
        r["data_storage"] = timed_requests(lambda i: srv.get("/api/v1/data/storage"), 20)
        r["data_integrity"] = timed_requests(lambda i: srv.post("/api/v1/data/integrity"), 20)

        def hello(i):
            t = time.perf_counter()
            with srv.client.stream("GET", "/api/v1/events") as resp:
                for line in resp.iter_lines():
                    if line.startswith("event: hello"):
                        break
            ms = (time.perf_counter() - t) * 1000
            return ms
        hellos = [hello(i) for i in range(21)]
        r["events_hello"] = {"first_ms": round(hellos[0], 2), **stats(hellos[1:]),
                             "note": "GET /api/v1/events until the hello frame"}
        out["endpoints"] = r
        out["server_memory"] = sampler.stop()
    out["server_stopped"] = srv.stopped
    return out


# ---------------------------------------------------------------- db
def db_section(base: Path, lock: Path, label: str) -> dict:
    """The SQL the API and the supervisor issue (SQLAlchemy cursor events), in-process on the real-data copy: per
    statement count, time, rows; EXPLAIN QUERY PLAN of the heaviest; table row counts and indexes."""
    from fastapi.testclient import TestClient
    from sqlalchemy import event

    from bns_studio.main import create_app
    from bns_studio.settings import Settings

    root, pristine, _ = real_copy(base)
    data = session_data(base, pristine, f"db-{label}")
    os.environ["BNS_STUDIO_AUTO_IMPORT"] = "0"
    os.environ.pop("BNS_EXPERIMENTS_DIR", None)
    app = create_app(Settings(root=root, data_dir=data, port=8698, static_dir=data / "no-static",
                              extra_hosts=("testserver",)))
    seen: dict[str, dict] = {}
    local = threading.local()

    def before(conn, cursor, statement, parameters, context, executemany):
        local.t = time.perf_counter()

    def after(conn, cursor, statement, parameters, context, executemany):
        ms = (time.perf_counter() - getattr(local, "t", time.perf_counter())) * 1000
        row = seen.setdefault(statement, {"count": 0, "total_ms": 0.0, "max_ms": 0.0, "samples": [], "params": None,
                                          "rows": None})
        row["count"] += 1
        row["total_ms"] += ms
        row["max_ms"] = max(row["max_ms"], ms)
        row["samples"].append(ms)
        row["params"] = parameters
        row["rows"] = cursor.rowcount if cursor.rowcount is not None and cursor.rowcount >= 0 else row["rows"]

    event.listen(app.state.db.engine, "before_cursor_execute", before)
    event.listen(app.state.db.engine, "after_cursor_execute", after)
    out: dict = {}
    with Lock(lock, "db") as lk, TestClient(app, base_url="http://127.0.0.1:8698") as c:
        out["lock_waited_s"] = lk.waited_s
        out["load"] = load_note()
        token = c.get("/api/v1/session").json()["csrf_token"]
        time.sleep(4.0)                           # supervisor: recovery, adoption, linking of the copied runs
        seen.clear()
        jobs = c.get("/api/v1/jobs", params={"limit": 200}).json()
        job = jobs[0]["job_id"] if jobs else None
        projects = c.get("/api/v1/projects").json()
        for _ in range(20):
            c.get("/api/v1/jobs")
            c.get("/api/v1/jobs", params={"limit": 200})
            c.get("/api/v1/projects")
            if projects:
                c.get(f"/api/v1/projects/{projects[0]['id']}")
            if job:
                c.get(f"/api/v1/jobs/{job}")
                c.get(f"/api/v1/jobs/{job}/events")
            c.get("/api/v1/events/since", params={"after": 0})
            c.get("/api/v1/health")
            c.get("/api/v1/data/storage")
            c.get("/api/v1/study-areas")
            c.get("/api/v1/runs")
            c.get(f"/api/v1/runs/{DEMO_RUN}")
            c.post("/api/v1/data/integrity", headers={"X-CSRF-Token": token})
        time.sleep(5.0)                           # supervisor ticks (lease, live jobs, queue)
        statements = sorted(seen.items(), key=lambda kv: -kv[1]["total_ms"])
        plans = []
        with app.state.db.engine.connect() as conn:
            for stmt, row in statements[:15]:
                try:
                    if stmt.lstrip().upper().startswith(("SELECT", "UPDATE", "DELETE", "INSERT", "WITH")):
                        plan = [list(p) for p in conn.exec_driver_sql("EXPLAIN QUERY PLAN " + stmt,
                                                                      row["params"] or ()).fetchall()]
                    else:
                        plan = None
                except Exception as exc:          # noqa: BLE001 - recorded
                    plan = f"{type(exc).__name__}: {exc}"[:300]
                plans.append({"statement": " ".join(stmt.split())[:600], "count": row["count"],
                              "total_ms": round(row["total_ms"], 2), "median_ms": round(statistics.median(
                                  row["samples"]), 3), "max_ms": round(row["max_ms"], 2), "rowcount": row["rows"],
                              "plan": [p[-1] for p in plan] if isinstance(plan, list) else plan})
            tables = [t for (t,) in conn.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            counts = {t: conn.exec_driver_sql(f'SELECT count(*) FROM "{t}"').scalar() for t in tables}
            indexes = [list(r) for r in conn.exec_driver_sql(
                "SELECT tbl_name, name FROM sqlite_master WHERE type='index' ORDER BY tbl_name, name")]
        out["statements_total"] = {"distinct": len(seen), "executions": sum(r["count"] for r in seen.values()),
                                   "total_ms": round(sum(r["total_ms"] for r in seen.values()), 1)}
        out["heaviest"] = plans
        out["row_counts"] = counts
        out["indexes"] = indexes
        out["database_mib"] = round((data / "bns.sqlite").stat().st_size / 2**20, 1)
        out["workload"] = ("20 x (jobs, jobs?limit=200, projects, project, job, job events, events/since, health, "
                           "data/storage, study-areas, runs, run detail, integrity) + 5 s of supervisor ticks")
    return out


# ---------------------------------------------------------------- cache
def cache_section(base: Path, lock: Path) -> dict:
    """PathGainCache.has (re-hashes the npz each call) against the API's TraceCache (hash once per file stamp), and
    the trace status of a fully, partly and not cached design: first call (cold memory) and repeated."""
    from bns.app import experiments as xp
    from bns.app import workspace as ws
    from bns.simulation.cache import PathGainCache
    from bns_studio.services import design as dz

    root, _, _ = real_copy(base)
    out: dict = {}
    with Lock(lock, "cache") as lk:
        out["lock_waited_s"] = lk.waited_s
        out["load"] = load_note()
        cfg = configs()
        d = dz.design(root, cfg["cached"])
        keys = list(dict.fromkeys(sj.job.key() for js in ws.jobs(d.ctx, d.stations, d.selected).values() for sj in js))
        cache = PathGainCache(root / "data" / "cache" / "pathgain")
        sizes = [cache.paths(k)[0].stat().st_size for k in keys]
        samples = []
        for _ in range(5):
            for k in keys:
                t = time.perf_counter()
                assert cache.has(k)
                samples.append((time.perf_counter() - t) * 1000)
        out["pathgain_cache_has"] = {**stats(samples), "entries": len(keys),
                                     "npz_kib_median": round(statistics.median(sizes) / 1024, 1),
                                     "npz_kib_max": round(max(sizes) / 1024, 1)}
        cold, warm = [], []
        for _ in range(5):
            tc = dz.TraceCache(root / "data" / "cache" / "pathgain")
            for k in keys:
                t = time.perf_counter()
                tc.has(k)
                cold.append((time.perf_counter() - t) * 1000)
            for k in keys:
                t = time.perf_counter()
                tc.has(k)
                warm.append((time.perf_counter() - t) * 1000)
        out["trace_cache_has_first"] = stats(cold)
        out["trace_cache_has_repeat"] = stats(warm)
        missing = []
        for k in keys:
            alt = "ff" + k[2:]
            t = time.perf_counter()
            cache.has(alt)
            missing.append((time.perf_counter() - t) * 1000)
        out["pathgain_cache_has_missing_entry"] = stats(missing)
        status = {}
        for name, c in cfg.items():
            dz.design(root, c)                    # the experiment context loaded: only the trace memory is cold
            dz._TRACE_CACHES.clear()
            dz._TIMED.clear()
            t = time.perf_counter()
            first = dz.trace_status(root, c)
            t_first = (time.perf_counter() - t) * 1000
            again = []
            for _ in range(20):
                t = time.perf_counter()
                dz.trace_status(root, c)
                again.append((time.perf_counter() - t) * 1000)
            status[name] = {"first_ms": round(t_first, 1), **stats(again), "jobs": first["all"]["jobs"],
                            "cached": first["all"]["cached"], "missing": first["all"]["missing"]}
        out["trace_status_in_process"] = status
        e = xp.Experiment.from_dict(cfg["cached"])
        out["experiment_context_cold_ms"] = timed_once(lambda: xp.context(root, e))
    return out


def timed_once(fn) -> float:
    t = time.perf_counter()
    fn()
    return round((time.perf_counter() - t) * 1000, 1)


# ---------------------------------------------------------------- jobs: cancellation, traces, memory
def job_config(bearing: float, *, profile: str = "preview", backend: str = "cpu", cached: bool = False) -> dict:
    """The demonstration (one station) on one carrier; preview profile unless `profile`; `cached`: as committed
    (every trace in the root's cache: the run only evaluates)."""
    c = demo_config()
    c["experiment_id"] = f"phase6-perf-{profile}-{backend}-{int(bearing * 10)}"
    c["name"] = f"Phase 6 backend measurement ({profile}, {backend}, bearing {bearing:g})"
    c["notes"] = "Web studio Phase 6: timing of jobs, cancellation and traces on a temporary root."
    c["origin"] = {}
    if not cached:
        c["stations"][0]["azimuth_deg"] = bearing
        if profile == "preview":
            c.update(profile="preview", cell_size_m=25.0, rays_per_site=100_000_000)
        c["backend"] = backend
    for carrier in c["carriers"]:
        carrier["selected"] = carrier["id"] == CARRIER
    return c


def job_state(srv: Server, job_id: str) -> dict:
    return srv.get(f"/api/v1/jobs/{job_id}").json()


def wait_job(srv: Server, job_id: str, states, timeout: float = 3600.0, poll: float = 0.02) -> tuple[dict, float]:
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        j = job_state(srv, job_id)
        if j["state"] in states:
            return j, time.perf_counter()
        time.sleep(poll)
    raise TimeoutError(f"job {job_id} not in {states} after {timeout} s")


def log_has(root: Path, job: dict, head: str) -> bool:
    folder = job.get("legacy_folder")
    if not folder:
        return False
    try:
        text = (root / folder / "log.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return any(line.startswith(head) for line in text.splitlines())


def workers(pid: int) -> list[int]:
    """Engine worker processes (python -m bns.simulation.worker) below a run process."""
    out = []
    for p in tree(pid):
        try:
            if "bns.simulation.worker" in " ".join(psutil.Process(p).cmdline()):
                out.append(p)
        except psutil.Error:
            continue
    return out


def last_reason(srv: Server, job_id: str) -> str | None:
    """The reason the job's last state change recorded (job events)."""
    items = srv.get(f"/api/v1/jobs/{job_id}/events", params={"limit": 1000}).json()["items"]
    states = [e["payload"] for e in items if e["type"] == "state"]
    return (states[-1].get("reason") if states else None)


def gone_after(pids: list[int], t_ref: float, timeout: float = 120.0) -> float | None:
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        if not any(psutil.pid_exists(p) and _running(p) for p in pids):
            return round(time.perf_counter() - t_ref, 3)
        time.sleep(0.01)
    return None


def _running(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def trace_record(root: Path, job: dict) -> dict:
    """Per-trace seconds and worker peaks from the run's log and the committed cache manifests."""
    folder = root / job["legacy_folder"]
    lines = (folder / "log.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    attempts = [json.loads(ln.split(" ", 1)[1]) for ln in lines if ln.startswith("ATTEMPT ")]
    progress = [ln for ln in lines if ln.startswith("PROGRESS ")]
    workload = next((json.loads(ln.split(" ", 1)[1]) for ln in lines if ln.startswith("WORKLOAD ")), None)
    plan = next((json.loads(ln.split(" ", 1)[1]) for ln in lines if ln.startswith("PLAN ")), None)
    done = next((json.loads(ln.split(" ", 1)[1]) for ln in lines if ln.startswith("DONE ")), None)
    traces = []
    run = job.get("output_run")
    manifests = []
    if run:
        m = json.loads(next((root / "outputs" / "runs").glob(f"*/{run}/manifest.json")).read_text(encoding="utf-8"))
        for j in m.get("jobs") or []:
            p = root / "data" / "cache" / "pathgain" / j["key"][:2] / f"{j['key']}.json"
            if p.is_file():
                manifests.append(json.loads(p.read_text(encoding="utf-8")))
    for mf in manifests:
        traces.append({"seconds": mf.get("seconds"), "worker_peak_working_set_gb": mf.get("worker_peak_working_set_gb"),
                       "worker_peak_commit_gb": mf.get("worker_peak_commit_gb"),
                       "variant": (mf.get("runtime") or {}).get("variant"), "threads": (mf.get("runtime") or {}).get(
                           "threads")})
    return {"workload": workload, "plan": plan, "attempts": attempts, "progress_lines": progress, "done": done,
            "traces": traces}


def submit(srv: Server, config: dict, **extra) -> dict:
    r = srv.post("/api/v1/jobs", {"experiment": config, "carriers": [CARRIER], **extra})
    if r.status_code != 202:
        raise RuntimeError(f"job refused: {r.status_code} {r.text[:400]}")
    return r.json()


def run_job(srv: Server, root: Path, config: dict, label: str) -> dict:
    """Submit, follow to completion; process-tree memory sampled; trace breakdown from the log and the cache."""
    t0 = time.perf_counter()
    job = submit(srv, config)
    pid_holder: dict = {}

    def pids():
        if "pid" not in pid_holder:
            j = job_state(srv, job["job_id"])
            if j.get("pid"):
                pid_holder["pid"] = j["pid"]
            else:
                return []
        return tree(pid_holder["pid"])
    sampler = Sampler(pids, interval=0.1)
    sampler.start()
    done, t1 = wait_job(srv, job["job_id"], ("completed", "failed", "cancelled", "interrupted"), poll=0.25)
    memory = sampler.stop()
    return {"label": label, "state": done["state"], "error": done.get("error"), "wall_s": round(t1 - t0, 2),
            "elapsed_s": done.get("elapsed_seconds"), "memory": memory, **trace_record(root, done)}


def jobs_section(base: Path, lock: Path, standard: bool) -> dict:
    root, data = job_root(base, "cpu")
    kernels = base / "jobs" / "cpu" / "kernels"
    shutil.rmtree(kernels, ignore_errors=True)
    out: dict = {"root": "temporary (demonstration project, backend/tests/archive_tree.py)",
                 "kernel_cache": "empty at the first trace (DRJIT_CACHE_DIR under the temporary base)"}
    with Lock(lock, "jobs") as lk, Server(root, data, PORTS["jobs"], base / "logs" / "jobs.log",
                                          env={"DRJIT_CACHE_DIR": str(kernels)}) as srv:
        out["lock_waited_s"] = lk.waited_s
        out["load"] = load_note()
        # cancellation while queued: a job scheduled an hour ahead stays queued
        later = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        q = submit(srv, job_config(101.0), not_before=later)
        t = time.perf_counter()
        r = srv.post(f"/api/v1/jobs/{q['job_id']}/cancel")
        t_resp = time.perf_counter() - t
        j, t_end = wait_job(srv, q["job_id"], ("cancelled",), timeout=30)
        out["cancel_queued"] = {"state_before": q["state"], "response_ms": round(t_resp * 1000, 1),
                                "state_in_response": r.json()["state"], "terminal_s": round(t_end - t, 3)}
        # traces: a cold kernel cache, then a warm one (another bearing: new keys)
        out["trace_preview_cold_kernels"] = run_job(srv, root, job_config(11.0), "preview, empty kernel cache")
        out["trace_preview_warm_kernels"] = run_job(srv, root, job_config(13.0), "preview, kernels cached")
        # cancellation while a worker traces (the worker process exists and has started its trace)
        rj = submit(srv, job_config(17.0))
        j, _ = wait_job(srv, rj["job_id"], ("running",), timeout=120)
        t_wait = time.perf_counter()
        while time.perf_counter() - t_wait < 120:
            j = job_state(srv, rj["job_id"])
            if j.get("pid") and workers(j["pid"]):
                break
            time.sleep(0.05)
        time.sleep(3.0)                          # past the worker's start-up: it compiles or traces
        pids, running_workers = tree(j["pid"]), workers(j["pid"])
        t = time.perf_counter()
        r = srv.post(f"/api/v1/jobs/{rj['job_id']}/cancel")
        t_resp = time.perf_counter() - t
        j2, t_end = wait_job(srv, rj["job_id"], ("cancelled", "completed", "failed"), timeout=300)
        out["cancel_running"] = {"processes_before": len(pids), "workers_before": len(running_workers),
                                 "response_ms": round(t_resp * 1000, 1),
                                 "state_in_response": r.json()["state"], "terminal_state": j2["state"],
                                 "terminal_s": round(t_end - t, 3), "process_tree_gone_s": gone_after(pids, t),
                                 "committed": j2.get("committed"), "reason": last_reason(srv, rj["job_id"])}
        # cancellation during evaluation: every trace cached, so the run only evaluates and writes its folder
        ej = submit(srv, job_config(0.0, cached=True))
        t_wait = time.perf_counter()
        j = job_state(srv, ej["job_id"])
        while time.perf_counter() - t_wait < 120 and not j.get("legacy_folder"):
            time.sleep(0.01)
            j = job_state(srv, ej["job_id"])
        log = root / j["legacy_folder"] / "log.txt"
        caught = False
        while time.perf_counter() - t_wait < 300:
            try:
                text = log.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            if "EVALUATING" in text or "OUTPUT " in text or "DONE " in text:
                caught = "EVALUATING" in text and "OUTPUT " not in text
                break
            time.sleep(0.002)
        pids = tree(j["pid"]) if j.get("pid") else []
        t = time.perf_counter()
        r = srv.post(f"/api/v1/jobs/{ej['job_id']}/cancel")
        t_resp = time.perf_counter() - t
        j2, t_end = wait_job(srv, ej["job_id"], ("cancelled", "completed", "failed"), timeout=300)
        out["cancel_evaluating"] = {"caught_evaluating": caught, "response_ms": round(t_resp * 1000, 1),
                                    "state_in_response": r.json()["state"], "terminal_state": j2["state"],
                                    "terminal_s": round(t_end - t, 3), "process_tree_gone_s": gone_after(pids, t),
                                    "reason": last_reason(srv, ej["job_id"]),
                                    "note": "evaluation is not interruptible: the run completes (documented)"}
        if standard:
            out["trace_standard"] = run_job(srv, root, job_config(19.0, profile="standard"),
                                            "standard profile, kernels cached by the preview traces")
    out["server_stopped"] = srv.stopped
    out["diagnose_trace_time"] = diagnose(lock)
    return out


def diagnose(lock: Path) -> dict:
    """scripts/diagnose_trace_time.py --cold (empty temporary kernel cache; nothing written to the path-gain cache):
    call 1 includes kernel compilation, call 2 does not. Development dataset tahrir_bab_al_sharqi_v2 (timing only)."""
    out = {}
    with Lock(lock, "diagnose_trace_time") as lk:
        out["lock_waited_s"] = lk.waited_s
        out["load"] = load_note()
        for profile in ("preview",):
            r = subprocess.run([sys.executable, "scripts/diagnose_trace_time.py", "--profile", profile, "--antenna",
                                "tr38901", "--frequency", "1.8e9", "--repeats", "2", "--cold"], check=False, cwd=ROOT,
                               capture_output=True, text=True, encoding="utf-8", timeout=1800)
            events = []
            for line in r.stdout.splitlines():
                try:
                    events.append(json.loads(line))
                except ValueError:
                    events.append({"text": line})
            out[profile] = {"exit_code": r.returncode, "events": events}
    return out


def gpu_section(base: Path, lock: Path) -> dict:
    from bns import runtime
    out: dict = {"gpu": runtime.gpu_description()}
    if not out["gpu"]:
        out["not_measured"] = "no NVIDIA GPU answers nvidia-smi on this computer"
        return out
    root, data = job_root(base, "gpu")
    kernels = base / "jobs" / "gpu" / "kernels"
    shutil.rmtree(kernels, ignore_errors=True)
    with Lock(lock, "gpu") as lk, Server(root, data, PORTS["gpu"], base / "logs" / "gpu.log",
                                         env={"DRJIT_CACHE_DIR": str(kernels)}) as srv:
        out["lock_waited_s"] = lk.waited_s
        out["load"] = load_note()
        out["gpu_memory_before_mib"] = gpu_used()
        samples: list[tuple[float, int | None]] = []
        stop = threading.Event()

        def sample():
            t0 = time.perf_counter()
            while not stop.is_set():
                samples.append((round(time.perf_counter() - t0, 2), gpu_used()))
                stop.wait(0.25)
        th = threading.Thread(target=sample, daemon=True)
        th.start()
        try:
            out["trace_preview_gpu"] = run_job(srv, root, job_config(11.0, backend="gpu"), "preview, GPU backend")
            out["trace_preview_gpu_warm"] = run_job(srv, root, job_config(13.0, backend="gpu"),
                                                    "preview, GPU backend, kernels cached")
        finally:
            stop.set()
            th.join(5)
        used = [u for _, u in samples if u is not None]
        out["gpu_memory_samples"] = len(used)
        out["gpu_memory_peak_mib"] = max(used) if used else None
        out["gpu_memory_peak_above_before_mib"] = (max(used) - out["gpu_memory_before_mib"]) if used and \
            out["gpu_memory_before_mib"] is not None else None
        out["note"] = ("memory.used of the whole GPU (nvidia-smi, every 0.25 s): the desktop and other programs are in "
                       "it too; the difference to the value before the jobs is the simulation's")
    out["server_stopped"] = srv.stopped
    return out


def gpu_used() -> int | None:
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                           check=False, capture_output=True, text=True, timeout=10)
        return int(r.stdout.strip().splitlines()[0]) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


# ---------------------------------------------------------------- Windows power throttling
THROTTLE = r"""
import json, sys, time
from pathlib import Path
if sys.argv[1] == "opted_out":
    from bns import runtime
    runtime.disable_power_throttling()
from bns.simulation.cache import PathGainCache
root = Path(sys.argv[2])
cache = PathGainCache(root / "data" / "cache" / "pathgain")
keys = sorted(p.stem for p in (root / "data" / "cache" / "pathgain").glob("*/*.npz"))[:15]
t = time.perf_counter()
for _ in range(20):
    for k in keys:
        cache.has(k)
has_ms = (time.perf_counter() - t) / 300 * 1000
t = time.perf_counter()
for _ in range(5):
    for m in (root / "outputs" / "runs").glob("*/*/manifest.json"):
        json.loads(m.read_text(encoding="utf-8"))
print(json.dumps({"has_ms": round(has_ms, 3), "manifests_ms": round((time.perf_counter() - t) / 5 * 1000, 1)}))
"""


def throttle_section(base: Path, lock: Path) -> dict:
    """The same request-like work (PathGainCache.has on 15 entries x 20; parsing the 49 run manifests x 5) in fresh
    processes started from this (background) process, with the system default and opted out of power throttling
    (bns.runtime.disable_power_throttling, which the studio server now calls), alternating six times."""
    root, _, _ = real_copy(base)
    out: dict = {"default": [], "opted_out": []}
    env = {k: v for k, v in os.environ.items() if k != "BNS_ALLOW_POWER_THROTTLING"}
    with Lock(lock, "power throttling A/B") as lk:
        out["lock_waited_s"] = lk.waited_s
        out["load"] = load_note()
        for _ in range(6):
            for mode in ("default", "opted_out"):
                r = subprocess.run([sys.executable, "-c", THROTTLE, mode, str(root)], check=False, cwd=ROOT, env=env,
                                   capture_output=True, text=True)
                out[mode].append(json.loads(r.stdout.strip().splitlines()[-1]))
    for mode in ("default", "opted_out"):
        out[f"{mode}_median"] = {k: statistics.median(x[k] for x in out[mode]) for k in ("has_ms", "manifests_ms")}
    out["note"] = ("the measuring process itself is opted out (main); each child decides for itself. Scheduling only: "
                   "the same files, the same answers")
    return out


# ---------------------------------------------------------------- the launcher's probes of a free port
def closed_port_section(base: Path, lock: Path) -> dict:
    """What the launcher's checks cost on a port nothing listens on: a connection attempt (socket.connect_ex and the
    HTTP health probe with urllib, as bns_studio.__main__ made them before Phase 6) against a bind of the port."""
    import urllib.request
    port = PORTS["startup"]
    out: dict = {"connect_ex_ms": [], "urlopen_ms": [], "bind_ms": []}
    with Lock(lock, "closed-port probes") as lk:
        out["lock_waited_s"] = lk.waited_s
        out["load"] = load_note()
        for _ in range(3):
            t = time.perf_counter()
            with socket.socket() as sock:
                sock.connect_ex(("127.0.0.1", port))
            out["connect_ex_ms"].append(round((time.perf_counter() - t) * 1000, 1))
            t = time.perf_counter()
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=2)
            except OSError:
                pass
            out["urlopen_ms"].append(round((time.perf_counter() - t) * 1000, 1))
            t = time.perf_counter()
            port_bindable(port)
            out["bind_ms"].append(round((time.perf_counter() - t) * 1000, 3))
    return out


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--label", required=True, help="before | after (| before-2, after-2: a second round)")
    ap.add_argument("--sections", default="startup,api,db,cache,jobs,gpu")
    ap.add_argument("--base", type=Path, default=SCRATCH)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--lock", type=Path, help="a shared measurement lock directory (held while a section measures)")
    ap.add_argument("--standard", action="store_true", help="also one standard-profile job (three traces)")
    args = ap.parse_args()
    from bns import runtime
    throttling_off = runtime.disable_power_throttling()     # this process measures too (in-process sections)
    base = args.base.resolve()
    if base == ROOT.resolve() or ROOT.resolve() in base.parents:
        print("The base folder must be outside the repository", file=sys.stderr)
        return 2
    base.mkdir(parents=True, exist_ok=True)
    sections = [s.strip() for s in args.sections.split(",") if s.strip()]
    record = json.loads(args.out.read_text(encoding="utf-8")) if args.out.is_file() else {}
    record.setdefault("check", "phase6-backend-perf")
    record.setdefault("runs", {})
    run = record["runs"].setdefault(args.label, {})
    run["machine"] = machine()
    run["started_utc"] = now()
    run["power_throttling_disabled"] = {
        "tool_process": throttling_off, "measured_servers_and_step_processes": os.name == "nt",
        "uv_run_python_m_bns_studio": False,
        "why": "two runs of the same code two hours apart differed by about 2x (Windows EcoQoS can confine a "
               "background process to efficiency cores, docs/benchmarks.md section 11); the harness opts its own "
               "processes out, as bns.runtime does for engine workers; the end-to-end start-up is the product as is"}
    if {"startup", "api", "db", "cache"} & set(sections):
        with Lock(args.lock, "prepare: copy of the real data and its database import"):
            run["real_data_copy"] = real_copy(base)[2]
    funcs = {"startup": lambda: startup(base, args.lock), "api": lambda: api(base, args.lock, args.label),
             "db": lambda: db_section(base, args.lock, args.label), "cache": lambda: cache_section(base, args.lock),
             "jobs": lambda: jobs_section(base, args.lock, args.standard), "gpu": lambda: gpu_section(base, args.lock),
             "throttle": lambda: throttle_section(base, args.lock),
             "closed_port": lambda: closed_port_section(base, args.lock)}
    for name in sections:
        print(f"[{now()}] {name}", flush=True)
        t0 = time.perf_counter()
        try:
            run[name] = funcs[name]()
        except Exception as exc:                  # noqa: BLE001 - recorded; the other sections still run
            import traceback
            run[name] = {"error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()[-3000:]}
        run[name]["section_seconds"] = round(time.perf_counter() - t0, 1)
        args.out.write_text(json.dumps(record, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    run["finished_utc"] = now()
    args.out.write_text(json.dumps(record, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    print(f"written {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
