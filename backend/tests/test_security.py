"""The request guard: loopback Host only, CSRF token and same origin for every state change."""

from __future__ import annotations

import pytest

from bns_studio.settings import Settings, SettingsError


def test_the_server_refuses_a_non_loopback_bind_and_invalid_ports():
    with pytest.raises(SettingsError):
        Settings(host="0.0.0.0")
    with pytest.raises(SettingsError):
        Settings(port=1023)
    with pytest.raises(SettingsError):
        Settings(port=65536)
    assert Settings(port=8501).port == 8501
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


def test_configured_vite_origin_passes_origin_check_but_still_requires_csrf(settings):
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from bns_studio.main import create_app

    dev_settings = replace(settings, dev_origins=("http://127.0.0.1:5173",))
    with TestClient(create_app(dev_settings), base_url=f"http://127.0.0.1:{settings.port}") as dev_client:
        response = dev_client.post("/api/v1/jobs", json={}, headers={
            "origin": "http://127.0.0.1:5173",
            "sec-fetch-site": "same-origin",
        })

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_token"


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


def test_no_request_path_reaches_the_filesystem(client, settings, monkeypatch):
    """Windows resolves //host/share paths over SMB: the static handlers must never resolve a requested path."""
    import pathlib
    import time

    settings.static_dir.mkdir(parents=True, exist_ok=True)
    (settings.static_dir / "index.html").write_text("<!doctype html><title>studio</title>", encoding="utf-8")
    (settings.static_dir / "assets").mkdir(exist_ok=True)
    (settings.static_dir / "assets" / "app-1.js").write_text("1", encoding="utf-8")
    touched: list[str] = []
    for name in ("resolve", "is_file", "exists", "stat"):
        original = getattr(pathlib.Path, name)

        def spy(self, *a, _original=original, **k):
            touched.append(str(self))
            return _original(self, *a, **k)
        monkeypatch.setattr(pathlib.Path, name, spy)
    for path in ("///192.0.2.2/share/x.txt", "/%5C%5C192.0.2.1%5Cshare%5Cx.txt", "/assets/%5C%5C192.0.2.3%5Cs%5Cx",
                 "/assets/..%5C..%5Cpyproject.toml", "/C:/Windows/win.ini", "/%2F%2F192.0.2.4/s/x"):
        t = time.perf_counter()
        r = client.get(path)
        assert time.perf_counter() - t < 2.0
        assert "pyproject" not in r.text and "[fonts]" not in r.text
    assert not [p for p in touched if "192.0.2" in p or "Windows" in p], touched
    assert client.get("/assets/app-1.js").text == "1"
    assert client.get("/assets/app-1.js").headers["cache-control"].endswith("immutable")


def test_oversized_bodies_are_refused(settings):
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from bns_studio.main import create_app
    small = replace(settings, max_upload_bytes=1000)
    with TestClient(create_app(small), base_url="http://127.0.0.1:8600") as c:
        r = c.post("/api/v1/jobs", content="x" * 1001, headers={"x-csrf-token": settings.session_token,
                                                                "content-type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"


def test_an_inline_experiment_names_only_existing_things(client, settings):
    exp = {"experiment_id": "x", "name": "x", "area": "tahrir_bab_al_sharqi_study", "variant": "\\host\\share",
           "profile": "preview", "cell_size_m": 25.0, "rays_per_site": 100000000, "backend": "cpu", "rx_height_m": 1.5,
           "radio": {}, "carriers": [{"id": "lte_1800"}], "stations": []}
    r = client.post("/api/v1/jobs", json={"experiment": exp, "carriers": ["lte_1800"]},
                    headers={"x-csrf-token": settings.session_token})
    assert r.status_code == 422 and "variant" in r.json()["error"]["details"]["fields"]
