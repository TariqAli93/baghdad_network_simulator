"""The request guard: loopback Host only, CSRF token and same origin for every state change."""

from __future__ import annotations

import pytest

from bns_studio.settings import Settings, SettingsError


def test_the_server_refuses_a_non_loopback_bind_and_the_streamlit_port():
    with pytest.raises(SettingsError):
        Settings(host="0.0.0.0")
    with pytest.raises(SettingsError):
        Settings(port=8501)
    assert Settings().port == 8600 and Settings().host == "127.0.0.1"


def test_a_rebound_host_name_is_refused(client):
    r = client.get("/api/v1/health", headers={"host": "evil.example:8600"})
    assert r.status_code == 421 and r.json()["error"]["code"] == "host_not_allowed"
    for host in ("127.0.0.1:8600", "localhost:8600", "[::1]:8600"):
        assert client.get("/api/v1/health", headers={"host": host}).status_code == 200


def test_state_changes_need_the_session_token(client, settings):
    TOKEN = settings.session_token
    body = {"experiment_id": "x", "carriers": ["lte_1800"]}
    r = client.post("/api/v1/jobs", json=body)
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_token"
    r = client.post("/api/v1/jobs", json=body, headers={"x-csrf-token": "wrong"})
    assert r.status_code == 403
    # the right token passes the guard (the experiment itself does not exist)
    r = client.post("/api/v1/jobs", json=body, headers={"x-csrf-token": TOKEN})
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_cross_origin_and_cross_site_state_changes_are_refused(client, settings):
    TOKEN = settings.session_token
    body = {"experiment_id": "x", "carriers": ["lte_1800"]}
    r = client.post("/api/v1/jobs", json=body, headers={"x-csrf-token": TOKEN, "origin": "http://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "origin_not_allowed"
    r = client.post("/api/v1/jobs", json=body, headers={"x-csrf-token": TOKEN, "sec-fetch-site": "cross-site"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "cross_site"
    r = client.post("/api/v1/jobs", json=body, headers={"x-csrf-token": TOKEN, "origin": "http://127.0.0.1:8600"})
    assert r.status_code == 404


def test_no_cors_is_granted(client):
    r = client.options("/api/v1/jobs", headers={"origin": "http://evil.example",
                                                "access-control-request-method": "POST"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


def test_security_headers_and_the_session_token(client, settings):
    TOKEN = settings.session_token
    r = client.get("/api/v1/session")
    assert r.json()["csrf_token"] == TOKEN
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"


def test_only_the_build_folder_is_served(client, settings):
    settings.static_dir.mkdir(parents=True)
    (settings.static_dir / "index.html").write_text("<!doctype html><title>studio</title>", encoding="utf-8")
    assert "studio" in client.get("/projects").text                      # client-side route
    for path in ("/../pyproject.toml", "/%2e%2e/pyproject.toml", "/..%5cpyproject.toml"):
        r = client.get(path)
        assert "baghdad-network-simulator" not in r.text
    assert client.get("/api/v1/nothing").status_code == 404


def test_module_workers_are_served_as_javascript(client, settings):
    (settings.static_dir / "assets").mkdir(parents=True)
    (settings.static_dir / "index.html").write_text("<!doctype html>", encoding="utf-8")
    (settings.static_dir / "assets" / "worker.mjs").write_text("export {}", encoding="utf-8")
    from fastapi.testclient import TestClient

    from bns_studio.main import create_app
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        r = c.get("/assets/worker.mjs")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
