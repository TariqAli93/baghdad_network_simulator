from __future__ import annotations

import re

import yaml
from matplotlib.colors import to_hex

from bns.app import carriers as ca
from bns.reporting import plotstyle
from bns.runtime import PROJECT_ROOT


def test_presentation_uses_the_project_colours(client):
    body = client.get("/api/v1/presentation").json()
    assert body["scenario_colors"] == plotstyle.SCENARIO_COLORS
    assert set(body["height_category_colors"]) == {"observed", "estimated", "synthetic", "placeholder"}
    maps = body["colormaps"]
    assert len(maps["sequential"]) == len(maps["diverging"]) == 256
    assert maps["sequential"][0] == to_hex(plotstyle.SEQUENTIAL(0.0)) and maps["sequential"][-1] == to_hex(
        plotstyle.SEQUENTIAL(1.0))
    assert maps["diverging"][128] == to_hex(plotstyle.DIVERGING(128 / 255))
    assert maps["sequential_bad"] == to_hex(plotstyle.SEQUENTIAL.get_bad())
    layers = {x["name"]: x for x in body["layers"]}
    assert {"sinr_db", "rate_bps", "covered", "serving_site", "serving_station"} <= set(layers)
    assert layers["rate_bps"]["raw_unit"] == "bit/s" and layers["rate_bps"]["display_scale"] == 1e-6


def test_beamwidth_is_read_from_the_radio_configuration(client):
    antenna = client.get("/api/v1/presentation").json()["antenna"]
    entry = yaml.safe_load((PROJECT_ROOT / "configs" / "radio_system.yaml").read_text(encoding="utf-8"))[
        "parameters"]["tx_antenna_pattern"]
    assert antenna["pattern"] == entry["value"]
    stated = re.search(r"(\d+(?:\.\d+)?)\s*degree beamwidth", " ".join(entry["justification"].split()))
    assert antenna["half_power_beamwidth_deg"] == (float(stated.group(1)) if stated else None)


def test_technologies_are_the_carrier_presets(client):
    body = client.get("/api/v1/technologies").json()
    presets = ca.presets(PROJECT_ROOT)
    assert [t["id"] for t in body] == [p["id"] for p in presets]
    gens = {t["id"]: t["generation"] for t in body}
    assert gens["lte_1800"] == "4g" and gens["nr_3500"] == "5g" and gens["c6g_8000"] == "6g"
    assert all(t["colour"] == plotstyle.SCENARIO_COLORS.get(t["id"]) for t in body)


def test_roadmap_is_the_configured_structure(client):
    body = client.get("/api/v1/roadmap").json()
    data = yaml.safe_load((PROJECT_ROOT / "configs" / "roadmap.yaml").read_text(encoding="utf-8"))
    assert [s["id"] for s in body["stages"]] == [s["id"] for s in data["stages"]]
    for got, stage in zip(body["stages"], data["stages"], strict=True):
        assert len(got["items"]) == len(stage["items"])
        for g, item in zip(got["items"], stage["items"], strict=True):
            assert g["kind"] == item["kind"] and g["sources"] == list(item.get("sources") or [])
            assert g["metric"] == item.get("metric")
