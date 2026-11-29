"""python -m bns_studio [--port N] [--no-browser]: one server process on the loopback interface.

If a studio already answers on the port, its address is opened instead of starting a second server
(a second instance would run its own jobs on the same CPU).

A free port is one that binds on the loopback interface and accepts no connection within 0.25 s. On Windows a
connection to a closed loopback port is refused only after about 2 s, so the old probes delayed every start by about
4 s (docs/web-studio/phase6-backend.md); the connection attempt now has a short timeout instead. The bind alone is
not enough: on Windows 127.0.0.1 binds beside a program listening on 0.0.0.0 or a dual-stack [::], and the studio
would take over that program's loopback traffic (Phase 6 review M1). The browser is opened once the port accepts a
connection and the studio answers.

The server process opts out of Windows power throttling before it imports the application, as the engine workers do
(bns.runtime.disable_power_throttling; BNS_ALLOW_POWER_THROTTLING=1 keeps the system default): treated as background
work, the same request code ran about 2x slower (docs/web-studio/phase6-backend.md). Scheduling only, never results.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import time
import urllib.request
import webbrowser

from bns_studio.settings import Settings


def _studio_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=2) as r:
            return "studio_version" in json.loads(r.read().decode())
    except (OSError, ValueError):
        return False


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def _port_bindable(port: int) -> bool:
    """The port binds on the loopback interface (closed again at once). Not proof that it is free: a program listening
    on every interface does not stop this bind on Windows (_port_available)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _listening(port: int, timeout: float = 0.25) -> bool:
    """A server accepts connections on the port (a closed port costs at most `timeout`, not the 2 s refusal)."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _port_available(port: int) -> bool:
    """Nothing holds the port: it binds on the loopback interface and nothing accepts a connection to it there."""
    return _port_bindable(port) and not _listening(port)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bns_studio")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)
    settings = Settings.from_env(**({"port": args.port} if args.port else {}))
    url = f"http://127.0.0.1:{settings.port}/"
    if not _port_available(settings.port):          # held: a studio (open it) or another program (refuse)
        if _studio_running(settings.port):
            print(f"The studio is already running at {url}")
            if not args.no_browser:
                webbrowser.open(url)
            return 0
        if not _port_free(settings.port):
            print(f"Port {settings.port} is used by another program; choose another with --port", file=sys.stderr)
            return 2

    from bns import runtime

    runtime.disable_power_throttling()

    import threading

    import uvicorn

    from bns_studio.main import create_app

    def open_when_ready():
        for _ in range(240):
            if _listening(settings.port) and _studio_running(settings.port):
                webbrowser.open(url)
                return
            time.sleep(0.25)

    if not args.no_browser:
        threading.Thread(target=open_when_ready, daemon=True).start()
    print(f"Baghdad Network Simulator studio: {url}")
    print("Ctrl+C stops the server; closing the browser does not stop a simulation.")
    # open event streams (GET /api/v1/events) never end by themselves: after 3 s of graceful shutdown uvicorn
    # cancels them, then the application stops its services (the simulation process keeps running)
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, workers=1, log_level="info",
                timeout_graceful_shutdown=3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
