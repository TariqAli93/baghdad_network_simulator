"""Printable, self-contained HTML report of a saved run (open in a browser, print to PDF).

Uses only what the run folder holds (manifest, summary, Markdown notes, PNG figures) and
keeps its label and limitations. No template engine: a small Markdown subset (headings,
paragraphs, bullet lists, tables, bold, inline code) is converted here.
"""

from __future__ import annotations

import base64
import html
import json
import math
import re
from fnmatch import fnmatch
from functools import lru_cache
from pathlib import Path

from bns.storage import for_root

# the fixed limitations section (P16): simulation not measurement, candidate 6G, building heights (accuracy and
# synthetic heights), 3.5 GHz assumed for Iraq; then the method limits every result shares
LIMITATION_KEYS = ("simulation", "heights", "candidate_6g", "band_3500", "validated", "shannon", "greedy",
                   "validation_scope")


def limitations(lang: str = "en") -> list[str]:
    """The scientific limitations every report carries, in the report language."""
    from bns.i18n import translate

    return [" ".join(translate(lang, f"limitations.general.{k}").split()) for k in LIMITATION_KEYS]


LIMITATIONS = limitations("en")

_CSS = """body{font-family:"Noto Sans Arabic","Segoe UI",Tahoma,Arial,sans-serif;color:#1b1b19;max-width:1000px;\
margin:24px auto;padding:0 16px;
font-size:14px;line-height:1.45}h1{font-size:22px}h2{font-size:18px;margin-top:28px;border-bottom:1px solid #ddd}
h3{font-size:15px}table{border-collapse:collapse;margin:8px 0;font-size:12px}td,th{border:1px solid #ccc;
padding:3px 6px;text-align:start;vertical-align:top}th{background:#f1f0ec}.label{border-inline-start:4px solid #c96a12;
background:#fff4e5;color:#6b3a06;padding:6px 10px;font-weight:600}img{max-width:100%;margin:8px 0}
code{background:#f1f0ec;padding:0 3px}@media print{h2{page-break-before:auto}img{page-break-inside:avoid}}
.label span{display:block;font-weight:400;font-size:12px;margin-top:2px}
code,.ltr{direction:ltr;unicode-bidi:isolate}.source{direction:ltr;text-align:left}
.note{font-size:12px;color:#5b5a55}"""


def _strip_label_line(md: str) -> str:
    """Saved notes start with the run's label line; the report shows the classification instead."""
    from bns.analysis.classification import display_text

    lines = display_text(md).splitlines()
    markers = ("APPROVED", "Preliminary Simulation", "Research Baseline", "Custom Experiment",
               "Sensitivity Analysis", "Validated Research Results")
    if lines and lines[0].startswith("# ") and any(m in lines[0] for m in markers):
        lines = lines[1:]
    return "\n".join(lines)


def _inline(text: str) -> str:
    t = html.escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
    t = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<i>\1</i>", t)
    return t


def markdown_to_html(md: str) -> str:
    out, lines, i = [], md.splitlines(), 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("#"):
            level = min(len(line) - len(line.lstrip("#")) + 1, 4)
            out.append(f"<h{level}>{_inline(line.lstrip('#').strip())}</h{level}>")
            i += 1
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            head, *body = rows
            out.append("<table><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in head) + "</tr>"
                       + "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in body)
                       + "</table>")
        elif line.lstrip().startswith(("- ", "* ")):
            items = []
            while i < len(lines) and lines[i].lstrip().startswith(("- ", "* ")):
                items.append(lines[i].lstrip()[2:])
                i += 1
            out.append("<ul>" + "".join(f"<li>{_inline(t)}</li>" for t in items) + "</ul>")
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not lines[i].startswith(("#", "|")):
                para.append(lines[i].strip())
                i += 1
            out.append(f"<p>{_inline(' '.join(para))}</p>")
    return "\n".join(out)


def _height_text(area: dict, lang: str = "en") -> str:
    """Where the run's building heights come from (real footprints in every case)."""
    from bns.i18n import translate

    model = area.get("height_model") or {}
    if model.get("kind") == "synthetic_urban":
        return translate(lang, "report.heights.synthetic", name=model.get("name"), seed=model.get("seed"),
                         pct=model.get("synthetic") or 0)
    if model:
        return translate(lang, "report.heights.model", name=model.get("name"), seed=model.get("seed"))
    return translate(lang, "report.heights.default")


def value_source(manifest: dict, name: str, lang: str = "en") -> str:
    """Where a parameter value of a run came from: the research baseline, a custom value, or not recorded."""
    from bns.i18n import translate

    if "overrides" not in manifest:
        return translate(lang, "report.not_recorded")
    custom = name in (manifest.get("overrides") or {})
    return translate(lang, "report.value_sources." + ("custom" if custom else "baseline"))


def _class_texts(lang: str, c) -> tuple[str, str, str]:
    """(headline, details, table value) of the run's classification in the report language."""
    from bns import i18n

    if lang == "en":            # the English report keeps the classification module's own wording
        return c.result, c.details, (f"{c.result} (configuration: {c.configuration}; dataset: {c.dataset}; "
                                     f"validation: {c.validation})")
    tr = i18n.translator(lang)
    head, details = i18n.classification_texts(tr, c)
    result, configuration, dataset, validation = i18n.classification_names(tr, c)
    return head, details, tr("report.rows.classification_value", result=result, configuration=configuration,
                             dataset=dataset, validation=validation)


GBA_SOURCE = re.compile(r"^dataset:.*(gba|globalbuildingatlas)", re.IGNORECASE)
# figures the run scripts draw from result arrays only (maps of results, serving maps, CDFs, plan coverage and
# history, the sensitivity sweep): the only recorded PNGs a run on GlobalBuildingAtlas heights may show or export
RESULT_FIGURES = ("network_*.png", "serving_site.png", "cdf.png", "coverage.png", "path_gain_db.png",
                  "rx_power_dbm.png", "sinr_db.png", "plan_coverage.png", "plan_history.png", "sensitivity.png")


@lru_cache(maxsize=32)
def _gba_sources(path: str, mtime_ns: int, size: int) -> bool:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if path.endswith("quality_report.json"):
        names = list((data.get("height_sources") or {}).get("by_count") or {})
    else:                                                # buildings.geojson: every height and alternative source
        names = []
        for f in data.get("features") or []:
            props = f.get("properties") or {}
            names.append(str(props.get("height_source") or ""))
            names += [str(a.get("source") or "") for a in props.get("height_alternatives") or [] if isinstance(a, dict)]
    return any(GBA_SOURCE.search(n) for n in names)


def dataset_root(run_dir: Path) -> Path | None:
    """The repository root of a run folder outputs/runs/<mode>/<run> (None when the folder is elsewhere)."""
    parents = Path(run_dir).resolve().parents
    root = parents[3] if len(parents) > 3 else None
    return root if root is not None and (root / "configs" / "study_area.yaml").is_file() else None


def gba_derived(manifest: dict, root: Path | None = None) -> bool:
    """The run's dataset uses GlobalBuildingAtlas heights (CC BY-NC 4.0): its per-building heights stay local.
    Decided from the dataset's recorded height provenance (data/scenes/<area>/<variant>/quality_report.json, else its
    buildings.geojson: any source dataset:...GlobalBuildingAtlas / gba), and, conservatively, from any mention of GBA
    in the run's recorded area (the variant name), which also decides when the dataset is not on this computer."""
    area = manifest.get("area") or {}
    text = json.dumps(area).lower()
    if "gba" in text or "globalbuildingatlas" in text:
        return True
    if root is None or not area.get("name") or not area.get("variant"):
        return False
    folder = for_root(root).scenes / str(area["name"]) / str(area["variant"])
    for name in ("quality_report.json", "buildings.geojson"):
        path = folder / name
        if path.is_file():
            st = path.stat()
            return _gba_sources(str(path), st.st_mtime_ns, st.st_size)
    return False


def _fmt(value, kind: str) -> str:
    """A recorded number as the report prints it (data-value keeps the recorded value itself)."""
    if value is None:
        return "—"
    v = float(value)
    if not math.isfinite(v):
        return "−∞" if v < 0 else ("∞" if v > 0 else "—")
    if kind == "share":
        return f"{v * 100:.1f} %"
    if kind == "rate":
        return f"{v / 1e6:.1f} Mbit/s"
    if kind == "density":
        return f"{v:.1f} /km²"
    if kind == "area":
        return f"{v:.3f} km²"
    if kind == "count":
        return f"{int(v)}"
    return f"{v:.1f} {kind}"


NOTE_FILES = ("summary.md", "sensitivity.md", "backend_agreement.md", "near_site_nr_28000.md")
GENERATION_KEYS = ("coverage_fraction", "sinr_db_median", "sinr_db_p5", "rate_p5_bps", "rate_median_bps")
STAT_COLUMNS = (("coverage_fraction", "coverage", "share"), ("rx_power_dbm_median", "rx_median", "dBm"),
                ("sinr_db_median", "sinr_median", "dB"), ("sinr_db_p5", "sinr_p5", "dB"),
                ("rate_p5_bps", "rate_p5", "rate"), ("rate_median_bps", "rate_median", "rate"),
                ("rate_3gpp_p5_bps", "mapped_p5", "rate"),
                ("interference_limited_share", "interference_limited", "share"),
                ("coverage_sinr_fraction", "coverage_sinr", "share"),
                ("coverage_rx_power_fraction", "coverage_rx_power", "share"),
                ("coverage_combined_fraction", "coverage_combined", "share"),
                ("rx_power_dbm_max", "rx_max", "dBm"))
# columns a run may not have recorded (single-site runs have no interference share; runs before the three coverage
# criteria have none of them): a missing key reads "not recorded", a criterion recorded without a threshold "not set"
RECORDED_LATER = ("interference_limited_share", "coverage_sinr_fraction", "coverage_rx_power_fraction",
                  "coverage_combined_fraction", "rx_power_dbm_max")


def _cell(key: str, value, kind: str, text: str | None = None) -> str:
    raw = "" if value is None else repr(float(value))
    shown = _fmt(value, kind) if text is None else text
    return (f"<td class='num ltr' data-key='{key}' data-value='{raw}'>{html.escape(shown)}</td>")


def _threshold_text(s: dict, key: str) -> str:
    """The threshold(s) of a coverage criterion as recorded, e.g. '(≥ -10 dB)'; empty when none is recorded."""
    sinr, rx = s.get("sinr_threshold_db"), s.get("rx_power_threshold_dbm")
    parts = {"coverage_sinr_fraction": [(sinr, "dB")], "coverage_rx_power_fraction": [(rx, "dBm")],
             "coverage_combined_fraction": [(sinr, "dB"), (rx, "dBm")]}.get(key, [])
    shown = [f"≥ {float(v):g} {unit}" for v, unit in parts if v is not None]
    return f" ({', '.join(shown)})" if shown else ""


def _stat_cell(s: dict, key: str, kind: str, lang: str) -> str:
    """A statistics cell: the recorded value; RECORDED_LATER columns say 'not recorded' / 'not set' instead of a
    dash, and the coverage criteria carry their recorded thresholds."""
    from bns.i18n import translate

    if key not in RECORDED_LATER:
        return _cell(key, s.get(key), kind)
    if key not in s:
        return _cell(key, None, kind, translate(lang, "report.cell.not_recorded"))
    if s[key] is None:
        return _cell(key, None, kind, translate(lang, "report.cell.not_set"))
    return _cell(key, s[key], kind, _fmt(s[key], kind) + _threshold_text(s, key))


def _carrier_summary(manifest: dict, summary: dict, cid: str) -> dict:
    r = (summary.get("results") or {}).get(cid) or {}
    kind = manifest.get("kind", "single_site")
    if kind == "multi_site":
        return r.get("network") or {}
    if kind == "site_plan":
        return r.get("final") or {}
    return r


def _statistics(manifest: dict, summary: dict, lang: str) -> list[str]:
    """Statistics per carrier, by generation and the site plans, from the run's summary.json (recorded values)."""
    from bns.i18n import recorded_text, translate, translator

    tr = translator(lang)

    def T(key: str, **values) -> str:
        return translate(lang, key, **values)

    E = html.escape
    scen = manifest.get("scenarios") or []
    if not summary.get("results") or not scen:
        return []
    C = "report.stats_columns."
    head = "".join(f"<th>{E(T(C + name))}</th>" for name in ("carrier", "band", "status")) + "".join(
        f"<th>{E(T(C + col))}</th>" for _, col, _ in STAT_COLUMNS)
    body, thresholds = [], set()

    def term(group: str, value: str) -> str:
        return T(f"common.{group}.{value}") if tr.has(f"common.{group}.{value}") else value

    def name(g: str) -> str:
        return T(f"report.generation_names.{g}") if tr.has(f"report.generation_names.{g}") else g

    for sc in scen:
        s = _carrier_summary(manifest, summary, sc["id"])
        if s.get("coverage_threshold") is not None:
            thresholds.add(float(s["coverage_threshold"]))
        status = sc.get("status", "")
        label = sc.get("label", sc["id"]) + (" *" if sc.get("custom") else "")
        body.append(f"<tr data-carrier='{E(sc['id'])}'><td><bdi lang='en'>{E(label)}</bdi></td>"
                    f"<td class='ltr'>{float(sc['frequency_hz']) / 1e9:g} GHz / "
                    f"{float(sc['bandwidth_hz']) / 1e6:g} MHz</td><td>{E(term('scenario_status', status))}</td>"
                    + "".join(_stat_cell(s, key, kind, lang) for key, _, kind in STAT_COLUMNS) + "</tr>")
    limit = ", ".join(f"{t:g}" for t in sorted(thresholds)) or "—"
    out = [f"<h2>{E(T('report.statistics'))}</h2><table class='stats'><tr>{head}</tr>{''.join(body)}</table>",
           f"<p class='note'>{E(T('report.stats_note', threshold=limit))}"
           + (f" {E(T('report.custom_note'))}" if any(sc.get("custom") for sc in scen) else "") + "</p>",
           f"<p class='note'>{E(T('report.criteria_note'))}</p>"]
    out += _density(manifest, summary, lang)
    gens = summary.get("generations") or {}
    if gens:
        G = "report.generation_columns."
        rows = "".join(
            f"<tr data-generation='{E(g)}'><td>{E(name(g))}</td>"
            f"<td class='ltr'>{E(', '.join(s.get('carriers') or []))}</td>"
            + "".join(_cell(key, s.get(key), kind) for key, _, kind in STAT_COLUMNS if key in GENERATION_KEYS)
            + "</tr>" for g, s in gens.items())
        heads = "".join(f"<th>{E(T(C + col))}</th>" for key, col, _ in STAT_COLUMNS if key in GENERATION_KEYS)
        out.append(f"<h2>{E(T('report.generations'))}</h2><table class='generations'><tr>"
                   f"<th>{E(T(G + 'generation'))}</th><th>{E(T(G + 'carriers'))}</th>{heads}</tr>{rows}</table>")
    if manifest.get("kind") == "site_plan":
        P = "report.plan_columns."
        rows = []
        for sc in scen:
            r = (summary.get("results") or {}).get(sc["id"]) or {}
            cov = (r.get("coverage_after") or [None])[-1]
            rows.append(f"<tr data-plan='{E(sc['id'])}'><td><bdi lang='en'>{E(sc.get('label', sc['id']))}</bdi></td>"
                        f"<td class='ltr'>{E(', '.join(r.get('selected') or []))}</td>"
                        + _cell("sites", r.get("sites"), "count") + _cell("coverage_after", cov, "share")
                        + f"<td>{E(str(recorded_text(tr, r.get('stopped_because')) or '—'))}</td>"
                        + _cell("uncovered_outdoor_cells", r.get("uncovered_outdoor_cells"), "count")
                        + _cell("site_density_per_km2", r.get("site_density_per_km2"), "density") + "</tr>")
        cols = ("carrier", "selected", "sites", "coverage", "stop", "uncovered", "density")
        out.append(f"<h2>{E(T('report.plans'))}</h2><table class='plans'><tr>"
                   + "".join(f"<th>{E(T(P + c))}</th>" for c in cols) + f"</tr>{''.join(rows)}</table>"
                   f"<p class='note'>{E(T('report.plan_note'))}</p>")
    return out


def _density(manifest: dict, summary: dict, lang: str) -> list[str]:
    """Sites per km² of a multi-site or workspace run per carrier (bns.app.results.Run.site_density): the recorded
    value with its definition, or for an older run the value derived from its recorded station count and receiver
    box, marked as such. Nothing when neither is recorded (site plans show their density in the plan table)."""
    from bns.app.results import Run
    from bns.i18n import translate

    if manifest.get("kind") != "multi_site":
        return []
    run = Run(Path("."), manifest, summary)
    E = html.escape
    D = "report.density."
    rows = []
    for sc in manifest.get("scenarios") or []:
        d = run.site_density(sc["id"])
        if d is None:
            continue
        rows.append(f"<tr data-density='{E(sc['id'])}'><td><bdi lang='en'>{E(sc.get('label', sc['id']))}</bdi></td>"
                    + _cell("stations", d.get("stations"), "count")
                    + _cell("receiver_area_km2", d.get("receiver_area_km2"), "area")
                    + _cell("outdoor_area_km2", d.get("outdoor_area_km2"), "area")
                    + _cell("sites_per_km2", d["sites_per_km2"], "density")
                    + f"<td>{E(' '.join(translate(lang, D + ('recorded' if d['recorded'] else 'derived')).split()))}"
                    "</td></tr>")
    if not rows:
        return []
    cols = ("carrier", "stations", "receiver_area", "outdoor_area", "density", "definition")
    return [f"<h2>{E(translate(lang, D + 'heading'))}</h2><table class='density'><tr>"
            + "".join(f"<th>{E(translate(lang, D + c))}</th>" for c in cols) + f"</tr>{''.join(rows)}</table>"]


def _height_shares(area: dict) -> dict | None:
    """Share of buildings (%) by height class as recorded: observed, estimated, synthetic (the Synthetic Urban Model's
    recorded share; its heights keep the placeholder category) and placeholder (the rest of that category)."""
    cats = area.get("height_categories_percent")
    if not cats:
        return None
    placeholder = float(cats.get("placeholder") or 0.0)
    synthetic = min(float(((area.get("height_model") or {}).get("synthetic")) or 0.0), placeholder)
    return {"observed": float(cats.get("observed") or 0.0), "estimated": float(cats.get("estimated") or 0.0),
            "synthetic": synthetic, "placeholder": max(placeholder - synthetic, 0.0)}


def run_limitations(manifest: dict, summary: dict, lang: str = "en") -> list[str]:
    """The limitations of this run, shown before the general ones: its building-height classes and what synthetic or
    placeholder heights mean for the results, its validation status, and the SINR interference floor of every carrier
    whose recorded SINR threshold lies below it (bns.simulation.radio.interference_floor_db)."""
    from bns.analysis.classification import from_manifest
    from bns.i18n import classification_names, translate, translator

    L = "report.run_limitations."
    out = []
    shares = _height_shares(manifest.get("area") or {})
    if shares is None:
        out.append(translate(lang, "report.run_limitations.heights_not_recorded"))
    else:
        out.append(translate(lang, "report.run_limitations.heights", **{k: f"{v:.1f} %" for k, v in shares.items()}))
    out.append(" ".join(translate(lang, "report.run_limitations.heights_effect").split()))
    c = from_manifest(manifest)
    status = c.validation if lang == "en" else classification_names(translator(lang), c)[3]
    out.append(translate(lang, "report.run_limitations.validation", status=status))
    items = []
    for sc in manifest.get("scenarios") or []:
        s = _carrier_summary(manifest, summary, sc["id"])
        if s.get("sinr_threshold_below_interference_floor") is True:
            items.append(translate(lang, L + "sinr_floor_item", carrier=sc.get("label", sc["id"]),
                                   threshold=f"{float(s['sinr_threshold_db']):g}",
                                   floor=f"{float(s['sinr_interference_floor_db']):.1f}"))
    if items:
        out.append(" ".join(translate(lang, "report.run_limitations.sinr_floor", items="; ".join(items)).split()))
    return out


def _drawn_figures(run_dir: Path, manifest: dict, summary: dict, saved: list[str]) -> list[tuple[str, bytes]]:
    """Figures drawn for the report when the run saved none of the kind (bns.reporting.figures, from the recorded
    arrays and summary only): the SINR and rate CDFs, and coverage versus station count."""
    from bns.app import results
    from bns.reporting import figures

    run = results.Run(Path(run_dir), manifest, summary)
    out = []
    arrays = Path(run_dir) / results.ARRAYS.get(run.kind, "-")
    if not any(n in ("cdf.png", "network_cdf.png") for n in saved) and manifest.get("scenarios") and arrays.is_file():
        try:
            known = {f["id"] for f in figures.available(run)}
            for fid in ("cdf-sinr_db", "cdf-rate_bps"):
                if fid in known:
                    out.append((f"{fid}.png", figures.render(run, fid, "png", dpi=150)))
        except (OSError, KeyError, TypeError, ValueError):
            out = []                          # an unreadable record: the report shows what the run saved
    if ("network_cdf.png" if run.kind == "multi_site" else "plan_history.png") not in saved:
        try:
            png = figures.render_growth(run, "png", dpi=150)
        except (KeyError, TypeError, ValueError):
            png = None
        if png is not None:
            out.append(("coverage_vs_stations.png", png))
    return out


def build_html(run_dir: Path, *, extra_markdown: dict[str, str] | None = None,
               invalid_reason: str | None = None, lang: str = "en",
               references: dict[str, dict] | None = None, root: Path | None = None) -> str:
    """The report in English (default) or Arabic (right-to-left). Saved notes and figures are the run's
    English records; in Arabic they stay left-to-right with a note saying so. `references` (registry id ->
    {title, check}, bns.app.sources.registry) names the cited sources; without it the ids are listed.
    Runs on GlobalBuildingAtlas heights (gba_derived; `root` is the repository root, found from the run folder when
    not given) leave out their recorded notes (they name per-building heights) and every figure but the result
    figures (RESULT_FIGURES)."""
    from bns.analysis.classification import from_manifest
    from bns.i18n import LANGUAGES, RTL, recorded_text, translate, translator

    lang = lang if lang in LANGUAGES else "en"
    tr = translator(lang)
    invalid_reason = recorded_text(tr, invalid_reason)      # recorded in English; translated when recognised

    def T(key: str, **values) -> str:
        return translate(lang, key, **values)

    E = html.escape
    run_dir = Path(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    c = from_manifest(manifest)
    label, detail, class_value = _class_texts(lang, c)
    run_id = manifest.get("run_id", run_dir.name)
    created = manifest.get("created_utc", "")
    direction = "rtl" if lang in RTL else "ltr"
    parts = [f"<!doctype html><html lang='{lang}' dir='{direction}'><head><meta charset='utf-8'>"
             f"<title>{E(T('report.title', run=run_id))}</title><style>{_CSS}</style></head><body>",
             (f"<div class='label' style='border-color:#b00020;background:#fde7ea;color:#7a0014'>"
              f"{E(T('report.invalid', reason=invalid_reason))}</div>" if invalid_reason else ""),
             f"<div class='label'>{E(label)}<span>{E(detail)}</span></div>",
             f"<h1>{E(T('report.heading'))}</h1><p><code>{E(run_id)}</code>"
             f" · {E(T('report.created', date=created if lang == 'en' or not created else tr.date(created)))}</p>"]
    area = manifest.get("area", {})
    profile = manifest.get("profile", {})
    R = "report.rows."

    def term(group: str, value: str) -> str:
        """A recorded category name in the report language; unknown values stay as recorded."""
        return T(f"common.{group}.{value}") if tr.has(f"common.{group}.{value}") else value

    workspace_devs = ((manifest.get("classification") or {}).get("deviations")
                      if manifest.get("source") == "workspace" else None)
    if workspace_devs:                  # per-station and carrier values as well as the run-wide overrides
        deviations = "; ".join(workspace_devs)
    elif manifest.get("overrides"):
        deviations = ", ".join(f"{k} = {v}" for k, v in manifest["overrides"].items())
    else:
        deviations = T("report.none") if "overrides" in manifest else T("report.not_recorded")
    profile_value = (T(R + "profile_value", name=profile.get("name"), cell=profile.get("cell_size_m"),
                       rays=f"{profile.get('rays_per_site'):.0e}") if profile.get("rays_per_site") else str(profile))
    rows = [(T(R + "classification"), class_value),
            (T(R + "kind"), manifest.get("kind", "single_site")), (T(R + "mode"), manifest.get("mode", "")),
            (T(R + "deviations"), deviations),
            (T(R + "area"), f"{area.get('name')} / {area.get('variant')} ({term('area_role', area.get('role', ''))})"),
            (T(R + "osm"), str(area.get("osm_snapshot_sha256", ""))[:16] + "..."),
            (T(R + "scene"), str(area.get("scene_fingerprint", ""))[:16] + "..."),
            (T(R + "heights"), _height_text(area, lang)),
            (T(R + "categories"), ", ".join(f"{term('height_category', k)} {v:.1f}" for k, v in
                                            (area.get("height_categories_percent") or {}).items())),
            (T(R + "profile"), profile_value),
            (T(R + "backend"), json.dumps(manifest.get("backend") or {"name": "cpu"})),
            (T(R + "versions"), ", ".join(f"{k} {v}" for k, v in (manifest.get("versions") or {}).items()
                                          if k in ("sionna-rt", "mitsuba", "drjit", "python")))]
    parts.append(f"<h2>{E(T('report.configuration'))}</h2><table>"
                 + "".join(f"<tr><th>{E(k)}</th><td>{E(str(v))}</td></tr>" for k, v in rows) + "</table>")
    gba = gba_derived(manifest, dataset_root(run_dir) if root is None else root)
    if gba:                             # CC BY-NC 4.0: per-building values never leave the local files
        parts.insert(3, f"<div class='label' data-gba='1'>{E(T('report.gba_licence'))}</div>")
    params = manifest.get("radio_parameters") or {}
    cited: list[str] = []
    if params:
        C = "report.radio_columns."
        for v in params.values():
            cited += [str(s) for s in (v.get("sources") or []) if isinstance(v, dict)]
        parts.append(f"<h2>{E(T('report.radio'))}</h2><table class='radio'><tr><th>{E(T(C + 'parameter'))}</th>"
                     f"<th>{E(T(C + 'value'))}</th><th>{E(T(C + 'source'))}</th><th>{E(T(C + 'unit'))}</th>"
                     f"<th>{E(T(C + 'sources'))}</th></tr>" + "".join(
                         f"<tr><td>{E(k)}</td><td>{E(str(v.get('value', v) if isinstance(v, dict) else v))}</td>"
                         f"<td>{E(value_source(manifest, k, lang))}</td>"
                         f"<td class='ltr'>{E(str(v.get('unit') or '') if isinstance(v, dict) else '')}</td>"
                         f"<td class='ltr'>"
                         f"{E(', '.join(map(str, v.get('sources') or [])) if isinstance(v, dict) else '')}</td></tr>"
                         for k, v in params.items()) + "</table>")
    summary_path = run_dir / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
    parts += _statistics(manifest, summary, lang)
    for sc in manifest.get("scenarios") or []:
        cited += [str(s) for s in sc.get("sources") or []]
    notes = [] if gba else [(name, (run_dir / name).read_text(encoding="utf-8")) for name in NOTE_FILES
                            if (run_dir / name).exists()]
    notes += list((extra_markdown or {}).items())
    if gba:
        parts.append(f"<p class='note'>{E(T('report.gba_notes_left_out'))}</p>")
    if notes and T("report.notes_english"):
        parts.append(f"<p class='note'>{E(T('report.notes_english'))}</p>")
    for title, md in notes:
        parts.append(f"<div class='source' lang='en' dir='ltr'><h2>{E(title)}</h2>"
                     + markdown_to_html(_strip_label_line(md)) + "</div>")
    pngs = sorted(p for p in run_dir.glob("*.png") if not gba or any(fnmatch(p.name, f) for f in RESULT_FIGURES))
    if pngs and "classification" not in manifest:
        parts.append(f"<p><i>{E(T('report.old_figures'))}</i></p>")
    if pngs and T("report.figures_english"):
        parts.append(f"<p class='note'>{E(T('report.figures_english'))}</p>")
    for png in pngs:
        data = base64.b64encode(png.read_bytes()).decode("ascii")
        parts.append(f"<h3 class='ltr'>{E(png.name)}</h3><img alt='{E(png.name)}' src='data:image/png;base64,{data}'>")
    drawn = _drawn_figures(run_dir, manifest, summary, [p.name for p in run_dir.glob("*.png")])
    if drawn:
        parts.append(f"<p class='note'>{E(T('report.figures_drawn'))}</p>")
    for name, png_bytes in drawn:
        data = base64.b64encode(png_bytes).decode("ascii")
        parts.append(f"<h3 class='ltr'>{E(name)}</h3><img alt='{E(name)}' data-drawn='1' "
                     f"src='data:image/png;base64,{data}'>")
    cited = list(dict.fromkeys(cited))
    if cited:
        S = "report.source_columns."
        refs = references or {}
        parts.append(f"<h2>{E(T('report.sources'))}</h2><table class='sources'><tr><th>{E(T(S + 'id'))}</th>"
                     f"<th>{E(T(S + 'document'))}</th><th>{E(T(S + 'check'))}</th></tr>" + "".join(
                         f"<tr data-ref='{E(i)}'><td class='ltr'><code>{E(i)}</code></td>"
                         f"<td class='source'>{E((refs.get(i) or {}).get('title') or T('report.source_unknown'))}</td>"
                         f"<td class='ltr'>{E((refs.get(i) or {}).get('check') or '')}</td></tr>" for i in cited)
                     + f"</table><p class='note'>{E(T('report.sources_note'))}</p>")
    parts.append(f"<h2>{E(T('report.limitations'))}</h2><ul class='run-limitations'>"
                 + "".join(f"<li>{E(text)}</li>" for text in run_limitations(manifest, summary, lang)) + "</ul><ul>"
                 + "".join(f"<li>{E(text)}</li>" for text in limitations(lang)) + "</ul>")
    parts.append(f"<div class='label'>{E(label)}<span>{E(detail)}</span></div></body></html>")
    return "\n".join(parts)
