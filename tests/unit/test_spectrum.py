"""WRC-27 agenda item 1.7 bands (configs/spectrum.yaml, ITU-RES256) and the check of a candidate 6G carrier against
them (requirement A6: a technology outside the WRC-27 range is a warning, never a refusal)."""

from __future__ import annotations

import pytest

from bns.app import spectrum
from bns.runtime import PROJECT_ROOT


def test_the_region_1_bands_are_the_registry_values():
    bands = spectrum.wrc27_bands(PROJECT_ROOT)
    assert [(b["low_hz"], b["high_hz"]) for b in bands] == [(4.4e9, 4.8e9), (7.125e9, 7.25e9), (7.75e9, 8.4e9),
                                                           (14.8e9, 15.35e9)]
    assert {b["source"] for b in bands} == {"ITU-RES256"}


@pytest.mark.parametrize("f, bw, inside", [
    (8.0e9, 400e6, True),          # c6g_8000: 7.8-8.2 GHz in 7.75-8.4
    (15.0e9, 400e6, True),         # c6g_15000: 14.8-15.2 GHz in 14.8-15.35
    (7.2e9, 100e6, True),          # 7.15-7.25 GHz in 7.125-7.25
    (7.5e9, 100e6, False),         # in the 7.25-7.75 GHz gap (not studied in Region 1)
    (15.3e9, 200e6, False),        # 15.2-15.4 GHz: the upper edge leaves 14.8-15.35
    (10.0e9, 400e6, False),
])
def test_a_carrier_is_inside_only_when_its_whole_channel_is_in_one_band(f, bw, inside):
    result = spectrum.wrc27_check(PROJECT_ROOT, f, bw)
    assert result["inside"] is inside
    assert result["source"] == "ITU-RES256" and result["region"] == 1
    if not inside:
        assert result["nearest"] is not None


def test_the_presets_of_the_project_are_inside():
    """The project's candidate 6G presets lie in the studied bands (configs/scenarios.yaml)."""
    import yaml
    scen = yaml.safe_load((PROJECT_ROOT / "configs" / "scenarios.yaml").read_text(encoding="utf-8"))
    rows = scen["scenarios"] if isinstance(scen, dict) and "scenarios" in scen else scen
    c6g = [s for s in rows if str(s.get("id", "")).startswith("c6g")]
    assert c6g and all(spectrum.wrc27_check(PROJECT_ROOT, float(s["frequency_hz"]), float(s["bandwidth_hz"]))["inside"]
                       for s in c6g)
