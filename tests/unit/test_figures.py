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
