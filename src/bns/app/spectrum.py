"""Spectrum references for checks (configs/spectrum.yaml): the WRC-27 agenda item 1.7 bands under study for IMT in
ITU Region 1 (Iraq), from Resolution 256 (WRC-23), registry id ITU-RES256.

A candidate 6G carrier whose whole channel (centre ± bandwidth/2) lies in one studied band is "inside"; anything else
is a warning for the user (requirement A6). The check never refuses a carrier and never changes a result: the
candidate 6G scenarios are research assumptions, and a study is not an allocation.
"""

from __future__ import annotations

from pathlib import Path

import yaml


def _config(root: Path) -> dict:
    data = yaml.safe_load((Path(root) / "configs" / "spectrum.yaml").read_text(encoding="utf-8"))
    return data["wrc27_region1_imt_study_bands"]


def wrc27_bands(root: Path) -> list[dict]:
    """[{low_hz, high_hz, source}] in ascending order."""
    c = _config(root)
    return sorted(({"low_hz": float(b["low_hz"]), "high_hz": float(b["high_hz"]), "source": c["source"]}
                   for b in c["bands"]), key=lambda b: b["low_hz"])


def wrc27_check(root: Path, frequency_hz: float, bandwidth_hz: float) -> dict:
    """{inside, band (when inside), nearest (when not: the band closest to the channel), region, source}."""
    c = _config(root)
    low, high = float(frequency_hz) - float(bandwidth_hz) / 2.0, float(frequency_hz) + float(bandwidth_hz) / 2.0
    bands = wrc27_bands(root)
    band = next((b for b in bands if b["low_hz"] <= low and high <= b["high_hz"]), None)

    def gap(b: dict) -> float:
        return max(b["low_hz"] - high, low - b["high_hz"], 0.0)
    return {"inside": band is not None, "band": band, "nearest": None if band else min(bands, key=gap),
            "channel_hz": [low, high], "region": int(c["region"]), "source": c["source"]}
