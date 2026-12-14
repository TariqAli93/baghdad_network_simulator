"""The workspace's design actions as functions of a configuration (no UI code).

Moved out of the legacy page (app/views/workspace.py; docs/web-studio/legacy-parity.md, "Logic in UI to move into
bns") so that the Simulation Studio and the legacy page share one definition of each action:

    template / apply_template   the new-station template (the research baseline, then the experiment's own values)
                                and "apply to all": power, sectors, bearing and downtilt on every station and on
                                each of its own carriers, the antenna on the mast of each roof (roof + mast)
    rule_stations               "place on N rule roofs": the first N roofs of the site rule (ws.rule_candidates, with
                                the rule's spacing) as stations S1..SN
    change_dataset              another dataset of the area: stations re-bound to the same buildings (ws.rebind),
                                those whose building is missing dropped; another area takes no station with it
    reset_carriers              the five presets again: added carriers leave the experiment and its stations,
                                edited ones return to their preset (stations follow)
    reset_to_baseline           the research baseline: the configuration files' baseline values, the standard
                                profile on the CPU, the five presets, every station with the baseline values
    as_candidate_6g             "duplicate as candidate 6G": the same stations on the two candidate 6G presets
    edit_station_carrier        one value of one of a station's carriers (its carriers become its own, as the
                                inspector shows them); own_carriers, one_set
    traced_per_station          the traced k/n of every station on every carrier (cache entries of its sector jobs)

Mixed networks (docs/assumptions.md section 11): a station with its own carriers keeps an explicit list in every
action here; it never falls back to every selected carrier.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, datetime
from pathlib import Path

from bns.app import carriers as ca
from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.simulation import experiment as ex

TEMPLATE_FIELDS = tuple(f.name for f in fields(ws.StationTemplate))
CARRIER_FIELDS = ("enabled", "tx_power_dbm", "pattern", "sectors", "azimuth_deg", "downtilt_deg")
CANDIDATE_6G_PREFIX = "c6g"            # configs/scenarios.yaml: the candidate 6G presets (c6g_8000, c6g_15000)


# ---------------------------------------------------------------- the new-station template
def template(ctx: ws.Context, values: dict | None) -> ws.StationTemplate:
    """The values a new station takes: the research baseline (StationTemplate.baseline), then the experiment's own
    template values (unknown keys ignored)."""
    own = {k: v for k, v in (values or {}).items() if k in TEMPLATE_FIELDS}
    return ws.StationTemplate(**{**asdict(ws.StationTemplate.baseline(ctx)), **own})


def on_mast(station: ws.Station, mast_height_m: float) -> ws.Station:
    """A rooftop station with its antenna on a mast of this height (roof + mast); a hypothetical station keeps its
    antenna height above ground."""
    if station.mount != ws.ROOFTOP or station.roof_height_m is None:
        return station
    return replace(station, antenna_height_m=float(station.roof_height_m) + float(mast_height_m))


def apply_template(stations: list[ws.Station], tp: ws.StationTemplate) -> list[ws.Station]:
    """"Apply to all": the template's power, sectors, sector-1 bearing and downtilt on every station (and on each of
    its own carriers), its mast on every roof. The antenna pattern is not part of it (as on the legacy page)."""
    values = {"tx_power_dbm": tp.tx_power_dbm, "sectors": tp.sectors, "azimuth_deg": tp.azimuth_deg,
              "downtilt_deg": tp.downtilt_deg}
    return [replace(on_mast(s, tp.mast_height_m), **values,
                    carriers=None if s.carriers is None else tuple(replace(e, **values) for e in s.carriers))
            for s in stations]


# ---------------------------------------------------------------- rule roofs
def rule_stations(ctx: ws.Context, tp: ws.StationTemplate, count: int) -> list[ws.Station]:
    """Stations S1..SN on the first `count` roofs the site rule accepts (tallest first, with its spacing); fewer when
    the rule gives fewer."""
    if int(count) < 1:
        raise ValueError("At least one rule roof must be asked for.")
    return [ws.from_candidate(ctx, c, tp, f"S{i + 1}") for i, c in enumerate(ws.rule_candidates(ctx)[:int(count)])]


# ---------------------------------------------------------------- dataset
@dataclass
class DatasetChange:
    experiment: xp.Experiment
    dropped: list[str]              # stations whose building is not in the new dataset (or is a monument there)
    cleared: list[str]              # stations of another area: they do not belong to the new one


def change_dataset(root: Path, experiment: xp.Experiment, area: str, variant: str,
                   context=xp.context) -> DatasetChange:
    """The configuration on another dataset: a rooftop station keeps its mast on the roof of the same building there
    (its new height and category, ws.rebind); one whose building is missing is dropped. Another area takes no station
    with it. `context(root, experiment)` loads the new dataset's context (bns.app.experiments.context)."""
    moved = replace(experiment, area=area, variant=variant)
    stations = xp.stations(experiment)
    cleared = []
    if area != experiment.area:
        cleared, stations = [s.station_id for s in stations], []
    ctx = context(root, moved)
    kept, dropped = ws.rebind(ctx, stations, template(ctx, experiment.template))
    return DatasetChange(replace(moved, stations=[asdict(s) for s in kept]), list(dropped), cleared)


def synthetic_percent(ctx: ws.Context) -> float | None:
    """The share of synthetic heights of the dataset (its quality report), or None when it records none."""
    value = (((ctx.exp.quality or {}).get("height_model") or {}).get("synthetic") or {}).get("synthetic_percent")
    return None if value is None else float(value)


# ---------------------------------------------------------------- resets
def reset_carriers(root: Path, carriers: list[dict], stations: list[ws.Station]) -> tuple[list[dict], list[ws.Station]]:
    """The five presets again, each with its selection flag: added carriers leave the experiment and the stations'
    own lists, an edited preset returns to its preset id (stations follow)."""
    selected = {c["preset"]: c.get("selected", True) for c in carriers if not c.get("added")}
    out = list(stations)
    for c in carriers:
        out = ws.without_carrier(out, c["id"]) if c.get("added") else ws.rename_carrier(out, c["id"], c["preset"])
    return [{**c, "selected": selected.get(c["id"], True)} for c in ca.presets(root)], out


def reset_to_baseline(root: Path, experiment: xp.Experiment, context=xp.context) -> xp.Experiment:
    """The research baseline (the configuration files' baseline values, bns.simulation.experiment.baseline_values):
    standard profile on the CPU with its cell size and rays, the baseline receiver height, radio values and new-station
    template, the five presets all selected, and every station with the baseline power, pattern, sectors, bearing 0 and
    downtilt, its antenna on the baseline mast of its roof. Stations keep their place and on/off state. A station with
    its own carriers keeps its own list (edited presets back to their preset, added carriers removed), each with the
    baseline values. `context(root, experiment)` loads the standard profile's context."""
    base = ex.baseline_values(root, "standard")
    carriers, stations = reset_carriers(root, experiment.carriers or [], xp.stations(experiment))
    out = replace(experiment, profile="standard", backend="cpu", cell_size_m=float(base["cell_size_m"]),
                  rays_per_site=int(base["rays_per_site"]), rx_height_m=float(base["rx_height_m"]),
                  carriers=[{**c, "selected": True} for c in carriers])
    ctx = context(root, out)
    tp = ws.StationTemplate.baseline(ctx)
    values = {"tx_power_dbm": tp.tx_power_dbm, "pattern": tp.pattern, "sectors": tp.sectors, "azimuth_deg": 0.0,
              "downtilt_deg": tp.downtilt_deg}
    reset = [replace(on_mast(s, tp.mast_height_m), **values,
                     carriers=None if s.carriers is None else tuple(replace(e, **values) for e in s.carriers))
             for s in stations]
    return replace(out, radio=asdict(ws.RadioSettings.baseline(ctx)), template=asdict(tp),
                   stations=[asdict(s) for s in reset])


# ---------------------------------------------------------------- candidate 6G
REFERENCE_5G = ("nr_3500",)         # the 5G mid-band preset a candidate 6G copy keeps (evidence.MID_BAND_5G)
def is_candidate_6g(carrier: dict) -> bool:
    """A carrier of a candidate 6G preset (configs/scenarios.yaml ids start with c6g): a research assumption, never an
    allocated band."""
    return str(carrier.get("preset", carrier.get("id", ""))).startswith(CANDIDATE_6G_PREFIX)


def as_candidate_6g(root: Path, experiment: xp.Experiment, name: str) -> xp.Experiment:
    """"Duplicate as candidate 6G": a new experiment with the same stations on the two candidate 6G presets and, as the
    reference they are compared with, the 5G mid-band preset (REFERENCE_5G; the five presets, those three selected).
    The 5G reference lets the run give the site-reuse indicator (bns.app.evidence.site_reuse: the same stations on
    nr_3500 and a candidate 6G carrier). The bands do not overlap, so the 5G carrier adds no interference to the 6G
    results (bns.simulation.network.spectral_overlap). A station with its own carriers transmits on exactly these
    three, with the values of its first carrier that is on (ws.with_carriers)."""
    presets = ca.presets(root)
    six = [c["id"] for c in presets if is_candidate_6g(c)]
    keep = [c["id"] for c in presets if c["id"] in REFERENCE_5G] + six
    stations = [s if s.carriers is None else ws.with_carriers(s, keep) for s in xp.stations(experiment)]
    now = datetime.now(UTC).isoformat(timespec="seconds")
    return replace(experiment, experiment_id=xp.new_id(name), name=name, created_utc=now, modified_utc=now,
                   origin={"duplicated_from": experiment.experiment_id},
                   carriers=[{**c, "selected": c["id"] in keep} for c in presets],
                   stations=[asdict(s) for s in stations])


# ---------------------------------------------------------------- one station's carriers
def _value(field: str, value):
    if field == "enabled":
        if not isinstance(value, bool):
            raise ValueError("enabled must be true or false.")
        return value
    if field == "pattern":
        if not isinstance(value, str):
            raise ValueError("pattern must be text.")
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number.")
    if field == "sectors":
        if float(value) != int(value):
            raise ValueError("sectors must be a whole number.")
        return int(value)
    return float(value) % 360.0 if field == "azimuth_deg" else float(value)


def listed_carriers(station: ws.Station, carriers: list[dict]) -> tuple[list[str], list[str]]:
    """(listed, selected): the carriers the inspector shows for a station (the experiment's selected carriers, then any
    of its own not among them) and the experiment's selected carriers."""
    selected = [c["id"] for c in carriers if c.get("selected", True)]
    return list(dict.fromkeys(selected + [e.carrier_id for e in station.carriers or ()])), selected


def own_carriers(station: ws.Station, listed: list[str], selected: list[str]) -> ws.Station:
    """The station's carriers become its own, as the inspector shows them: every listed carrier, on where it
    transmitted (every selected one). A station that has its own carriers is returned unchanged."""
    if station.carriers is not None:
        return station
    return replace(station, carriers=tuple(ws.new_carrier(station, c, enabled=c in selected) for c in listed))


def edit_station_carrier(station: ws.Station, listed: list[str], selected: list[str], carrier_id: str, field: str,
                         value) -> ws.Station:
    """One value of one of the station's carriers. `listed`: the carriers the inspector shows for it (the selected
    carriers and any of its own); `selected`: the experiment's selected carriers. A station on every selected carrier
    first gets its own carriers (own_carriers); a listed carrier missing from its own list is added switched off, then
    edited. A bearing is taken modulo 360°; an isotropic antenna has one sector."""
    if field not in CARRIER_FIELDS:
        raise ValueError(f"{field!r} is not a value of a station's carrier ({', '.join(CARRIER_FIELDS)}).")
    if carrier_id not in listed:
        raise ValueError(f"{carrier_id} is not shown for {station.station_id}.")
    value = _value(field, value)
    entries = list(own_carriers(station, listed, selected).carriers)
    if not any(e.carrier_id == carrier_id for e in entries):
        entries.append(ws.new_carrier(station, carrier_id, enabled=False))
    out = []
    for e in entries:
        if e.carrier_id == carrier_id:
            e = replace(e, **{field: value})
            if e.pattern == "iso":
                e = replace(e, sectors=1)
        out.append(e)
    return replace(station, carriers=tuple(out))


def one_set(station: ws.Station) -> ws.Station:
    """One set of values on every selected carrier again: the values of its first own carrier that is on (none on:
    the station's own values)."""
    if station.carriers is None:
        return station
    first = next((e for e in station.carriers if e.enabled), None)
    values = {} if first is None else {"tx_power_dbm": first.tx_power_dbm, "pattern": first.pattern,
                                       "sectors": first.sectors, "azimuth_deg": first.azimuth_deg,
                                       "downtilt_deg": first.downtilt_deg}
    return replace(station, carriers=None, **values)


# ---------------------------------------------------------------- traced k/n
def traced_per_station(ctx: ws.Context, stations: list[ws.Station], carriers: list[dict],
                       cache) -> dict[str, dict[str, tuple[int, int]]]:
    """carrier -> station -> (cached, jobs): the station's own sector jobs on the carrier (as if switched on, so a
    station that is off shows its traces too) and how many of them the path-gain cache holds. A station not on the
    carrier has (0, 0)."""
    every = [replace(s, enabled=True) for s in stations]
    out = {}
    for c in carriers:
        counts = {s.station_id: [0, 0] for s in stations}
        for sj in ws.jobs(ctx, every, [c])[c["id"]]:
            k = counts[every[sj.station].station_id]
            k[1] += 1
            k[0] += bool(cache.has(sj.job.key()))
        out[c["id"]] = {sid: (have, n) for sid, (have, n) in counts.items()}
    return out


# ---------------------------------------------------------------- run control
def coverage_target(root: Path, experiment: xp.Experiment) -> float:
    """The coverage target a run of the experiment records (the research baseline's, configs/radio_system.yaml): what
    the workspace passes when it starts a run, and what "run again" passes too."""
    return float(ex.baseline_values(root, xp.base_profile(experiment))["coverage_target"])


# ---------------------------------------------------------------- what the Studio shows with a result
LANGS = ("ar", "en")


def limitation_texts(exp) -> list[dict]:
    """The scientific limitations of a run of this experiment (bns.simulation.experiment.limitation_items) worded in
    both languages as the legacy page words them (the area's role translated); the deviations item is left out (the
    deviations are listed one by one, deviation_texts). [{key, values, ar, en}]."""
    from bns import i18n

    out = []
    for key, values in ex.limitation_items(exp):
        if key == "limitations.deviations":
            continue
        texts = {}
        for lang in LANGS:
            v = dict(values)
            if "role" in v:
                v["role"] = i18n.translate(lang, f"common.area_role.{v['role']}")
            texts[lang] = i18n.translate(lang, key, **v)
        out.append({"key": key, "values": dict(values), **texts})
    return out


def deviation_texts(deviations) -> list[dict]:
    """Recorded deviations (English, as the classification records them) worded in both languages
    (bns.i18n.deviation_text); every one of them, in order. [{text, ar, en}]."""
    from bns import i18n

    tr = {lang: i18n.translator(lang) for lang in LANGS}
    return [{"text": d, **{lang: i18n.deviation_text(tr[lang], d) for lang in LANGS}} for d in deviations]


def serving_share_per_station(serving, outdoor, station_ids: list[str]) -> dict[str, float]:
    """The share of outdoor cells each station serves (a serving-station layer: index into station_ids, -1 none), for
    the stations that serve any (app/views/workspace.py, the generations table)."""
    import numpy as np

    served = np.asarray(serving)[np.asarray(outdoor, dtype=bool)]
    if served.size == 0:
        return {}
    return {sid: float((served == i).mean()) for i, sid in enumerate(station_ids) if (served == i).any()}


def height_display(building) -> str:
    """The height category a building is shown with: synthetic for a placeholder height from a height model (the
    Synthetic Urban Model), else its category (observed / estimated / placeholder)."""
    from bns.app.area_statistics import display_category

    return display_category({"height_category": building.height.category, "height_source": building.height.source})


# ---------------------------------------------------------------- WRC-27 band check (A6): a warning, never an error
def spectrum_warnings(root: Path, carriers: list[dict]) -> list[dict]:
    """Candidate 6G carriers (is_candidate_6g: their preset, also when customised) whose channel does not lie in one
    band under study for IMT in Region 1 at WRC-27 (bns.app.spectrum.wrc27_check, configs/spectrum.yaml, ITU-RES256).
    Each is a warning (code carrier_outside_wrc27) with the channel, the nearest band and the source; never a refusal:
    the candidate 6G scenarios are research assumptions and a study is not an allocation."""
    from bns.app import spectrum

    out = []
    for c in carriers:
        if not is_candidate_6g(c):
            continue
        r = spectrum.wrc27_check(root, float(c["frequency_hz"]), float(c["bandwidth_hz"]))
        if r["inside"]:
            continue
        out.append({"code": "carrier_outside_wrc27", "severity": "warning", "carrier": c["id"],
                    "values": {"channel_hz": list(r["channel_hz"]), "nearest": dict(r["nearest"]),
                               "region": r["region"], "source": r["source"]}})
    return out


# ---------------------------------------------------------------- sensitivity templates (A13)
SENSITIVITY_SOURCES = {"rain_rate_mm_h": "configs/atmosphere.yaml"}


def sensitivity_templates(root: Path) -> list[dict]:
    """The sensitivity experiments the core records values for: the rain cases of configs/atmosphere.yaml (each with its
    label, approval state and source; rain is a sensitivity dimension of bns.analysis.classification). Nothing else is
    offered: the other sensitivity dimensions (threshold, target, load) have no recorded case values, and a
    height-model variant is a dataset (chosen in the dataset section, classified by its dataset)."""
    from bns.propagation import atmosphere as atm

    _, cases = atm.load_conditions(Path(root) / "configs" / "atmosphere.yaml")
    return [{"id": f"rain_rate_mm_h:{c['conditions'].rain_rate_mm_h:g}", "dimension": "rain",
             "parameter": "rain_rate_mm_h", "value": float(c["conditions"].rain_rate_mm_h), "label": c["label"],
             "approved": bool(c["approved"]), "source": c["source"],
             "recorded_in": SENSITIVITY_SOURCES["rain_rate_mm_h"]}
            for c in cases]


def sensitivity_experiment(experiment: xp.Experiment, template: dict) -> xp.Experiment:
    """The experiment with exactly the template's one value changed (its radio value) and the template recorded in its
    origin; ws.classify then makes it a Sensitivity Analysis (the value is a sensitivity dimension). Refused for a
    parameter that is not a recorded sensitivity dimension."""
    from bns.analysis import classification

    param = template.get("parameter")
    if param not in SENSITIVITY_SOURCES or param not in classification.SENSITIVITY_KEYS:
        raise ValueError(f"{param!r} is not a recorded sensitivity dimension.")
    return replace(experiment, radio={**(experiment.radio or {}), param: float(template["value"])},
                   origin={"template": str(template["id"])})


# ---------------------------------------------------------------- the open-ground antenna height
def hypothetical_height_limit(ctx: ws.Context) -> float | None:
    """The highest antenna above open ground a design may give (a hypothetical station): the scene's vertical extent,
    i.e. its tallest building (heights above the flat ground). The radio system defines no range for an antenna above
    open ground (configs/radio_system.yaml bounds only the mast above a roof), so the scene is the only recorded bound;
    None for a scene without buildings."""
    heights = [float(b.height.height_m) for b in ctx.exp.buildings]
    return max(heights) if heights else None
