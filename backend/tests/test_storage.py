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


# ---------------------------------------------------------------- inventory without checksums (Phase 6)
def test_an_inventory_for_counts_hashes_nothing_and_counts_the_same(monkeypatch):
    """GET /api/v1/storage shows only the inventory's counts: discover(checksums=False) gives the same summary and
    warnings as the full inventory without reading a file's bytes for a checksum."""
    from bns_studio.migration import discover as dm

    full = discover(PROJECT_ROOT)

    def no_hashing(_path, chunk=0):
        raise AssertionError("a checksum was computed")
    monkeypatch.setattr(dm, "sha256", no_hashing)
    counts = dm.discover(PROJECT_ROOT, checksums=False)
    assert counts.summary() == full.summary()
    assert counts.warnings == full.warnings
    assert [r.path for r in counts.runs] == [r.path for r in full.runs]
    assert all(r.manifest.sha256 is None for r in counts.runs)
    assert [(r.manifest.path, r.manifest.bytes) for r in counts.runs] == [(r.manifest.path, r.manifest.bytes)
                                                                          for r in full.runs]


def test_incomplete_run_folders_are_found_without_an_inventory(monkeypatch):
    from bns_studio.migration import discover as dm

    full = discover(PROJECT_ROOT)
    monkeypatch.setattr(dm, "_run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a manifest was read")))
    incomplete, other, warnings = dm.incomplete(PROJECT_ROOT)
    assert incomplete == full.incomplete_runs
    assert other == full.other_result_folders
    assert set(warnings) <= set(full.warnings)


def test_the_storage_endpoint_does_not_hash_the_runs(client, monkeypatch):
    from bns_studio.migration import discover as dm

    def no_hashing(_path, chunk=0):
        raise AssertionError("a checksum was computed")
    monkeypatch.setattr(dm, "sha256", no_hashing)
    assert client.get("/api/v1/storage").status_code == 200
    assert client.get("/api/v1/runs/incomplete").status_code == 200
