"""MATLAB cross-check results read and compared by the core (bns.validation.matlab_case), the B1 check
(bns.analysis.readiness.b1_check) and the validation evidence of one run (bns.analysis.validation_scope).

The comparison is what scripts/compare_matlab.py writes; importing a result never marks a run validated by
itself: that needs the B1 criterion in every band, the same propagation scope and the final-scene convergence.
"""

import json

import numpy as np
import pytest

from bns.analysis import classification as cl
from bns.analysis import readiness
from bns.analysis import validation_scope as vs
from bns.validation import matlab_case as mc

SPEC = {"case": "uma-x", "bands": ["nr_3500", "nr_28000"], "frequencies_hz": [3.5e9, 28e9]}
RECEIVERS = {1: {"id": "1", "los": "1", "sionna_pathloss_db_nr_3500": "80.0", "sionna_pathloss_db_nr_28000": "98.0"},
             2: {"id": "2", "los": "1", "sionna_pathloss_db_nr_3500": "82.0", "sionna_pathloss_db_nr_28000": "100.0"},
             3: {"id": "3", "los": "0", "sionna_pathloss_db_nr_3500": "100.0", "sionna_pathloss_db_nr_28000": "120.0"}}


def csv_text(rows):
    return "id,frequency_hz,matlab_pathloss_db,matlab_rays\n" + "".join(f"{i},{f},{pl},3\n" for i, f, pl in rows)


RESULTS = csv_text([(1, 3.5e9, 81.0), (2, 3.5e9, 83.0), (3, 3.5e9, "NaN"),
                    (1, 28e9, 101.0), (2, 28e9, 103.0), (3, 28e9, 125.0)])


def test_matlab_results_are_read_and_compared_per_band_and_los_class():
    rows = mc.read_results(RESULTS, SPEC, RECEIVERS)
    out, lines = mc.compare(SPEC, RECEIVERS, rows)
    assert out["nr_3500_LOS"] == {"n": 2, "reached": 2, "mean_db": 1.0, "median_db": 1.0, "rmse_db": 1.0}
    assert out["nr_3500_NLOS"] == {"n": 1, "reached": 0}
    assert out["nr_28000_LOS"]["median_db"] == pytest.approx(3.0) and out["nr_28000_NLOS"]["mean_db"] == 5.0
    assert lines[0] == "# MATLAB vs Sionna, case uma-x" and len(lines) == 4 + 4


@pytest.mark.parametrize("text, reason", [
    ("id,frequency_hz\n1,3.5e9\n", "matlab_pathloss_db"),
    (csv_text([(9, 3.5e9, 80.0)]), "not receivers of the case"),
    (csv_text([(1, 5e9, 80.0)]), "not frequencies of the case"),
    (csv_text([(1, 3.5e9, "abc")]), "not a finite number"),
    ("", "empty"),
])
def test_a_results_file_that_does_not_belong_to_the_case_is_refused(text, reason):
    with pytest.raises(ValueError, match=reason):
        mc.read_results(text, SPEC, RECEIVERS)


def test_b1_needs_the_los_median_within_tolerance_in_every_band():
    out, _ = mc.compare(SPEC, RECEIVERS, mc.read_results(RESULTS, SPEC, RECEIVERS))
    assert readiness.b1_check(out, 2.0) == (False, ["nr_28000_LOS"])
    assert readiness.b1_check(out, 3.0) == (True, [])
    assert readiness.b1_check({"nr_3500_NLOS": {"median_db": 0.0}}, 2.0) == (False, ["no LOS cells"])


# ---------------------------------------------------------------- review 2026-11-29: no pass without valid data
ALL = [(i, f) for f in (3.5e9, 28e9) for i in (1, 2, 3)]


def results_with(value):
    return csv_text([(i, f, value) for i, f in ALL])


@pytest.mark.parametrize("token", ["NAN", "nan", "NaN", "", " NaN "])
def test_unreached_tokens_are_case_insensitive_and_all_unreached_fails_b1(token):
    rows = mc.read_results(results_with(token), SPEC, RECEIVERS)
    out, _ = mc.compare(SPEC, RECEIVERS, rows)
    assert all(v["reached"] == 0 and "median_db" not in v for v in out.values())
    passes, failing = readiness.b1_check(out, 2.0)
    assert not passes and set(failing) == {"nr_3500_LOS", "nr_28000_LOS"}
    assert mc.UNREACHED_TOKENS == ("", "nan")


@pytest.mark.parametrize("value", ["-nan", "+nan", "inf", "-inf", "Infinity", "1e999"])
def test_a_non_finite_number_is_refused_never_read_as_a_path_loss(value):
    with pytest.raises(ValueError, match="not a finite number"):
        mc.read_results(results_with(value), SPEC, RECEIVERS)


def test_an_empty_file_or_a_header_alone_is_refused():
    with pytest.raises(ValueError, match="empty"):
        mc.read_results("", SPEC, RECEIVERS)
    with pytest.raises(ValueError, match="no result rows"):
        mc.read_results("id,frequency_hz,matlab_pathloss_db,matlab_rays\n", SPEC, RECEIVERS)


def test_b1_fails_on_a_non_finite_median_no_reached_cell_or_no_tolerance():
    assert readiness.b1_check({"a_LOS": {"n": 2, "reached": 2, "median_db": float("nan")}}, 2.0) == (False, ["a_LOS"])
    assert readiness.b1_check({"a_LOS": {"n": 2, "reached": 0, "median_db": 0.1}}, 2.0) == (False, ["a_LOS"])
    assert readiness.b1_check({"a_LOS": {"n": 2, "reached": 2, "median_db": float("inf")}}, 2.0) == (False, ["a_LOS"])
    assert readiness.b1_check({"a_LOS": {"n": 2, "reached": 2, "median_db": 0.1}}, None) == \
        (False, ["no B1 tolerance configured"])
    assert readiness.b1_check({"a_LOS": {"n": 2, "reached": 2, "median_db": 0.1}}, float("nan"))[0] is False


def test_duplicated_or_missing_receiver_rows_are_refused():
    rows = [(i, f, 81.0) for i, f in ALL]
    with pytest.raises(ValueError, match="more than once"):
        mc.read_results(csv_text(rows + [(1, 3.5e9, 81.0)] * 50), SPEC, RECEIVERS)
    with pytest.raises(ValueError, match="missing"):
        mc.read_results(csv_text(rows[:-1]), SPEC, RECEIVERS)


def test_the_comparison_is_strict_json():
    out, _ = mc.compare(SPEC, RECEIVERS, mc.read_results(RESULTS, SPEC, RECEIVERS))
    json.dumps(out, allow_nan=False)


def test_results_must_come_from_this_package_when_they_name_one(tmp_path):
    (tmp_path / "receivers.csv").write_text("# label\nid,los\n1,1\n", encoding="utf-8")
    (tmp_path / "case.json").write_text(json.dumps(SPEC), encoding="utf-8")
    import hashlib
    expected = hashlib.sha256((tmp_path / "receivers.csv").read_bytes() + (tmp_path / "case.json").read_bytes())
    assert mc.package_checksum(tmp_path) == expected.hexdigest()
    rows = [(i, f, 81.0) for i, f in ALL]
    with_pkg = "id,frequency_hz,matlab_pathloss_db,matlab_rays,package_sha256\n" + "".join(
        f"{i},{f},{pl},3,{expected.hexdigest()}\n" for i, f, pl in rows)
    read = mc.read_results(with_pkg, SPEC, RECEIVERS, package=expected.hexdigest())
    assert mc.results_package(read) == expected.hexdigest()
    with pytest.raises(ValueError, match="another package"):
        mc.read_results(with_pkg, SPEC, RECEIVERS, package="0" * 64)
    assert mc.results_package(mc.read_results(csv_text(rows), SPEC, RECEIVERS)) is None   # an old package


def test_a_package_is_named_by_its_source_comparison_and_receiver_count():
    m = {"area": {"name": "a", "variant": "v"}}
    assert mc.case_name(m, "UMa", "tr38901-a-v-preview-20261126T130157Z", 100) == "uma-a-v-20261126t130157z-100pc"
    assert mc.case_name(m, "UMa", "tr38901-a-v-preview-20261126T130157Z", 50) != \
        mc.case_name(m, "UMa", "tr38901-a-v-preview-20261126T130157Z", 100)
    assert mc.case_name(m, "UMa", "tr38901-other", 100) != mc.case_name(m, "UMa", "tr38901-a-v-preview-1", 100)


# ---------------------------------------------------------------- the validation evidence of one run
def manifest(**changes):
    m = {"area": {"scene_fingerprint": "abc"}, "grid": {"center_xy": [0, 0], "size_xy": [100, 100],
                                                         "cell_size_m": 25.0, "height_m": 1.5},
         "profile": {"name": "preview", "rays_per_site": 100000000, "cell_size_m": 25.0},
         "versions": {"sionna-rt": "2.2.0", "mitsuba": "3.9.1", "drjit": "1.5.0"},
         "backend": {"name": "cpu", "variant": "llvm_ad_mono_polarized"},
         "sectors_per_site": [{"pattern": "tr38901", "polarization": "V", "orientation_rad": [0.0, 0.1, 0.0]}],
         "mechanisms": {"max_depth": 2}, "seeds": [1],
         "classification": cl.Classification(cl.BASELINE, cl.ESTIMATED, cl.PENDING).as_dict()}
    m.update(changes)
    return m


GOOD = {"nr_3500_LOS": {"n": 100, "reached": 100, "median_db": 0.5},
        "nr_28000_LOS": {"n": 100, "reached": 100, "median_db": 1.0}}


def write_case(root, source_manifest, comparison):
    run = root / "outputs" / "runs" / "development" / "src"
    run.mkdir(parents=True)
    (run / "manifest.json").write_text(json.dumps(source_manifest), encoding="utf-8")
    case = root / "validation" / "matlab" / "uma-x"
    case.mkdir(parents=True)
    (case / "case.json").write_text(json.dumps({**SPEC, "source_run": "outputs/runs/development/src"}),
                                    encoding="utf-8")
    (case / "comparison.json").write_text(json.dumps(comparison), encoding="utf-8")
    (root / "configs").mkdir()
    (root / "configs" / "approvals.yaml").write_text("decisions:\n  B1_validation:\n    los_median_abs_tolerance_db: 2.0\n",
                                                     encoding="utf-8")


def test_a_run_without_matching_evidence_stays_pending_and_says_what_is_missing(tmp_path):
    write_case(tmp_path, manifest(), GOOD)
    e = vs.run_evidence(tmp_path, manifest())
    assert e["key"] == vs.key(vs.from_manifest(manifest())) and e["key"]
    assert e["matlab"] == [{"case": "uma-x", "passes": True, "failing": [], "same_scope": True}]
    assert e["convergence"]["same_scope"] is False                   # no convergence record for this scope
    assert e["validation"] == cl.PENDING and e["recorded_validation"] == cl.PENDING and not e["validated"]
    assert "convergence" in " ".join(e["missing"])


def test_evidence_of_another_scope_never_applies(tmp_path):
    write_case(tmp_path, manifest(), GOOD)
    other = manifest(grid={"center_xy": [0, 0], "size_xy": [100, 100], "cell_size_m": 10.0, "height_m": 1.5})
    e = vs.run_evidence(tmp_path, other)
    assert e["matlab"][0]["same_scope"] is False and e["key"] != vs.key(vs.from_manifest(manifest()))
    assert any("MATLAB" in m for m in e["missing"])


def test_a_run_whose_record_lacks_a_propagation_input_has_no_scope(tmp_path):
    e = vs.run_evidence(tmp_path, {"area": {}})
    assert e["scope"] is None and e["key"] == "" and e["validation"] == cl.PENDING


def test_the_convergence_condition_is_the_one_the_classification_uses(tmp_path):
    scope = vs.from_manifest(manifest())
    conv = {"scene_fingerprint": "abc", "backend": "cpu", "cell_size_m": 25.0, "rays_per_site": 1e8}
    assert cl.convergence_matches(conv, scope)
    assert not cl.convergence_matches({**conv, "rays_per_site": 3e7}, scope)
    assert not cl.convergence_matches(None, scope)
    assert np.isclose(scope["grid"]["cell_size_m"], 25.0)
