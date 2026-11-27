from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from bns_studio.main import create_app
from bns_studio.settings import Settings

TOKEN = "test-token"


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as c:
        yield c
