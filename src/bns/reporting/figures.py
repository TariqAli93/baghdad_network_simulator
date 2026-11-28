"""Publication figures of a saved run (A14): SVG (vector, text kept as text) and high-resolution PNG.

Redrawn with matplotlib and the project style (bns.reporting.plotstyle: one colour per scenario, the sequential
ramp for magnitudes) from the run's recorded arrays only; nothing is recomputed. The PNG figures a run saved at
run time (150 dpi) stay as they are; these are new renderings of the same recorded values.

    available(run)                       [{id, kind, layer, title}] for the layers the run recorded
    render(run, figure_id, "svg"|"png", dpi=300) -> bytes   (identical bytes for identical input)

Figure ids: map-<layer> (one panel per carrier, outdoor cells only, the stations marked) and cdf-<metric>
(empirical CDF over the outdoor cells, one line per carrier). Texts are English, like every recorded figure.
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


def _map(run: results.Run, layer: str, arrays: dict):
    from matplotlib.figure import Figure

    title, unit, scale, rng = MAPS[layer]
    carriers = [sc for sc in run.scenarios if f"{sc['id']}_{layer}" in arrays]
    xs = arrays["x"] if "x" in arrays else run.grid.x_centers
    ys = arrays["y"] if "y" in arrays else run.grid.y_centers
    cell = float(run.manifest["grid"]["cell_size_m"])
    extent = [xs[0] - cell / 2, xs[-1] + cell / 2, ys[0] - cell / 2, ys[-1] + cell / 2]
    outdoor = np.asarray(arrays["outdoor"], dtype=bool)
    values = {sc["id"]: np.where(outdoor, np.asarray(arrays[f"{sc['id']}_{layer}"], dtype=float) * scale, np.nan)
              for sc in carriers}
    if rng is None:
        finite = np.concatenate([v[np.isfinite(v)] for v in values.values()] or [np.zeros(1)])
        rng = (0.0, float(finite.max()) if finite.size else 1.0)
    n = len(carriers)
    fig = Figure(figsize=(3.9 * n, 4.4))
    axes = fig.subplots(1, n, sharey=True, squeeze=False)[0]
    cmap = plotstyle.SEQUENTIAL.with_extremes(under=plotstyle.SURFACE)
    im = None
    for ax, sc in zip(axes, carriers, strict=True):
        im = ax.imshow(values[sc["id"]], origin="lower", extent=extent, cmap=cmap, vmin=rng[0], vmax=rng[1],
                       interpolation="nearest")
        for sid, x, y in _stations(run, sc["id"]):
            ax.plot(x, y, marker="^", color=plotstyle.INK, markersize=6, linestyle="none")
            ax.annotate(sid, (x, y), xytext=(4, 4), textcoords="offset points", fontsize=7)
        ax.set_title(_carrier_title(sc), fontsize=9)
        ax.grid(False)
        ax.set_xlabel("x [m]")
    axes[0].set_ylabel("y [m]")
    fig.colorbar(im, ax=list(axes), label=unit, shrink=0.85, extend="min" if layer != "rate_bps" else "neither")
    fig.suptitle(f"{title}  |  {run.classification.label}", x=0.02, ha="left", fontsize=10, fontweight="bold")
    return fig


def _cdf(run: results.Run, metric: str, arrays: dict):
    from matplotlib.figure import Figure

    title, unit, scale = CDFS[metric]
    outdoor = np.asarray(arrays["outdoor"], dtype=bool)
    fig = Figure(figsize=(7.2, 4.4))
    ax = fig.subplots()
    seen: dict[str, int] = {}
    for sc in run.scenarios:
        key = f"{sc['id']}_{metric}"
        if key not in arrays:
            continue
        x, f = results.cdf(np.asarray(arrays[key], dtype=float)[outdoor] * scale)
        preset = str(sc.get("preset") or sc["id"])
        n = seen[preset] = seen.get(preset, -1) + 1
        colour = plotstyle.SCENARIO_COLORS.get(preset, plotstyle.NEUTRAL_SERIES)
        name = f"{sc.get('label', sc['id'])} {float(sc['frequency_hz']) / 1e9:g} GHz"
        ax.step(x, f, where="post", color=colour, linestyle=("-", "--", ":", "-.")[n % 4], label=name)
        if x.size:
            plotstyle.label_line_end(ax, x[-1], f[-1], name)
    ax.set_xlabel(f"{title} [{unit}]")
    ax.set_ylabel("Share of outdoor cells at or below")
    ax.set_ylim(0, 1.02)
    ax.legend(loc="lower right", fontsize=8)
    ax.set_title(f"{title}, outdoor cells  |  {run.classification.label}", fontsize=10)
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
