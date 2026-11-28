"""Statistics of a study-area dataset (legacy Study area page), moved out of the interface (app/views/study_area.py).

    display_category(props)            synthetic when a placeholder height comes from a height model (app/ui.py)
    provenance_counts(quality)         documented / synthetic / placeholder, as the legacy page counts them
    tallest_buildings(features, n)     the tallest buildings with their height provenance and alternatives
    external_evaluations(root, area)   aggregate results of the external height-dataset evaluations

External evaluations: only aggregate values (numbers, or tables of numbers) are returned. Entries that describe a
single building (the tagged tower, lists of buildings) are left out and named in `left_out`: per-building
GlobalBuildingAtlas values (CC BY-NC 4.0) stay in the local files (configs/distribution.yaml, docs/licensing.md).
The tallest-buildings table is shown in the local studio only; it is never part of an export.
"""

from __future__ import annotations

import json
from numbers import Number
from pathlib import Path

EVALUATIONS = (("gba", "GlobalBuildingAtlas", "CC BY-NC 4.0"), ("3d_globfp", "3D-GloBFP", "CC BY 4.0"))
SINGLE_BUILDING_PREFIXES = ("tower",)


def display_category(props: dict) -> str:
    if props.get("height_category") == "placeholder" and str(props.get("height_source") or "").startswith("model:"):
        return "synthetic"
    return str(props.get("height_category"))


def provenance_counts(quality: dict) -> dict:
    """Counts of the quality report: documented = observed + estimated; synthetic = height-model draws; placeholder =
    the remaining placeholders (app/views/study_area.py)."""
    cats = (quality.get("height_categories") or {}).get("by_count") or {}
    model = quality.get("height_model") or {}
    synthetic = int((model.get("synthetic") or {}).get("synthetic_buildings", 0)) if model else 0
    total = int(quality.get("buildings") or 0)
    observed, estimated = int(cats.get("observed", 0)), int(cats.get("estimated", 0))
    documented, placeholder = observed + estimated, int(cats.get("placeholder", 0)) - synthetic
    share = (lambda n: n / total) if total else (lambda n: None)
    return {"buildings": total, "documented": documented, "synthetic": synthetic, "placeholder": placeholder,
            "observed": observed, "estimated": estimated,
            "shares": {"documented": share(documented), "synthetic": share(synthetic),
                       "placeholder": share(placeholder)},
            "seed": model.get("seed") if model else None}


def tallest_buildings(features: list[dict], n: int = 25) -> list[dict]:
    rows = []
    for f in features:
        p = f.get("properties") or {}
        if p.get("height_m") is None:
            continue
        alts = p.get("height_alternatives", p.get("alternatives")) or []
        rows.append({"building_id": str(p.get("building_id")), "height_m": float(p["height_m"]),
                     "category": display_category(p), "source": p.get("height_source"),
                     "method": p.get("height_method"),
                     "alternatives": [{"source": a.get("source"), "height_m": a.get("height_m")}
                                      for a in alts if isinstance(a, dict)]})
    rows.sort(key=lambda r: -r["height_m"])
    return rows[:n]


def _aggregate(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, Number):
        return True
    return isinstance(value, dict) and bool(value) and all(isinstance(v, Number) and not isinstance(v, bool)
                                                           for v in value.values())


def external_evaluations(root: Path, area: str) -> list[dict]:
    out = []
    for name, title, licence in EVALUATIONS:
        path = Path(root) / "outputs" / "datasets" / area / f"{name}_evaluation.json"
        entry = {"dataset": name, "title": title, "licence": licence,
                 "file": f"outputs/datasets/{area}/{name}_evaluation.json", "values": None, "left_out": []}
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8")) or {}
            keep = {k: v for k, v in data.items() if _aggregate(v) and not k.startswith(SINGLE_BUILDING_PREFIXES)}
            entry["values"] = keep
            entry["left_out"] = sorted(k for k in data if k not in keep)
        out.append(entry)
    return out
