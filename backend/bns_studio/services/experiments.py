"""Writing experiments from the studio: through the core's experiment files, mirrored into the database.

Until Streamlit is retired the authoritative store of an experiment is its file (bns.app.experiments: save, save_as,
duplicate, rename, delete; the run scripts read it). Every write here:

1. checks the configuration it was based on: `base_modified_utc` (and, when given, `base_sha256` of the file, since
   the core's modification time has a resolution of one second); a file that changed since (another tab, the
   Streamlit workspace) answers 409 with the current configuration and a structured difference, never overwritten
   silently;
2. validates the configuration through the core (bns_studio.services.design.parse: Experiment.from_dict,
   Station.from_dict, bns.app.carriers rules); errors answer 422 with the core's codes;
3. writes through bns.app.experiments (atomic replace; delete moves the file to .deleted/);
4. mirrors that one experiment into the database (bns_studio.migration.importer.import_experiment, the import code,
   under the cross-process import lock; while another process imports, the mirror is deferred to the next import)
   and, in the same transaction, records an audit row with the structured difference and an `experiment.saved`
   (`experiment.deleted`) event, and drops the experiment's draft when the save supersedes it.

Writes are serialised in this process (one lock): a check and its write never interleave with another studio write.

Drafts (A9): unsaved edits kept in the `drafts` table with the modification time they started from; never read by a
run (runs use saved experiments only).
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import threading
import time
from dataclasses import asdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from bns.app import design_actions as da
from bns.app import experiments as xp
from bns.app import reopen as ro
from bns.app import results
from bns.app import workspace as ws
from bns_studio.api.common import EXPERIMENT_ID, checked, not_found, read_json
from bns_studio.database import Database
from bns_studio.database import models as m
from bns_studio.database.events import publish
from bns_studio.errors import ApiError
from bns_studio.migration import importer
from bns_studio.migration.lock import ImportBusy, import_lock
from bns_studio.services import area_lifecycle, projects
from bns_studio.services import design as dz

log = logging.getLogger("bns_studio.experiments")
WRITE_LOCK = threading.Lock()
LOCK_WAIT_SECONDS = 5.0           # a running full import of another process: wait, then defer the mirror
IGNORED = ("created_utc", "modified_utc")


# ---------------------------------------------------------------- files
SHARING_RETRIES, SHARING_PAUSE_SECONDS = 20, 0.025


def _core(fn, *args):
    """A core write (bns.app.experiments), retried briefly when Windows refuses the atomic replace because another
    request is reading the file at that moment (a sharing violation, PermissionError): readers hold it for
    milliseconds. Anything else, or a file still held after half a second, is raised."""
    for attempt in range(SHARING_RETRIES):
        try:
            return fn(*args)
        except PermissionError:
            if attempt == SHARING_RETRIES - 1:
                raise
            time.sleep(SHARING_PAUSE_SECONDS)
    raise AssertionError("unreachable")


def path(root: Path, experiment_id: str) -> Path:
    checked(experiment_id, EXPERIMENT_ID, "experiment")
    p = xp.folder(root) / f"{experiment_id}.json"
    if not p.is_file() or p.resolve().parent != xp.folder(root).resolve():
        raise not_found("experiment", experiment_id)
    return p


def current(root: Path, experiment_id: str) -> tuple[dict, str]:
    """The stored configuration and the SHA-256 of its file."""
    raw = path(root, experiment_id).read_bytes()
    return json.loads(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest()


def normalized(config: dict) -> dict:
    """The configuration as bns.app.experiments stores it: known fields only (Experiment.from_dict) and every station
    with all its fields (Station.from_dict, then its dataclass fields, as the workspace saves stations)."""
    e = xp.Experiment.from_dict(copy.deepcopy(config))
    stations = [asdict(ws.Station.from_dict(d)) for d in e.stations]
    return json.loads(json.dumps({**e.to_dict(), "stations": stations}, ensure_ascii=False))


# ---------------------------------------------------------------- structured difference
def _station_carriers(v) -> dict | None:
    return None if v is None else {c["carrier_id"]: c for c in v}


def _keyed(old: list | None, new: list | None, key: str) -> dict:
    a = {d.get(key): d for d in old or [] if isinstance(d, dict)}
    b = {d.get(key): d for d in new or [] if isinstance(d, dict)}
    out = {"added": [k for k in b if k not in a], "removed": [k for k in a if k not in b], "changed": {},
           "order": None}
    for k in (k for k in b if k in a):
        x, y = a[k], b[k]
        changes = {}
        for f in dict.fromkeys([*x, *y]):
            if f == "carriers" and key == "station_id":
                cx, cy = _station_carriers(x.get(f)), _station_carriers(y.get(f))
                if cx is None or cy is None:
                    if (cx is None) != (cy is None):
                        changes["carriers"] = ["all" if cx is None else sorted(cx), "all" if cy is None else sorted(cy)]
                    continue
                for cid in dict.fromkeys([*cx, *cy]):
                    if cid not in cy:
                        changes[f"carriers.{cid}"] = [cx[cid], None]
                    elif cid not in cx:
                        changes[f"carriers.{cid}"] = [None, cy[cid]]
                    else:
                        for g in dict.fromkeys([*cx[cid], *cy[cid]]):
                            if cx[cid].get(g) != cy[cid].get(g):
                                changes[f"carriers.{cid}.{g}"] = [cx[cid].get(g), cy[cid].get(g)]
                continue
            if x.get(f) != y.get(f):
                changes[f] = [x.get(f), y.get(f)]
        if changes:
            out["changed"][k] = changes
    common_a = [k for k in a if k in b]
    common_b = [k for k in b if k in a]
    if common_a != common_b:
        out["order"] = [common_a, common_b]
    return out


def difference(old: dict, new: dict) -> dict:
    """field -> [old, new] (nested dicts as 'radio.coverage_threshold'), stations and carriers by key (added,
    removed, changed field -> [old, new], order). A station without the `carriers` key equals one with null."""
    fields_: dict[str, list] = {}
    for k in dict.fromkeys([*old, *new]):
        if k in ("stations", "carriers") or k in IGNORED:
            continue
        a, b = old.get(k), new.get(k)
        if isinstance(a, dict) and isinstance(b, dict):
            for kk in dict.fromkeys([*a, *b]):
                if a.get(kk) != b.get(kk):
                    fields_[f"{k}.{kk}"] = [a.get(kk), b.get(kk)]
        elif a != b:
            fields_[k] = [a, b]
    return {"fields": fields_, "stations": _keyed(old.get("stations"), new.get("stations"), "station_id"),
            "carriers": _keyed(old.get("carriers"), new.get("carriers"), "id")}


def is_empty(diff: dict) -> bool:
    return not diff["fields"] and all(not (d["added"] or d["removed"] or d["changed"] or d["order"])
                                      for d in (diff["stations"], diff["carriers"]))


# ---------------------------------------------------------------- checks
def _conflict(stored: dict, sha: str, mine: dict | None) -> ApiError:
    return ApiError(409, "experiment_conflict", "The experiment was changed since this version was loaded (another "
                    "tab or the Streamlit workspace); nothing was written.",
                    {"current": stored, "modified_utc": stored.get("modified_utc"), "sha256": sha,
                     "difference": difference(stored, mine) if mine is not None else None})


def check_base(stored: dict, sha: str, base_modified_utc: str | None, base_sha256: str | None,
               mine: dict | None) -> None:
    """The file must still be the version the write was based on: its modification time AND its checksum (the core's
    time has a resolution of one second, so a change within the same second is caught by the checksum only)."""
    if base_modified_utc is None or base_sha256 is None:
        raise ApiError(428, "base_required", "A write must name the version it was based on (base_modified_utc and "
                       "base_sha256).")
    if stored.get("modified_utc") != base_modified_utc or base_sha256 != sha:
        raise _conflict(stored, sha, mine)


def require_plan_scope(db: Database, area: str, *, project_id: str | None = None,
                       experiment_id: str | None = None) -> None:
    """Project-scoped writes never target an archived/deleted area or another project's scientific key."""
    with db.session() as s:
        owner = (s.scalar(select(m.Experiment.project_id).where(m.Experiment.legacy_id == experiment_id))
                 if experiment_id else None)
        if project_id and owner and project_id != owner:
            raise ApiError(409, "experiment_not_in_project", "The experiment belongs to another project")
        scope = project_id or owner
        if scope:
            projects.require_active(projects._get(s, scope))
            area_lifecycle.require_available(s, area, scope)
        else:
            area_lifecycle.require_available(s, area)


def _valid(root: Path, config: dict) -> None:
    """Hard technical errors refuse the write (422, the core's codes); warnings never do."""
    _, errors, _ = dz.parse(root, config)
    if errors:
        raise dz.DesignError(errors)


# ---------------------------------------------------------------- mirror, audit, event
def _mirror(db: Database, root: Path, experiment_id: str, *, action: str, diff: dict | None, saved: dict | None,
            drop_draft: bool, project_id: str | None = None) -> dict:
    """import_experiment and, in its transaction, the audit row, the event and the draft removal. A failed mirror
    never undoes the file write (the file is authoritative): it is reported and the event is still recorded."""
    event_type = "experiment.deleted" if action == "delete" else "experiment.saved"
    payload = {"experiment_id": experiment_id, "action": action,
               "name": (saved or {}).get("name"), "modified_utc": (saved or {}).get("modified_utc")}
    audit = {"experiment_id": experiment_id, "action": action, "difference": diff,
             "modified_utc": (saved or {}).get("modified_utc")}

    def within(s: Session, row: m.Experiment | None, outcome: str) -> None:
        publish(s, "experiment", event_type, row.id if row is not None else experiment_id,
                revision=row.revision if row is not None else None, payload={**payload, "mirror": outcome},
                journal="experiment", audit=audit, action=action)
        if drop_draft:
            _drop_draft(s, experiment_id)

    try:
        with import_lock(db.path, wait=LOCK_WAIT_SECONDS):      # one import into the database at a time
            result = importer.import_experiment(db, root, experiment_id, within=within, project_id=project_id)
    except ImportBusy as exc:                           # another process imports: the next import mirrors the file
        result = {"id": None, "outcome": "deferred", "path": None, "message": str(exc)}
    except Exception as exc:                            # noqa: BLE001 - the write stands; the mirror is reported
        log.exception("experiment %s: database mirror failed", experiment_id)
        result = {"id": None, "outcome": "error", "path": None, "message": f"{type(exc).__name__}: {exc}"}
    if result["outcome"] in ("deferred", "error"):
        with db.session() as s:
            publish(s, "experiment", event_type, experiment_id, payload={**payload, "mirror": result["outcome"]},
                    journal="experiment", audit={**audit, "mirror_error": result["message"]}, action=action)
            if drop_draft:
                _drop_draft(s, experiment_id)
    return result


def _answer(root: Path, experiment_id: str, mirror: dict, diff: dict | None) -> dict:
    stored, sha = current(root, experiment_id)
    if mirror.get("path") and Path(mirror["path"]).is_absolute():      # an experiments folder outside the project
        mirror = {**mirror, "path": Path(mirror["path"]).name}
    return {"experiment_id": experiment_id, "config": stored, "modified_utc": stored.get("modified_utc"),
            "sha256": sha, "difference": diff, "mirror": mirror}


# ---------------------------------------------------------------- writes
def create(root: Path, db: Database, *, name: str, area: str | None = None, variant: str | None = None,
           duplicate_of: str | None = None, as_candidate_6g: bool = False, template: str | None = None,
           project_id: str | None = None) -> dict:
    """A new experiment from the research baseline (design.baseline_config), a copy of a saved one
    (bns.app.experiments.duplicate) or a copy on the two candidate 6G presets (bns.app.design_actions.as_candidate_6g:
    "duplicate as candidate 6G")."""
    if not name or not name.strip():
        raise ApiError(422, "name_required", "An experiment needs a name.")
    if as_candidate_6g and duplicate_of is None:
        raise ApiError(422, "invalid_request", "as_candidate_6g copies a saved experiment: name it in duplicate_of.")
    if template is not None and duplicate_of is not None:
        raise ApiError(422, "invalid_request", "A template starts from the research baseline, not from a copy.")
    if project_id:
        target_area = xp.load(root, duplicate_of).area if duplicate_of else area
        if not target_area:
            raise ApiError(422, "area_required", "Select an active study area")
        require_plan_scope(db, target_area, project_id=project_id)
    elif duplicate_of:
        require_plan_scope(db, xp.load(root, duplicate_of).area, experiment_id=duplicate_of)
    elif area:
        require_plan_scope(db, area)
    with WRITE_LOCK:
        if duplicate_of is not None and as_candidate_6g:
            path(root, duplicate_of)
            saved = _core(xp.save_new, root, da.as_candidate_6g(root, xp.load(root, duplicate_of), name.strip()))
            action = "duplicate"
        elif duplicate_of is not None:
            path(root, duplicate_of)
            saved = _core(xp.duplicate_new, root, duplicate_of, name.strip())
            action = "duplicate"
        elif template is not None:
            saved = _core(xp.save_new, root, dz.from_template(root, name.strip(), template, area, variant))
            action = "create"
        else:
            saved = _core(xp.save_new, root, dz.baseline_config(root, name.strip(), area, variant))
            action = "create"
        new = saved.to_dict()
        diff = difference({}, new)
        mirror = _mirror(db, root, saved.experiment_id, action=action, diff=diff, saved=new, drop_draft=False,
                         project_id=project_id)
        return _answer(root, saved.experiment_id, mirror, diff)


def save(root: Path, db: Database, experiment_id: str, config: dict, base_modified_utc: str | None,
         base_sha256: str | None = None) -> dict:
    """The full configuration over the saved one (xp.save), if the file is still the version it was based on."""
    if config.get("experiment_id") != experiment_id:
        raise ApiError(422, "experiment_id_mismatch", "The configuration names another experiment.",
                       {"experiment_id": config.get("experiment_id")})
    try:
        mine = normalized(config)
    except (TypeError, ValueError, AttributeError) as exc:
        raise dz.DesignError([dz.Issue("experiment_invalid", f"Not an experiment configuration: {exc}")]) from exc
    if base_modified_utc is None or base_sha256 is None:
        raise ApiError(428, "base_required", "A write must name the version it was based on (base_modified_utc and "
                       "base_sha256).")
    path(root, experiment_id)
    # an unknown or unsafe area is a refused configuration (422) before it is an unavailable area (409)
    _valid(root, mine)            # slow (up to a few tenths of a second cold): before the version check, never between
    require_plan_scope(db, mine.get('area', ''), experiment_id=experiment_id)
    with WRITE_LOCK:
        stored, sha = current(root, experiment_id)
        check_base(stored, sha, base_modified_utc, base_sha256, mine)
        diff = difference(stored, mine)
        e = xp.Experiment.from_dict({**mine, "created_utc": stored.get("created_utc", mine.get("created_utc", "")),
                                     "origin": mine.get("origin", stored.get("origin", {}))})
        saved = _core(xp.save, root, e).to_dict()
        mirror = _mirror(db, root, experiment_id, action="update", diff=diff, saved=saved, drop_draft=True)
        return _answer(root, experiment_id, mirror, diff)


def save_as(root: Path, db: Database, experiment_id: str, config: dict, name: str,
            project_id: str | None = None) -> dict:
    """The working configuration under a new id and name (xp.save_as; origin saved_as_from); the original stays."""
    if not name or not name.strip():
        raise ApiError(422, "name_required", "An experiment needs a name.")
    checked(experiment_id, EXPERIMENT_ID, "experiment")     # the original may have been deleted elsewhere meanwhile
    try:
        mine = normalized({**config, "experiment_id": experiment_id})
    except (TypeError, ValueError, AttributeError) as exc:
        raise dz.DesignError([dz.Issue("experiment_invalid", f"Not an experiment configuration: {exc}")]) from exc
    _valid(root, mine)                    # 422 for an unknown area before the 409 of an unavailable one
    require_plan_scope(db, mine.get('area', ''), project_id=project_id)
    with WRITE_LOCK:
        saved = _core(xp.save_as_new, root, xp.Experiment.from_dict(mine), name.strip()).to_dict()
        diff = difference({}, saved)
        mirror = _mirror(db, root, saved["experiment_id"], action="save_as", diff=diff, saved=saved, drop_draft=False,
                         project_id=project_id)
        return _answer(root, saved["experiment_id"], mirror, diff)


def rename(root: Path, db: Database, experiment_id: str, name: str, base_modified_utc: str | None,
           base_sha256: str | None = None) -> dict:
    if not name or not name.strip():
        raise ApiError(422, "name_required", "An experiment needs a name.")
    with WRITE_LOCK:
        stored, sha = current(root, experiment_id)
        check_base(stored, sha, base_modified_utc, base_sha256, {**stored, "name": name.strip()})
        saved = _core(xp.rename, root, experiment_id, name.strip()).to_dict()
        diff = difference(stored, saved)
        mirror = _mirror(db, root, experiment_id, action="rename", diff=diff, saved=saved, drop_draft=False)
        return _answer(root, experiment_id, mirror, diff)


def delete(root: Path, db: Database, experiment_id: str, base_modified_utc: str | None = None,
           base_sha256: str | None = None) -> dict:
    """Move the file to .deleted/ (xp.delete, recoverable); the database row is marked deleted; runs stay."""
    with WRITE_LOCK:
        stored, sha = current(root, experiment_id)
        if base_modified_utc is not None:
            check_base(stored, sha, base_modified_utc, base_sha256, None)
        _core(xp.delete, root, experiment_id)
        mirror = _mirror(db, root, experiment_id, action="delete", diff=None, saved=stored, drop_draft=True)
        found = importer._experiment_file(Path(root), experiment_id)
        return {"experiment_id": experiment_id, "deleted": True,
                "moved_to": f".deleted/{found[0].name}" if found and found[1] else None,      # never an absolute path
                "mirror": {**mirror, "path": Path(mirror["path"]).name if mirror.get("path")
                           and Path(mirror["path"]).is_absolute() else mirror.get("path")}}


# ---------------------------------------------------------------- drafts
def _drop_draft(s: Session, experiment_id: str) -> None:
    row = s.scalar(select(m.Draft).where(m.Draft.experiment_legacy_id == experiment_id))
    if row is not None:
        s.delete(row)


def _draft_out(row: m.Draft) -> dict:
    return {"experiment_id": row.experiment_legacy_id, "base_modified_utc": row.base_modified_utc,
            "base_sha256": row.payload.get("base_sha256"), "config": row.payload.get("config", {}),
            "updated_at": row.updated_at, "revision": row.revision}


def put_draft(root: Path, db: Database, experiment_id: str, config: dict, base_modified_utc: str | None,
              base_sha256: str | None = None) -> dict:
    """Keep the unsaved edits of an experiment: ONE draft per experiment (the last tab that autosaved wins; a save in
    any tab drops it). A draft must start from the saved file as it is now: one based on an older version (a draft
    request still in flight after a save, or a tab that did not see another tab's save) is refused (409
    draft_outdated), so a stale draft is never recreated."""
    if base_modified_utc is None:
        raise ApiError(428, "base_required", "A draft must name the saved version it started from.")
    if config.get("experiment_id") != experiment_id:
        raise ApiError(422, "experiment_id_mismatch", "The draft names another experiment.")
    with WRITE_LOCK:
        stored, sha = current(root, experiment_id)
        if stored.get("modified_utc") != base_modified_utc or (base_sha256 is not None and base_sha256 != sha):
            raise ApiError(409, "draft_outdated", "The draft starts from an older version than the saved experiment.",
                           {"modified_utc": stored.get("modified_utc"), "sha256": sha})
        with db.session() as s:
            row = s.scalar(select(m.Draft).where(m.Draft.experiment_legacy_id == experiment_id))
            payload = {"config": config, "base_sha256": base_sha256}
            if row is None:
                row = m.Draft(experiment_legacy_id=experiment_id, base_modified_utc=base_modified_utc, payload=payload)
                s.add(row)
            else:
                row.base_modified_utc, row.payload = base_modified_utc, payload
            s.flush()
            return _draft_out(row)


def get_draft(db: Database, experiment_id: str) -> dict | None:
    checked(experiment_id, EXPERIMENT_ID, "experiment")
    with db.session() as s:
        row = s.scalar(select(m.Draft).where(m.Draft.experiment_legacy_id == experiment_id))
        return _draft_out(row) if row is not None else None


def delete_draft(db: Database, experiment_id: str) -> bool:
    checked(experiment_id, EXPERIMENT_ID, "experiment")
    with db.session() as s:
        row = s.scalar(select(m.Draft).where(m.Draft.experiment_legacy_id == experiment_id))
        if row is None:
            return False
        s.delete(row)
        return True


# ---------------------------------------------------------------- carrier edits (bns.app.carriers)
def _stations(config: dict) -> list[ws.Station]:
    return [ws.Station.from_dict(d) for d in config.get("stations") or []]


def _as_dicts(stations: list[ws.Station]) -> list[dict]:
    return json.loads(json.dumps([asdict(s) for s in stations], ensure_ascii=False))


def carrier_edit(root: Path, config: dict, op: str, *, carrier_id: str | None = None, preset: str | None = None,
                 frequency_hz: float | None = None, bandwidth_hz: float | None = None) -> dict:
    """The workspace's carrier actions on a configuration, by the core's rules (refusals: CarrierError codes):

    customize        one carrier with another frequency and/or bandwidth (ca.customize); stations follow its new id
    equal_bandwidth  every carrier with the same bandwidth (ca.equal_bandwidth); stations follow
    add              a carrier derived from a preset (ca.add)
    remove           an added carrier (ca.remove; ws.without_carrier)
    reset            the five presets again: added carriers leave the experiment and its stations, edited ones return

    Returns {carriers, stations}; nothing is saved."""
    from bns.app import carriers as ca

    try:
        e = xp.Experiment.from_dict(copy.deepcopy(config))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ApiError(422, "experiment_invalid", f"Not an experiment configuration: {exc}") from exc
    issues = dz.dataset_issues(root, e.area, e.variant) + dz.structure_issues(e)
    if issues:
        raise dz.DesignError(issues)
    try:
        stations = _stations(config)
    except (TypeError, ValueError, AttributeError) as exc:
        raise ApiError(422, "experiment_invalid", f"Not an experiment configuration: {exc}") from exc
    rows = dz.carriers_of(root, e)
    try:
        ctx = dz.context(root, e)
    except ApiError:
        raise
    except Exception as exc:                            # noqa: BLE001 - a technical problem stops the edit
        raise ApiError(422, "experiment_unavailable", dz.relative(root, str(exc))) from exc
    scene = ctx.exp.scene_dir
    patterns = dz.patterns_in_use(stations, (e.template or {}).get("pattern")
                                  or ws.StationTemplate.baseline(ctx).pattern)

    def follow(old: list[dict], new: list[dict]) -> list[ws.Station]:
        ids = [c["id"] for c in new]
        dup = next((i for i in ids if ids.count(i) > 1), None)
        if dup is not None:
            raise ApiError(422, "carrier_duplicate", f"{dup} is already a carrier of the experiment.", {"id": dup})
        out = stations
        for a, b in zip(old, new, strict=True):
            if a["id"] != b["id"]:
                out = ws.rename_carrier(out, a["id"], b["id"])
        return out

    try:
        if op == "customize":
            i = next((k for k, c in enumerate(rows) if c["id"] == carrier_id), None)
            if i is None:
                raise ApiError(404, "not_found", f"No carrier {carrier_id!r}", {"carrier": carrier_id})
            row = rows[i]
            new_row = {**ca.customize(row, frequency_hz=float(frequency_hz if frequency_hz is not None
                                                                else row["frequency_hz"]),
                                      bandwidth_hz=float(bandwidth_hz if bandwidth_hz is not None
                                                         else row["bandwidth_hz"]), scene_dir=scene,
                                      patterns=patterns),
                       "selected": row.get("selected", True), **({"added": True} if row.get("added") else {})}
            new = [*rows[:i], new_row, *rows[i + 1:]]
            stations = follow(rows, new)
        elif op == "equal_bandwidth":
            same = ca.equal_bandwidth(rows, float(bandwidth_hz), scene, patterns)
            new = [{**c, "selected": old.get("selected", True), **({"added": True} if old.get("added") else {})}
                   for c, old in zip(same, rows, strict=True)]
            stations = follow(rows, new)
        elif op == "add":
            new = ca.add(rows, ca.preset(root, preset), frequency_hz=float(frequency_hz),
                         bandwidth_hz=float(bandwidth_hz), scene_dir=scene, patterns=patterns)
        elif op == "remove":
            new = ca.remove(rows, carrier_id)
            stations = ws.without_carrier(stations, carrier_id)
        elif op == "reset":
            new, stations = da.reset_carriers(root, rows, stations)
        else:
            raise ApiError(422, "invalid_request", f"Unknown carrier operation {op!r}")
    except ca.CarrierError as exc:
        raise ApiError(422, f"carrier_{exc.code}", str(exc), {"code": exc.code, **exc.values}) from exc
    except StopIteration as exc:
        raise ApiError(404, "not_found", f"No preset {preset!r}", {"preset": preset}) from exc
    except (TypeError, ValueError) as exc:
        raise ApiError(422, "invalid_request", str(exc)) from exc
    return {"carriers": json.loads(json.dumps(new, ensure_ascii=False)), "stations": _as_dicts(stations)}


# ---------------------------------------------------------------- a saved run opened as an experiment
def saved_run(root: Path, run_id: str) -> results.Run:
    """A run folder with a manifest, as recorded (its summary when it has one; the invalidation reason)."""
    from bns_studio.api import runs as runs_api

    folder = runs_api.run_folder(Path(root), run_id)          # an exact run key under outputs/runs/<mode>/ only
    manifest = copy.deepcopy(read_json(folder / "manifest.json"))
    summary = copy.deepcopy(read_json(folder / "summary.json")) if (folder / "summary.json").is_file() else {}
    return results.Run(folder, manifest, summary, results.invalidated(root).get(manifest.get("run_id", folder.name)))


def _refused(root: Path, exc: ro.Refused, run_id: str) -> ApiError:
    return ApiError(422, "reopen_refused", dz.relative(root, str(exc)),
                    {"run_id": run_id, "code": exc.code,
                     **{k: dz.relative(root, v) if isinstance(v, str) else v for k, v in exc.values.items()}})


def reopen_check(root: Path, run_id: str) -> dict:
    """Whether the run opens as an experiment (bns.app.reopen.from_run, nothing written): the check, or the refusal."""
    run = saved_run(root, run_id)
    try:
        e, found = ro.from_run(root, run, "check", context=dz.context)
    except ro.Refused as exc:
        return {"run_id": run_id, "reopenable": False, "code": exc.code, "reason": dz.relative(root, str(exc)),
                "values": {k: dz.relative(root, v) if isinstance(v, str) else v for k, v in exc.values.items()},
                "check": None, "area": None, "variant": None, "invalid_reason": run.invalid, "classification": None}
    # the reopened design's own classification (bns), with its recorded or today's radio values; the run keeps its own
    d, _, _ = dz.parse(root, e.to_dict())
    classification = dz.run_classification(d, [c["id"] for c in d.selected])[0] if d is not None else None
    return {"run_id": run_id, "reopenable": True, "code": None, "reason": None, "values": {}, "check": found,
            "area": e.area, "variant": e.variant, "invalid_reason": run.invalid, "classification": classification}


def from_run(root: Path, db: Database, run_id: str, name: str) -> dict:
    """A new experiment holding the run's design (bns.app.reopen.from_run: its job keys reproduce the run's exactly,
    else 422 reopen_refused with the core's code), saved through bns.app.experiments and mirrored."""
    if not name or not name.strip():
        raise ApiError(422, "name_required", "An experiment needs a name.")
    run = saved_run(root, run_id)
    try:
        e, found = ro.from_run(root, run, name.strip(), context=dz.context)
    except ro.Refused as exc:
        raise _refused(root, exc, run_id) from exc
    _valid(root, e.to_dict())
    with WRITE_LOCK:
        saved = _core(xp.save_new, root, e)
        new = saved.to_dict()
        diff = difference({}, new)
        mirror = _mirror(db, root, saved.experiment_id, action="create", diff=diff, saved=new, drop_draft=False)
        return {**_answer(root, saved.experiment_id, mirror, diff), "reopen": found}


def first_run(root: Path, area: str, variant: str) -> dict:
    """The run the workspace opens on first start (bns.app.reopen.first_run) and whether it opens as an experiment."""
    run = ro.first_run(results.list_runs(root), area, variant)
    if run is None:
        return {"run_id": None, "reopenable": False, "code": None, "reason": None, "values": {}}
    found = reopen_check(root, run.path.name)
    return {"run_id": run.path.name, "reopenable": found["reopenable"], "code": found["code"],
            "reason": found["reason"], "values": found["values"]}
