"""Publication figures of a saved run (A14): SVG (vector, text kept as text) and high-resolution PNG.

Redrawn with matplotlib and the project style (bns.reporting.plotstyle: one colour per scenario, the sequential
ramp for magnitudes) from the run's recorded arrays only; nothing is recomputed. The PNG figures a run saved at
run time (150 dpi) stay as they are; these are new renderings of the same recorded values.

    available(run)                       [{id, kind, layer, title}] for the layers the run recorded
    render(run, figure_id, "svg"|"png", dpi=300) -> bytes   (identical bytes for identical input)

Figure ids: map-<layer> (one panel per carrier, the stations marked; cells below or above the colour range, without a
propagation path, or inside buildings each have their own colour) and cdf-<metric> (the CDF over the outdoor cells
exactly as Analysis draws it, bns.app.results.comparison_cdf: SINR cells without a value at the -40 dB floor, rates
positive only on a logarithmic axis; the counts are in the legend). Texts are English, like every recorded figure.

Beside them: growth_series / render_growth (coverage against the number of stations, from the run's recorded
`grown_in_given_order` or a site plan's `coverage_after`; None when the run recorded neither) and site_colours (a
colour map with one distinct colour per site for serving-site maps of any number of sites).
"""

from __future__ import annotations

import io
import threading

import numpy as np

from bns.app import results
from bns.reporting import plotstyle

# layer -> (title, unit, display scale, colour range in display units or None for the data range)
MAPS = {
    "sinr_db": ("SINR", "dB", 1.0, (-10.0, 40.0)),
    "rx_power_dbm": ("Received power (serving sector)", "dBm", 1.0, (-120.0, -20.0)),
    "interference_dbm": ("Interference power (all non-serving sectors)", "dBm", 1.0, (-130.0, -50.0)),
    "path_gain_db": ("Path gain", "dB", 1.0, (-160.0, -60.0)),
    "rate_bps": ("Shannon rate (upper bound)", "Mbit/s", 1e-6, None),
}
CDFS = {"sinr_db": ("SINR", "dB", 1.0), "rate_bps": ("Shannon rate (upper bound)", "Mbit/s", 1e-6)}
FORMATS = ("svg", "png")
MIN_DPI, MAX_DPI = 150, 600
# map cells outside the colour range or without a receiver value: never the background colour
UNDER_COLOUR = "#f2b8a0"          # below the range (a value, but under the colour bar's start)
OVER_COLOUR = "#03152e"           # above the range
NO_PATH_COLOUR = "#7d7b74"        # outdoor cell that no propagation path reached (-inf)
INDOOR_COLOUR = "#e9e8e3"         # inside a building footprint: no receiver (plotstyle's masked colour)
_LOCK = threading.Lock()              # plotstyle.apply sets matplotlib's global rcParams


def _arrays(run: results.Run) -> dict[str, np.ndarray]:
    with np.load(run.path / results.ARRAYS[run.kind]) as z:      # closed again (Windows keeps open files locked)
        return {k: z[k] for k in z.files}


def available(run: results.Run) -> list[dict]:
    with np.load(run.path / results.ARRAYS[run.kind]) as z:
        names = set(z.files)
    ids = [sc["id"] for sc in run.scenarios]
    out = []
    for layer, (title, *_rest) in MAPS.items():
        if any(f"{cid}_{layer}" in names for cid in ids):
            out.append({"id": f"map-{layer}", "kind": "map", "layer": layer, "title": f"{title} map"})
    for metric, (title, *_rest) in CDFS.items():
        if any(f"{cid}_{metric}" in names for cid in ids):
            out.append({"id": f"cdf-{metric}", "kind": "cdf", "layer": metric, "title": f"{title} distribution"})
    return out


def _carrier_title(sc: dict) -> str:
    return (f"{sc.get('label', sc['id'])}{' (custom)' if sc.get('custom') else ''}\n"
            f"{float(sc['frequency_hz']) / 1e9:g} GHz, {float(sc['bandwidth_hz']) / 1e6:g} MHz")


def _stations(run: results.Run, cid: str) -> list[tuple[str, float, float]]:
    try:
        s = run.scenario_summary(cid) or {}
    except (KeyError, TypeError):
        s = {}
    ids = s.get("transmitting_stations")
    sites = run.sites_for(cid) if run.kind == "site_plan" and cid in (run.summary.get("results") or {}) else run.sites
    pos = {str(x["candidate_id"]): (float(x["x"]), float(x["y"])) for x in sites}
    for st in run.manifest.get("stations") or []:
        if isinstance(st, dict) and "x" in st:
            pos.setdefault(str(st["station_id"]), (float(st["x"]), float(st["y"])))
    keep = pos if ids is None else {k: v for k, v in pos.items() if k in set(map(str, ids))}
    return [(k, x, y) for k, (x, y) in keep.items()]


def map_rgba(values: np.ndarray, outdoor: np.ndarray, vmin: float, vmax: float) -> np.ndarray:
    """RGBA of a map in display units: the sequential ramp inside [vmin, vmax]; below and above the range their own
    colours (the colour bar's arrows); outdoor cells without a value (no propagation path) and cells inside buildings
    (no receiver) two further colours. No cell takes the background colour."""
    from matplotlib.colors import Normalize, to_rgba

    v = np.asarray(values, dtype=float)
    outdoor = np.asarray(outdoor, dtype=bool)
    finite = np.isfinite(v)
    rgba = np.asarray(plotstyle.SEQUENTIAL(Normalize(vmin, vmax, clip=True)(np.where(finite, v, vmin))), dtype=float)
    for mask, colour in ((outdoor & finite & (v < vmin), UNDER_COLOUR), (outdoor & finite & (v > vmax), OVER_COLOUR),
                         (outdoor & ~finite, NO_PATH_COLOUR), (~outdoor, INDOOR_COLOUR)):
        rgba[mask] = to_rgba(colour)
    return rgba


def _map(run: results.Run, layer: str, arrays: dict):
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import Normalize
    from matplotlib.figure import Figure
    from matplotlib.patches import Patch

    title, unit, scale, rng = MAPS[layer]
    carriers = [sc for sc in run.scenarios if f"{sc['id']}_{layer}" in arrays]
    xs = arrays["x"] if "x" in arrays else run.grid.x_centers
    ys = arrays["y"] if "y" in arrays else run.grid.y_centers
    cell = float(run.manifest["grid"]["cell_size_m"])
    extent = [xs[0] - cell / 2, xs[-1] + cell / 2, ys[0] - cell / 2, ys[-1] + cell / 2]
    outdoor = np.asarray(arrays["outdoor"], dtype=bool)
    values = {sc["id"]: np.asarray(arrays[f"{sc['id']}_{layer}"], dtype=float) * scale for sc in carriers}
    if rng is None:                                   # rates: 0 to the largest recorded outdoor value
        finite = np.concatenate([v[outdoor & np.isfinite(v)] for v in values.values()] or [np.zeros(1)])
        rng = (0.0, float(finite.max()) if finite.size and finite.max() > 0 else 1.0)
    n = len(carriers)
    fig = Figure(figsize=(3.9 * n, 4.9))
    axes = fig.subplots(1, n, sharey=True, squeeze=False)[0]
    counts = {"under": 0, "over": 0, "no_path": 0}
    for ax, sc in zip(axes, carriers, strict=True):
        v = values[sc["id"]]
        ok = outdoor & np.isfinite(v)
        counts["under"] += int((ok & (v < rng[0])).sum())
        counts["over"] += int((ok & (v > rng[1])).sum())
        counts["no_path"] += int((outdoor & ~np.isfinite(v)).sum())
        ax.imshow(map_rgba(v, outdoor, rng[0], rng[1]), origin="lower", extent=extent, interpolation="nearest")
        for sid, x, y in _stations(run, sc["id"]):
            ax.plot(x, y, marker="^", color=plotstyle.INK, markersize=6, linestyle="none")
            ax.annotate(sid, (x, y), xytext=(4, 4), textcoords="offset points", fontsize=7)
        ax.set_title(_carrier_title(sc), fontsize=9)
        ax.grid(False)
        ax.set_xlabel("x [m]")
    axes[0].set_ylabel("y [m]")
    cmap = plotstyle.SEQUENTIAL.with_extremes(under=UNDER_COLOUR, over=OVER_COLOUR)
    fig.colorbar(ScalarMappable(Normalize(rng[0], rng[1]), cmap), ax=list(axes), label=unit, shrink=0.85,
                 extend="both")
    lo, hi = (f"{b:g}".replace("-", "−") for b in rng)
    fig.legend(handles=[Patch(color=UNDER_COLOUR, label=f"below {lo} {unit} ({counts['under']} cells)"),
                        Patch(color=OVER_COLOUR, label=f"above {hi} {unit} ({counts['over']} cells)"),
                        Patch(color=NO_PATH_COLOUR, label=f"no propagation path ({counts['no_path']} cells)"),
                        Patch(color=INDOOR_COLOUR, label="inside a building (no receiver)")],
               loc="lower left", ncol=4, fontsize=7, frameon=False)
    fig.suptitle(f"{title}  |  {run.classification.label}", x=0.02, ha="left", fontsize=10, fontweight="bold")
    return fig


def cdf_series(run: results.Run, metric: str, arrays: dict) -> list[dict]:
    """Per carrier, the CDF over the run's outdoor cells exactly as Analysis draws it (bns.app.results.comparison_cdf:
    SINR cells without a value at the floor, rates positive only on a logarithmic axis), in display units."""
    _, _, scale = CDFS[metric]
    outdoor = np.asarray(arrays["outdoor"], dtype=bool)
    out = []
    for sc in run.scenarios:
        key = f"{sc['id']}_{metric}"
        if key not in arrays:
            continue
        c = results.comparison_cdf(np.asarray(arrays[key], dtype=float)[outdoor], metric)
        out.append({"carrier": sc["id"], "scenario": sc, "x": np.asarray(c["x"]) * scale, "f": np.asarray(c["f"]),
                    "floored": c["floored"], "dropped": c["dropped"], "non_finite": c["non_finite"],
                    "rule": c["rule"], "outdoor_cells": int(outdoor.sum())})
    return out


def _cdf(run: results.Run, metric: str, arrays: dict):
    from matplotlib.figure import Figure

    title, unit, _ = CDFS[metric]
    fig = Figure(figsize=(7.2, 4.8))
    ax = fig.subplots()
    seen: dict[str, int] = {}
    rules = []
    for s in cdf_series(run, metric, arrays):
        sc = s["scenario"]
        preset = str(sc.get("preset") or sc["id"])
        n = seen[preset] = seen.get(preset, -1) + 1
        colour = plotstyle.SCENARIO_COLORS.get(preset, plotstyle.NEUTRAL_SERIES)
        label = str(sc.get("label", sc["id"]))
        name = label if "GHz" in label else f"{label} {float(sc['frequency_hz']) / 1e9:g} GHz"
        if metric == "sinr_db":
            floor = f"{results.SINR_CDF_FLOOR_DB:g}".replace("-", "−")
            note = f"{s['floored']} of {s['outdoor_cells']} outdoor cells without a value at {floor} dB"
        else:
            note = f"{s['dropped']} of {s['outdoor_cells']} outdoor cells without a positive rate (curve starts there)"
        ax.step(s["x"], s["f"], where="post", color=colour, linestyle=("-", "--", ":", "-.")[n % 4],
                label=f"{name}: {note}")
        if s["x"].size:
            plotstyle.label_line_end(ax, s["x"][-1], s["f"][-1], name)
        rules.append(s["rule"])
    if metric in results.RATE_METRICS:
        ax.set_xscale("log")
    ax.set_xlabel(f"{title} [{unit}]")
    ax.set_ylabel("Share of outdoor cells at or below")
    ax.set_ylim(0, 1.02)
    ax.legend(loc="upper left", fontsize=7)
    ax.set_title(f"{title}, outdoor cells  |  {run.classification.label}", fontsize=10)
    if rules:
        fig.text(0.01, 0.005, f"As in Analysis: {rules[0]}.", fontsize=7, color=plotstyle.INK_SECONDARY, ha="left")
    return fig


def render(run: results.Run, figure_id: str, fmt: str, dpi: int = 300) -> bytes:
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {FORMATS}, not {fmt!r}")
    if not MIN_DPI <= int(dpi) <= MAX_DPI:
        raise ValueError(f"dpi must be between {MIN_DPI} and {MAX_DPI}")
    known = {f["id"]: f for f in available(run)}
    if figure_id not in known:
        raise KeyError(figure_id)
    spec = known[figure_id]
    arrays = _arrays(run)
    with _LOCK:
        import matplotlib

        plotstyle.apply()
        with matplotlib.rc_context({"svg.fonttype": "none", "svg.hashsalt": "bns-figure", "savefig.dpi": int(dpi)}):
            fig = (_map if spec["kind"] == "map" else _cdf)(run, spec["layer"], arrays)
            buf = io.BytesIO()
            meta = {"Date": None, "Creator": "Baghdad Network Simulator"} if fmt == "svg" else {"Software": None}
            fig.savefig(buf, format=fmt, dpi=int(dpi), metadata=meta)
    return buf.getvalue()


# ---------------------------------------------------------------- serving-site colours, coverage growth
def site_colours(n: int):
    """A ListedColormap with one colour per site (index 0..n-1): the qualitative tab10 / tab20 palettes up to 20
    sites, beyond that n evenly spaced colours of a cyclic map, so no two sites share a colour."""
    import matplotlib
    from matplotlib.colors import ListedColormap

    n = max(int(n), 1)
    if n <= 10:
        colours = matplotlib.colormaps["tab10"].colors[:n]
    elif n <= 20:
        colours = matplotlib.colormaps["tab20"].colors[:n]
    else:
        colours = [matplotlib.colormaps["hsv"](k / n) for k in range(n)]
    return ListedColormap(list(colours), name=f"sites{n}")


def growth_series(run: results.Run) -> list[dict]:
    """Coverage against the number of transmitting stations, per carrier, as recorded: a multi-site run's
    `grown_in_given_order` (stations added in the given order) or a site plan's `coverage_after` (greedy selection
    order). Nothing is recomputed; a carrier without such a record is left out."""
    out = []
    for sc in run.scenarios:
        r = (run.summary.get("results") or {}).get(sc["id"]) or {}
        if run.kind == "site_plan" and r.get("coverage_after"):
            cov = [float(v) for v in r["coverage_after"]]
            out.append({"scenario": sc, "stations": list(range(1, len(cov) + 1)), "coverage": cov,
                        "order": "greedy selection", "target": r.get("target")})
        elif r.get("grown_in_given_order"):
            steps = r["grown_in_given_order"]
            out.append({"scenario": sc, "stations": [len(g.get("sites") or []) for g in steps],
                        "coverage": [float(g["coverage_fraction"]) for g in steps], "order": "given order",
                        "target": (r.get("greedy_sinr") or {}).get("target")})
    return out


def render_growth(run: results.Run, fmt: str = "png", dpi: int = 150) -> bytes | None:
    """Coverage versus station count (growth_series) as a figure, or None when the run recorded no such series."""
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {FORMATS}, not {fmt!r}")
    series = growth_series(run)
    if not series:
        return None
    with _LOCK:
        import matplotlib
        from matplotlib.figure import Figure

        plotstyle.apply()
        with matplotlib.rc_context({"svg.fonttype": "none", "svg.hashsalt": "bns-figure", "savefig.dpi": int(dpi)}):
            fig = Figure(figsize=(7.2, 4.4))
            ax = fig.subplots()
            seen: dict[str, int] = {}
            for s in series:
                sc = s["scenario"]
                preset = str(sc.get("preset") or sc["id"])
                n = seen[preset] = seen.get(preset, -1) + 1
                ax.plot(s["stations"], [100 * v for v in s["coverage"]], marker="o",
                        color=plotstyle.SCENARIO_COLORS.get(preset, plotstyle.NEUTRAL_SERIES),
                        linestyle=("-", "--", ":", "-.")[n % 4],
                        label=f"{sc.get('label', sc['id'])} {float(sc['frequency_hz']) / 1e9:g} GHz")
            targets = {float(s["target"]) for s in series if s.get("target") is not None}
            for t in targets:
                ax.axhline(100 * t, color=plotstyle.INK_SECONDARY, linestyle="--", linewidth=1)
            orders = sorted({s["order"] for s in series})
            ax.set_xlabel(f"stations transmitting ({', '.join(orders)})")
            ax.set_ylabel("outdoor cells covered [%]")
            ax.legend(loc="lower right", fontsize=7)
            ax.set_title(f"Coverage versus station count  |  {run.classification.label}", fontsize=10)
            buf = io.BytesIO()
            meta = {"Date": None, "Creator": "Baghdad Network Simulator"} if fmt == "svg" else {"Software": None}
            fig.savefig(buf, format=fmt, dpi=int(dpi), metadata=meta)
    return buf.getvalue()
