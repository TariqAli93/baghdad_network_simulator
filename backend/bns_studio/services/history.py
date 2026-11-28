"""The Projects screen's history and research status (legacy app/views/history.py and app/views/research_status.py),
read from the core. Nothing scientific is computed here.

    research status   bns.app.research_status.status (the study district and its dataset, the configuration and
                      validation state from bns.analysis.readiness, the readiness indicators, the limitations), with
                      the legacy wording of every text from bns.i18n in the requested language; recomputed at most
                      every TTL_SECONDS (the indicators read the dataset, convergence and MATLAB records)
    script runs       the background runs of the former Run Simulation page (bns.app.control: scripts/run_multi_site.py
                      in outputs/app_runs/<id>/), with their state and log tail; workspace runs are the job API's
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from bns import i18n
from bns.app import control
from bns.app import research_status as rs
from bns_studio.errors import ApiError

TTL_SECONDS = 60.0
SCRIPT_RUNS = 5                        # the legacy History lists the five newest
_CACHE: dict[tuple, tuple[float, rs.ResearchStatus]] = {}
_LOCK = threading.Lock()


def _status(root: Path) -> rs.ResearchStatus:
    key = (str(root),)
    now = time.monotonic()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit is not None and now - hit[0] < TTL_SECONDS:
            return hit[1]
    value = rs.status(root)
    with _LOCK:
        _CACHE[key] = (now, value)
    return value


def research_status(root: Path, lang: str) -> dict:
    s = _status(root)
    tr = i18n.translator(lang)
    ds = s.dataset
    if s.dataset_state == "missing":
        dataset_text = tr("dashboard.status.dataset_missing")
    elif s.dataset_state == "synthetic":
        dataset_text = tr("dashboard.status.dataset_synthetic", pct=float(ds["synthetic_percent"]),
                          documented=ds.get("documented", 0))
    else:
        dataset_text = tr("dashboard.status.dataset_plain", documented=ds.get("documented", 0),
                          buildings=ds.get("buildings", 0))
    name = s.area.get("name", "")
    from bns.analysis import readiness

    return {
        "area": {**{k: s.area.get(k) for k in ("name", "role", "variant", "receiver_area_m")},
                 "label": tr(f"study_area.names.{name}") if tr.has(f"study_area.names.{name}") else name},
        "dataset": {"state": s.dataset_state, "text": dataset_text,
                    **{k: ds.get(k) for k in ("available", "buildings", "documented", "synthetic", "synthetic_percent",
                                              "plain_placeholders", "fit_for_research", "model")}},
        "configuration": {"state": s.configuration, "baseline": s.configuration == readiness.BASELINE,
                          "text": tr("dashboard.status.configuration_baseline" if s.configuration == readiness.BASELINE
                                     else "dashboard.status.configuration_custom")},
        "validation": {"done": s.validation_done, "text": tr("dashboard.status.validation_done" if s.validation_done
                                                             else "dashboard.status.validation_text")},
        "classification_text": tr("research_status.classification_text"),
        "note": tr("dashboard.status.note"),
        "indicators": [{"id": i.id, "title": tr(f"readiness.title.{i.id}") if tr.has(f"readiness.title.{i.id}")
                        else i.title, "state": i.state, "state_text": tr(f"readiness.state.{i.state}")
                        if tr.has(f"readiness.state.{i.state}") else i.state, "detail": i.detail}
                       for i in s.indicators],
        "limitations": [{"key": k, "text": tr(f"limitations.general.{k}")} for k in s.limitations],
        "lang": tr.lang,
    }


# ---------------------------------------------------------------- script runs (bns.app.control)
def _script_state(root: Path, folder: Path) -> dict:
    """A script run's state; its log lines and error with the project's paths made relative (answers never disclose
    where the studio's files are)."""
    from bns_studio.services.design import relative

    s = control.state(folder)
    req = s.request
    return {"id": folder.name, "kind": "script", "execution": s.execution, "running": s.running,
            "title": f"{req.get('area')}/{req.get('variant')} · {req.get('profile')}",
            "started_utc": req.get("started_utc"), "progress": list(s.progress) if s.progress else None,
            "output_run": s.output.name if s.output else None,
            "error": relative(root, s.error) if s.error else None, "cancelled": s.cancelled,
            "log_tail": [relative(root, line) for line in s.log_tail]}


def script_runs(root: Path, limit: int = SCRIPT_RUNS) -> list[dict]:
    out = []
    for folder in control.history(root)[:limit]:
        try:
            out.append(_script_state(root, folder))
        except (OSError, ValueError, KeyError):        # an unreadable request: listed by name only, nothing inferred
            out.append({"id": folder.name, "kind": "script", "execution": "Unreadable", "running": False,
                        "title": folder.name, "started_utc": None, "progress": None, "output_run": None,
                        "error": "request.json unreadable", "cancelled": False, "log_tail": []})
    return out


def cancel_script_run(root: Path, run_id: str) -> dict:
    """Write the cancel file of a running script run (bns.app.control.cancel); a finished one is left as it is."""
    folder = next((f for f in control.history(root) if f.name == run_id), None)
    if folder is None:
        raise ApiError(404, "not_found", f"No background run {run_id!r}", {"id": run_id})
    s = control.state(folder)
    if not s.running:
        raise ApiError(409, "not_running", f"The background run {run_id} is not running ({s.execution}).",
                       {"id": run_id, "execution": s.execution})
    control.cancel(folder)
    return _script_state(root, folder)
