from __future__ import annotations

import subprocess
import sys


def test_health_reports_the_engine_versions(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["engine"]["sionna-rt"] == "2.2.0" and body["engine"]["drjit"] == "1.5.0"
    assert body["data_dir_writable"] is True


def test_the_server_process_never_loads_the_engine():
    """Dr.Jit in the server process would bypass the isolated workers (and their crash handling)."""
    code = ("import sys; from fastapi.testclient import TestClient; from bns_studio.main import create_app; "
            "c = TestClient(create_app(), base_url='http://127.0.0.1:8600'); "
            "assert c.get('/api/v1/health').status_code == 200; c.get('/api/v1/jobs'); "
            "print(sorted(m for m in ('drjit', 'mitsuba', 'sionna') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], check=False, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[]"


def test_the_openapi_contract_is_served_under_the_versioned_prefix(client):
    spec = client.get("/api/v1/openapi.json").json()
    assert "/api/v1/jobs" in spec["paths"] and "/api/v1/health" in spec["paths"]


def test_errors_are_structured(client):
    r = client.get("/api/v1/jobs/not-a-job")
    assert r.status_code == 404
    assert set(r.json()["error"]) == {"code", "message", "details"}
