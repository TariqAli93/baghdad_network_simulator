"""Task 01: the studio starts on an empty workspace: no database, no scenes, no runs, no experiments, no import."""

from __future__ import annotations

import shutil

from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns.runtime import PROJECT_ROOT
from bns_studio.main import create_app
from bns_studio.settings import Settings


def test_a_workspace_without_scenes_or_records_starts_with_empty_lists(tmp_path, monkeypatch):
    monkeypatch.delenv("BNS_STUDIO_AUTO_IMPORT", raising=False)
    root = tmp_path / "fresh"
    shutil.copytree(PROJECT_ROOT / "configs", root / "configs")          # the code's configuration, no data
    settings = Settings(root=root, data_dir=root / "outputs" / "studio", static_dir=tmp_path / "dist",
                        tiles_dir=tmp_path / "tiles", session_token=TOKEN)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        assert c.get("/api/v1/health").json()["status"] == "ok"
        for path in ("/api/v1/projects", "/api/v1/experiments", "/api/v1/runs", "/api/v1/migration/imports",
                     "/api/v1/jobs"):
            r = c.get(path)
            assert r.status_code == 200 and r.json() == [], path
        areas = c.get("/api/v1/study-areas")
        assert areas.status_code == 200
        assert all(a["variants"] == [] for a in areas.json())           # configured areas, nothing built
        missing = c.get("/")                                             # no frontend build: an explanation
        assert missing.status_code == 503 and missing.json()["error"]["code"] == "frontend_not_built"
    assert not (root / "data").exists()                                  # nothing built or downloaded
