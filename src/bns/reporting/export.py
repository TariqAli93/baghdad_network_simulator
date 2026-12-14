"""Plain-text exports of a run: one CSV row per receiver cell, sites as GeoJSON.

Coordinates are written both in local metres (scene frame) and in WGS84 degrees,
so the results can be opened in a GIS without the project code.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np


def cells_csv(path: Path, grid, transformer, outdoor, columns: dict[str, np.ndarray], label: str) -> None:
    """columns: name -> [y, x] array. Non-finite values are written as empty fields."""
    xs, ys = np.meshgrid(grid.x_centers, grid.y_centers)
    lon, lat = transformer.transform(xs, ys, direction="INVERSE")
    names = list(columns)
    with Path(path).open("w", newline="", encoding="utf-8") as f:
        f.write(f"# {label}\n")
        w = csv.writer(f)
        w.writerow(["x_m", "y_m", "lon", "lat", "outdoor", *names])
        for iy in range(xs.shape[0]):
            for ix in range(xs.shape[1]):
                row = [f"{xs[iy, ix]:.2f}", f"{ys[iy, ix]:.2f}", f"{lon[iy, ix]:.7f}", f"{lat[iy, ix]:.7f}",
                       int(outdoor[iy, ix])]
                for n in names:
                    v = columns[n][iy, ix]
                    if isinstance(v, (np.bool_, bool)):
                        row.append(int(v))
                    elif np.issubdtype(np.asarray(v).dtype, np.integer):
                        row.append(int(v))
                    else:
                        row.append(f"{float(v):.4f}" if np.isfinite(v) else "")
                w.writerow(row)


def sites_geojson(path: Path, transformer, placed: list, label: str) -> None:
    features = []
    for s in placed:
        lon, lat = transformer.transform(s.x, s.y, direction="INVERSE")
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                         "properties": {"site_id": s.candidate_id, "building_id": s.building_id,
                                        "x_m": s.x, "y_m": s.y, "antenna_height_m": s.z,
                                        "roof_height_m": s.roof_height_m,
                                        "roof_height_category": s.height_category}})
    Path(path).write_text(json.dumps({"type": "FeatureCollection", "label": label, "features": features},
                                     indent=1), encoding="utf-8")


HEIGHT_FIELDS = ("antenna_height_m", "roof_height_m")


def _transmitting(run, scenario_id: str) -> list[str]:
    r = (run.summary.get("results") or {}).get(scenario_id) or {}
    if run.kind == "site_plan":
        return list(r.get("selected") or [])
    net = r.get("network") if run.kind == "multi_site" else r
    if (net or {}).get("transmitting_stations") is not None:
        return list(net["transmitting_stations"])
    return [s["candidate_id"] for s in run.sites]


def stations_geojson(run, transformer, *, proj: str, redact_heights: str | None = None) -> dict:
    """The stations of a workspace run (its design) or the sites / candidates of a script run as GeoJSON points
    (RFC 7946: WGS 84 lon/lat through the scene's own transformer), with the carriers each one transmitted.
    `redact_heights` (a reason) empties every height: per-building heights of a restricted dataset (the
    GlobalBuildingAtlas, CC BY-NC 4.0) never leave the local files."""
    m = run.manifest
    sending = {sc["id"]: set(_transmitting(run, sc["id"])) for sc in m.get("scenarios") or []}
    recorded = {s.get("station_id"): s for s in m.get("stations") or [] if isinstance(s, dict)}
    exp = m.get("experiment") if isinstance(m.get("experiment"), dict) else {}
    design = ((exp or {}).get("config") or {}).get("stations")
    rows = []
    if m.get("source") == "workspace" and design:
        for d in design:
            rec = recorded.get(d["station_id"]) or {}
            rows.append({"station_id": d["station_id"], "kind": "station", "building_id": d.get("building_id"),
                         "mount": d.get("mount"), "x_m": float(d["x"]), "y_m": float(d["y"]),
                         "antenna_height_m": d.get("antenna_height_m"), "roof_height_m": d.get("roof_height_m"),
                         "roof_height_category": d.get("height_category"), "tx_power_dbm": d.get("tx_power_dbm"),
                         "in_run": d["station_id"] in recorded,
                         "sector_bearings_deg": rec.get("sector_bearings_deg"), "selected_for": None})
    else:
        plan = run.kind == "site_plan"
        for s in run.sites:
            rows.append({"station_id": s["candidate_id"], "kind": "candidate" if plan else "site",
                         "building_id": s.get("building_id"), "mount": s.get("mount"), "x_m": float(s["x"]),
                         "y_m": float(s["y"]), "antenna_height_m": s.get("z"), "roof_height_m": s.get("roof_height_m"),
                         "roof_height_category": s.get("height_category"), "tx_power_dbm": s.get("tx_power_dbm"),
                         "in_run": True, "sector_bearings_deg": m.get("sector_bearings_deg"), "selected_for": None})
    features = []
    for r in rows:
        r["carriers"] = [cid for cid, ids in sending.items() if r["station_id"] in ids]
        if run.kind == "site_plan":
            r["selected_for"] = list(r["carriers"])
            r["in_run"] = bool(r["carriers"])
        if redact_heights:
            r.update({k: None for k in HEIGHT_FIELDS})
        lon, lat = transformer.transform(r["x_m"], r["y_m"], direction="INVERSE")
        order = ("station_id", "kind", "building_id", "mount", "x_m", "y_m", "antenna_height_m", "roof_height_m",
                 "roof_height_category", "tx_power_dbm", "in_run", "carriers", "sector_bearings_deg", "selected_for")
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [float(lon), float(lat)]},
                         "properties": {k: r[k] for k in order}})
    c = run.classification
    out = {"type": "FeatureCollection", "run_id": run.path.name, "label": c.label, "classification": c.as_dict(),
           "crs_note": "WGS 84 longitude/latitude (RFC 7946); x_m, y_m in the scene's local transverse Mercator",
           "local_crs": proj, "features": features}
    if redact_heights:
        out["redacted"] = {"fields": sorted(HEIGHT_FIELDS), "reason": redact_heights}
    return out


STATISTICS_FIELDS = ("carrier", "label", "preset", "custom", "frequency_hz", "bandwidth_hz", "status", "carriers",
                     "outdoor_cells", "coverage_definition", "coverage_threshold", "coverage_fraction",
                     "rx_power_dbm_median", "rx_power_dbm_p5", "sinr_db_median", "sinr_db_p5", "rate_median_bps",
                     "rate_p5_bps", "rate_3gpp_median_bps", "rate_3gpp_p5_bps", "rate_3gpp_model",
                     "interference_limited_share", "unreached_fraction",
                     # the three coverage criteria (bns.simulation.radio); runs before them leave these empty
                     "sinr_threshold_db", "rx_power_threshold_dbm", "coverage_sinr_fraction",
                     "coverage_rx_power_fraction", "coverage_combined_fraction", "sinr_interference_floor_db",
                     "sinr_threshold_below_interference_floor", "rx_power_dbm_max",
                     "interference_over_noise_db_median", "sites_per_km2", "sites_per_km2_definition")
_SUMMARY_KEYS = STATISTICS_FIELDS[8:]


def statistics_rows(run) -> list[dict]:
    """One row per carrier (and per generation of a mixed network) with the run's recorded summary values; a value
    the run did not record is None, never filled in. Field names are the summary's own (machine-readable, English)."""
    rows = []
    for sc in run.scenarios:
        try:
            s = run.scenario_summary(sc["id"]) or {}
        except (KeyError, TypeError):
            s = {}
        rows.append({"carrier": sc["id"], "label": sc.get("label"), "preset": sc.get("preset", sc["id"]),
                     "custom": bool(sc.get("custom", False)), "frequency_hz": float(sc["frequency_hz"]),
                     "bandwidth_hz": float(sc["bandwidth_hz"]), "status": sc.get("status"), "carriers": sc["id"],
                     **{k: s.get(k) for k in _SUMMARY_KEYS}})
    for gen, s in (run.summary.get("generations") or {}).items():
        rows.append({"carrier": f"generation_{gen}", "label": f"generation {gen}", "preset": None, "custom": False,
                     "frequency_hz": None, "bandwidth_hz": None, "status": None,
                     "carriers": " ".join(s.get("carriers") or []), **{k: s.get(k) for k in _SUMMARY_KEYS}})
    return rows


def coverage_breakdown_md(rows: list[tuple[str, dict]]) -> list[str]:
    """Markdown table of the three coverage criteria of each carrier summary (bns.simulation.radio):
    SINR, received power and both, with their thresholds and the interference floor of the SINR.
    A criterion without a threshold is shown as "not set", never as a number."""
    def pct(v):
        return "not set" if v is None else f"{100 * v:.1f} %"

    def thr(v, unit):
        return "not set" if v is None else f"{v:g} {unit}"

    lines = ["Coverage by criterion (share of outdoor cells; the run's criterion decides planning):", "",
             "| Carrier | Criterion | SINR threshold | SINR coverage | Rx-power threshold | Rx-power coverage | "
             "Combined | Max received power | SINR interference floor |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name, s in rows:
        floor = s.get("sinr_interference_floor_db")
        below = s.get("sinr_threshold_below_interference_floor")
        peak = s.get("rx_power_dbm_max")
        lines.append(
            f"| {name} | {s.get('coverage_definition')} | {thr(s.get('sinr_threshold_db'), 'dB')} | "
            f"{pct(s.get('coverage_sinr_fraction'))} | {thr(s.get('rx_power_threshold_dbm'), 'dBm')} | "
            f"{pct(s.get('coverage_rx_power_fraction'))} | {pct(s.get('coverage_combined_fraction'))} | "
            f"{'n/a' if peak is None else f'{peak:.1f} dBm'} | "
            f"{'none' if floor is None else f'{floor:.1f} dB' + (' (threshold below it)' if below else '')} |")
    lines += ["", "Below the SINR interference floor, -10 log10(load x (transmitters - 1)), interference alone "
                  "cannot make a cell uncovered: only noise (range) can. SINR coverage near 100 % there is a "
                  "property of the criterion, not a sign of a strong network."]
    return lines
