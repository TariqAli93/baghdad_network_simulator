"""Gate evidence (Phase 3, Study Area): the studio's build of an imported snapshot equals scripts/build_dataset.py's
build of the original area (area_build_check.py). Needs the repository's tahrir_bab_al_sharqi_v2 snapshot."""

from __future__ import annotations

from area_build_check import ORIGINAL, run_check
from studio_data import needs

from bns.runtime import PROJECT_ROOT


def test_the_studio_build_equals_the_cli_build_of_the_original_area(tmp_path):
    needs(PROJECT_ROOT / "data" / "raw" / "osm" / f"{ORIGINAL}.json", "the tahrir_bab_al_sharqi_v2 snapshot")
    r = run_check(tmp_path)
    assert r["snapshot"]["studio_sha256"] == r["snapshot"]["original_sha256"]
    assert r["created"]["rectangle"]["width_m"] == r["created"]["rectangle"]["height_m"] == 1000.0
    assert r["studio_build"]["state"] == "completed" and r["studio_build"]["variant"] == "osm"
    assert r["cli_build"]["exit_code"] == 0
    cmp = r["studio_vs_cli"]
    assert cmp["scene_fingerprint"]["studio"] == cmp["scene_fingerprint"]["cli"]
    for f in ("scene.xml", "meshes/buildings.ply", "meshes/ground.ply", "footprints.json", "buildings.geojson"):
        assert cmp["files"][f]["identical"], f
    assert cmp["buildings"]["features_equal"] and cmp["buildings"]["studio"] == cmp["buildings"]["cli"] > 1000
    # only the area's own name differs (the report and the metadata name the area they were built for)
    assert all(d.startswith(("$.area", "$.area.name")) for d in cmp["quality_report_differences"]), cmp
    assert all(d.startswith("$.area") for d in cmp["scene_meta_differences"]), cmp
    # the manifest names the area and its snapshot, and the quality report's checksum follows the area name
    assert all(d.startswith(("$.dataset:", "$.created_utc:", "$.inputs.osm_snapshot:",
                             "$.outputs.quality_report_sha256:"))
               for d in r["dataset_manifest_differences"]), r["dataset_manifest_differences"]
    assert r["studio_build"]["import"] == "completed"
