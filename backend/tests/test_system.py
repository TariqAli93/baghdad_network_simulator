from __future__ import annotations

import json
import subprocess
import sys

from fastapi.routing import APIRoute

from bns_studio import openapi_dump
from bns_studio.api import analysis, areas, catalog, experiments, geometry, jobs, runs, storage, system
from bns_studio.main import create_app

ROUTERS = (system, jobs, catalog, areas, experiments, runs, analysis, geometry, storage)


def test_health_reports_the_engine_versions(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["engine"]["sionna-rt"] == "2.2.0" and body["engine"]["drjit"] == "1.5.0"
    assert body["data_dir_writable"] is True


# every read endpoint, on real data where it exists; the geometry check needs the session token
_ENGINE_CHECK = """
import sys, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from bns_studio.main import create_app
from bns_studio.settings import Settings
tmp = Path(tempfile.mkdtemp())
c = TestClient(create_app(Settings(data_dir=tmp / 'studio', static_dir=tmp / 'dist', session_token='t')),
               base_url='http://127.0.0.1:8600')
def ok(url):
    r = c.get(url)
    assert r.status_code == 200, (url, r.status_code, r.text[:300])
    return r
ok('/api/v1/health'); ok('/api/v1/jobs')
for url in ('/api/v1/presentation', '/api/v1/technologies', '/api/v1/roadmap', '/api/v1/study-areas',
            '/api/v1/experiments', '/api/v1/runs/incomplete', '/api/v1/planning/plans', '/api/v1/validation',
            '/api/v1/storage'):
    ok(url)
for a in ok('/api/v1/study-areas').json():
    for v in a['variants'][:1]:
        base = f"/api/v1/study-areas/{a['name']}/variants/{v}"
        ok(base + '/buildings'); ok(base + '/quality')
for e in ok('/api/v1/experiments').json():
    ok(f"/api/v1/experiments/{e['experiment_id']}")
runs = ok('/api/v1/runs').json()
for run in [r for r in runs if r['source'] == 'workspace'][:1] + [r for r in runs if r['source'] == 'script'][:1]:
    rid = run['run_id']
    detail = ok(f'/api/v1/runs/{rid}').json()
    cid = detail['carriers'][0]['id']
    ok(f'/api/v1/runs/{rid}/grids/{cid}/sinr_db/meta'); ok(f'/api/v1/runs/{rid}/grids/{cid}/sinr_db')
    ok(f'/api/v1/runs/{rid}/grids/outdoor'); ok(f'/api/v1/runs/{rid}/distributions/{cid}/sinr_db')
    ok(f'/api/v1/runs/{rid}/report?lang=en')
assert c.post('/api/v1/geometry/validate', headers={'x-csrf-token': 't'},
              json={'kind': 'circle', 'center': [44.4085, 33.328], 'radius_m': 500}).status_code == 200
print(sorted(m for m in ('drjit', 'mitsuba', 'sionna') if m in sys.modules))
"""


def test_the_server_process_never_loads_the_engine():
    """Dr.Jit in the server process would bypass the isolated workers (and their crash handling)."""
    out = subprocess.run([sys.executable, "-c", _ENGINE_CHECK], check=False, capture_output=True, text=True,
                         timeout=300)
    assert out.returncode == 0, out.stderr[-3000:]
    assert out.stdout.strip().splitlines()[-1] == "[]"


def test_the_openapi_contract_is_served_under_the_versioned_prefix(client):
    spec = client.get("/api/v1/openapi.json").json()
    assert "/api/v1/jobs" in spec["paths"] and "/api/v1/health" in spec["paths"]
    assert "/api/v1/runs/{run_id}/grids/{carrier}/{layer}/meta" in spec["paths"]


def test_operation_ids_are_the_route_names_and_unique():
    routes = [r for m in ROUTERS for r in m.router.routes if isinstance(r, APIRoute) and r.include_in_schema]
    ids = [op["operationId"] for path in create_app().openapi()["paths"].values() for op in path.values()]
    assert len(ids) == len(set(ids)) == len(routes)
    assert set(ids) == {r.name for r in routes}
    assert {"list_runs", "get_run_grid_meta", "get_run_grid", "validate_geometry", "create_job"} <= set(ids)
    assert all(r.tags for r in routes)


def test_openapi_dump_writes_the_sorted_contract(tmp_path):
    out = tmp_path / "openapi.json"
    assert openapi_dump.main([str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    spec = json.loads(text)
    assert spec == create_app().openapi()
    assert text == json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def test_errors_are_structured(client):
    r = client.get("/api/v1/jobs/not-a-job")
    assert r.status_code == 404
    assert set(r.json()["error"]) == {"code", "message", "details"}


def test_large_responses_are_compressed_and_the_guard_still_applies(client):
    r = client.get("/api/v1/presentation", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"
    assert r.headers["x-content-type-options"] == "nosniff"             # Guard headers on a compressed body
    assert client.get("/api/v1/presentation", headers={"host": "evil.example"}).status_code == 421
