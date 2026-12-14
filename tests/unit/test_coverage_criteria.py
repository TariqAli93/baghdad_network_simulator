"""Three coverage criteria side by side: SINR, received power and both (hand-checked numbers)."""

import numpy as np
import pytest

from bns.analysis.radio_system import RadioSystem
from bns.simulation.radio import RadioInputs, interference_floor_db, multi_site, single_site

OUTDOOR = np.array([[True, True, True, False]])


def inputs(**changes):
    base = dict(tx_power_dbm=46.0, rx_gain_dbi=0.0, noise_figure_db=7.0, noise_temperature_k=290.0,
                bandwidth_hz=20e6, coverage_definition="snr_db", coverage_threshold=0.0,
                interference_activity=1.0)
    base.update(changes)
    return RadioInputs(**base)


# received -54, -84 and -94 dBm; noise -93.97 dBm -> SNR about +40, +10, -0.03 dB
GAIN = np.array([[1e-10, 1e-13, 1e-14, 1e-10]])


def test_each_criterion_is_reported_with_its_own_threshold():
    r = single_site(GAIN, OUTDOOR, inputs(rx_power_threshold_dbm=-60.0), np.zeros((1, 4)))
    s = r.summary
    assert s["sinr_threshold_db"] == 0.0 and s["rx_power_threshold_dbm"] == -60.0
    assert s["coverage_sinr_fraction"] == pytest.approx(2 / 3)       # +40 and +10 dB pass, -0.03 dB fails
    assert s["coverage_rx_power_fraction"] == pytest.approx(1 / 3)   # only -54 dBm reaches -60 dBm
    assert s["coverage_combined_fraction"] == pytest.approx(1 / 3)
    assert s["coverage_fraction"] == s["coverage_sinr_fraction"]      # the run's criterion is SINR
    assert s["rx_power_dbm_max"] == pytest.approx(-54.0)


def test_combined_criterion_decides_covered_cells_and_the_coverage_fraction():
    r = single_site(GAIN, OUTDOOR, inputs(coverage_definition="combined", rx_power_threshold_dbm=-90.0),
                    np.zeros((1, 4)))
    assert r.covered.tolist() == [[True, True, False, False]]
    assert r.summary["coverage_fraction"] == pytest.approx(2 / 3)


def test_received_power_criterion_alone_leaves_sinr_coverage_unset():
    r = single_site(GAIN, OUTDOOR, inputs(coverage_definition="rx_power_dbm", coverage_threshold=-90.0),
                    np.zeros((1, 4)))
    s = r.summary
    assert s["sinr_threshold_db"] is None and s["coverage_sinr_fraction"] is None
    assert s["coverage_combined_fraction"] is None
    assert s["coverage_rx_power_fraction"] == pytest.approx(2 / 3) == s["coverage_fraction"]


def test_without_a_received_power_threshold_nothing_is_invented():
    s = single_site(GAIN, OUTDOOR, inputs(), np.zeros((1, 4))).summary
    assert s["rx_power_threshold_dbm"] is None
    assert s["coverage_rx_power_fraction"] is None and s["coverage_combined_fraction"] is None


def test_inconsistent_criteria_are_refused():
    with pytest.raises(ValueError):
        inputs(coverage_definition="combined")                      # no received-power threshold
    with pytest.raises(ValueError):
        inputs(coverage_definition="rx_power_dbm", coverage_threshold=-90.0, rx_power_threshold_dbm=-80.0)
    with pytest.raises(ValueError):
        inputs(coverage_definition="rsrp")


def test_interference_floor_is_the_analytical_lower_bound_of_best_server_sinr():
    assert interference_floor_db(1, 1.0) is None
    assert interference_floor_db(3, 1.0) == pytest.approx(-10 * np.log10(2))      # one 3-sector site: -3 dB
    assert interference_floor_db(12, 0.5) == pytest.approx(-10 * np.log10(5.5))
    # equal-strength sectors without noise reach the floor exactly; no cell can fall below it
    rng = np.random.default_rng(1)
    stack = 10 ** rng.uniform(-9, -6, size=(5, 1, 200))
    r = multi_site(stack, np.ones((1, 200), bool), inputs(noise_figure_db=-100.0), np.zeros_like(stack))
    assert r.sinr_db.min() >= interference_floor_db(5, 1.0) - 1e-9
    assert r.summary["sinr_threshold_below_interference_floor"] is False      # 0 dB is above -6 dB
    low = multi_site(stack, np.ones((1, 200), bool), inputs(coverage_threshold=-10.0), np.zeros_like(stack))
    assert low.summary["sinr_threshold_below_interference_floor"] is True


def _system(criterion, rx_entry):
    entries = {"coverage_threshold": {"value": -10.0, "definition": criterion, "status": "development",
                                      "justification": "test"}}
    if rx_entry is not None:
        entries["rx_power_threshold_dbm"] = rx_entry
    return RadioSystem.from_entries(entries)


def test_radio_system_accepts_an_optional_received_power_threshold():
    undecided = _system("snr_db", {"status": "undecided"})
    assert undecided.optional("rx_power_threshold_dbm", mode="development") is None
    per_band = _system("combined", {"status": "development", "justification": "test",
                                    "value": {"lte_1800": -95.0, "nr_3500": -90.0}})
    assert per_band.optional("rx_power_threshold_dbm", "nr_3500", mode="development") == -90.0
    with pytest.raises(ValueError):
        _system("combined", None)                       # combined needs the received-power threshold
    with pytest.raises(ValueError):
        _system("rx_power_dbm", {"status": "development", "justification": "t", "value": -90.0})
