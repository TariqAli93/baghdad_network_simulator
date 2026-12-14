"""Radio-system results from cached path gain: received power, SNR/SINR, coverage, rate.

Inputs are path-gain maps (propagation only, from the ray tracer) and explicit
radio-system inputs. The outputs are radio-system results and carry the label
of the configuration that produced them; a path-gain map alone is never
reported as coverage.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from bns.analysis import link_budget as lb
from bns.analysis import metrics
from bns.core.units import dbm_to_watt, linear_to_db, noise_power_dbm

# The coverage criteria (docs/assumptions.md section 16). "snr_db": SINR of the best server at or above
# coverage_threshold (dB); "rx_power_dbm": received power of the best server at or above coverage_threshold
# (dBm); "combined": both, SINR >= coverage_threshold (dB) and received power >= rx_power_threshold_dbm.
COVERAGE_DEFINITIONS = ("snr_db", "rx_power_dbm", "combined")


@dataclass(frozen=True)
class RadioInputs:
    tx_power_dbm: float                 # power to add to the traced path gain (see RadioSystem)
    rx_gain_dbi: float
    noise_figure_db: float
    noise_temperature_k: float
    bandwidth_hz: float
    coverage_definition: str            # the criterion that decides `covered` (COVERAGE_DEFINITIONS)
    coverage_threshold: float           # dB for snr_db and combined, dBm for rx_power_dbm
    interference_activity: float
    rx_power_threshold_dbm: float | None = None   # received-power threshold beside an SINR criterion

    def __init__(self, *, eirp_dbm=None, tx_power_dbm=None, rx_power_threshold_dbm=None, **rest):
        # eirp_dbm is accepted as a synonym for an isotropic radiator
        object.__setattr__(self, "tx_power_dbm", tx_power_dbm if tx_power_dbm is not None else eirp_dbm)
        object.__setattr__(self, "rx_power_threshold_dbm",
                           None if rx_power_threshold_dbm is None else float(rx_power_threshold_dbm))
        for name, value in rest.items():
            object.__setattr__(self, name, value)
        if self.coverage_definition not in COVERAGE_DEFINITIONS:
            raise ValueError(f"coverage_definition must be one of {COVERAGE_DEFINITIONS}.")
        if self.coverage_definition == "combined" and self.rx_power_threshold_dbm is None:
            raise ValueError("Combined coverage needs a received-power threshold (rx_power_threshold_dbm).")
        if self.coverage_definition == "rx_power_dbm" and self.rx_power_threshold_dbm is not None:
            raise ValueError("With coverage_definition 'rx_power_dbm' the received-power threshold is "
                             "coverage_threshold; do not give rx_power_threshold_dbm as well.")

    @property
    def sinr_threshold_db(self) -> float | None:
        """The SINR threshold, or None when coverage is defined by received power alone."""
        return None if self.coverage_definition == "rx_power_dbm" else float(self.coverage_threshold)

    @property
    def rx_threshold_dbm(self) -> float | None:
        """The received-power threshold, or None when none was given."""
        return (float(self.coverage_threshold) if self.coverage_definition == "rx_power_dbm"
                else self.rx_power_threshold_dbm)


def interference_floor_db(transmitters: int, interference_activity: float) -> float | None:
    """Lowest possible best-server SINR when noise is negligible: -10 log10(activity * (K - 1)).

    With K co-channel transmitters and the strongest one serving, every interferer is at most as
    strong as the server, so SINR >= 1 / (activity * (K - 1)) whenever noise and other carriers are
    negligible. An SINR threshold below this floor can only be missed where noise matters, so SINR
    coverage then measures range (noise), not interference. None when there is no interference."""
    if transmitters < 2 or interference_activity <= 0:
        return None
    return float(-10 * np.log10(interference_activity * (transmitters - 1)))


@dataclass
class RadioResult:
    rx_power_dbm: np.ndarray        # best transmitter
    sinr_db: np.ndarray             # SNR for one transmitter
    serving: np.ndarray             # index of the serving transmitter, -1 if none
    rate_bps: np.ndarray            # Shannon upper bound
    covered: np.ndarray             # outdoor cells meeting the criterion
    noise_dbm: float
    summary: dict


def _check(path_gain: np.ndarray) -> np.ndarray:
    gain = np.asarray(path_gain, dtype=float)
    if not np.all(np.isfinite(gain)):
        raise ValueError("Path gain contains NaN or infinite values.")
    if np.any(gain < 0) or np.any(gain > 1):
        raise ValueError("Path gain must lie between 0 (no path) and 1.")
    return gain


def multi_site(path_gain_stack, outdoor, inputs: RadioInputs, extra_loss_db,
               external_interference_w=None) -> RadioResult:
    """Strongest transmitter serves, all others interfere (same carrier), shape [tx, y, x].
    external_interference_w: power [y, x] in watts from other carriers inside this band (never serving)."""
    gain = _check(path_gain_stack)
    outdoor = np.asarray(outdoor, dtype=bool)
    rx_dbm = lb.received_power_dbm(inputs.tx_power_dbm, gain, rx_gain_dbi=inputs.rx_gain_dbi,
                                   extra_loss_db=extra_loss_db)
    received_w = np.where(np.isfinite(rx_dbm), dbm_to_watt(np.where(np.isfinite(rx_dbm), rx_dbm, 0.0)), 0.0)
    noise_dbm = float(noise_power_dbm(inputs.bandwidth_hz, inputs.noise_figure_db, inputs.noise_temperature_k))
    sinr = lb.sinr(received_w, dbm_to_watt(noise_dbm), interference_activity=inputs.interference_activity,
                   external_interference_w=external_interference_w)
    sinr_db = linear_to_db(sinr.sinr)
    best_dbm = rx_dbm.max(axis=0)
    rate = lb.shannon_capacity_bps(inputs.bandwidth_hz, sinr.sinr)
    sinr_thr, rx_thr = inputs.sinr_threshold_db, inputs.rx_threshold_dbm
    with np.errstate(invalid="ignore"):
        sinr_ok = None if sinr_thr is None else sinr_db >= sinr_thr
        power_ok = None if rx_thr is None else best_dbm >= rx_thr
    criterion = {"snr_db": sinr_ok, "rx_power_dbm": power_ok,
                 "combined": None if sinr_ok is None or power_ok is None else sinr_ok & power_ok}
    covered = outdoor & criterion[inputs.coverage_definition]
    reached = outdoor & np.isfinite(best_dbm)
    n_out = int(outdoor.sum())
    if n_out == 0:
        raise ValueError("No outdoor cells: coverage is undefined.")

    def share(ok):
        return None if ok is None else float(np.count_nonzero(outdoor & ok) / n_out)

    floor_db = interference_floor_db(int(gain.shape[0]), float(inputs.interference_activity))
    summary = {
        "transmitters": int(gain.shape[0]),
        "outdoor_cells": n_out,
        "unreached_fraction": float(1 - reached.sum() / n_out),
        "coverage_definition": inputs.coverage_definition,
        "coverage_threshold": inputs.coverage_threshold,
        "coverage_fraction": float(np.count_nonzero(covered) / n_out),
        # the three criteria side by side (None where its threshold is not given)
        "sinr_threshold_db": sinr_thr,
        "rx_power_threshold_dbm": rx_thr,
        "coverage_sinr_fraction": share(sinr_ok),
        "coverage_rx_power_fraction": share(power_ok),
        "coverage_combined_fraction": share(None if sinr_ok is None or power_ok is None else sinr_ok & power_ok),
        # diagnostic: below this SINR floor only noise (range) can make a cell uncovered
        "sinr_interference_floor_db": floor_db,
        "sinr_threshold_below_interference_floor": (None if floor_db is None or sinr_thr is None
                                                    else bool(sinr_thr < floor_db)),
        "rx_power_dbm_max": float(best_dbm[reached].max()) if reached.any() else None,
        "noise_dbm": noise_dbm,
        "rx_power_dbm_median": float(np.median(best_dbm[reached])) if reached.any() else None,
        "rx_power_dbm_p5": float(np.percentile(best_dbm[reached], 5)) if reached.any() else None,
        "sinr_db_median": float(np.median(sinr_db[reached])) if reached.any() else None,
        "sinr_db_p5": metrics.percentile(np.where(np.isfinite(sinr_db), sinr_db, -1e9), 5, outdoor),
        "rate_median_bps": metrics.percentile(rate, 50, outdoor),
        "rate_p5_bps": metrics.percentile(rate, 5, outdoor),
        "rate_note": "Shannon capacity B*log2(1+SINR): a theoretical upper bound, not user throughput",
    }
    return RadioResult(best_dbm, sinr_db, sinr.serving, rate, covered, noise_dbm, summary)


def single_site(path_gain, outdoor, inputs: RadioInputs, extra_loss_db) -> RadioResult:
    """One transmitter: SINR is the SNR."""
    gain = np.asarray(path_gain, dtype=float)
    return multi_site(gain[None, ...], outdoor, inputs, np.asarray(extra_loss_db)[None, ...])
