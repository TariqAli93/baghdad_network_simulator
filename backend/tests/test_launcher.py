"""python -m bns_studio: what it checks before starting a server (Phase 6).

On Windows a connection to a closed loopback port is refused only after about 2 s (measured on the development PC,
docs/web-studio/phase6-backend.md), so the launcher no longer asks a free port whether a studio answers there: it
first tries to bind the port (decided at once) and probes with connections only when something holds it. The
browser is opened once the port accepts a connection and the studio answers.
"""

from __future__ import annotations

import socket
import threading
import time

import pytest

import bns_studio.__main__ as launcher


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def listener():
    """A socket listening on a loopback port (not a studio)."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    yield s.getsockname()[1]
    s.close()


def test_a_free_port_is_bindable_and_a_listening_one_is_not(listener):
    assert launcher._port_bindable(free_port()) is True
    assert launcher._port_bindable(listener) is False


def test_listening_is_answered_at_once_for_a_closed_port():
    t0 = time.perf_counter()
    assert launcher._listening(free_port(), timeout=0.2) is False
    assert time.perf_counter() - t0 < 1.0              # a connect timeout, never the 2 s refusal


def test_listening_sees_a_listening_socket(listener):
    assert launcher._listening(listener) is True


def _no_server(monkeypatch) -> list:
    """Replace the server start; record what main() would run."""
    started = []
    import uvicorn

    import bns_studio.main as main
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: started.append(kw))
    monkeypatch.setattr(main, "create_app", lambda settings: object())
    return started


def test_a_free_port_starts_without_probing_it(monkeypatch, tmp_path):
    started = _no_server(monkeypatch)
    monkeypatch.setenv("BNS_STUDIO_DATA", str(tmp_path / "studio"))

    def refuse(_port):
        raise AssertionError("a free port must not be probed with a connection")
    monkeypatch.setattr(launcher, "_studio_running", refuse)
    monkeypatch.setattr(launcher, "_port_free", refuse)
    port = free_port()
    assert launcher.main(["--port", str(port), "--no-browser"]) == 0
    assert started and started[0]["port"] == port


def test_a_port_held_by_another_program_is_refused(monkeypatch, listener, tmp_path):
    started = _no_server(monkeypatch)
    monkeypatch.setenv("BNS_STUDIO_DATA", str(tmp_path / "studio"))
    monkeypatch.setattr(launcher, "_studio_running", lambda port: False)
    assert launcher.main(["--port", str(listener), "--no-browser"]) == 2
    assert not started


def test_a_running_studio_is_opened_instead_of_a_second_server(monkeypatch, listener, tmp_path):
    started = _no_server(monkeypatch)
    opened = []
    monkeypatch.setenv("BNS_STUDIO_DATA", str(tmp_path / "studio"))
    monkeypatch.setattr(launcher, "_studio_running", lambda port: True)
    monkeypatch.setattr(launcher.webbrowser, "open", opened.append)
    assert launcher.main(["--port", str(listener)]) == 0
    assert not started and opened == [f"http://127.0.0.1:{listener}/"]


def test_the_browser_opens_once_the_studio_answers(monkeypatch, tmp_path):
    """The waiting thread probes with short connection attempts and opens the address when the studio answers."""
    port = free_port()
    opened, answered = [], threading.Event()
    monkeypatch.setenv("BNS_STUDIO_DATA", str(tmp_path / "studio"))
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: (opened.append(url), answered.set()))
    monkeypatch.setattr(launcher, "_studio_running", lambda p: p == port and launcher._listening(p))
    import uvicorn

    import bns_studio.main as main
    monkeypatch.setattr(main, "create_app", lambda settings: object())

    def serve(app, **kw):                            # what uvicorn does: listen once the application started
        with socket.socket() as s:
            s.bind(("127.0.0.1", kw["port"]))
            s.listen()
            assert answered.wait(10)
    monkeypatch.setattr(uvicorn, "run", serve)
    assert launcher.main(["--port", str(port)]) == 0
    assert opened == [f"http://127.0.0.1:{port}/"]


def test_the_server_process_opts_out_of_power_throttling_first(monkeypatch, tmp_path):
    """Windows may run a process it treats as background work on the efficiency cores: the same request code was
    about 2x slower and twice as variable with the default (measured on the development PC; the engine workers
    already opt out, bns.runtime.init). The server process opts out before it imports the application."""
    from bns import runtime

    order = []
    monkeypatch.setattr(runtime, "disable_power_throttling", lambda: order.append("opt-out") or True)
    import uvicorn

    import bns_studio.main as main
    monkeypatch.setattr(main, "create_app", lambda settings: order.append("create_app") or object())
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: order.append("run"))
    monkeypatch.setenv("BNS_STUDIO_DATA", str(tmp_path / "studio"))
    assert launcher.main(["--port", str(free_port()), "--no-browser"]) == 0
    assert order == ["opt-out", "create_app", "run"]


def test_a_running_studio_is_not_started_again_and_nothing_is_changed(monkeypatch, listener, tmp_path):
    from bns import runtime

    called = []
    monkeypatch.setattr(runtime, "disable_power_throttling", lambda: called.append(1) or True)
    monkeypatch.setattr(launcher, "_studio_running", lambda port: True)
    monkeypatch.setenv("BNS_STUDIO_DATA", str(tmp_path / "studio"))
    assert launcher.main(["--port", str(listener), "--no-browser"]) == 0
    assert called == []
