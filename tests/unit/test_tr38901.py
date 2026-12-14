"""TR 38.901 UMa/UMi path loss and LOS probability against hand calculations and identities."""

import numpy as np
import pytest

from bns.validation import tr38901 as m


def test_breakpoints_match_the_table_in_the_reference_notes():
    # docs/references.md §5.1, user at 1.5 m
    assert m.breakpoint_m(25.0, 1.5, 3.5e9) == pytest.approx(560.0)
    assert m.breakpoint_m(10.0, 1.5, 1.8e9) == pytest.approx(108.0)
    assert m.breakpoint_m(10.0, 1.5, 28e9) == pytest.approx(1680.0)


def test_uma_los_hand_value_and_continuity_at_the_breakpoint():
    d3 = np.sqrt(100.0**2 + 23.5**2)
    assert m.pathloss_los("UMa", 100.0, 3.5e9, 25.0, 1.5) == pytest.approx(28 + 22 * np.log10(d3) + 20 * np.log10(3.5))
    for scenario, h in (("UMa", 25.0), ("UMi", 10.0)):
        bp = m.breakpoint_m(h, 1.5, 1.8e9)
        below, above = m.pathloss_los(scenario, [bp * (1 - 1e-9), bp * (1 + 1e-9)], 1.8e9, h, 1.5)
        assert below == pytest.approx(above, abs=1e-3)


def test_nlos_is_never_below_los_and_frequency_enters_as_20_log_f_for_uma():
    d = np.linspace(10, 1000, 50)
    for scenario, h in (("UMa", 25.0), ("UMi", 10.0)):
        assert np.all(m.pathloss_nlos(scenario, d, 8e9, h, 1.5) >= m.pathloss_los(scenario, d, 8e9, h, 1.5))
    d = np.array([50.0, 200.0])                      # below the UMa breakpoint at both frequencies
    diff = m.pathloss_los("UMa", d, 28e9, 25.0, 1.5) - m.pathloss_los("UMa", d, 3.5e9, 25.0, 1.5)
    assert diff == pytest.approx(20 * np.log10(8.0))


def test_umi_nlos_hand_value():
    d3 = np.sqrt(300.0**2 + 8.5**2)
    expected = max(32.4 + 21 * np.log10(d3) + 20 * np.log10(3.5), 35.3 * np.log10(d3) + 22.4 + 21.3 * np.log10(3.5))
    assert m.pathloss_nlos("UMi", 300.0, 3.5e9, 10.0, 1.5) == pytest.approx(expected)


def test_los_probability_is_one_near_the_site_and_decreases():
    p = m.los_probability("UMi", [5.0, 18.0, 50.0, 200.0])
    assert p[0] == 1.0 and p[1] == 1.0 and p[1] > p[2] > p[3]
    assert m.los_probability("UMa", 100.0) == pytest.approx(0.18 + np.exp(-100 / 63) * 0.82)


def test_applicability_refuses_heights_and_distances_outside_the_model():
    mask, reasons = m.applicable("UMa", [5.0, 50.0, 6000.0], 3.5e9, 25.0, 1.5)
    assert mask.tolist() == [False, True, False] and reasons == []
    mask, reasons = m.applicable("UMa", [50.0], 3.5e9, 58.0, 1.5)
    assert not mask.any() and "assumes 25 m" in reasons[0]


# --- user height above 13 m (UMa) -------------------------------------------------


def test_uma_los_probability_includes_the_user_height_term_above_13_m():
    # TR 38.901 Table 7.4.2-1: C'(hUT) = ((hUT - 13) / 10)^1.5 for 13 m < hUT <= 23 m
    base = 0.18 + np.exp(-100 / 63) * 0.82
    c = (0.7) ** 1.5
    expected = base * (1 + c * 5 / 4 * 1.0 * np.exp(-100 / 150))
    assert m.los_probability("UMa", 100.0, h_ut=20.0) == pytest.approx(expected)
    assert m.los_probability("UMa", 100.0, h_ut=20.0) == pytest.approx(0.478, abs=1e-3)
    # C' = 0 up to 13 m, and the probability stays 1 within 18 m at any height
    assert m.los_probability("UMa", 100.0, h_ut=13.0) == pytest.approx(base)
    assert m.los_probability("UMa", 100.0, h_ut=1.5) == pytest.approx(base)
    assert m.los_probability("UMa", 15.0, h_ut=20.0) == 1.0


def test_umi_los_probability_does_not_depend_on_the_user_height():
    assert m.los_probability("UMi", 100.0, h_ut=20.0) == pytest.approx(m.los_probability("UMi", 100.0))


def test_uma_los_probability_refuses_a_user_above_23_m():
    with pytest.raises(ValueError, match="23"):
        m.los_probability("UMa", 100.0, h_ut=24.0)


def test_applicability_refuses_uma_users_above_13_m_and_keeps_umi():
    # above 13 m UMa needs the random environment height hE (Note 1 of Table 7.4.1-1)
    mask, reasons = m.applicable("UMa", [50.0], 3.5e9, 25.0, 20.0)
    assert not mask.any() and any("13 m" in r for r in reasons)
    mask, reasons = m.applicable("UMa", [50.0], 3.5e9, 25.0, 13.0)    # C(d2D, hUT) = 0 at exactly 13 m
    assert mask.all() and reasons == []
    mask, reasons = m.applicable("UMi", [50.0], 3.5e9, 10.0, 20.0)
    assert mask.all() and reasons == []


# --- LOS classification of traced cells ---------------------------------------------


def test_los_classification_uses_the_share_of_free_space_power():
    free = np.array([1e-8, 1e-8, 1e-8, 1e-8, 1e-8, 2e-9])
    los_only = np.array([1e-8, 1.02e-8, 0.95e-8, 0.5e-8, 0.0, 2e-9 * 0.89])
    fraction, cls = m.classify_los(los_only, free, threshold=0.9)
    assert fraction == pytest.approx([1.0, 1.02, 0.95, 0.5, 0.0, 0.89])
    assert cls.tolist() == ["LOS", "LOS", "LOS", "mixed", "NLOS", "mixed"]


def test_los_classification_threshold_of_one_and_invalid_inputs():
    fraction, cls = m.classify_los([1e-8, 0.999e-8], [1e-8, 1e-8], threshold=1.0)
    assert cls.tolist() == ["LOS", "mixed"]
    for bad in (0.0, -0.1, 1.5):
        with pytest.raises(ValueError):
            m.classify_los([1.0], [1.0], threshold=bad)
    with pytest.raises(ValueError):
        m.classify_los([1.0], [0.0], threshold=0.9)


# --- path-loss exponent fit ---------------------------------------------------------


def test_exponent_fit_recovers_an_exact_power_law():
    d3 = np.linspace(20.0, 500.0, 40)
    pl = 40.0 + 10 * 2.2 * np.log10(d3)
    assert m.fit_pathloss_exponent(pl, d3) == pytest.approx(2.2)
    assert m.fit_pathloss_exponent(pl[:2], d3[:2], min_points=3) is None
