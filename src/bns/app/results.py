"""Saved experiment runs: find them, read their manifests, summaries and maps.

The application shows results from these folders only; it never recomputes
propagation to display a run. Two kinds exist:
  single_site  scripts/run_single_site.py  (bands.npz)
  multi_site   scripts/run_multi_site.py   (network.npz; one site is the single-site case)
  site_plan    scripts/plan_sites.py       (plan.npz; final network of the selected sites per scenario)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np

from bns.geospatial.grid import Grid
from bns.storage import for_root

ARRAYS = {"single_site": "bands.npz", "multi_site": "network.npz", "site_plan": "plan.npz"}

# Fields that must match before two runs are compared as the same experiment.
COMPARABLE = {
    "area": lambda m: (m["area"]["name"], m["area"].get("variant"), m["area"].get("scene_fingerprint")),
    "receiver grid": lambda m: json.dumps(m["grid"], sort_keys=True),
    "profile": lambda m: (m["profile"]["name"], m["profile"]["cell_size_m"], m["profile"]["rays_per_site"]),
    "propagation mechanisms": lambda m: json.dumps(m.get("mechanisms"), sort_keys=True),
    "antennas": lambda m: antenna_configurations(m),
    "radio parameters": lambda m: json.dumps(m.get("radio_parameters"), sort_keys=True),
    "sensitivity overrides": lambda m: json.dumps(m.get("overrides_for_sensitivity") or {}, sort_keys=True),
    "backend": lambda m: (m.get("backend") or {}).get("name", "cpu"),
    "mode": lambda m: m.get("mode"),
}


def antenna_configurations(manifest: dict) -> list[str]:
    """The distinct antenna configurations of a run (sorted JSON texts): each station's antenna set of a workspace
    run, else the one sector set every site uses. Runs with a different number of stations but the same antenna
    configurations compare equal (the station positions are compared separately, results.same_sites)."""
    if manifest.get("stations"):
        configs = [s.get("antennas") for s in manifest["stations"]]
    else:
        configs = [manifest.get("sectors_per_site") or manifest.get("site", {}).get("sectors")]
    return sorted({json.dumps(c, sort_keys=True) for c in configs})


# Site density (sites per km²): the definition plan_sites.py uses for site_density_per_km2, recorded beside every
# multi-site and workspace network summary.
SITE_DENSITY_DEFINITION = ("stations transmitting on the carrier divided by the area of the receiver box (the study "
                           "area's receiver_area_m, buildings included; the same definition as a site plan's "
                           "site_density_per_km2); outdoor_area_km2 = outdoor receiver cells x cell area")
SITE_DENSITY_FROM_GRID = ("recorded station count divided by the recorded receiver box (the area's receiver_area_km2, "
                          "else the receiver grid extent size_xy; buildings included); derived for display, not "
                          "recorded by the run itself")


def site_density(stations: int, receiver_size_m, outdoor=None, cell_size_m: float | None = None) -> dict:
    """Sites per km² of the receiver box (SITE_DENSITY_DEFINITION), with the areas it is based on."""
    area_km2 = float(receiver_size_m[0]) * float(receiver_size_m[1]) / 1e6
    if area_km2 <= 0:
        raise ValueError("The receiver box has no area.")
    out = {"sites_per_km2": int(stations) / area_km2, "receiver_area_km2": area_km2,
           "sites_per_km2_definition": SITE_DENSITY_DEFINITION}
    if outdoor is not None and cell_size_m is not None:
        out["outdoor_area_km2"] = float(np.count_nonzero(outdoor)) * float(cell_size_m) ** 2 / 1e6
    return out


def invalidated(root: Path) -> dict[str, str]:
    """run id -> reason, from configs/invalidated_runs.yaml (runs kept but not to be interpreted)."""
    import yaml

    path = Path(root) / "configs" / "invalidated_runs.yaml"
    if not path.exists():
        return {}
    return {str(k): str(v) for k, v in ((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("runs")
                                        or {}).items()}


@dataclass
class Run:
    path: Path
    manifest: dict
    summary: dict
    invalid: str | None = None       # reason, when the run is invalid for research interpretation

    @property
    def run_id(self) -> str:
        return self.manifest.get("run_id", self.path.name)

    @property
    def kind(self) -> str:
        return self.manifest.get("kind", "single_site")

    @property
    def classification(self):
        """Scientific classification (configuration, dataset, validation) recorded by the run, or for runs
        before 2026-11-27 derived from what they recorded (configuration not recorded -> preliminary)."""
        from bns.analysis.classification import from_manifest
        return from_manifest(self.manifest)

    @property
    def label(self) -> str:
        return self.classification.label

    @property
    def recorded_label(self) -> str:
        """The label written into the run's files when it was made (provenance; not shown as a status)."""
        return self.manifest.get("label", "")

    @property
    def is_development(self) -> bool:
        return self.manifest.get("mode") != "research"

    @property
    def scenarios(self) -> list[dict]:
        return self.manifest["scenarios"]

    @property
    def grid(self) -> Grid:
        g = self.manifest["grid"]
        return Grid(tuple(g["center_xy"]), tuple(g["size_xy"]), float(g["cell_size_m"]), float(g["height_m"]))

    @property
    def sites(self) -> list[dict]:
        """[{candidate_id, x, y, z, building_id, roof_height_m, height_category}, ...] (candidates for a plan)"""
        if self.kind in ("multi_site", "site_plan"):
            return self.manifest["sites"]
        c = dict(self.manifest["site"]["candidate"])
        return [c]

    def sites_for(self, scenario_id: str) -> list[dict]:
        """Sites transmitting in this scenario's maps (a plan's selection, in selection order)."""
        if self.kind != "site_plan":
            return self.sites
        by_id = {s["candidate_id"]: s for s in self.sites}
        return [by_id[i] for i in self.summary["results"][scenario_id]["selected"]]

    @property
    def backend(self) -> str:
        return (self.manifest.get("backend") or {}).get("name", "cpu")

    @property
    def sector_azimuths_rad(self) -> list[float]:
        sectors = self.manifest.get("sectors_per_site") or self.manifest.get("site", {}).get("sectors", [])
        return [float(s["orientation_rad"][0]) for s in sectors if s.get("pattern") != "iso"]

    def site_azimuths_rad(self, scenario_id: str | None = None) -> dict[str, list[float]]:
        """Sector yaws of every site; workspace runs record each station's own antennas, and per carrier those of
        mixed networks (a station not on the carrier has none)."""
        if self.manifest.get("stations"):
            out = {}
            for s in self.manifest["stations"]:
                per = s.get("carrier_antennas")
                ants = ((per.get(scenario_id) or {}).get("antennas") or [] if per is not None and scenario_id
                        else s.get("antennas") or [])
                out[s["station_id"]] = [float(a["orientation_rad"][0]) for a in ants if a.get("pattern") != "iso"]
            return out
        return {s["candidate_id"]: self.sector_azimuths_rad for s in self.sites}

    @property
    def is_workspace(self) -> bool:
        return self.manifest.get("source") == "workspace"

    @property
    def sector_bearings_deg(self) -> list[float]:
        """Compass bearings of the recorded sector yaws (the recorded engine values, only converted)."""
        from bns.simulation.setup import scene_azimuth_to_bearing_deg
        return [scene_azimuth_to_bearing_deg(a) for a in self.sector_azimuths_rad]

    @cached_property
    def arrays(self):
        return np.load(self.path / ARRAYS[self.kind])

    @property
    def outdoor(self) -> np.ndarray:
        return self.arrays["outdoor"]

    def layer(self, scenario_id: str, name: str) -> np.ndarray | None:
        key = f"{scenario_id}_{name}"
        return self.arrays[key] if key in self.arrays.files else None

    def layers(self) -> list[str]:
        sid = self.scenarios[0]["id"]
        return [k[len(sid) + 1:] for k in self.arrays.files if k.startswith(sid + "_") and "_alone" not in k]

    def scenario_summary(self, scenario_id: str) -> dict:
        """The radio summary of the whole configuration (all sites; a plan's final selection)."""
        r = self.summary["results"][scenario_id]
        if self.kind == "multi_site":
            return r["network"]
        if self.kind == "site_plan":
            return r["final"] or {}
        return r

    def site_density(self, scenario_id: str) -> dict | None:
        """Sites per km² of a carrier as recorded: {sites_per_km2, definition, stations, receiver_area_km2,
        outdoor_area_km2 (None when not recorded), recorded}. Multi-site and workspace runs record it in the network
        summary; site plans record site_density_per_km2. For an older multi-site run it is derived from the recorded
        station count and the recorded receiver grid extent (recorded False, its own definition); otherwise None."""
        try:
            s = self.scenario_summary(scenario_id) or {}
            r = (self.summary.get("results") or {}).get(scenario_id) or {}
        except (KeyError, TypeError):
            return None
        area = self.manifest.get("area") or {}
        if s.get("sites_per_km2") is not None:
            return {"sites_per_km2": s["sites_per_km2"], "definition": s.get("sites_per_km2_definition"),
                    "stations": s.get("sites"), "receiver_area_km2": s.get("receiver_area_km2"),
                    "outdoor_area_km2": s.get("outdoor_area_km2"), "recorded": True}
        if self.kind == "site_plan" and r.get("site_density_per_km2") is not None:
            return {"sites_per_km2": r["site_density_per_km2"], "definition": SITE_DENSITY_DEFINITION,
                    "stations": r.get("sites"), "receiver_area_km2": area.get("receiver_area_km2"),
                    "outdoor_area_km2": None, "recorded": True}
        if self.kind != "multi_site":
            return None
        n = s.get("sites")
        if n is None and s.get("transmitting_stations") is not None:
            n = len(s["transmitting_stations"])
        size = (self.manifest.get("grid") or {}).get("size_xy")
        km2 = area.get("receiver_area_km2") or (float(size[0]) * float(size[1]) / 1e6 if size else None)
        if n is None or not km2:
            return None
        return {"sites_per_km2": int(n) / float(km2), "definition": SITE_DENSITY_FROM_GRID, "stations": int(n),
                "receiver_area_km2": float(km2), "outdoor_area_km2": None, "recorded": False}

    def site_alone_sinr(self, scenario_id: str, site_index: int) -> np.ndarray | None:
        return self.layer(scenario_id, f"alone{site_index}_sinr_db")


def load_run(path: Path) -> Run:
    path = Path(path)
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    summary = json.loads((path / "summary.json").read_text(encoding="utf-8"))
    return Run(path, manifest, summary)


def list_runs(root: Path) -> list[Run]:
    """Every complete run under outputs/runs/{development,research}, newest first."""
    bad = invalidated(root)
    runs = []
    for mode in ("research", "development"):
        folder = for_root(root).runs / mode
        if not folder.exists():
            continue
        for d in folder.iterdir():
            if not (d / "manifest.json").exists() or not (d / "summary.json").exists():
                continue
            try:
                run = load_run(d)
            except (ValueError, KeyError):
                continue
            if (d / ARRAYS.get(run.kind, "")).exists():
                run.invalid = bad.get(run.run_id)
                runs.append(run)
    # newest first, invalid runs after every valid one (kept for reproducibility, never the default)
    runs.sort(key=lambda r: r.manifest.get("created_utc", ""), reverse=True)
    return [r for r in runs if not r.invalid] + [r for r in runs if r.invalid]


def differences(a: Run, b: Run) -> list[str]:
    """Material configuration differences between two runs (empty: comparable as one experiment)."""
    out = []
    for name, key in COMPARABLE.items():
        try:
            if key(a.manifest) != key(b.manifest):
                out.append(name)
        except (KeyError, TypeError):
            out.append(f"{name} (not recorded)")
    return out


def list_validations(root: Path) -> list[Path]:
    """TR 38.901 comparison folders under outputs/validation, newest first."""
    folder = for_root(root).validation
    return sorted((d for d in folder.glob("tr38901-*") if (d / "summary.json").exists()), reverse=True) \
        if folder.exists() else []


def cdf(values: np.ndarray, floor: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Sorted values and the share at or below each; -inf replaced by `floor` if given."""
    v = np.asarray(values, dtype=float).ravel()
    if floor is not None:
        v = np.where(np.isfinite(v), v, floor)
    v = np.sort(v[np.isfinite(v)])
    return v, np.arange(1, v.size + 1) / max(v.size, 1)


# ---------------------------------------------------------------- comparison of runs (Analysis screen)
SINR_CDF_FLOOR_DB = -40.0          # unreached outdoor cells enter the SINR curve here (app/views/comparison.py:57)
RATE_METRICS = ("rate_bps", "rate_3gpp_bps")
DIFFERENCE_LAYERS = ("rx_power_dbm", "sinr_db", "interference_dbm", "path_gain_db")   # dB layers: B - A is a ratio
DIFF_PERCENTILE = 99               # colour range of a difference map: this percentile of |B - A| ...
DIFF_MIN_LIMIT = 0.1               # ... and never narrower than this (dB); 1 dB when no cell has a value


def comparison_cdf(values: np.ndarray, metric: str) -> dict:
    """The CDF the comparison draws over a run's outdoor cells (app/views/comparison.py:51-65): SINR with unreached
    cells at SINR_CDF_FLOOR_DB; rates for a logarithmic axis, positive rates only, each point keeping its share of all
    finite cells (so the curve starts at the share of cells without a rate); any other metric as recorded."""
    v = np.asarray(values, dtype=float).ravel()
    non_finite = int((~np.isfinite(v)).sum())
    if metric == "sinr_db":
        x, f = cdf(v, floor=SINR_CDF_FLOOR_DB)
        return {"x": x, "f": f, "floored": non_finite, "dropped": 0, "non_finite": non_finite,
                "rule": f"cells without a value at {SINR_CDF_FLOOR_DB:g} dB"}
    x, f = cdf(v, floor=None)
    if metric in RATE_METRICS:
        keep = x > 0
        return {"x": x[keep], "f": f[keep], "floored": 0, "dropped": int((~keep).sum()), "non_finite": non_finite,
                "rule": "positive rates only (logarithmic axis); shares of all cells with a value"}
    return {"x": x, "f": f, "floored": 0, "dropped": 0, "non_finite": non_finite,
            "rule": "cells with a value (others left out)"}


def site_positions(run: Run, scenario_id: str | None = None) -> list[tuple[float, float, float]]:
    """Transmitting site positions of a run's carrier (default: its first), rounded to 0.1 m and sorted."""
    sid = scenario_id or run.scenarios[0]["id"]
    return sorted((round(float(s["x"]), 1), round(float(s["y"]), 1), round(float(s["z"]), 1))
                  for s in run.sites_for(sid))


def same_sites(a: Run, b: Run) -> bool:
    """Two runs use identical station locations (app/views/comparison.py:127-130)."""
    return site_positions(a) == site_positions(b)


def grids_comparable(a: Run, b: Run) -> bool:
    """The receiver grids are recorded identically: only then are maps compared cell by cell."""
    return json.dumps(a.manifest.get("grid"), sort_keys=True) == json.dumps(b.manifest.get("grid"), sort_keys=True)


def cells_comparable(a: Run, b: Run) -> bool:
    """The two runs' cells are the same places: the same study area and an identical receiver grid. A different
    dataset variant of the area is allowed (COMPARABLE reports it as a difference; the cells stay the same places)."""
    name_a = (a.manifest.get("area") or {}).get("name")
    return bool(name_a) and name_a == (b.manifest.get("area") or {}).get("name") and grids_comparable(a, b)


def difference_map(a: np.ndarray, b: np.ndarray, outdoor: np.ndarray) -> dict:
    """B - A on the outdoor cells where both have a value (NaN elsewhere) and its symmetric colour limit
    (app/views/workspace.py:1128-1134): the DIFF_PERCENTILE of |B - A|, at least DIFF_MIN_LIMIT, 1.0 when empty."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if a.shape != b.shape:
        raise ValueError(f"The grids differ in shape: {a.shape} and {b.shape}.")
    outdoor = np.asarray(outdoor, dtype=bool)
    both = outdoor & np.isfinite(a) & np.isfinite(b)
    with np.errstate(invalid="ignore"):             # -inf - -inf outside `both` is never used
        diff = np.where(both, b - a, np.nan)
    lim = float(np.nanpercentile(np.abs(diff), DIFF_PERCENTILE)) if both.any() else 1.0
    return {"values": diff, "limit": max(lim, DIFF_MIN_LIMIT), "finite": int(both.sum()),
            "no_path": int((outdoor & ~both).sum())}
