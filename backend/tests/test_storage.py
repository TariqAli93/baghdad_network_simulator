from __future__ import annotations

from bns.runtime import PROJECT_ROOT
from bns_studio.api.storage import FOLDERS, folder_size
from bns_studio.migration.discover import discover


def test_storage_reports_the_inventory_and_folder_sizes(client):
    body = client.get("/api/v1/storage").json()
    summary = discover(PROJECT_ROOT).summary()
    assert body["inventory"]["runs"] == summary["runs"]
    assert body["inventory"]["incomplete_runs"] == summary["incomplete_runs"]
    assert [f["path"] for f in body["folders"]] == list(FOLDERS)
    for f in body["folders"]:
        size, files = folder_size(PROJECT_ROOT / f["path"])
        assert f["exists"] == (PROJECT_ROOT / f["path"]).is_dir()
        assert (f["bytes"], f["files"]) == (size, files)


def test_folder_size_counts_files_below(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / "a" / "x.bin").write_bytes(b"12345")
    (tmp_path / "a" / "b" / "y.bin").write_bytes(b"123")
    assert folder_size(tmp_path) == (8, 2)
    assert folder_size(tmp_path / "missing") == (0, 0)
