"""Storage use and safe cleanup (A16): what the studio's data takes on disk, and moving regenerable data aside.

usage(root, data_dir, db, store) measures every category: the path-gain cache split into entries a recorded run
references (its manifest's jobs) and unreferenced ones, work folders of traces, the artifact store (exports,
photographs), the database and its backups, scenes, the drjit kernel cache, downloaded datasets, run folders,
experiments, raw data and the recycle folder.

Cleanup offers only regenerable data:
    work_folders        data/cache/work/run-<pid>-<id> of finished or abandoned traces (no live process <pid>, not
                        written to for WORK_IDLE_S); a trace removes its own folder when it ends normally
    exports             artifacts of the export kinds (reports, tables, GeoJSON, GeoTIFF, figures, ZIPs, project
                        archives) that no database row references; photographs are never offered
    pathgain_unreferenced   cache entries (.json + .npz) that no manifest names (every manifest.json under
                        outputs/runs and outputs/validation, every 64-hex value at any depth: run jobs, validation
                        jobs, antenna-placement edge_jobs); refused while a workspace run is active or a job is queued
                        or running (busy); an experiment shown in the Studio without a run may use them and would need
                        ray tracing again
Runs, experiments (and .deleted/ ones), raw data, backups, scenes, the database and referenced artifacts are never
candidates (guard(): only paths under the three cleanable roots are ever moved).

Chosen behaviour: a cleanup MOVES the files to a recycle batch (<data>/recycle/<UTC>-<category>/, with RECYCLE.json:
every file, its size, SHA-256 and original place), never deletes them; the batch can be restored. Space is freed
only when the user empties a batch (a second, explicit confirmation): the gain is the same in the end, and a mistake
in between costs nothing. Every move, restore and emptying needs the count and size the user confirmed (409 when the
candidates changed meanwhile) and is recorded in the audit log. The batch's journal is written before the first move
and after every item; a move that fails is undone (see cleanup()), and a batch that could not be undone stays listed
("incomplete") and restorable.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select

from bns_studio.artifacts import Artifact, ArtifactError, ArtifactStore, sha256_of
from bns_studio.database import Database
from bns_studio.database import models as m
from bns_studio.database.events import publish

CATEGORIES = ("work_folders", "exports", "pathgain_unreferenced")
EXPORT_KINDS = frozenset({"export", "table", "geojson", "geotiff", "figure", "report", "project"})
WORK_IDLE_S = 600.0
WORK_NAME = re.compile(r"run-(\d+)-[0-9a-f]{8}")
CACHE_NAME = re.compile(r"[0-9a-f]{64}")


class StorageError(RuntimeError):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code, self.details = code, details or {}


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def folder_size(path: Path) -> tuple[int, int]:
    """(bytes, files) under path, without following links."""
    total = count = 0
    stack = [str(path)]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for e in entries:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                    elif e.is_file(follow_symlinks=False):
                        total += e.stat(follow_symlinks=False).st_size
                        count += 1
        except OSError:
            continue
    return total, count


# ---------------------------------------------------------------- what is referenced
MANIFEST_ROOTS = ("outputs/runs", "outputs/validation")


def _hex_values(value, out: set[str]) -> None:
    """Every 64-hex string anywhere in a JSON value (dict keys and values, lists, at any depth)."""
    stack = [value]
    while stack:
        v = stack.pop()
        if isinstance(v, str):
            if CACHE_NAME.fullmatch(v):
                out.add(v)
        elif isinstance(v, dict):
            stack.extend(v.keys())
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)


def referenced_keys(root: Path) -> set[str]:
    """Path-gain cache keys any recorded manifest names: every manifest.json under outputs/runs and outputs/validation
    at any depth, every 64-hex value in it at any depth (run jobs[].key, validation jobs as a dict of bands, the
    antenna-placement edge_jobs, ...). Conservative: a hash that is not a cache key only keeps nothing extra."""
    keys: set[str] = set()
    for rel in MANIFEST_ROOTS:
        base = Path(root) / rel
        for manifest in base.rglob("manifest.json") if base.is_dir() else []:
            try:
                _hex_values(json.loads(manifest.read_text(encoding="utf-8")), keys)
            except (OSError, ValueError):
                continue
    return keys


def busy(root: Path, db: Database | None) -> str | None:
    """Why the path-gain cache must not be cleaned now (a trace may need or be writing its entries), or None: a
    workspace run is active (bns.app.workspace_runs.active), or a job is queued (scheduled ones included), running
    or cancelling."""
    from bns.app import workspace_runs as wr

    try:
        run = wr.active(Path(root))
    except Exception:                                    # noqa: BLE001 - unknown: assume busy
        return "the workspace run state cannot be read"
    if run is not None:
        return f"a workspace run is active ({getattr(run, 'folder', Path('?')).name})"
    if db is not None:
        with db.session() as s:
            n = s.scalar(select(func.count()).select_from(m.Job).where(m.Job.state.in_(("queued", "running",
                                                                                         "cancelling"))))
        if n:
            return f"{n} job(s) are queued or running"
    return None


def cache_entries(root: Path) -> dict[str, list[Path]]:
    """The path-gain cache's entries: key -> its files (<shard>/<key>.npz, .json; the shard is the key's first two
    characters)."""
    return _scan_cache(root)[0]


def _scan_cache(root: Path) -> tuple[dict[str, list[Path]], dict[str, int]]:
    """(entries, bytes of each): one listing per shard folder. The listing gives every file's type and size on
    Windows (os.scandir), so no file is opened or stat-ed one by one (4,340 files: most of the storage panel's time,
    docs/web-studio/phase6-backend.md)."""
    out: dict[str, list[Path]] = {}
    sizes: dict[str, int] = {}
    base = Path(root) / "data" / "cache" / "pathgain"
    try:
        shards = sorted(os.scandir(base), key=lambda d: d.name)
    except OSError:
        return out, sizes
    for shard in shards:
        if not shard.is_dir():
            continue
        try:
            with os.scandir(shard.path) as it:
                files = sorted(it, key=lambda f: f.name)
        except OSError:
            continue
        for f in files:
            stem = Path(f.name).stem
            if f.is_file() and CACHE_NAME.fullmatch(stem) and shard.name == stem[:2]:
                out.setdefault(stem, []).append(Path(base / shard.name / f.name))
                sizes[stem] = sizes.get(stem, 0) + f.stat().st_size
    return out, sizes


def _alive(pid: int) -> bool:
    try:
        import psutil

        return psutil.pid_exists(pid)
    except Exception:                                    # noqa: BLE001 - unknown: keep the folder
        return True


def referenced_artifacts(db: Database) -> set[str]:
    with db.session() as s:
        ids = {i for i in s.scalars(select(m.BuildingObservation.photo_artifact_id)) if i}
        ids |= {i for i in s.scalars(select(m.Report.artifact_id)) if i}
    return ids


# ---------------------------------------------------------------- candidates
def candidates(root: Path, db: Database, store: ArtifactStore, category: str, now: float | None = None, *,
               scanned: tuple[set[str], dict[str, list[Path]], dict[str, int]] | None = None) -> list[dict]:
    """[{id, path (absolute), rel, bytes, files}] of one cleanup category, sorted by id. `scanned`: the referenced
    keys, the cache entries and their sizes when the caller has just read them (usage: one scan of each)."""
    now = time.time() if now is None else now
    root = Path(root)
    out = []
    if category == "work_folders":
        base = root / "data" / "cache" / "work"
        for d in sorted(base.iterdir()) if base.is_dir() else []:
            match = WORK_NAME.fullmatch(d.name)
            if not d.is_dir() or not match:
                continue
            size, files = folder_size(d)
            newest = max([d.stat().st_mtime] + [p.stat().st_mtime for p in d.rglob("*")])
            if _alive(int(match[1])) or now - newest < WORK_IDLE_S:
                continue
            out.append({"id": d.name, "path": d, "bytes": size, "files": files})
    elif category == "exports":
        used = referenced_artifacts(db)
        for a in store.all():
            if a.kind in EXPORT_KINDS and a.id not in used and store.path_of(a).is_file():
                out.append({"id": a.id, "path": store.path_of(a), "bytes": a.bytes, "files": 1, "artifact": a})
    elif category == "pathgain_unreferenced":
        used, entries, sizes = scanned or (referenced_keys(root), *_scan_cache(root))
        for key, files in sorted(entries.items()):
            if key not in used:
                out.append({"id": key, "path": files, "bytes": sizes[key], "files": len(files)})
    else:
        raise StorageError("unknown_category", f"No cleanup category {category!r}", {"categories": list(CATEGORIES)})
    roots = _roots(root, store)
    for c in out:
        paths = c["path"] if isinstance(c["path"], list) else [c["path"]]
        for p in paths:
            guard(root, store, p, roots)
    return out


def _roots(root: Path, store: ArtifactStore) -> tuple[list[Path], Path, Path, Path]:
    """(the cleanable roots, the artifact store, its staging and orphan folders), resolved."""
    return ([(Path(root) / "data" / "cache" / "work").resolve(), (Path(root) / "data" / "cache" / "pathgain")
             .resolve(), store.root.resolve()], store.root.resolve(), store.staging.resolve(), store.orphans.resolve())


def guard(root: Path, store: ArtifactStore, path: Path, roots: tuple | None = None) -> None:
    """Only data under the cleanable roots may ever be moved; anything else is refused. `roots`: _roots(root, store)
    when the caller guards many paths (resolved once, not for every file)."""
    allowed, art, staging, orphans = roots or _roots(root, store)
    p = Path(path).resolve()
    if not any(p != a and p.is_relative_to(a) for a in allowed):
        raise StorageError("not_cleanable", f"{p.name} is not regenerable data", {"path": p.name})
    if p.is_relative_to(art) and (staging in p.parents or orphans in p.parents):
        raise StorageError("not_cleanable", "staged or orphaned artifact files are never moved by a cleanup")


def summary(items: list[dict]) -> dict:
    return {"count": len(items), "bytes": sum(i["bytes"] for i in items), "files": sum(i["files"] for i in items)}


# ---------------------------------------------------------------- usage
def usage(root: Path, data_dir: Path, db: Database, store: ArtifactStore) -> dict:
    root, data_dir = Path(root), Path(data_dir)

    def size(rel_or_path) -> dict:
        p = rel_or_path if isinstance(rel_or_path, Path) else root / rel_or_path
        b, f = folder_size(p) if p.is_dir() else ((p.stat().st_size, 1) if p.is_file() else (0, 0))
        return {"bytes": b, "files": f}

    used, (entries, sizes) = referenced_keys(root), _scan_cache(root)   # read once: the offer below reuses them
    ref = {"bytes": 0, "files": 0, "entries": 0}
    unref = {"bytes": 0, "files": 0, "entries": 0}
    for key, files in entries.items():
        bucket = ref if key in used else unref
        bucket["entries"] += 1
        bucket["files"] += len(files)
        bucket["bytes"] += sizes[key]
    arts = {"exports": {"bytes": 0, "files": 0}, "photos": {"bytes": 0, "files": 0},
            "other": {"bytes": 0, "files": 0}}
    for a in store.all():
        group = "exports" if a.kind in EXPORT_KINDS else "photos" if a.kind == "photo" else "other"
        arts[group]["bytes"] += a.bytes
        arts[group]["files"] += 1
    db_files = [p for p in data_dir.glob(f"{db.path.name}*") if p.is_file()]
    from bns.app import experiments as xp

    categories = [
        {"id": "pathgain_referenced", "cleanable": False, **ref},
        {"id": "pathgain_unreferenced", "cleanable": True, **unref},
        {"id": "work_folders", "cleanable": True, **size("data/cache/work")},
        {"id": "artifacts_exports", "cleanable": True, **arts["exports"]},
        {"id": "artifacts_photos", "cleanable": False, **arts["photos"]},
        {"id": "artifacts_other", "cleanable": False, **arts["other"]},
        {"id": "database", "cleanable": False, "bytes": sum(p.stat().st_size for p in db_files),
         "files": len(db_files)},
        {"id": "backups", "cleanable": False, **size(data_dir / "backups")},
        {"id": "scenes", "cleanable": False, **size("data/scenes")},
        {"id": "drjit_kernels", "cleanable": False, **size("data/cache/drjit")},
        {"id": "datasets_cache", "cleanable": False, **size("data/cache/datasets")},
        {"id": "runs", "cleanable": False, **size("outputs/runs")},
        {"id": "experiments", "cleanable": False, **size(xp.folder(root))},
        {"id": "raw_data", "cleanable": False, **size("data/raw")},
        {"id": "tiles", "cleanable": False, **size("data/tiles")},
        {"id": "recycle", "cleanable": False, **size(data_dir / "recycle")},
    ]
    offers = {c: summary(candidates(root, db, store, c, scanned=(used, entries, sizes))) for c in CATEGORIES}
    try:
        st = shutil.disk_usage(root)
        disk = {"total": st.total, "used": st.used, "free": st.free}
    except OSError:
        disk = None
    return {"measured_utc": _now(), "categories": categories, "cleanup": offers, "disk": disk,
            "recycle_batches": recycle_batches(data_dir)}


# ---------------------------------------------------------------- cleanup and the recycle folder
def recycle_root(data_dir: Path) -> Path:
    return Path(data_dir) / "recycle"


def recycle_batches(data_dir: Path) -> list[dict]:
    out = []
    for d in sorted(recycle_root(data_dir).glob("*/RECYCLE.json")):
        try:
            rec = json.loads(d.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"batch": d.parent.name, "category": rec.get("category"), "created_utc": rec.get("created_utc"),
                    "count": len(rec.get("items") or []), "bytes": rec.get("bytes", 0),
                    "state": rec.get("state", "recycled")})
    return out


def _check_confirmed(found: dict, confirm: dict | None) -> None:
    if not confirm or int(confirm.get("count", -1)) != found["count"] or int(confirm.get("bytes", -1)) != \
            found["bytes"]:
        raise StorageError("confirmation_mismatch", "Confirm the count and size shown: they differ from what would "
                           "be moved now", {"found": found})


def _move(src: Path, dst: Path) -> None:
    """One move on the same volume (a rename); the destination must not exist (nothing is ever replaced)."""
    if dst.exists():
        raise FileExistsError(17, "the destination exists", str(dst))
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.rename(src, dst)


def _journal(folder: Path, record: dict) -> None:
    """RECYCLE.json, replaced atomically (a reader never sees half of it)."""
    tmp = folder / "RECYCLE.json.partial"
    tmp.write_text(json.dumps(record, indent=1, default=str), encoding="utf-8")
    for attempt in range(5):
        try:
            os.replace(tmp, folder / "RECYCLE.json")
            return
        except PermissionError:                          # a reader has it open for an instant (Windows)
            if attempt == 4:
                raise
            time.sleep(0.05)


def _paths(it: dict) -> list[Path]:
    return it["path"] if isinstance(it["path"], list) else [it["path"]]


def _move_back(root: Path, store: ArtifactStore, folder: Path, record: dict) -> list[str]:
    """Undo the moves the journal records, newest first; what cannot be moved back stays recorded (problems)."""
    problems = []
    for entry in reversed(record["items"]):
        if "artifact" in entry:
            if entry.get("moved"):
                try:
                    store.restore(Artifact.from_dict(entry["artifact"]), folder / entry["moved"])
                    entry["moved"] = None
                except (OSError, ArtifactError) as exc:
                    problems.append(f"{entry['id']}: {exc}")
            continue
        for rel in list(reversed(entry["moved"])):
            try:
                _move(folder / "files" / rel, Path(root) / rel)
                entry["moved"].remove(rel)
            except OSError as exc:
                problems.append(f"{rel}: {exc}")
    return problems


def cleanup(root: Path, data_dir: Path, db: Database, store: ArtifactStore, category: str,
            confirm: dict | None) -> dict:
    """Move every candidate of `category` into a new recycle batch, after the user confirmed its count and size.

    The batch's journal (RECYCLE.json, state "moving", every planned item) is written before anything moves and
    again after every item (the files it moved). A move that fails (a file in use: WinError 32) moves everything
    back and removes the batch (StorageError in_use: nothing was moved); if moving back fails too, the batch stays
    with state "incomplete" and the files it holds, listed and restorable. A crash leaves state "moving": restorable
    the same way. The path-gain cache is not cleaned while a workspace run is active or a job is queued or running
    (busy)."""
    root = Path(root)
    if category == "pathgain_unreferenced":
        reason = busy(root, db)
        if reason:
            raise StorageError("busy", f"The path-gain cache is in use: {reason}. Clean it when no simulation is "
                               "queued or running.", {"reason": reason})
    items = candidates(root, db, store, category)
    found = summary(items)
    _check_confirmed(found, confirm)
    if not items:
        return {"batch": None, **found}
    batch = f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{category}-{uuid.uuid4().hex[:6]}"
    folder = recycle_root(data_dir) / batch
    folder.mkdir(parents=True)
    record = {"batch": batch, "category": category, "created_utc": _now(), "state": "moving", "items": [],
              "bytes": found["bytes"]}
    for it in items:
        if category == "exports":
            a: Artifact = it["artifact"]
            record["items"].append({"id": a.id, "artifact": a.as_dict(), "moved": None, "bytes": a.bytes})
        else:
            record["items"].append({"id": it["id"], "paths": [p.relative_to(root).as_posix() for p in _paths(it)],
                                    "files": [], "moved": [], "bytes": it["bytes"]})
    _journal(folder, record)                                  # before anything moves
    current: Path | None = None
    try:
        for it, entry in zip(items, record["items"], strict=True):
            if category == "exports":
                current = store.path_of(it["artifact"])
                moved = store.retire(it["artifact"].id, folder / "artifacts")
                entry["moved"] = moved.relative_to(folder).as_posix()
            else:
                for p in _paths(it):
                    current = p
                    rel = p.relative_to(root).as_posix()
                    if p.is_file():
                        entry["files"].append({"path": rel, "bytes": p.stat().st_size, "sha256": sha256_of(p)[0]})
                    _move(p, folder / "files" / rel)              # same volume: a rename, nothing copied
                    entry["moved"].append(rel)
            _journal(folder, record)
    except (OSError, ArtifactError) as exc:
        shown = current.relative_to(root).as_posix() if current and current.is_relative_to(root) else \
            (current.name if current else "")
        problems = _move_back(root, store, folder, record)
        if problems:
            record["state"], record["error"] = "incomplete", f"{shown}: {exc}"
            _journal(folder, record)
            with db.session() as s:
                publish(s, "data", "data.cleanup.incomplete", batch, payload={"category": category},
                        audit={"category": category, "batch": batch, "error": record["error"][:500],
                               "problems": problems[:50]}, action="cleanup")
            raise StorageError("incomplete", f"{shown} could not be moved ({exc}) and moving back failed for "
                               f"{len(problems)} file(s): the recycle batch {batch} holds them; restore it",
                               {"batch": batch, "path": shown, "problems": problems[:50]}) from exc
        shutil.rmtree(folder, ignore_errors=True)
        raise StorageError("in_use", f"{shown} is in use or cannot be moved ({exc}); nothing was moved, try again "
                           "when it is closed", {"path": shown}) from exc
    record["state"] = "recycled"
    _journal(folder, record)
    with db.session() as s:
        publish(s, "data", "data.cleanup", batch, payload={"category": category, **found},
                audit={"category": category, "batch": batch, **found,
                       "ids": [i["id"] for i in record["items"]][:500]}, action="cleanup")
    return {"batch": batch, **found}


def _batch(data_dir: Path, batch: str) -> tuple[Path, dict]:
    if not re.fullmatch(r"[0-9TZ]{16}-[a-z_]+-[0-9a-f]{6}", batch or ""):
        raise StorageError("not_found", f"No recycle batch {batch!r}")
    folder = recycle_root(data_dir) / batch
    if not (folder / "RECYCLE.json").is_file():
        raise StorageError("not_found", f"No recycle batch {batch!r}")
    return folder, json.loads((folder / "RECYCLE.json").read_text(encoding="utf-8"))


RESTORABLE = ("recycled", "incomplete", "moving")


def restore(root: Path, data_dir: Path, db: Database, store: ArtifactStore, batch: str) -> dict:
    """Put a batch back where it came from: every file the batch folder holds (whatever its journal recorded last,
    so an incomplete or interrupted batch too). Refused, nothing moved, when any original place is taken."""
    folder, rec = _batch(data_dir, batch)
    if rec.get("state") not in RESTORABLE:
        raise StorageError("not_recycled", f"The batch is {rec.get('state')}")
    root = Path(root)
    taken, moves, artifacts = [], [], []
    for it in rec["items"]:
        if "artifact" in it:
            a = Artifact.from_dict(it["artifact"])
            held = folder / "artifacts" / a.relative_path
            if held.is_file():
                artifacts.append((a, held))
                if store.path_of(a).exists():
                    taken.append(it["id"])
            continue
        for p in it["paths"]:
            if (folder / "files" / p).exists():
                moves.append(p)
                if (root / p).exists():
                    taken.append(p)
    if taken:
        raise StorageError("taken", "Some original places are occupied again; nothing was restored", {"items": taken})
    for a, held in artifacts:
        store.restore(a, held)
    for p in moves:
        _move(folder / "files" / p, root / p)
    rec["state"], rec["restored_utc"] = "restored", _now()
    _journal(folder, rec)
    with db.session() as s:
        publish(s, "data", "data.recycle.restored", batch, payload={"category": rec["category"]},
                audit={"batch": batch, "count": len(rec["items"]), "bytes": rec.get("bytes")}, action="restore")
    return {"batch": batch, "count": len(rec["items"]), "bytes": rec.get("bytes", 0)}


def empty(data_dir: Path, db: Database, batch: str, confirm: dict | None) -> dict:
    """Permanently delete one recycle batch (the only deletion here), after the user confirmed its count and size."""
    folder, rec = _batch(data_dir, batch)
    if rec.get("state") != "recycled":
        raise StorageError("not_recycled", f"The batch is {rec.get('state')}")
    found = {"count": len(rec["items"]), "bytes": int(rec.get("bytes", 0)), "files": 0}
    found["files"] = folder_size(folder)[1] - 1
    _check_confirmed(found, confirm)
    for sub in ("files", "artifacts"):
        if (folder / sub).exists():
            shutil.rmtree(folder / sub)
    rec["state"], rec["emptied_utc"] = "emptied", _now()
    (folder / "RECYCLE.json").write_text(json.dumps(rec, indent=1, default=str), encoding="utf-8")
    with db.session() as s:
        publish(s, "data", "data.recycle.emptied", batch, payload={"category": rec["category"], **found},
                audit={"batch": batch, **found}, action="delete")
    return {"batch": batch, **found}


# ---------------------------------------------------------------- the offline basemap of an area (A2)
BASEMAP_MARGIN_M = 3000.0
BASEMAP_MAX_ZOOM = 15


def basemap_archives(tiles_dir: Path) -> list[dict]:
    out = []
    for p in sorted(Path(tiles_dir).glob("*.pmtiles")):
        rec = p.with_name(p.name + ".json")
        try:
            meta = json.loads(rec.read_text(encoding="utf-8")) if rec.is_file() else {}
        except (OSError, ValueError):
            meta = {}
        out.append({"archive": p.name, "bytes": p.stat().st_size, "sha256": meta.get("sha256"),
                    "bbox": meta.get("bbox"), "prepared": (meta.get("prepared") or {}).get("at")})
    return out


def fetch_basemap(out: Path, bbox: tuple[float, float, float, float], basis: str) -> dict:
    """The network part (bns_studio.tiles.prepare against the newest public Protomaps build). Tests replace it."""
    import httpx

    from bns_studio.tiles import prepare as tp

    headers = {"User-Agent": "bns-studio-tiles-prepare (one-time offline extract of a study area)"}
    with httpx.Client(timeout=httpx.Timeout(60.0, connect=20.0), headers=headers, follow_redirects=False,
                      limits=httpx.Limits(max_connections=8)) as client:
        key, build = tp.latest_build(client)
        return tp.prepare(out, bbox, tp.BUILD_URL.format(key=key), client=client, max_zoom=BASEMAP_MAX_ZOOM,
                          bbox_basis=basis, build=build)


def prepare_area_basemap(root: Path, area: str, out: Path) -> dict:
    """The area's clip box plus BASEMAP_MARGIN_M, extracted to `out` (which must not exist)."""
    from bns_studio.tiles import prepare as tp

    if out.exists():
        raise StorageError("exists", f"{out.name} exists; it is never replaced")
    out.parent.mkdir(parents=True, exist_ok=True)
    bbox = tp.default_bbox(root, area, BASEMAP_MARGIN_M)
    basis = f"{area} clip box (receiver area + margin, configs/study_area.yaml) + {BASEMAP_MARGIN_M:g} m"
    return fetch_basemap(out, bbox, basis)
