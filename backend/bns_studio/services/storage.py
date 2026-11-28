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
    pathgain_unreferenced   cache entries (.json + .npz) that no recorded run's manifest names; an experiment shown
                        in the Studio without a run may use them and would need ray tracing again
Runs, experiments (and .deleted/ ones), raw data, backups, scenes, the database and referenced artifacts are never
candidates (guard(): only paths under the three cleanable roots are ever moved).

Chosen behaviour: a cleanup MOVES the files to a recycle batch (<data>/recycle/<UTC>-<category>/, with RECYCLE.json:
every file, its size, SHA-256 and original place), never deletes them; the batch can be restored. Space is freed
only when the user empties a batch (a second, explicit confirmation): the gain is the same in the end, and a mistake
in between costs nothing. Every move, restore and emptying needs the count and size the user confirmed (409 when the
candidates changed meanwhile) and is recorded in the audit log.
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

from sqlalchemy import select

from bns_studio.artifacts import Artifact, ArtifactStore, sha256_of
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
def referenced_keys(root: Path) -> set[str]:
    """Path-gain cache keys named by any recorded run (outputs/runs/*/*/manifest.json, jobs[].key)."""
    keys = set()
    for manifest in (Path(root) / "outputs" / "runs").glob("*/*/manifest.json"):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for job in data.get("jobs") or []:
            if isinstance(job, dict) and CACHE_NAME.fullmatch(str(job.get("key", ""))):
                keys.add(job["key"])
    return keys


def cache_entries(root: Path) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    base = Path(root) / "data" / "cache" / "pathgain"
    for p in base.glob("*/*"):
        if p.is_file() and CACHE_NAME.fullmatch(p.stem) and p.parent.name == p.stem[:2]:
            out.setdefault(p.stem, []).append(p)
    return out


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
def candidates(root: Path, db: Database, store: ArtifactStore, category: str, now: float | None = None) -> list[dict]:
    """[{id, path (absolute), rel, bytes, files}] of one cleanup category, sorted by id."""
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
        used = referenced_keys(root)
        for key, files in sorted(cache_entries(root).items()):
            if key not in used:
                out.append({"id": key, "path": files, "bytes": sum(p.stat().st_size for p in files),
                            "files": len(files)})
    else:
        raise StorageError("unknown_category", f"No cleanup category {category!r}", {"categories": list(CATEGORIES)})
    for c in out:
        paths = c["path"] if isinstance(c["path"], list) else [c["path"]]
        for p in paths:
            guard(root, store, p)
    return out


def guard(root: Path, store: ArtifactStore, path: Path) -> None:
    """Only data under the cleanable roots may ever be moved; anything else is refused."""
    p = Path(path).resolve()
    allowed = [(Path(root) / "data" / "cache" / "work").resolve(), (Path(root) / "data" / "cache" / "pathgain")
               .resolve(), store.root.resolve()]
    if not any(p != a and p.is_relative_to(a) for a in allowed):
        raise StorageError("not_cleanable", f"{p.name} is not regenerable data", {"path": p.name})
    if p.is_relative_to(store.root.resolve()) and (store.staging.resolve() in p.parents or
                                                   store.orphans.resolve() in p.parents):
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

    used = referenced_keys(root)
    ref = {"bytes": 0, "files": 0, "entries": 0}
    unref = {"bytes": 0, "files": 0, "entries": 0}
    for key, files in cache_entries(root).items():
        bucket = ref if key in used else unref
        bucket["entries"] += 1
        bucket["files"] += len(files)
        bucket["bytes"] += sum(p.stat().st_size for p in files)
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
    offers = {c: summary(candidates(root, db, store, c)) for c in CATEGORIES}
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


def cleanup(root: Path, data_dir: Path, db: Database, store: ArtifactStore, category: str,
            confirm: dict | None) -> dict:
    """Move every candidate of `category` into a new recycle batch, after the user confirmed its count and size."""
    items = candidates(root, db, store, category)
    found = summary(items)
    _check_confirmed(found, confirm)
    if not items:
        return {"batch": None, **found}
    batch = f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{category}-{uuid.uuid4().hex[:6]}"
    folder = recycle_root(data_dir) / batch
    folder.mkdir(parents=True)
    record = {"batch": batch, "category": category, "created_utc": _now(), "state": "recycled", "items": [],
              "bytes": found["bytes"]}
    root = Path(root)
    for it in items:
        if category == "exports":
            a: Artifact = it["artifact"]
            moved = store.retire(a.id, folder / "artifacts")
            record["items"].append({"id": a.id, "artifact": a.as_dict(), "moved": moved.relative_to(folder).as_posix(),
                                    "bytes": a.bytes})
            continue
        paths = it["path"] if isinstance(it["path"], list) else [it["path"]]
        files = []
        for p in paths:
            rel = p.relative_to(root).as_posix()
            target = folder / "files" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if p.is_file():
                files.append({"path": rel, "bytes": p.stat().st_size, "sha256": sha256_of(p)[0]})
            os.replace(p, target)                                 # same volume: a rename, nothing copied
        record["items"].append({"id": it["id"], "paths": [p.relative_to(root).as_posix() for p in paths],
                                "files": files, "bytes": it["bytes"]})
    (folder / "RECYCLE.json").write_text(json.dumps(record, indent=1, default=str), encoding="utf-8")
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


def restore(root: Path, data_dir: Path, db: Database, store: ArtifactStore, batch: str) -> dict:
    """Put a recycled batch back where it came from (refused, nothing moved, when any original place is taken)."""
    folder, rec = _batch(data_dir, batch)
    if rec.get("state") != "recycled":
        raise StorageError("not_recycled", f"The batch is {rec.get('state')}")
    root = Path(root)
    taken = []
    for it in rec["items"]:
        if "artifact" in it:
            a = Artifact.from_dict(it["artifact"])
            if store.path_of(a).exists():
                taken.append(it["id"])
        else:
            taken += [p for p in it["paths"] if (root / p).exists()]
    if taken:
        raise StorageError("taken", "Some original places are occupied again; nothing was restored", {"items": taken})
    for it in rec["items"]:
        if "artifact" in it:
            store.restore(Artifact.from_dict(it["artifact"]), folder / it["moved"])
            continue
        for p in it["paths"]:
            target = root / p
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(folder / "files" / p, target)
    rec["state"], rec["restored_utc"] = "restored", _now()
    (folder / "RECYCLE.json").write_text(json.dumps(rec, indent=1, default=str), encoding="utf-8")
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
