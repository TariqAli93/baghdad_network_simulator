"""Parameter sources (P17): every radio parameter, rate mapping and scenario with its registry entries."""

from pathlib import Path

import pytest
import yaml

from bns.app import sources
from bns.core.units import noise_power_dbm

ROOT = Path(__file__).resolve().parents[2]

REGISTRY = """# Registry

| ID | Document | Used for | Check |
|---|---|---|---|
| `A-1` | Doc one. https://example.org/a1. | power | Read |
| `B-2` | Doc two, no link | noise | Open |

| ID | Dataset | Licence | Used for | Check |
|---|---|---|---|---|
| `D-3` | A dataset https://example.org/d3 | CC BY 4.0 | footprints | Page |
"""


def test_registry_rows_are_read_by_their_table_header(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "references.md").write_text(REGISTRY, encoding="utf-8")
    reg = sources.registry(tmp_path)
    assert list(reg) == ["A-1", "B-2", "D-3"]
    assert reg["A-1"] == {"id": "A-1", "title": "Doc one. https://example.org/a1.", "url": "https://example.org/a1",
                          "used_for": "power", "check": "Read", "licence": None}
    assert reg["B-2"]["url"] is None and reg["D-3"]["licence"] == "CC BY 4.0"
    assert reg["D-3"]["title"] == "A dataset https://example.org/d3"


def test_every_cited_source_of_the_real_configuration_is_registered():
    reg = sources.registry(ROOT)
    rows = sources.parameter_rows(ROOT)
    assert {r["entity"] for r in rows} == {"radio_system", "rate_mapping", "scenario"}
    for r in rows:
        assert r["sources"], (r["entity"], r["field"])
        for s in r["sources"]:
            assert s["id"] in reg and s["known"], (r["field"], s["id"])


def test_parameter_rows_keep_the_configured_values_and_states():
    radio = yaml.safe_load((ROOT / "configs" / "radio_system.yaml").read_text(encoding="utf-8"))["parameters"]
    rows = {(r["entity"], r["field"]): r for r in sources.parameter_rows(ROOT)}
    for name, e in radio.items():
        r = rows[("radio_system", name)]
        assert (r["value"], r["unit"], r["status"]) == (e.get("value"), e.get("unit", ""), e["status"])
        assert [s["id"] for s in r["sources"]] == e["sources"]
        assert r["configuration"] in ("research baseline", "modified (custom)")
    nr = rows[("scenario", "nr_3500")]
    assert nr["status"] == "assumed" and nr["value"] == 3.5e9 and nr["unit"] == "Hz"
    assert rows[("scenario", "c6g_8000")]["status"] == "candidate"
    assert rows[("rate_mapping", "nr_based_candidate_6g")]["caveat"]


def test_one_parameter_is_found_by_entity_and_field():
    row = sources.parameter(ROOT, "radio_system", "tx_power_dbm")
    assert row["value"] == 46.0 and row["sources"][0]["id"] == "3GPP-TR38914"
    with pytest.raises(KeyError):
        sources.parameter(ROOT, "radio_system", "no_such_parameter")


def test_scenario_rows_compute_noise_power_and_peak_eirp_through_the_core():
    radio = yaml.safe_load((ROOT / "configs" / "radio_system.yaml").read_text(encoding="utf-8"))["parameters"]
    scen = yaml.safe_load((ROOT / "configs" / "scenarios.yaml").read_text(encoding="utf-8"))["scenarios"]
    rows = sources.scenario_rows(ROOT)
    assert [r["id"] for r in rows] == [s["id"] for s in scen]
    for r, s in zip(rows, scen, strict=True):
        expected = float(noise_power_dbm(s["bandwidth_hz"], radio["noise_figure_db"]["value"],
                                         radio["noise_temperature_k"]["value"]))
        assert r["noise_power_dbm"] == pytest.approx(expected, abs=1e-12)
        assert r["peak_eirp_dbm"] == pytest.approx(54.0)       # 46 dBm conducted + 8 dBi traced pattern peak
        assert r["sources"] and r["status"] == s["status"]
