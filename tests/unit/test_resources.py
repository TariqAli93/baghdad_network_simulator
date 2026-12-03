"""Pre-execution resource check of a simulation run (bns.app.resources): array arithmetic, measured against the
radio evaluation itself, and the refusal rules (only what this computer cannot hold is refused)."""

import tracemalloc

import numpy as np
import pytest

from bns.app import resources as rs
from bns.simulation.network import network
from bns.simulation.radio import RadioInputs

GB = 1024**3


def _inputs(sectors: int) -> RadioInputs:
    return RadioInputs(tx_power_dbm=np.full((sectors, 1, 1), 40.0), rx_gain_dbi=0.0, noise_figure_db=7.0,
                       noise_temperature_k=290.0, bandwidth_hz=20e6, coverage_definition="rx_power_dbm",
                       coverage_threshold=-100.0, interference_activity=1.0)


@pytest.mark.parametrize(("sectors", "side"), [(3, 80), (6, 100), (24, 120)])
def test_the_memory_estimate_covers_the_measured_peak_of_one_carriers_evaluation(sectors, side):
    """What ws.evaluate holds for one carrier: the loaded maps, their stack, the loss stack and network()."""
    rng = np.random.default_rng(1)
    outdoor = rng.random((side, side)) > 0.3
    tracemalloc.start()
    try:
        entries = [rng.random((side, side)) * 1e-9 for _ in range(sectors)]
        stack = np.stack(entries)
        loss = np.stack([np.ones((side, side)) for _ in range(sectors)])
        network(stack, np.arange(sectors) // 3, outdoor, _inputs(sectors), loss)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    estimate = rs.estimate(cells=side * side, evaluation_sectors={"c": sectors}, to_trace=0)
    assert estimate.memory_bytes >= peak


def test_the_estimate_is_array_arithmetic():
    e = rs.estimate(cells=1000, evaluation_sectors={"a": 6, "b": 3}, to_trace=4, loaded_maps=9, station_layers=5)
    per_cell = rs.BYTES_PER_VALUE * 1000
    # the largest carrier's evaluation, the layers every evaluated carrier keeps, the maps kept loaded for the
    # whole run and every station's own layer
    assert e.memory_bytes == (rs.STACK_COPIES * 6 + 2 * rs.CELL_ARRAYS + 9 + 5) * per_cell
    # new cache entries (one map each) and the run's recorded layers per carrier
    assert e.disk_bytes == 4 * (per_cell + rs.ENTRY_OVERHEAD_BYTES) + 2 * rs.RUN_LAYERS * per_cell
    assert (e.cells, e.to_trace, e.carriers) == (1000, 4, 2)


def test_nothing_to_evaluate_needs_nothing():
    e = rs.estimate(cells=500, evaluation_sectors={}, to_trace=0)
    assert e.memory_bytes == 0 and e.disk_bytes == 0


@pytest.mark.parametrize("bad", [{"cells": -1}, {"to_trace": -1}, {"evaluation_sectors": {"a": -2}},
                                 {"loaded_maps": -1}, {"station_layers": -1}])
def test_negative_counts_are_refused(bad):
    args = {"cells": 10, "evaluation_sectors": {"a": 1}, "to_trace": 0, **bad}
    with pytest.raises(ValueError):
        rs.estimate(**args)


def _machine(total=16 * GB, available=8 * GB, disk_free=100 * GB):
    return rs.Machine(memory_total_bytes=total, memory_available_bytes=available, disk_free_bytes=disk_free)


def _need(memory=0, disk=0):
    return rs.Estimate(cells=1, carriers=1, to_trace=0, memory_bytes=memory, disk_bytes=disk)


def test_a_run_that_fits_has_no_issue():
    assert rs.check(_need(memory=1 * GB, disk=1 * GB), _machine()) == []


def test_more_memory_than_the_computer_has_is_refused():
    issues = rs.check(_need(memory=20 * GB), _machine(total=16 * GB))
    assert [(i.code, i.severity) for i in issues] == [("insufficient_memory", "error")]
    assert issues[0].details["needed_bytes"] == 20 * GB and issues[0].details["total_bytes"] == 16 * GB


def test_more_memory_than_is_free_now_is_a_warning_only():
    """Other programs may close before a queued run starts: free memory is never a refusal."""
    issues = rs.check(_need(memory=10 * GB), _machine(total=16 * GB, available=6 * GB))
    assert [(i.code, i.severity) for i in issues] == [("memory_low", "warning")]


def test_more_disk_than_is_free_is_refused_and_a_large_share_is_a_warning():
    assert [i.code for i in rs.check(_need(disk=200 * GB), _machine(disk_free=100 * GB))] == ["insufficient_disk"]
    issues = rs.check(_need(disk=60 * GB), _machine(disk_free=100 * GB))
    assert [(i.code, i.severity) for i in issues] == [("disk_low", "warning")]


def test_an_unknown_machine_value_is_not_checked():
    machine = rs.Machine(memory_total_bytes=None, memory_available_bytes=None, disk_free_bytes=None)
    assert rs.check(_need(memory=10**15, disk=10**15), machine) == []


def test_errors_only_and_a_summary_for_the_api():
    issues = rs.check(_need(memory=20 * GB, disk=60 * GB), _machine(total=16 * GB, available=4 * GB))
    assert [i.code for i in rs.errors(issues)] == ["insufficient_memory"]
    out = rs.summary(_need(memory=20 * GB, disk=60 * GB), _machine(), issues)
    assert out["memory_bytes"] == 20 * GB and out["disk_bytes"] == 60 * GB
    assert out["machine"]["memory_total_bytes"] == 16 * GB
    # a refusal is not repeated as a warning about free memory
    assert {i["code"] for i in out["issues"]} == {"insufficient_memory", "disk_low"}
    assert out["basis"]


class _Job:
    def __init__(self, key):
        self._key = key

    def key(self):
        return self._key


def test_the_scripts_estimate_counts_their_own_jobs():
    """run_multi_site, plan_sites and run_single_site keep every traced map of the run (prop.compute returns them
    all) and stack one carrier's sectors at a time; a job shared by two carriers is one map and one trace."""
    jobs = {"a": [_Job("k1"), _Job("k2"), _Job("k3")], "b": [_Job("k3"), _Job("k4")]}
    e = rs.for_jobs(cells=100, jobs_by_carrier=jobs, has=lambda k: k in {"k1"}, kept_maps=7)
    assert e == rs.estimate(cells=100, evaluation_sectors={"a": 3, "b": 2}, to_trace=3, loaded_maps=4,
                            station_layers=7)


def test_a_script_gate_reports_and_refuses_only_errors(tmp_path, monkeypatch):
    """Command-line runs (run_workspace, run_multi_site, run_single_site, plan_sites) print the estimate as one
    RESOURCES line, warnings as WARNING lines and a refusal as an ERROR line (the run log's error), then stop."""
    lines: list[str] = []
    monkeypatch.setattr(rs, "machine", lambda folder: _machine(total=16 * GB, available=2 * GB))
    assert rs.gate(_need(memory=4 * GB), tmp_path, lines.append) is True
    assert lines[0].startswith("RESOURCES {") and lines[1].startswith("WARNING ")
    lines.clear()
    assert rs.gate(_need(memory=20 * GB), tmp_path, lines.append) is False
    assert lines[0].startswith("RESOURCES ") and lines[-1].startswith("ERROR ") and "20.0 GB" in lines[-1]


def test_the_machine_is_read_from_the_operating_system(tmp_path):
    m = rs.machine(tmp_path)
    assert m.memory_total_bytes and m.memory_total_bytes > 0
    assert m.memory_available_bytes is not None and m.disk_free_bytes and m.disk_free_bytes > 0


def test_the_disk_of_a_missing_folder_is_read_from_its_nearest_existing_parent(tmp_path):
    assert rs.machine(tmp_path / "not" / "yet").disk_free_bytes == rs.machine(tmp_path).disk_free_bytes
