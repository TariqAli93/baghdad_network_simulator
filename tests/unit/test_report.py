"""Printable run report: Markdown subset, label kept, figures embedded."""

import json

from bns.i18n import translate
from bns.reporting.report import build_html, markdown_to_html


def test_markdown_subset_converts_headings_tables_lists_and_escapes_html():
    out = markdown_to_html("# Title\n\nSome **bold** `code` <x>\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n- one\n- two\n")
    assert "<h2>Title</h2>" in out and "<b>bold</b>" in out and "<code>code</code>" in out
    assert "&lt;x&gt;" in out
    assert "<th>a</th>" in out and "<td>2</td>" in out and "---" not in out
    assert "<li>one</li><li>two</li>" in out


def test_report_of_a_historical_run_shows_its_classification_not_the_old_label(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({
        "label": "DEVELOPMENT — NOT APPROVED FOR RESEARCH", "run_id": "r1", "mode": "development",
        "area": {"fit_for_research": False},
        "profile": {"name": "preview", "cell_size_m": 25, "rays_per_site": 1e8},
        "radio_parameters": {"tx_power_dbm": {"value": 46.0, "status": "candidate"}}}), encoding="utf-8")
    (tmp_path / "summary.md").write_text("# DEVELOPMENT — NOT APPROVED FOR RESEARCH\n\n| x | y |\n|---|---|\n| 1 | 2 |\n",
                                         encoding="utf-8")
    (tmp_path / "fig.png").write_bytes(b"\x89PNG\r\n")
    page = build_html(tmp_path)
    assert "NOT APPROVED" not in page and "DEVELOPMENT" not in page
    assert page.count("Preliminary Simulation") >= 2                       # top and bottom
    assert "Configuration not recorded" in page and "Validation Pending" in page
    assert "not recorded (run before 2026-11-27)" in page                  # value source, not an approval status
    assert "data:image/png;base64," in page and "<td>2</td>" in page
    assert "Scientific limitations" in page and "Shannon rates are theoretical upper bounds" in page


def test_report_of_a_new_custom_run_names_its_custom_values(tmp_path):
    from bns.analysis import classification as cl

    c = cl.Classification(cl.CUSTOM, cl.INCOMPLETE, cl.PENDING)
    (tmp_path / "manifest.json").write_text(json.dumps({
        "label": c.label, "classification": c.as_dict(), "run_id": "r2", "mode": "development",
        "overrides": {"tx_power_dbm": 43.0}, "profile": {"name": "standard"},
        "radio_parameters": {"tx_power_dbm": {"value": 43.0}, "noise_figure_db": {"value": 9.0}}}), encoding="utf-8")
    page = build_html(tmp_path)
    assert "Preliminary Simulation" in page and "Custom Experiment" in page
    assert "tx_power_dbm = 43.0" in page
    assert "<td>tx_power_dbm</td><td>43.0</td><td>custom value</td>" in page
    assert "<td>noise_figure_db</td><td>9.0</td><td>research baseline</td>" in page


def test_report_of_an_invalid_run_says_so_at_the_top(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"label": "DEVELOPMENT — NOT APPROVED FOR RESEARCH",
                                                        "run_id": "r1"}), encoding="utf-8")
    page = build_html(tmp_path, invalid_reason="monument sites")
    assert page.index("INVALID FOR RESEARCH INTERPRETATION") < page.index("<h1>") and "monument sites" in page


def _multi_site(tmp_path, variant="synthetic_urban-seed42+fp_3d_globfp"):
    from bns.analysis import classification as cl

    c = cl.Classification(cl.BASELINE, cl.ESTIMATED, cl.PENDING)
    (tmp_path / "manifest.json").write_text(json.dumps({
        "label": c.label, "classification": c.as_dict(), "run_id": "r4", "kind": "multi_site", "overrides": {},
        "area": {"name": "a", "variant": variant},
        "profile": {"name": "standard", "cell_size_m": 10, "rays_per_site": 1e9},
        "radio_parameters": {"tx_power_dbm": {"value": 46.0, "unit": "dBm per sector carrier",
                                              "sources": ["3GPP-TR38914", "ITU-M2292"]}},
        "scenarios": [{"id": "nr_3500", "label": "5G NR mid-band", "frequency_hz": 3.5e9, "bandwidth_hz": 1e8,
                       "status": "assumed", "sources": ["IRQ-CMC-WP"]},
                      {"id": "c6g_8000.f8000b100", "label": "Candidate 6G upper mid-band", "frequency_hz": 8e9,
                       "bandwidth_hz": 1e8, "status": "candidate", "custom": True}]}), encoding="utf-8")
    net = {"coverage_fraction": 0.98765, "rx_power_dbm_median": -54.94, "sinr_db_median": 4.8956, "sinr_db_p5": -1.82,
           "rate_p5_bps": 291631583.78, "rate_median_bps": 812437349.49, "rate_3gpp_p5_bps": None,
           "coverage_threshold": -10.0}
    (tmp_path / "summary.json").write_text(json.dumps({"results": {
        "nr_3500": {"network": net}, "c6g_8000.f8000b100": {"network": {**net, "coverage_fraction": 1.0}}},
        "generations": {"5g": {"carriers": ["nr_3500"], "coverage_fraction": 0.98765, "rate_p5_bps": 291631583.78}}}),
        encoding="utf-8")
    (tmp_path / "summary.md").write_text("# x\n\n- S1 rooftop on way/1 (roof 23.4 m)\n", encoding="utf-8")


def test_statistics_carry_the_recorded_values_and_the_fixed_limitations(tmp_path):
    _multi_site(tmp_path)
    page = build_html(tmp_path, references={"3GPP-TR38914": {"title": "TR 38.914 doc", "check": "Read"}})
    assert "<tr data-carrier='nr_3500'>" in page and "data-key='coverage_fraction' data-value='0.98765'>98.8 %" in page
    assert "data-key='rate_p5_bps' data-value='291631583.78'>291.6 Mbit/s" in page
    assert "data-key='rate_3gpp_p5_bps' data-value=''>—" in page                 # not recorded: never filled
    assert "Candidate 6G upper mid-band *" in page and "custom carrier" in page
    assert "<tr data-generation='5g'>" in page
    assert "<td class='ltr'>dBm per sector carrier</td><td class='ltr'>3GPP-TR38914, ITU-M2292</td>" in page
    assert "<tr data-ref='3GPP-TR38914'>" in page and "TR 38.914 doc" in page and "not in the source registry" in page
    for key in ("simulation", "heights", "candidate_6g", "band_3500"):           # P16, the fixed section
        assert " ".join(translate("en", f"limitations.general.{key}").split()) in page
    assert page.rindex("<h2>") == page.index("<h2>Scientific limitations</h2>")  # limitations stay last
    assert "roof 23.4 m" in page and "data-gba" not in page


def test_runs_on_globalbuildingatlas_heights_leave_their_notes_out(tmp_path):
    _multi_site(tmp_path, variant="osm+gba")
    for lang in ("en", "ar"):
        page = build_html(tmp_path, lang=lang)
        assert "data-gba='1'" in page and "CC BY-NC 4.0" in page
        assert "roof 23.4 m" not in page and "way/1" not in page


def test_site_plan_reports_list_the_selection_with_its_recorded_stop_reason(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({
        "run_id": "p", "kind": "site_plan", "area": {}, "profile": {},
        "scenarios": [{"id": "nr_3500", "label": "5G NR mid-band", "frequency_hz": 3.5e9, "bandwidth_hz": 1e8,
                       "status": "assumed"}]}), encoding="utf-8")
    (tmp_path / "summary.json").write_text(json.dumps({"results": {"nr_3500": {
        "selected": ["site-003", "site-001"], "sites": 2, "coverage_after": [0.9, 0.97],
        "stopped_because": "target reached",
        "uncovered_outdoor_cells": 12, "site_density_per_km2": 2.0, "final": {"coverage_fraction": 0.97}}}}),
        encoding="utf-8")
    page = build_html(tmp_path, lang="ar")
    assert "<tr data-plan='nr_3500'>" in page and "site-003, site-001" in page
    assert "data-key='coverage_after' data-value='0.97'>97.0 %" in page and "target reached" not in page


def _quality(root, area, variant, sources):
    folder = root / "data" / "scenes" / area / variant
    folder.mkdir(parents=True)
    (folder / "quality_report.json").write_text(json.dumps({"height_sources": {"by_count": sources}}), encoding="utf-8")


def test_gba_derived_follows_the_datasets_height_provenance_not_only_its_name(tmp_path):
    from bns.reporting.report import gba_derived

    _quality(tmp_path, "a", "osm+extra", {"osm:height": 3, "dataset:GlobalBuildingAtlas GBA.LoD1": 2})
    _quality(tmp_path, "a", "osm+3d_globfp", {"osm:height": 3, "dataset:3D-GloBFP figshare": 9})
    assert gba_derived({"area": {"name": "a", "variant": "osm+extra"}}, tmp_path) is True       # name says nothing
    assert gba_derived({"area": {"name": "a", "variant": "osm+3d_globfp"}}, tmp_path) is False
    assert gba_derived({"area": {"name": "a", "variant": "osm+gba"}}, tmp_path) is True         # the name alone
    assert gba_derived({"area": {"name": "a", "variant": "osm+3d_globfp"}}) is False            # no dataset: name


def test_a_gba_report_embeds_only_result_figures(tmp_path):
    root = tmp_path / "repo"
    (root / "configs").mkdir(parents=True)
    (root / "configs" / "study_area.yaml").write_text("areas: {}\n", encoding="utf-8")
    run = root / "outputs" / "runs" / "development" / "r"
    run.mkdir(parents=True)
    _multi_site(run, variant="osm+extra")
    _quality(root, "a", "osm+extra", {"dataset:GlobalBuildingAtlas GBA.LoD1": 1})
    for name in ("network_sinr_db.png", "near_site_nr_3500.png", "footprint_heights.png"):
        (run / name).write_bytes(b"\x89PNG\r\n")
    page = build_html(run)                                   # the dataset root is found from the run folder
    assert "data-gba='1'" in page and "roof 23.4 m" not in page
    assert "network_sinr_db.png" in page and "near_site_nr_3500.png" not in page and "footprint_heights" not in page
