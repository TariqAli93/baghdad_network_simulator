"""Copy an installation from the repository's legacy layout into a workspace folder (bns.storage), losing nothing.

    python -m bns_studio.migration.workspace plan    --target DIR [--source ROOT] [--report FILE]
    python -m bns_studio.migration.workspace migrate --target DIR [--source ROOT] --confirm
    python -m bns_studio.migration.workspace verify  --target DIR [--source ROOT]
    python -m bns_studio.migration.workspace status  --target DIR

`plan` is a dry run: it reads the source and the target and writes nothing (the report goes to stdout, or to
--report). `migrate` (only with --confirm, with no studio server, job or import using the source database):

1. backup   an online copy of the source database, integrity-checked and compared table by table, and a copy of
            configs/study_area.yaml, into <target>/studio/backups/pre-workspace-migration-<UTC>/;
2. files    every user file is copied (temporary name, SHA-256 checked, then renamed); a target file that already
            holds the same bytes counts as copied (a rerun continues where the last one stopped); a target file
            with other bytes is a conflict: nothing is overwritten and the migration stops before the database;
3. areas    study areas created in the studio are written to the workspace's study_areas/study_area.yaml (the
            research areas stay in the application's configs/);
4. database an online copy of the source database, unchanged: rows, IDs, classifications, run records (immutable
            by trigger) and import records keep their recorded paths, which are layout-independent record keys
            (bns.storage.Workspace.record_key / recorded: data/scenes/... names <workspace>/scenes/...);
5. verify   checksums of every copied file, PRAGMA integrity_check and foreign_key_check, the row count of every
            table, and that every recorded path that names a file in the source names one in the workspace.

The state is kept in <target>/studio/migrations/workspace-migration.json after every step, so an interrupted
migration is resumed by running `migrate` again. The source is only read: nothing in the repository is changed,
moved or deleted. The switch is explicit: set BNS_WORKSPACE=<target> (and unset it to go back; see ROLLBACK).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import yaml

from bns.geospatial.study_area import area_entries, created_in_studio
from bns.storage import _LAYOUT, LEGACY, WORKSPACE, Workspace, validate_root
from bns_studio.backup import _alive
from bns_studio.jobs.supervisor import LOCK_KEY
from bns_studio.migration import lock

STATE_NAME = "workspace-migration.json"
# storage kinds copied file by file (the studio folder without its database, locks and area records)
FILE_KINDS = ("scenes", "runs", "datasets", "experiments", "app_runs", "app_state", "validation", "maps",
              "study_areas", "studio_dir")
CACHE_PARTS = ("pathgain",)                    # data/cache: the path-gain maps; compiled kernels and work folders
STUDIO_SKIP = {"bns.sqlite", "bns.sqlite-wal", "bns.sqlite-shm", "bns.sqlite-journal", "bns.sqlite.import-lock",
               "locks", "areas", "migrations"}
# (table, column) holding a recorded path (a record key, bns.storage) (bns_studio.database.models)
PATH_COLUMNS = (("osm_snapshots", "path"), ("scene_builds", "scene_path"), ("experiments", "source_path"),
                ("runs", "path"), ("jobs", "legacy_folder"), ("pathgain_cache", "path"), ("import_records", "path"))
ROLLBACK = """Rollback: the source installation was only read. To go back, close the studio and remove the
BNS_WORKSPACE setting: the application uses the repository again exactly as before. The workspace folder can be
kept or moved aside; delete it only by hand, and only once it is no longer needed. Recovery of an interrupted
migration: run `migrate` again (it continues); a conflict names the target file that differs: move that file
aside by hand, then run `migrate` again. The pre-migration backup of the database is in
<target>/studio/backups/pre-workspace-migration-<UTC>/."""


class MigrationError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _ro(db: Path) -> sqlite3.Connection:
    """A read-only connection. A database closed cleanly (no -wal beside it) is opened immutable, so not even
    SQLite's sidecar files appear in the installation; otherwise mode=ro (its sidecars exist already)."""
    flag = "mode=ro" if db.with_name(db.name + "-wal").exists() else "immutable=1"
    return sqlite3.connect(f"file:{quote(Path(db).as_posix(), safe='/:')}?{flag}", uri=True)


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


@dataclass
class Item:
    kind: str
    source: str                 # relative to the source root
    target: str                 # relative to the target workspace
    bytes: int
    status: str = "copy"        # copy | identical | conflict | copied
    sha256: str | None = None


@dataclass
class Plan:
    source: str
    target: str
    created_utc: str
    items: list[Item] = field(default_factory=list)
    user_areas: dict = field(default_factory=dict)
    database: dict = field(default_factory=dict)
    left_in_place: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def conflicts(self) -> list[Item]:
        return [i for i in self.items if i.status == "conflict"]

    def summary(self) -> dict:
        by: dict[str, dict] = {}
        for i in self.items:
            s = by.setdefault(i.kind, {"files": 0, "bytes": 0, "copy": 0, "identical": 0, "conflict": 0,
                                       "copied": 0})
            s["files"] += 1
            s["bytes"] += i.bytes
            s[i.status] += 1
        return by

    def to_dict(self) -> dict:
        d = asdict(self)
        d["summary"] = self.summary()
        d["conflicts"] = [asdict(i) for i in self.conflicts]
        return d


# ------------------------------------------------------------------ the two layouts
def workspaces(source_root: Path, target: Path) -> tuple[Workspace, Workspace]:
    src = Workspace(root=Path(source_root).resolve(), layout=LEGACY, app_root=Path(source_root).resolve())
    if not (src.app_root / "configs").is_dir():
        raise MigrationError(f"{src.root} is not an installation (no configs/ folder)")
    tgt = Workspace(root=validate_root(target), layout=WORKSPACE, app_root=src.app_root)
    if tgt.root.is_relative_to(src.root):
        raise MigrationError("the workspace must lie outside the installation it is copied from")
    return src, tgt


# ------------------------------------------------------------------ discovery
def _user_areas(src: Workspace) -> dict[str, dict]:
    """Study areas created in the studio: in the installation's own user file and, from earlier versions, appended
    to configs/study_area.yaml (area_entries reads both; an identical entry in both counts once)."""
    entries = area_entries(src.area_configs)
    return {n: e for n, e in entries.items() if created_in_studio(e, n, src.root)}


def _user_raw(src: Workspace, areas: dict[str, dict]) -> list[str]:
    """Raw files written by the studio (relative to data/raw): the snapshots and height files of user areas, and
    every observation file (studio-*.csv). Other raw files are the committed research data and stay in place."""
    out = []
    for name, entry in areas.items():
        snap = entry.get("snapshot") or name
        out += [p.relative_to(src.raw).as_posix() for p in sorted((src.raw / "osm").glob(f"{snap}.*"))
                if p.is_file()]
        folder = src.raw / "heights"
        out += [p.relative_to(src.raw).as_posix() for p in sorted(folder.glob(f"*/{name}.*")) if p.is_file()]
    out += [p.relative_to(src.raw).as_posix() for p in sorted((src.raw / "heights").glob("*/studio-*.csv"))]
    return sorted(set(out))


def _walk(folder: Path):
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            yield p


def discover(source_root: Path, target: Path) -> tuple[Plan, Workspace, Workspace]:
    """The dry-run plan: what would be copied, what is already there, what conflicts. Writes nothing."""
    src, tgt = workspaces(source_root, target)
    plan = Plan(source=str(src.root), target=str(tgt.root), created_utc=_now())
    pairs: list[tuple[Path, Path, str]] = []
    for kind in FILE_KINDS:
        base, dest = src._path(kind), tgt._path(kind)
        if not base.is_dir():
            continue
        for p in _walk(base):
            rel = p.relative_to(base)
            if kind == "studio_dir" and rel.parts[0] in STUDIO_SKIP:
                continue
            if kind == "study_areas" and rel.as_posix() == "study_area.yaml":
                continue                                  # the user-area file is merged by _write_areas
            pairs.append((p, dest / rel, kind))
    for part in CACHE_PARTS:
        for p in _walk(src.cache / part):
            pairs.append((p, tgt.cache / part / p.relative_to(src.cache / part), "cache"))
    areas = _user_areas(src)
    for rel in _user_raw(src, areas):
        pairs.append((src.raw / rel, tgt.raw / rel, "raw"))
    seen: dict[Path, Path] = {}
    for s, t, kind in pairs:
        if t in seen:
            plan.warnings.append(f"duplicate target {tgt.rel(t)} for {src.rel(s)} and {src.rel(seen[t])}")
            continue
        seen[t] = s
        item = Item(kind=kind, source=src.rel(s), target=tgt.rel(t), bytes=s.stat().st_size)
        if t.exists():
            same = t.is_file() and t.stat().st_size == item.bytes and sha256(t) == sha256(s)
            item.status = "identical" if same else "conflict"
        plan.items.append(item)
    # incomplete or missing records are reported, never repaired
    for folder in sorted(src.runs.glob("*/*")) if src.runs.is_dir() else []:
        if folder.is_dir() and not (folder / "manifest.json").is_file():
            plan.warnings.append(f"{src.rel(folder)}: run folder without manifest.json (copied as it is)")
    plan.user_areas = _plan_areas(areas, tgt)
    plan.database = _plan_database(src, tgt)
    for name, why in (("cache/drjit", "compiled kernels: rebuilt on the first trace"),
                      ("cache/work", "temporary work folders"),
                      ("data/raw (research)", "committed, hashed research data: read from the application"),
                      ("configs", "research configuration: read from the application")):
        plan.left_in_place.append({"item": name, "reason": why})
    known = {_LAYOUT[LEGACY][k].split("/")[1] for k in _LAYOUT[LEGACY] if _LAYOUT[LEGACY][k].startswith("outputs/")}
    outputs = src.root / "outputs"
    for other in sorted(p.name for p in outputs.iterdir() if p.is_dir() and p.name not in known) \
            if outputs.is_dir() else []:
        plan.left_in_place.append({"item": f"outputs/{other}", "reason": "no workspace location yet: stays in the "
                                   "repository and is still read from there"})
    return plan, src, tgt


def _plan_areas(areas: dict[str, dict], tgt: Workspace) -> dict:
    existing = {}
    if tgt.user_area_config.is_file():
        existing = (yaml.safe_load(tgt.user_area_config.read_text(encoding="utf-8")) or {}).get("areas") or {}
    conflicts = sorted(n for n in areas if n in existing and existing[n] != areas[n])
    return {"names": sorted(areas), "already": sorted(n for n in areas if existing.get(n) == areas[n]),
            "conflicts": conflicts, "target_only": sorted(set(existing) - set(areas))}


def _tables(con: sqlite3.Connection) -> list[str]:
    return [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE "
                                      "'sqlite_%' ORDER BY name")]


def counts(db: Path) -> dict[str, int]:
    con = _ro(db)
    try:
        return {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in _tables(con)}
    finally:
        con.close()


def _plan_database(src: Workspace, tgt: Workspace) -> dict:
    if not src.database.is_file():
        return {"source": None, "note": "no studio database: nothing to copy (a new one is made at the first start)"}
    con = _ro(src.database)
    try:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()
    return {"source": src.rel(src.database), "tables": counts(src.database), "integrity": integrity,
            "target_exists": tgt.database.exists(),
            "recorded_paths": "kept verbatim (layout-independent record keys; nothing in the database is rewritten)"}


# ------------------------------------------------------------------ state
def _state_path(tgt: Workspace) -> Path:
    return tgt.studio_dir / "migrations" / STATE_NAME


def read_state(tgt: Workspace) -> dict:
    p = _state_path(tgt)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def _write_state(tgt: Workspace, state: dict) -> None:
    p = _state_path(tgt)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


# ------------------------------------------------------------------ migrate
def _server_holding(db: Path) -> dict | None:
    """The lease of a live studio server on this database (read-only; bns_studio.jobs.supervisor.server_holding)."""
    con = _ro(db)
    try:
        row = con.execute("SELECT value FROM app_settings WHERE key = ?", (LOCK_KEY,)).fetchone()
    except sqlite3.Error:                             # no schema yet: no server has used it
        return None
    finally:
        con.close()
    try:
        held = json.loads(row[0]) if row and isinstance(row[0], str) else {}
    except ValueError:
        return None
    pid = int(held.get("pid") or 0)
    return held if pid and _alive(pid, held.get("process_started_utc")) else None


def _live_jobs(db: Path) -> list[str]:
    con = _ro(db)
    try:
        rows = con.execute("SELECT id, pid, process_started_utc FROM jobs WHERE state IN ('running', 'cancelling') "
                           "AND pid IS NOT NULL").fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        con.close()
    return [job for job, pid, started in rows if _alive(pid, started)]


def _refuse_if_in_use(src: Workspace) -> None:
    if not src.database.is_file():
        return
    holder = _server_holding(src.database)
    if holder is not None:
        raise MigrationError(f"a studio server (process {holder.get('pid')}) uses {src.database}: stop it first")
    if jobs := _live_jobs(src.database):
        raise MigrationError(f"{len(jobs)} simulation job(s) are running: wait for them or cancel them first")


def _backup(src: Workspace, tgt: Workspace, state: dict) -> None:
    if state.get("backup", {}).get("verified"):
        return
    folder = tgt.backups / f"pre-workspace-migration-{_now()}"
    folder.mkdir(parents=True, exist_ok=False)
    record: dict = {"folder": tgt.rel(folder)}
    if src.database.is_file():
        copy = folder / "bns.sqlite"
        source, dest = _ro(src.database), sqlite3.connect(copy)
        try:
            source.backup(dest)                     # SQLite online backup: a consistent copy
            problems = _check_database(dest)
        finally:
            dest.close()
            source.close()
        if problems:
            raise MigrationError("the database backup failed its checks: " + "; ".join(problems))
        if counts(copy) != counts(src.database):
            raise MigrationError("the database backup does not hold the same rows as the source")
        record["database"] = {"file": tgt.rel(copy), "sha256": sha256(copy), "tables": counts(copy)}
    cfg = src.research_config("study_area.yaml")
    if cfg.is_file():
        shutil.copy2(cfg, folder / "study_area.yaml")
        if sha256(folder / "study_area.yaml") != sha256(cfg):
            raise MigrationError("the copy of configs/study_area.yaml differs from the original")
        record["study_area_yaml"] = sha256(cfg)
    record["verified"] = True
    state["backup"] = record
    _write_state(tgt, state)


def _copy_file(source: Path, target: Path, expected: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.migrating")
    shutil.copy2(source, tmp)
    if sha256(tmp) != expected:
        tmp.unlink(missing_ok=True)
        raise MigrationError(f"copy of {source} does not match its checksum")
    if target.exists():                              # appeared meanwhile: never replaced
        tmp.unlink(missing_ok=True)
        raise MigrationError(f"{target} appeared during the copy; nothing was overwritten")
    os.replace(tmp, target)


def _copy_files(plan: Plan, src: Workspace, tgt: Workspace, state: dict) -> None:
    done = state.setdefault("files", {})
    for n, item in enumerate(plan.items, 1):
        if item.status == "conflict":
            continue
        source = src.root / item.source if not Path(item.source).is_absolute() else Path(item.source)
        target = tgt.root / item.target
        item.sha256 = done.get(item.target) or sha256(source)
        if item.status == "copy":
            _copy_file(source, target, item.sha256)
        item.status = "copied"
        done[item.target] = item.sha256
        if n % 200 == 0:
            _write_state(tgt, state)
    _write_state(tgt, state)


def _write_areas(areas: dict[str, dict], tgt: Workspace, state: dict) -> None:
    path = tgt.user_area_config
    existing = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("areas") or {} if path.is_file() else {}
    missing = {n: e for n, e in areas.items() if n not in existing}
    if missing:
        merged = {**existing, **missing}
        header = ("# Study areas created in the studio, copied from the installation's configs/study_area.yaml by\n"
                  f"# the workspace migration of {_now()} (bns_studio.migration.workspace). Research areas stay in\n"
                  "# the application's configs/study_area.yaml; both are read together (load_area_configs).\n")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".yaml.migrating")
        tmp.write_text(header + yaml.safe_dump({"areas": merged}, allow_unicode=True, sort_keys=False),
                       encoding="utf-8")
        if (yaml.safe_load(tmp.read_text(encoding="utf-8")) or {}).get("areas") != merged:
            tmp.unlink(missing_ok=True)
            raise MigrationError("the workspace study-area file did not read back identically")
        os.replace(tmp, path)
    state["areas"] = {"written": sorted(missing), "already": sorted(set(areas) - set(missing))}
    _write_state(tgt, state)


def _copy_database(src: Workspace, tgt: Workspace, state: dict) -> None:
    if not src.database.is_file() or state.get("database", {}).get("verified"):
        return
    if tgt.database.exists():
        raise MigrationError(f"{tgt.database} exists and was not made by this migration: nothing was overwritten")
    tgt.database.parent.mkdir(parents=True, exist_ok=True)
    tmp = tgt.database.with_name("bns.sqlite.migrating")
    tmp.unlink(missing_ok=True)                       # an interrupted earlier attempt (never the real database)
    source, dest = _ro(src.database), sqlite3.connect(tmp)
    try:
        source.backup(dest)                            # SQLite online backup: every row and ID, unchanged
        problems = _check_database(dest)
    finally:
        dest.close()
        source.close()
    if problems or counts(tmp) != counts(src.database):
        tmp.unlink(missing_ok=True)
        raise MigrationError("the database copy failed its checks: " + "; ".join(problems or ["row counts differ"]))
    os.replace(tmp, tgt.database)
    state["database"] = {"tables": counts(tgt.database), "sha256": sha256(tgt.database), "verified": True}
    _write_state(tgt, state)


def _check_database(con: sqlite3.Connection) -> list[str]:
    out = []
    if (r := con.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
        out.append(f"integrity_check: {r}")
    if fk := con.execute("PRAGMA foreign_key_check").fetchall():
        out.append(f"foreign_key_check: {len(fk)} broken reference(s), first {fk[0]}")
    return out


def migrate(source_root: Path, target: Path, *, confirm: bool) -> dict:
    if not confirm:
        raise MigrationError("migrate copies the installation: run `plan` first, then migrate with --confirm")
    plan, src, tgt = discover(source_root, target)
    if plan.conflicts or plan.user_areas["conflicts"]:
        raise MigrationError(f"{len(plan.conflicts) + len(plan.user_areas['conflicts'])} conflict(s): target files "
                             "differ from the source; nothing was overwritten (see `plan`)")
    _refuse_if_in_use(src)
    tgt.ensure()
    state = read_state(tgt)
    if state.get("source") not in (None, plan.source):
        raise MigrationError(f"this workspace was migrated from {state['source']}, not from {plan.source}")
    state.update({"source": plan.source, "target": plan.target, "phase": "started",
                  "started_utc": state.get("started_utc") or plan.created_utc, "resumed": bool(state)})
    _write_state(tgt, state)
    source_lock = lock.import_lock(src.database) if src.database.is_file() else nullcontext()
    with lock.import_lock(tgt.database), source_lock:
        _backup(src, tgt, state)
        state["phase"] = "files"
        _write_state(tgt, state)
        _copy_files(plan, src, tgt, state)
        state["phase"] = "areas"
        _write_state(tgt, state)
        _write_areas(_user_areas(src), tgt, state)
        state["phase"] = "database"
        _write_state(tgt, state)
        _copy_database(src, tgt, state)
        report = verify(source_root, target)
    state["phase"] = "verified" if report["ok"] else "verification_failed"
    state["finished_utc"] = _now()
    _write_state(tgt, state)
    return report


# ------------------------------------------------------------------ verify
def verify(source_root: Path, target: Path) -> dict:
    """Checksums, database checks, row counts and references of a migrated workspace (reads only)."""
    src, tgt = workspaces(source_root, target)
    state = read_state(tgt)
    problems: list[str] = []
    files = state.get("files") or {}
    for rel, digest in files.items():
        p = tgt.root / rel
        if not p.is_file() or sha256(p) != digest:
            problems.append(f"file {rel}: missing or changed")
    plan, _, _ = discover(source_root, target)
    copied = {i.target for i in plan.items}
    if not_copied := sorted(copied - set(files)):
        problems.append(f"{len(not_copied)} source file(s) not yet copied (first: {not_copied[0]})")
    db: dict = {}
    if src.database.is_file():
        if not tgt.database.is_file():
            problems.append("the workspace has no database yet")
        else:
            con = _ro(tgt.database)
            try:
                problems += _check_database(con)
                db["references"] = _references(con, src, tgt)
            finally:
                con.close()
            if counts(tgt.database) != counts(src.database):
                problems.append("row counts differ from the source database")
            broken = db["references"]["broken"]
            if broken:
                problems.append(f"{len(broken)} reference(s) resolve in the source but not in the workspace "
                                f"(first: {broken[0]})")
    areas = _user_areas(src)
    if areas:
        written = (yaml.safe_load(tgt.user_area_config.read_text(encoding="utf-8")) or {}).get("areas") or {} \
            if tgt.user_area_config.is_file() else {}
        if bad := sorted(n for n in areas if written.get(n) != areas[n]):
            problems.append(f"study areas missing or different in the workspace: {', '.join(bad)}")
    return {"ok": not problems, "problems": problems, "files": len(files), "database": db,
            "state": state.get("phase"), "rollback": ROLLBACK}


def _references(con: sqlite3.Connection, src: Workspace, tgt: Workspace) -> dict:
    """Every recorded path that names an existing file or folder in the source must name one in the workspace
    (or, for research data, in the application); a path already missing in the source is reported, not failed."""
    out: dict = {"checked": 0, "missing_before": [], "broken": []}
    tables = set(_tables(con))
    for table, col in PATH_COLUMNS:
        if table not in tables:
            continue
        for (value,) in con.execute(f'SELECT DISTINCT "{col}" FROM "{table}" WHERE "{col}" IS NOT NULL'):
            out["checked"] += 1
            if not src.recorded(value).exists():
                out["missing_before"].append(f"{table}.{col}: {value}")
            elif not tgt.recorded(value).exists():
                out["broken"].append(f"{table}.{col}: {value}")
    return out


# ------------------------------------------------------------------ reports and command line
def markdown(plan: Plan) -> str:
    lines = [f"# Workspace migration plan ({plan.created_utc})", "", f"- Source: `{plan.source}`",
             f"- Target: `{plan.target}`", "", "| Kind | Files | MB | To copy | Already there | Conflicts |",
             "|---|---|---|---|---|---|"]
    for kind, s in sorted(plan.summary().items()):
        lines.append(f"| {kind} | {s['files']} | {s['bytes'] / 1e6:.1f} | {s['copy']} | {s['identical']} | "
                     f"{s['conflict']} |")
    db = plan.database
    lines += ["", "## Database", "", f"- {json.dumps(db, ensure_ascii=False)}", "", "## Study areas created in the "
              "studio", "", f"- {json.dumps(plan.user_areas, ensure_ascii=False)}", "", "## Left in place", ""]
    lines += [f"- `{x['item']}`: {x['reason']}" for x in plan.left_in_place]
    lines += ["", "## Warnings", ""] + [f"- {w}" for w in plan.warnings or ["none"]]
    lines += ["", "## Conflicts", ""] + [f"- `{i.target}` differs from `{i.source}`" for i in plan.conflicts] \
        + (["- none"] if not plan.conflicts else [])
    lines += ["", "## Rollback", "", ROLLBACK, ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    from bns.storage import APP_ROOT

    ap = argparse.ArgumentParser(prog="python -m bns_studio.migration.workspace", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("plan", "migrate", "verify", "status"))
    ap.add_argument("--target", required=True, help="the workspace folder (absolute; spaces and Arabic allowed)")
    ap.add_argument("--source", default=str(APP_ROOT), help="the installation (default: this repository)")
    ap.add_argument("--report", help="plan: also write the report (JSON and .md) to this file")
    ap.add_argument("--confirm", action="store_true", help="migrate: required, after reading the plan")
    args = ap.parse_args(argv)
    try:
        if args.command == "plan":
            plan, _, _ = discover(Path(args.source), Path(args.target))
            text = markdown(plan)
            print(text)
            if args.report:
                out = Path(args.report)
                out.write_text(json.dumps(plan.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
                out.with_suffix(".md").write_text(text, encoding="utf-8")
            return 1 if plan.conflicts or plan.user_areas.get("conflicts") else 0
        if args.command == "status":
            tgt = Workspace(root=validate_root(args.target), layout=WORKSPACE)
            print(json.dumps(read_state(tgt), indent=2, ensure_ascii=False)[:20000])
            return 0
        report = (migrate(Path(args.source), Path(args.target), confirm=args.confirm) if args.command == "migrate"
                  else verify(Path(args.source), Path(args.target)))
        print(json.dumps({k: v for k, v in report.items() if k != "rollback"}, indent=2, ensure_ascii=False))
        print(report["rollback"])
        if report["ok"]:
            print(f"\nVerified. To use the workspace: set BNS_WORKSPACE={Path(args.target)} and start the studio.")
        return 0 if report["ok"] else 1
    except (MigrationError, lock.ImportBusy, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

