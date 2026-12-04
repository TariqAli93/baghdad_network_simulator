"""Standard-library bootstrap and maintenance entry point for the local browser app.

No PowerShell or project dependencies are needed to inspect the installation.
Normal startup never downloads packages, rebuilds the UI or deletes research data.
Readiness covers software only (Windows, uv, the locked Python runtime, LLVM, the frontend build): the
studio starts on an empty workspace, and study areas, scenes and datasets are prepared from the application.
Use --dev to run the API beside Vite with hot module replacement, without building the frontend.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path


def project_root(path: Path) -> Path:
    """Find a project beside the executable or one directory above its bundle."""
    path = path.resolve()
    for candidate in (path, path.parent):
        if (candidate / "pyproject.toml").is_file() and (candidate / "frontend/package.json").is_file() and (
                candidate / "scripts/launcher.py").is_file():
            return candidate
    raise ValueError("Choose the extracted Baghdad Network Simulator project folder.")


def configure_root(path: Path) -> None:
    global ROOT, FRONTEND, PYTHON, DIST, STAMP
    ROOT = path.resolve()
    FRONTEND = ROOT / "frontend"
    PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    DIST = FRONTEND / "dist"
    STAMP = DIST / ".bns-build"


configure_root(Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
               else Path(__file__).resolve().parents[1])
# A GUI worker can stream subprocess output without changing the console CLI.
OUTPUT = ContextVar("launcher_output", default=None)
# The scientific engine must never be imported by the launcher itself.
RUNTIME_PROBE = (
    "import sys,struct; assert sys.version_info[:2] == (3,13) and struct.calcsize('P') == 8;"
    "import fastapi,sqlalchemy,alembic,uvicorn,numpy,scipy,shapely,pyproj,bns,bns_studio;"
    "from importlib.metadata import version;"
    "assert all(version(p)==v for p,v in {'sionna-rt':'2.2.0','mitsuba':'3.9.1',"
    "'drjit':'1.5.0','itur':'0.4.0'}.items())"
)
PORT_PROBE = (
    "from bns_studio.__main__ import _port_available,_studio_running;"
    "import sys;p=int(sys.argv[1]);"
    "sys.exit(0 if _port_available(p) else 10 if _studio_running(p) else 2)"
)
DEV_PORT = 5173


@dataclass(frozen=True)
class Check:
    key: str
    status: str
    detail: str


class LaunchError(RuntimeError):
    pass


def env() -> dict[str, str]:
    """Always sync this checkout's environment, never an unrelated active venv."""
    result = os.environ.copy()
    for key in ("VIRTUAL_ENV", "UV_PROJECT", "UV_WORKING_DIRECTORY", "UV_PYTHON", "UV_ACTIVE"):
        result.pop(key, None)
    result["UV_PROJECT_ENVIRONMENT"] = str(PYTHON.parent.parent)
    result["PYTHONUTF8"] = "1"
    result["UV_PYTHON_DOWNLOADS"] = "never"
    if getattr(sys, "frozen", False):
        # Never let the bundled GUI interpreter or Tcl/Tk environment leak into project tools.
        for key in ("PYTHONHOME", "PYTHONPATH", "TCL_LIBRARY", "TK_LIBRARY"):
            result.pop(key, None)
        bundled = Path(getattr(sys, "_MEIPASS", sys.executable)).resolve()
        entries = []
        for part in result.get("PATH", "").split(os.pathsep):
            try:
                if part and not Path(part).resolve().is_relative_to(bundled):
                    entries.append(part)
            except (OSError, ValueError):
                continue
        result["PATH"] = os.pathsep.join(entries)
    return result


def tool(name: str) -> str | None:
    # Resolve actual .cmd shims before .ps1: this path never needs PowerShell.
    if os.name == "nt":
        return shutil.which(name + ".exe") or shutil.which(name + ".cmd") or shutil.which(name)
    return shutil.which(name)


def run(argv, *, cwd=None, capture=False, timeout=None, allow_python_download=False):
    command = [str(part) for part in argv]
    child_env = env()
    cwd = ROOT if cwd is None else cwd
    if allow_python_download:
        child_env.pop("UV_PYTHON_DOWNLOADS", None)
    output = OUTPUT.get()
    options = {"cwd": cwd, "env": child_env, "text": True, "encoding": "utf-8", "errors": "replace"}
    if output is not None and os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        if output is not None and not capture:
            output("Running: " + subprocess.list2cmdline(command))
            with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, **options) as process:
                assert process.stdout is not None
                for line in process.stdout:
                    output(line.rstrip())
                return subprocess.CompletedProcess(command, process.wait())
        return subprocess.run(command, check=False, capture_output=capture, timeout=timeout, **options)
    except (OSError, subprocess.TimeoutExpired) as exc:
        if capture:
            return subprocess.CompletedProcess(command, 1, "", str(exc))
        raise LaunchError(f"Cannot run {command[0]}: {exc}") from exc


def require(argv, *, cwd=None, allow_python_download=False):
    result = run(argv, cwd=cwd, allow_python_download=allow_python_download)
    if result.returncode:
        raise LaunchError(f"{argv[0]} failed (exit {result.returncode}). No application was started.")


def refresh_path():
    if os.name != "nt":
        return
    import winreg
    paths = [os.environ.get("PATH", "")]
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(hive, key) as handle:
                value, _ = winreg.QueryValueEx(handle, "Path")
                paths.append(os.path.expandvars(value))
        except OSError:
            pass
    local = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    roaming = Path(os.environ.get("APPDATA", str(Path.home())))
    paths += [str(local / "Microsoft/WinGet/Links"), str(Path.home() / ".local/bin"),
              str(roaming / "npm"), str(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs")]
    os.environ["PATH"] = os.pathsep.join(paths)


def tool_version(name: str) -> tuple[int, ...] | None:
    path = tool(name)
    if not path:
        return None
    result = run([path, "--version"], capture=True, timeout=15)
    match = re.search(r"(?<!\d)(\d+)\.(\d+)\.(\d+)", result.stdout or "")
    return tuple(map(int, match.groups())) if result.returncode == 0 and match else None


def llvm_path() -> Path | None:
    override = os.environ.get("DRJIT_LIBLLVM_PATH")
    candidates = [Path(override)] if override else [
        Path(r"C:\Program Files\LLVM\bin\LLVM-C.dll"),
        Path(r"C:\Program Files (x86)\LLVM\bin\LLVM-C.dll"),
    ]
    return next((path for path in candidates if path.is_file()), None)


def frontend_fingerprint(frontend: Path | None = None) -> str:
    """Hash build inputs, not node_modules, caches or generated output. `frontend`: another frontend folder
    (scripts/make_distribution.py stamps the build it packages with the archived sources' fingerprint)."""
    frontend = FRONTEND if frontend is None else Path(frontend)
    digest = hashlib.sha256()
    paths = [p for p in frontend.iterdir() if p.is_file() and p.name not in
             {"README.md", ".gitignore", "tsconfig.tsbuildinfo"} and not p.name.endswith(".tsbuildinfo")]
    for folder in ("src", "public"):
        paths.extend(p for p in (frontend / folder).rglob("*") if p.is_file())
    for path in sorted(paths):
        digest.update(path.relative_to(frontend).as_posix().encode())
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def built_frontend() -> bool:
    custom = os.environ.get("BNS_STUDIO_STATIC")
    directory = Path(custom) if custom else DIST
    if not (directory / "index.html").is_file() or not (directory / "assets").is_dir():
        return False
    if custom:
        return True  # Explicit external builds are never overwritten by setup.
    try:
        return STAMP.read_text(encoding="ascii").strip() == frontend_fingerprint()
    except OSError:
        return False


def inspect_environment(*, force_build=False, dev=False) -> list[Check]:
    checks = []
    supported = os.name == "nt" and sys.getwindowsversion().major >= 10 and struct.calcsize("P") == 8
    checks.append(Check("windows", "PASS" if supported else "BLOCKED", "Windows 10/11 x64 required"))
    uv = tool_version("uv")
    uv_ok = uv is not None and uv >= (0, 9, 0)
    checks.append(Check("uv", "PASS" if uv_ok else "MISSING",
                        ".".join(map(str, uv)) if uv_ok else "uv 0.9+"))
    probe = run([PYTHON, "-c", RUNTIME_PROBE], capture=True, timeout=30) if PYTHON.is_file() else None
    runtime_ok = uv_ok and probe is not None and probe.returncode == 0
    if runtime_ok:
        sync = run([tool("uv"), "sync", "--check", "--frozen", "--offline", "--no-python-downloads"],
                   capture=True, timeout=60)
        runtime_ok = sync.returncode == 0
        detail = (sync.stderr or sync.stdout or "").strip()[-500:]
    else:
        detail = ((probe.stderr or "").strip()[-500:] if probe is not None else "No project Python environment")
    checks.append(Check("python", "PASS" if runtime_ok else "MISSING",
                        "Python 3.13 x64 and locked runtime" if runtime_ok
                        else detail or "Locked dependencies need sync"))
    llvm = llvm_path()
    checks.append(Check("llvm", "PASS" if llvm else ("BLOCKED" if os.environ.get("DRJIT_LIBLLVM_PATH") else "MISSING"),
                        str(llvm) if llvm
                        else "LLVM-C.dll not found; requires LLVM 18.1.8 or a valid DRJIT_LIBLLVM_PATH"))
    if dev:
        node, pnpm = tool_version("node"), tool_version("pnpm")
        checks.append(Check("node", "PASS" if node and node >= (22, 12, 0) else "MISSING", "Node.js 22.12+"))
        checks.append(Check("pnpm", "PASS" if pnpm and pnpm[0] == 10 else "MISSING", "pnpm 10.x"))
        dependencies = (FRONTEND / "node_modules" / "vite" / "package.json").is_file()
        checks.append(Check("frontend dependencies", "PASS" if dependencies else "MISSING",
                            "Vite dependencies installed" if dependencies else "Run pnpm install"))
    else:
        custom = os.environ.get("BNS_STUDIO_STATIC")
        built = built_frontend() and not force_build
        checks.append(Check("frontend", "PASS" if built else ("BLOCKED" if custom else "MISSING"),
                            "Production Vue build ready" if built else "Production build missing, unverified or stale"))
        if not built and not custom:
            node, pnpm = tool_version("node"), tool_version("pnpm")
            checks.append(Check("node", "PASS" if node and node >= (22, 12, 0) else "MISSING", "Node.js 22.12+"))
            checks.append(Check("pnpm", "PASS" if pnpm and pnpm[0] == 10 else "MISSING", "pnpm 10.x"))
        else:
            checks.append(Check("build tools", "INFO", "Node.js and pnpm not needed for a ready frontend"))
    # Research data (study areas, scenes, datasets, basemaps) is never a startup requirement.
    tiles = Path(os.environ.get("BNS_STUDIO_TILES", str(ROOT / "data/tiles")))
    has_map = any(p.is_file() for p in tiles.glob("*.pmtiles"))
    checks.append(Check("basemap", "INFO", "Local archive present" if has_map else
                        "Optional basemap: prepare explicitly in the Studio while online"))
    checks.append(Check("gpu", "INFO", "Optional; use --doctor for engine/GPU and database checks"))
    return checks


def display(checks):
    for item in checks:
        print(f"[{item.status:7}] {item.key:12} {item.detail}", flush=True)


def pending(checks):
    return [item for item in checks if item.status in ("MISSING", "BLOCKED")]


def confirm(message: str) -> bool:
    try:
        return input(message + " [y/N]: ").strip().casefold() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        return False


def install_winget(package, *arguments):
    winget = tool("winget")
    if not winget:
        raise LaunchError(f"Windows Package Manager is unavailable. Install {package} manually, then rerun.")
    options = ["--disable-interactivity"] if OUTPUT.get() is not None else []
    require([winget, "install", "--id", package, "--exact", *arguments, *options])
    refresh_path()


def repair(checks, *, dev=False):
    """Only called after the user explicitly approves the listed operations."""
    keys = {item.key for item in checks if item.status == "MISSING"}
    if "uv" in keys:
        install_winget("astral-sh.uv")
    if "llvm" in keys:
        install_winget("LLVM.LLVM", "--version", "18.1.8")
    if "node" in keys:
        install_winget("OpenJS.NodeJS.LTS")
    if "pnpm" in keys:
        npm = tool("npm")
        if not npm:
            raise LaunchError("npm is missing. Finish Node.js installation and reopen the launcher.")
        require([npm, "install", "--global", "pnpm@10"])
        refresh_path()
    if "python" in keys:
        uv = tool("uv")
        if not uv:
            raise LaunchError("uv is not available after installation. Reopen the launcher.")
        require([uv, "sync", "--frozen", "--python", "3.13"], allow_python_download=True)
    if dev and "frontend dependencies" in keys:
        pnpm = tool("pnpm")
        node_version, pnpm_version = tool_version("node"), tool_version("pnpm")
        if not node_version or node_version < (22, 12, 0) or not pnpm_version or pnpm_version[0] != 10:
            raise LaunchError("Frontend development tools are still missing or incompatible.")
        require([pnpm, "install", "--frozen-lockfile"], cwd=FRONTEND)
    if "frontend" in keys:
        pnpm = tool("pnpm")
        if not pnpm:
            raise LaunchError("pnpm is not available after installation. Reopen the launcher.")
        node_version, pnpm_version = tool_version("node"), tool_version("pnpm")
        if not node_version or node_version < (22, 12, 0) or not pnpm_version or pnpm_version[0] != 10:
            raise LaunchError("Frontend build tools are still missing or incompatible.")
        require([pnpm, "install", "--frozen-lockfile"], cwd=FRONTEND)
        require([pnpm, "run", "build"], cwd=FRONTEND)
        if not (DIST / "index.html").is_file() or not (DIST / "assets").is_dir():
            raise LaunchError("Frontend build finished without index.html.")
        STAMP.write_text(frontend_fingerprint() + "\n", encoding="ascii")


def port_state(port):
    if not PYTHON.is_file():
        return None
    probe = run([PYTHON, "-c", PORT_PROBE, str(port)], capture=True, timeout=15)
    return probe.returncode if probe.returncode in (0, 10, 2) else None


def prepare(args) -> bool:
    print("\n== Environment check ==")
    checks = inspect_environment(force_build=args.build, dev=args.dev)
    display(checks)
    missing = pending(checks)
    if args.check:
        return not missing
    if not missing:
        return True
    if any(item.status == "BLOCKED" for item in missing):
        print("Resolve blocked items manually. Application not started.")
        return False
    if port_state(args.port) == 10:
        print("Studio is running. Stop it before changing the environment or building the frontend.")
        return False
    print("\nRepair plan: " + ", ".join(item.key for item in missing))
    print("Installation/build may need internet and Windows administrator approval.")
    print("Stop other Studio instances and simulation workers before approving; existing research files are kept.")
    if not confirm("Install or repair these missing requirements?"):
        print("Installation declined. Application not started.")
        return False
    repair(checks, dev=args.dev)
    print("\n== Rechecking environment ==")
    checks = inspect_environment(dev=args.dev)
    display(checks)
    if pending(checks):
        print("Requirements remain incomplete. Application not started.")
        return False
    return True


def python_command(*args):
    if not PYTHON.is_file():
        raise LaunchError("Project Python environment missing. Run the launcher and approve setup first.")
    return run([PYTHON, *args]).returncode


def _http_ready(url: str, *, vite: bool) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1) as response:
            body = response.read(65536)
    except (OSError, ValueError):
        return False
    if vite:
        return response.status == 200 and b"/@vite/client" in body
    try:
        return "studio_version" in json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return False


def _backend_allows_dev_origin(port: int) -> bool:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/v1/jobs",
        data=b"{}",
        headers={
            "Origin": f"http://127.0.0.1:{DEV_PORT}",
            "Sec-Fetch-Site": "same-origin",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        urllib.request.urlopen(request, timeout=2)
    except urllib.error.HTTPError as exc:
        try:
            response = json.loads(exc.read().decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return False
        return response.get("error", {}).get("code") == "csrf_token"
    except OSError as exc:
        raise LaunchError(f"Cannot verify the running backend's dev origin: {exc}") from exc
    return False


def wait_for_dev_servers(backend_process, vite_process, backend_port: int, timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    while True:
        for label, process in (("backend", backend_process), ("Vite", vite_process)):
            if process is not None and process.poll() is not None:
                raise LaunchError(f"The {label} process exited with code {process.returncode} before becoming ready.")
        if _http_ready(f"http://127.0.0.1:{backend_port}/api/v1/health", vite=False) and _http_ready(
                f"http://127.0.0.1:{DEV_PORT}/", vite=True):
            return
        if time.monotonic() >= deadline:
            raise LaunchError("Development servers did not become ready within 120 seconds.")
        time.sleep(0.25)


def _kill_process_tree(label, process) -> None:
    taskkill = shutil.which("taskkill") or "taskkill"
    result = subprocess.run([taskkill, "/PID", str(process.pid), "/T", "/F"],
                            check=False, capture_output=True, text=True, timeout=10)
    if result.returncode and process.poll() is None:
        raise LaunchError(f"Could not stop the {label} process tree: "
                          f"{(result.stderr or result.stdout).strip()}")


def _stop_dev_processes(processes) -> None:
    running = [(label, process) for label, process in processes if process.poll() is None]
    signal_failures = {}
    for label, process in reversed(running):
        try:
            if os.name == "nt":
                if label == "Vite":
                    # Ctrl+Break on pnpm.cmd prompts to terminate its batch job; taskkill targets only this tree.
                    _kill_process_tree(label, process)
                    continue
                process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                os.killpg(process.pid, signal.SIGINT)
        except ProcessLookupError:
            pass
        except (OSError, LaunchError) as exc:
            signal_failures[label] = exc

    for label, process in reversed(running):
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                _kill_process_tree(label, process)
            else:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired as exc:
                raise LaunchError(f"The {label} process did not stop.") from exc
        if label in signal_failures and process.poll() is None:
            raise LaunchError(f"Could not request graceful shutdown of {label}: {signal_failures[label]}")


def run_dev(port: int, *, no_browser: bool = False) -> int:
    if port == DEV_PORT:
        raise LaunchError(f"The backend and Vite cannot both use port {DEV_PORT}.")
    vite_state = port_state(DEV_PORT)
    if vite_state != 0:
        raise LaunchError(f"Vite's development port {DEV_PORT} is occupied.")
    backend_state = port_state(port)
    if backend_state is None:
        raise LaunchError("Cannot verify that the backend port is available.")
    if backend_state == 2:
        raise LaunchError(f"Backend port {port} is occupied by another program.")
    if backend_state == 10 and not _backend_allows_dev_origin(port):
        raise LaunchError(
            f"The backend already running on port {port} refuses Vite's origin. Stop it, then restart --dev."
        )

    processes = []
    process_options = {}
    if os.name == "nt":
        process_options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        process_options["start_new_session"] = True
    try:
        backend_process = None
        if backend_state == 0:
            print(f"Starting backend on http://127.0.0.1:{port}/", flush=True)
            backend_env = env()
            backend_env["BNS_STUDIO_DEV_ORIGIN"] = f"http://127.0.0.1:{DEV_PORT}"
            backend_process = subprocess.Popen(
                [str(PYTHON), "-m", "bns_studio", "--port", str(port), "--no-browser"],
                cwd=ROOT, env=backend_env, **process_options)
            processes.append(("backend", backend_process))

        print(f"Starting Vite on http://127.0.0.1:{DEV_PORT}/", flush=True)
        pnpm = tool("pnpm")
        if not pnpm:
            raise LaunchError("pnpm is unavailable. Recheck the frontend development requirements.")
        frontend_env = env()
        frontend_env["BNS_STUDIO_BACKEND"] = f"http://127.0.0.1:{port}"
        vite_process = subprocess.Popen([pnpm, "dev"], cwd=FRONTEND, env=frontend_env, **process_options)
        processes.append(("Vite", vite_process))

        wait_for_dev_servers(backend_process, vite_process, port)
        url = f"http://127.0.0.1:{DEV_PORT}/"
        print(f"Development studio ready: {url}", flush=True)
        if not no_browser:
            webbrowser.open(url)
        while True:
            for label, process in processes:
                code = process.poll()
                if code is not None:
                    raise LaunchError(f"The {label} process exited with code {code}.")
            time.sleep(0.25)
    finally:
        _stop_dev_processes(processes)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    for flag in ("check", "setup", "build", "doctor", "migrate", "benchmark", "research", "menu", "dev"):
        actions.add_argument("--" + flag, action="store_true")
    parser.add_argument("--port", type=int, default=int(os.environ.get("BNS_STUDIO_PORT", "8600")))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--quick", action="store_true", help="quick diagnostics")
    parser.add_argument("--dry-run", action="store_true", help="preview legacy data import")
    parser.add_argument("--database", help="explicit legacy import destination")
    parser.add_argument("--full", action="store_true", help="include the Phase 0 benchmark")
    args = parser.parse_args(argv)
    if not 1024 <= args.port <= 65535:
        parser.error("port must be 1024–65535")
    if args.menu:
        print("\n1 Start  2 Check  3 Setup  4 Build  5 Diagnose  6 Import  7 Benchmark  8 Research console  0 Exit")
        try:
            choice = input("Select: ").strip()
        except (EOFError, KeyboardInterrupt):
            return 1
        options = {"1": [], "2": ["--check"], "3": ["--setup"], "4": ["--build"],
                   "5": ["--doctor"], "6": ["--migrate"], "7": ["--benchmark"], "8": ["--research"]}
        if choice == "0":
            return 0
        if choice not in options:
            print("Unknown option.")
            return 1
        return main(options[choice] + ["--port", str(args.port)] + (["--no-browser"] if args.no_browser else []))
    try:
        if args.doctor:
            return python_command("scripts/doctor.py", "--save", *(["--quick"] if args.quick else []))
        if args.migrate:
            if not args.dry_run and not confirm(
                    "Import legacy records with a database backup (stop the Studio first)?"):
                return 1
            return python_command("scripts/launcher_tasks.py", "migrate",
                                  *(["--dry-run"] if args.dry_run else []),
                                  *(["--database", args.database] if args.database else []))
        if args.benchmark:
            if not confirm("Run the research benchmark? It can create new run outputs and take substantial time."):
                return 1
            return python_command("scripts/launcher_tasks.py", "benchmark", *(["--full"] if args.full else []))
        if args.research:
            shell = os.environ.get("COMSPEC", "cmd.exe")
            if not PYTHON.is_file():
                raise LaunchError("Set up the project environment first.")
            child_env = env()
            child_env["VIRTUAL_ENV"] = str(PYTHON.parent.parent)
            child_env["PATH"] = str(PYTHON.parent) + os.pathsep + child_env.get("PATH", "")
            return subprocess.call([shell], cwd=ROOT, env=child_env)
        if not prepare(args):
            return 1
        if args.check or args.setup or args.build:
            return 0
        if args.dev:
            return run_dev(args.port, no_browser=args.no_browser)
        # Retain the proven server lifecycle, loopback, health and port-conflict implementation.
        return python_command("-m", "bns_studio", "--port", str(args.port),
                              *(["--no-browser"] if args.no_browser else []))
    except (LaunchError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
