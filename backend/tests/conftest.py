from __future__ import annotations

import pytest
from area_tree import area_root, studio  # noqa: F401  (fixtures of the Study Area write tests)
from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns_studio.main import create_app
from bns_studio.settings import Settings


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as c:
        yield c


@pytest.fixture
def runs(client):
    out = client.get("/api/v1/runs").json()
    if not out:
        pytest.skip("no saved runs on this computer")
    return out


@pytest.fixture
def mixed_run(runs):
    """A workspace run of a mixed-generation network (it has generation layers)."""
    found = [r for r in runs if r["manifest_generation"] == "workspace-mixed" and not r["invalid"]]
    if not found:
        pytest.skip("no workspace run with mixed generations on this computer")
    return max(found, key=lambda r: len(r["carriers"]))
