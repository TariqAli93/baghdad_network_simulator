"""Study Area statistics (legacy Study area page): counts by provenance, tallest buildings, external evaluations
(aggregate values only: per-building GlobalBuildingAtlas values never leave the local files)."""

import json

from bns.app import area_statistics as st


def feature(bid, h, cat, src, alts=None, method="m"):
    return {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": []},
            "properties": {"building_id": bid, "height_m": h, "height_category": cat, "height_source": src,
                           "height_method": method, "height_alternatives": alts or []}}


def test_display_category_marks_height_model_draws_as_synthetic():
    assert st.display_category({"height_category": "placeholder", "height_source": "model:synthetic_urban:x"}) == \
        "synthetic"
    assert st.display_category({"height_category": "placeholder", "height_source": "placeholder"}) == "placeholder"
    assert st.display_category({"height_category": "observed", "height_source": "osm:height"}) == "observed"


def test_provenance_counts_follow_the_legacy_arithmetic():
    quality = {"buildings": 10, "height_categories": {"by_count": {"observed": 1, "estimated": 2, "placeholder": 7}},
               "height_model": {"synthetic": {"synthetic_buildings": 5}, "seed": 42}}
    c = st.provenance_counts(quality)
    assert c == {"buildings": 10, "documented": 3, "synthetic": 5, "placeholder": 2, "observed": 1, "estimated": 2,
                 "shares": {"documented": 0.3, "synthetic": 0.5, "placeholder": 0.2}, "seed": 42}


def test_tallest_buildings_are_sorted_and_keep_their_provenance():
    features = [feature("a", 9.0, "placeholder", "placeholder"),
                feature("b", 55.0, "observed", "osm:height", [{"source": "dataset:3D-GloBFP", "height_m": 80.0}]),
                feature("c", 21.0, "placeholder", "model:synthetic_urban:mid"), feature("d", None, "placeholder", "x")]
    rows = st.tallest_buildings(features, n=2)
    assert [r["building_id"] for r in rows] == ["b", "c"]
    assert rows[0] == {"building_id": "b", "height_m": 55.0, "category": "observed", "source": "osm:height",
                       "method": "m", "alternatives": [{"source": "dataset:3D-GloBFP", "height_m": 80.0}]}
    assert rows[1]["category"] == "synthetic"


def test_external_evaluations_keep_aggregates_and_leave_out_single_buildings(tmp_path):
    folder = tmp_path / "outputs" / "datasets" / "area"
    folder.mkdir(parents=True)
    (folder / "gba_evaluation.json").write_text(json.dumps({
        "receiver_buildings": 899, "receiver_with_gba": 479, "receiver_area_share_with_gba": 0.79,
        "tagged_rmse_m": 19.1, "tower_gba_m": 5.43, "per_building": [{"building_id": "way/1", "h": 3}]}),
        encoding="utf-8")
    (folder / "3d_globfp_evaluation.json").write_text(json.dumps({
        "buildings": 1194, "match_kinds": {"merged": 568, "split": 101},
        "tower": {"building_id": "way/919688856", "height_m": 80.0}}), encoding="utf-8")
    out = {e["dataset"]: e for e in st.external_evaluations(tmp_path, "area")}
    assert out["gba"]["values"] == {"receiver_buildings": 899, "receiver_with_gba": 479,
                                    "receiver_area_share_with_gba": 0.79, "tagged_rmse_m": 19.1}
    assert sorted(out["gba"]["left_out"]) == ["per_building", "tower_gba_m"]
    assert out["gba"]["licence"] == "CC BY-NC 4.0" and out["gba"]["file"].endswith("gba_evaluation.json")
    assert out["3d_globfp"]["values"] == {"buildings": 1194, "match_kinds": {"merged": 568, "split": 101}}
    assert out["3d_globfp"]["left_out"] == ["tower"]
    assert "5.43" not in json.dumps(out) and "919688856" not in json.dumps(out)


def test_external_evaluations_say_when_none_was_made(tmp_path):
    out = st.external_evaluations(tmp_path, "area")
    assert [e["dataset"] for e in out] == ["gba", "3d_globfp"]
    assert all(e["values"] is None and e["left_out"] == [] for e in out)
