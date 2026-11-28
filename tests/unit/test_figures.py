"""Publication figures (A14): redrawn from a run's recorded arrays with the project style, as SVG and PNG."""

import io
import json

import numpy as np
import pytest
from PIL import Image

from bns.analysis import classification as cl
from bns.app import results
from bns.reporting import figures


@pytest.fixture
def run(tmp_path):
    c = cl.Classification(cl.CUSTOM, cl.ESTIMATED, cl.PENDING)
    m = {"run_id": "r", "kind": "multi_site", "classification": c.as_dict(), "label": c.label,
         "grid": {"center_xy": [0, 0], "size_xy": [40, 30], "cell_size_m": 10, "height_m": 1.5},
         "sites": [{"candidate_id": "S1", "x": 0.0, "y": 0.0}],
         "scenarios": [{"id": "nr_3500", "label": "5G NR mid-band", "frequency_hz": 3.5e9, "bandwidth_hz": 1e8},
                       {"id": "c6g_8000", "label": "Candidate 6G upper mid-band", "frequency_hz": 8e9,
                        "bandwidth_hz": 4e8}]}
    (tmp_path / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    (tmp_path / "summary.json").write_text(json.dumps({"results": {}}), encoding="utf-8")
    rng = np.random.default_rng(1)
    arrays = {"x": np.array([-15.0, -5.0, 5.0, 15.0]), "y": np.array([-10.0, 0.0, 10.0]),
              "outdoor": np.array([[1, 1, 0, 1], [1, 1, 1, 1], [0, 1, 1, 1]], dtype=bool)}
    for cid in ("nr_3500", "c6g_8000"):
        arrays[f"{cid}_sinr_db"] = rng.normal(10, 5, (3, 4)).astype(np.float32)
        arrays[f"{cid}_rate_bps"] = rng.uniform(1e7, 1e9, (3, 4)).astype(np.float32)
    arrays["nr_3500_sinr_db"][0, 0] = -np.inf
    np.savez(tmp_path / "network.npz", **arrays)
    return results.load_run(tmp_path)


def test_available_figures_follow_the_recorded_layers(run):
    names = [f["id"] for f in figures.available(run)]
    assert names == ["map-sinr_db", "map-rate_bps", "cdf-sinr_db", "cdf-rate_bps"]
    with pytest.raises(KeyError):
        figures.render(run, "map-path_gain_db", "svg")


def test_svg_is_vector_text_with_the_classification_and_reproducible(run):
    a = figures.render(run, "map-sinr_db", "svg")
    assert a.startswith(b"<?xml") and b"<svg" in a
    assert run.classification.label.encode() in a                          # fonts kept as text: label searchable
    assert a == figures.render(run, "map-sinr_db", "svg")                    # same bytes every time


def test_png_is_high_resolution(run):
    png = figures.render(run, "cdf-rate_bps", "png", dpi=300)
    with Image.open(io.BytesIO(png)) as im:
        assert im.format == "PNG" and round(im.info["dpi"][0]) == 300 and im.size[0] > 1500
    with pytest.raises(ValueError):
        figures.render(run, "cdf-rate_bps", "png", dpi=50)
    with pytest.raises(ValueError):
        figures.render(run, "cdf-rate_bps", "pdf")


def test_the_sinr_cdf_keeps_cells_without_a_value_at_the_analysis_floor(run):
    from bns.app.results import SINR_CDF_FLOOR_DB

    series = {s["carrier"]: s for s in figures.cdf_series(run, "sinr_db", figures._arrays(run))}
    nr = series["nr_3500"]
    assert nr["outdoor_cells"] == 10 and nr["floored"] == 1 and len(nr["x"]) == 10      # no cell is dropped
    assert nr["x"][0] == SINR_CDF_FLOOR_DB and nr["f"][-1] == 1.0
    svg = figures.render(run, "cdf-sinr_db", "svg").decode("utf-8")
    assert "1 of 10 outdoor cells without a value at −40 dB" in svg
    assert "cells without a value at -40 dB" in svg                                     # the rule, as recorded


def test_the_rate_cdf_follows_the_analysis_rule_on_a_logarithmic_axis(run):
    series = figures.cdf_series(run, "rate_bps", figures._arrays(run))
    assert all(s["dropped"] == 0 and s["x"].min() > 0 for s in series)                  # every fixture rate > 0
    assert "positive rates only" in figures.render(run, "cdf-rate_bps", "svg").decode("utf-8")


def test_map_cells_out_of_range_without_a_path_and_indoors_have_their_own_colours():
    from matplotlib.colors import to_rgba

    from bns.reporting import plotstyle

    v = np.array([[-50.0, 0.0, 60.0], [-np.inf, 15.0, 5.0]])
    outdoor = np.array([[True, True, True], [True, True, False]])
    rgba = figures.map_rgba(v, outdoor, -10.0, 40.0)
    assert tuple(rgba[0, 0]) == to_rgba(figures.UNDER_COLOUR)          # below the range: visible, not background
    assert tuple(rgba[0, 2]) == to_rgba(figures.OVER_COLOUR)
    assert tuple(rgba[1, 0]) == to_rgba(figures.NO_PATH_COLOUR)        # outdoor, no propagation path
    assert tuple(rgba[1, 2]) == to_rgba(figures.INDOOR_COLOUR)         # inside a building: no receiver
    assert tuple(rgba[0, 1]) == tuple(plotstyle.SEQUENTIAL(0.2))
    colours = {figures.UNDER_COLOUR, figures.OVER_COLOUR, figures.NO_PATH_COLOUR, figures.INDOOR_COLOUR,
               plotstyle.SURFACE}
    assert len({to_rgba(c) for c in colours}) == 5


def test_map_figures_name_the_special_cells_and_extend_the_colour_bar(run):
    svg = figures.render(run, "map-sinr_db", "svg").decode("utf-8")
    assert "no propagation path" in svg and "inside a building" in svg and "below −10 dB" in svg
