"""Scene builds started from the studio: scripts/build_dataset.py as a background process (the CLI, unchanged).

One build at a time, and none while a simulation is active (a workspace run of bns.app.workspace_runs, or a job of
the studio's job table that is queued or running): they would compete for the CPU. A build is a folder

    outputs/studio/builds/<id>/state.json   request, command, state, exit code, times, variant, import
    outputs/studio/builds/<id>/build.log    the script's output (stdout and stderr)

with the states queued -> running -> completed | failed. A build whose server stopped while it ran is settled at
the next start: completed (and imported) when the script finished its scene (the summary line in its log and the
scene's scene.xml), interrupted otherwise; a process still alive is followed until it ends. An import that a
stopped server left running is run again (it is idempotent). Responses carry no absolute path (scrub_paths).
Every state change is published on the event stream (topic "dataset"). After a completed build the studio
database imports the new scene (the legacy import: idempotent, it adds only what is new), so the variant appears
in the area's variants and its buildings in the database.

The command is built from validated names only (the area from configs/study_area.yaml, height models from
configs/height_models.yaml, datasets from configs/height_datasets.yaml); the variant name is predicted with the
script's own naming rule and checked against the script's output.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import func, select

from bns.app import workspace_runs as wr
from bns.geospatial import heights as ht
from bns.geospatial import scene_versions
from bns.storage import for_root
from bns_studio.database import Database, uuid7
from bns_studio.database import models as m
from bns_studio.database.events import publish
from bns_studio.errors import ApiError
from bns_studio.services import areas as sa

log = logging.getLogger("bns_studio.dataset_builds")
BUILD_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[0-9a-f]{4}-[0-9a-f]{12}")
DATASET_KEY = re.compile(r"[a-z0-9][a-z0-9_]{0,47}")
ACTIVE = ("queued", "running")
DEFAULT_SEED = 42                     # scripts/build_dataset.py: the documented default seed of a height model
MAX_SEED = 2**31 - 1
TAIL_BYTES = 64 * 1024


def builds_dir(root: Path) -> Path:
    return sa.studio_dir(root) / "builds"


def predict_variant(height_model: str | None, seed: int | None, observations_sha256: str | None,
                    height_datasets: list[str], add_footprints: list[str]) -> str:
    """scripts/build_dataset.py's variant name: "osm" or "<model>-seed<N>", then "+observations-<sha[:8]>",
    "+<height dataset>" for each, "+fp_<footprint dataset>" for each."""
    variant = "osm" if not height_model else f"{height_model}-seed{DEFAULT_SEED if seed is None else seed}"
    if observations_sha256:
        variant += f"+observations-{observations_sha256[:8]}"
    for key in height_datasets:
        variant += f"+{key}"
    for key in add_footprints:
        variant += f"+fp_{key}"
    return variant


def parse_variant(variant: str) -> dict:
    """The build options a variant name stands for (the inverse of predict_variant, observations dropped)."""
    parts = variant.split("+")
    head, rest = parts[0], parts[1:]
    out: dict[str, Any] = {"height_model": None, "seed": None, "height_datasets": [], "add_footprints": []}
    if head != "osm":
        model, sep, seed = head.rpartition("-seed")
        if not sep or not model or not seed.isdigit():
            raise ValueError(f"not a variant name of scripts/build_dataset.py: {variant!r}")
        out["height_model"], out["seed"] = model, int(seed)
    for part in rest:
        if part.startswith("observations-") or re.fullmatch(r"v-[a-f0-9]{12}-[a-f0-9]{12}", part):
            continue
        if part.startswith("fp_"):
            out["add_footprints"].append(part[3:])
        else:
            out["height_datasets"].append(part)
    return out


def _pid_alive(pid: int | None, created: float | None) -> bool:
    if not pid:
        return False
    try:
        import psutil

        p = psutil.Process(pid)
        return created is None or abs(p.create_time() - created) < 2.0
    except Exception:                               # gone, or not inspectable: treated as gone
        return False


class DatasetBuilds:
    def __init__(self, root: Path, db: Database | None, import_scenes: Callable[[], dict] | None = None):
        self.root, self.db, self.import_scenes = Path(root), db, import_scenes
        self.lock = threading.Lock()
        self.threads: dict[str, threading.Thread] = {}
        self._file_locks: dict[str, threading.Lock] = {}
        self._cancel: dict[str, threading.Event] = {}

    # ------------------------------------------------------------------ records
    def _folder(self, build_id: str) -> Path:
        if not BUILD_ID.fullmatch(build_id or ""):
            raise ApiError(404, "not_found", f"No build {build_id!r}")
        names = {p.name for p in builds_dir(self.root).iterdir()} if builds_dir(self.root).is_dir() else set()
        if build_id not in names:
            raise ApiError(404, "not_found", f"No build {build_id!r}")
        return builds_dir(self.root) / build_id

    def _read(self, folder: Path) -> dict:
        return json.loads(sa.retrying_io(lambda: (folder / "state.json").read_text(encoding="utf-8")))

    def _write(self, folder: Path, state: dict) -> None:
        lock = self._file_locks.setdefault(folder.name, threading.Lock())
        with lock:
            sa.atomic_write(folder / "state.json", json.dumps(state, indent=2, ensure_ascii=False).encode("utf-8"))

    def _event(self, state: dict, type_: str | None = None) -> None:
        if self.db is None:
            return
        payload = {k: state.get(k) for k in ("area", "variant", "state", "exit_code", "seconds", "error")}
        payload["import"] = (state.get("import") or {}).get("state")
        try:
            with self.db.session() as s:
                publish(s, "dataset", type_ or f"dataset.build.{state['state']}", state["id"], payload=payload)
        except Exception:                           # the record on disk is the truth; the event is a notification
            log.exception("build %s: event not published", state.get("id"))

    def all(self) -> list[dict]:
        folder = builds_dir(self.root)
        if not folder.is_dir():
            return []
        out = []
        for p in folder.iterdir():
            if BUILD_ID.fullmatch(p.name) and (p / "state.json").is_file():
                try:
                    out.append(self._read(p))
                except (OSError, ValueError):
                    continue
        return sorted(out, key=lambda b: b.get("created_utc") or "", reverse=True)

    def _shown(self, state: dict) -> dict:
        """A record as the API shows it: without absolute paths (error, import error, log lines)."""
        out = dict(state)
        out["error"] = sa.scrub_paths(out.get("error"), self.root)
        if isinstance(out.get("import"), dict):
            out["import"] = {**out["import"], "error": sa.scrub_paths(out["import"].get("error"), self.root)}
        out["log_tail"] = [sa.scrub_paths(ln, self.root) or "" for ln in out.get("log_tail") or []]
        return out

    def list(self, area: str | None = None, limit: int = 20) -> list[dict]:
        return [self._shown(b) for b in self.all() if area is None or b.get("area") == area][:limit]

    def get(self, build_id: str, tail: int = 40) -> dict:
        folder = self._folder(build_id)
        state = self._read(folder)
        state["log_tail"] = self.tail(folder, tail)
        return self._shown(state)

    @staticmethod
    def tail(folder: Path, lines: int) -> list[str]:
        path = folder / "build.log"
        if lines <= 0 or not path.is_file():
            return []
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - TAIL_BYTES))
            text = handle.read().decode("utf-8", errors="replace")
        return text.splitlines()[-lines:]

    def running(self) -> dict | None:
        for b in self.all():
            if b.get("state") in ACTIVE:
                return b
        return None

    # ------------------------------------------------------------------ options and checks
    def _models(self) -> dict[str, ht.HeightModel]:
        path = self.root / "configs" / "height_models.yaml"
        return ht.load_height_models(path) if path.is_file() else {}

    def _datasets(self) -> dict[str, dict]:
        path = self.root / "configs" / "height_datasets.yaml"
        if not path.is_file():
            return {}
        return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("datasets") or {}

    def _extract(self, key: str, names: tuple[str, ...], suffixes: tuple[str, ...]) -> Path | None:
        for n in names:
            for suffix in suffixes:
                p = for_root(self.root).find_raw("heights", key, f"{n}{suffix}")
                if p.is_file():
                    return p
        return None

    def _height_extract(self, key: str, area) -> Path | None:
        """scripts/build_dataset.py --height-dataset: data/raw/heights/<key>/<area>.geojson or .json."""
        return self._extract(key, (area.name,), (".geojson", ".json"))

    def _footprint_extract(self, key: str, area) -> Path | None:
        """scripts/build_dataset.py --add-footprints: the extract of the area, or of the snapshot it shares."""
        return self._extract(key, (area.name, area.snapshot), (".geojson",))

    def options(self, name: str) -> dict:
        area = sa.area_of(self.root, name)
        datasets = self._datasets()
        return {
            "area": name, "default_seed": DEFAULT_SEED,
            "snapshot": sa.snapshot_info(self.root, area),
            "height_models": [{"name": k, "kind": v.kind, "approved": v.approved,
                               "synthetic": v.kind == "synthetic_urban",
                               "rationale": " ".join((v.rationale or "").split())} for k, v in self._models().items()],
            "height_datasets": [{"key": k, "name": d.get("name", k), "licence": d.get("licence"),
                                 "available": self._height_extract(k, area) is not None} for k, d in datasets.items()],
            "footprint_datasets": [{"key": k, "name": d.get("name", k), "licence": d.get("licence"),
                                    "available": self._footprint_extract(k, area) is not None}
                                   for k, d in datasets.items()],
            "worklist_required": bool((sa.area_entry(self.root, name).get("observations") or {}).get("worklist")),
            "running": self.running(),
        }

    def _check(self, name: str, height_model: str | None, seed: int | None, height_datasets: list[str],
               add_footprints: list[str]) -> None:
        area = sa.area_of(self.root, name)
        osm = sa.snapshot_folder(self.root, area.snapshot)
        if not (osm / f"{area.snapshot}.json").is_file() or not (osm / f"{area.snapshot}.meta.json").is_file():
            raise ApiError(409, "snapshot_missing", "The area has no OpenStreetMap snapshot yet: import a file or "
                           "fetch one first", {"snapshot": area.snapshot})
        if height_model is not None and height_model not in self._models():
            raise ApiError(422, "unknown_height_model", f"No height model {height_model!r} in "
                           "configs/height_models.yaml", {"height_model": height_model})
        if seed is not None and not (0 <= seed <= MAX_SEED):
            raise ApiError(422, "invalid_seed", f"The seed must be 0-{MAX_SEED}", {"seed": seed})
        datasets = self._datasets()
        for key in [*height_datasets, *add_footprints]:
            if not DATASET_KEY.fullmatch(key) or key not in datasets:
                raise ApiError(422, "unknown_dataset", f"No dataset {key!r} in configs/height_datasets.yaml",
                               {"dataset": key})
        for key in height_datasets:
            if self._height_extract(key, area) is None:
                raise ApiError(409, "extract_missing", f"No {key} extract for {name} "
                               "(scripts/import_height_dataset.py)", {"dataset": key})
        for key in add_footprints:
            if self._footprint_extract(key, area) is None:
                raise ApiError(409, "extract_missing", f"No {key} footprint extract for {name} "
                               "(scripts/import_height_dataset.py)", {"dataset": key})
        sa.worklist_rows(self.root, name)          # a configured worklist must exist (the script needs it)

    def _cpu_free(self) -> None:
        busy = self.running()
        if busy is not None:
            raise ApiError(409, "build_running", "A scene build is running; one build at a time",
                           {"build_id": busy["id"], "area": busy.get("area")})
        run = wr.active(self.root)
        if run is not None:
            raise ApiError(409, "simulation_running", "A simulation is running; a scene build would compete with it "
                           "for the CPU. Start the build when the simulation has finished",
                           {"run": run.folder.name})
        if self.db is not None:
            from sqlalchemy import or_

            from bns_studio.jobs.supervisor import now_utc

            # a job competes for the CPU when it runs (or is cancelling) or is queued and due; a scheduled job (A17)
            # waiting for its not_before time does not block a build now (the supervisor's own rule)
            due = or_(m.Job.state.in_(("running", "cancelling")),
                      (m.Job.state == "queued") & or_(m.Job.not_before.is_(None), m.Job.not_before <= now_utc()))
            with self.db.session() as s:
                job = s.scalar(select(m.Job.id).where(due).limit(1))
                n = s.scalar(select(func.count()).select_from(m.Job).where(due))
            if job is not None:
                raise ApiError(409, "simulation_running", "A simulation job is queued or running; a scene build "
                               "would compete with it for the CPU", {"job_id": job, "jobs": n})

    # ------------------------------------------------------------------ start, follow
    def start(self, name: str, *, height_model: str | None = None, seed: int | None = None,
              height_datasets: list[str] | None = None, add_footprints: list[str] | None = None,
              observations: tuple[bytes, list[str]] | None = None, origin: str = "build",
              versioned: bool = False, force_new: bool = False) -> dict:
        """Start a build (202): `observations` = (the CSV bytes, the observation ids) for "apply observations"."""
        height_datasets, add_footprints = list(height_datasets or []), list(add_footprints or [])
        if height_model is None:
            seed = None                             # the script ignores a seed without a height model
        self._check(name, height_model, seed, height_datasets, add_footprints)
        obs_sha = hashlib.sha256(observations[0]).hexdigest() if observations else None
        variant = predict_variant(height_model, seed, obs_sha, height_datasets, add_footprints)
        with self.lock:
            self._cpu_free()
            build_id = uuid7()
            fingerprint = None
            version_suffix = None
            if versioned:
                try:
                    inputs = scene_versions.build_inputs(self.root, name, height_model, seed, height_datasets,
                                                        add_footprints, obs_sha)
                    fingerprint = scene_versions.identity(inputs)
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    raise ApiError(422, "build_inputs_invalid", "Scene inputs could not be verified",
                                   {"reason": sa.scrub_paths(str(exc), self.root)}) from exc
                if not force_new:
                    for previous in self.all():
                        if (previous.get("area") == name and previous.get("state") == "completed"
                                and previous.get("fingerprint") == fingerprint
                                and scene_versions.verified_manifest(self.root, name, previous["variant"],
                                                                    fingerprint) is not None):
                            # Retry a failed database import without rebuilding a verified scene.
                            if self.import_scenes and (previous.get("import") or {}).get("state") != "completed":
                                self._import(builds_dir(self.root) / previous["id"], previous, resumed=True)
                            return {**self._shown(previous), "reused": True}
                version_suffix = f"v-{fingerprint[:12]}-{build_id.replace('-', '')[-12:]}"
                variant += "+" + version_suffix
                if len(variant) > 128:
                    raise ApiError(422, "variant_too_long", "Select fewer supplementary sources for this version")
            if (for_root(self.root).scenes / name / variant).exists() or \
                    (for_root(self.root).datasets / name / variant).exists():
                raise ApiError(409, "variant_exists", f"The variant {variant} of {name} exists; a scene is never "
                               "rebuilt in place" + (" (these observations are already applied)" if obs_sha else ""),
                               {"variant": variant})
            obs_file = None
            obs_path = None
            if observations:
                # the same content as an earlier apply whose build failed: that file, not a duplicate
                path = sa.existing_observations_file(self.root, name, obs_sha)
                if path is None:
                    path = sa.observations_file(self.root, name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with open(path, "xb") as handle:    # a new raw file, never an existing one
                        handle.write(observations[0])
                obs_path = path
                obs_file = for_root(self.root).rel(path)
                if self.db is not None:
                    sa.mark_exported(self.db, name, observations[1], obs_file, obs_sha)
            folder = builds_dir(self.root) / build_id
            folder.mkdir(parents=True)
            command = [sys.executable, str(self.root / "scripts" / "build_dataset.py"), "--area", name]
            if height_model:
                command += ["--height-model", height_model]
                if seed is not None:
                    command += ["--seed", str(seed)]
            if obs_path:
                command += ["--observations", str(obs_path)]
            for key in height_datasets:
                command += ["--height-dataset", key]
            for key in add_footprints:
                command += ["--add-footprints", key]
            if version_suffix:
                command += ["--scene-version", version_suffix, "--build-fingerprint", fingerprint]
            state = {"id": build_id, "area": name, "origin": origin, "variant": variant,
                     "fingerprint": fingerprint,
                     "options": {"height_model": height_model, "seed": seed, "height_datasets": height_datasets,
                                 "add_footprints": add_footprints, "observations": obs_file,
                                 "observations_sha256": obs_sha,
                                 "observation_count": len(observations[1]) if observations else 0},
                     "command": ["python", *[Path(c).relative_to(self.root).as_posix() if c.startswith(str(self.root))
                                             else c for c in command[1:]]],
                     "state": "queued", "created_utc": sa.utc_now(), "started_utc": None, "finished_utc": None,
                     "exit_code": None, "seconds": None, "pid": None, "process_created": None, "error": None,
                     "note": None, "built_variant": None, "import": None}
            self._write(folder, state)
            self._event(state)
            thread = threading.Thread(target=self._run, args=(folder, command, state), daemon=True,
                                      name=f"scene-build-{build_id[:8]}")
            self.threads[build_id] = thread
            self._cancel[build_id] = threading.Event()
            state["state"] = "running"              # visible to running() before the lock is released
            state["started_utc"] = sa.utc_now()
            self._write(folder, state)
            thread.start()
        return state

    def cancel(self, build_id: str) -> dict:
        folder = self._folder(build_id)
        with self.lock:
            state = self._read(folder)
            event = self._cancel.get(build_id)
            if state["state"] not in ACTIVE or event is None:
                raise ApiError(409, "build_not_cancellable",
                               "Only a running build owned by this server can be cancelled")
            event.set()
        return self.get(build_id)

    def _run(self, folder: Path, command: list[str], state: dict) -> None:
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        t0 = time.monotonic()
        code = None
        cancelled = False
        cancel = self._cancel[state['id']]
        try:
            with open(folder / "build.log", "wb") as logf:
                try:
                    proc = subprocess.Popen(command, cwd=self.root, stdout=logf, stderr=subprocess.STDOUT,
                                            stdin=subprocess.DEVNULL, env=env, creationflags=flags)
                except OSError as exc:              # the process could not be started
                    log.exception("build %s could not start", state["id"])
                    state["error"] = f"the build could not start: {type(exc).__name__}: {exc}"
                    proc = None
                if proc is not None:
                    state["pid"] = proc.pid
                    try:
                        import psutil

                        state["process_created"] = psutil.Process(proc.pid).create_time()
                    except Exception:
                        state["process_created"] = None
                    try:
                        self._write(folder, state)
                        self._event(state)
                    except OSError:                 # the record is written again when the process ends
                        log.exception("build %s: state not recorded while running", state["id"])
                    while True:
                        try:
                            code = proc.wait(timeout=0.25)
                            break
                        except subprocess.TimeoutExpired:
                            if cancel.is_set():
                                cancelled = True
                                proc.terminate()
                                try:
                                    code = proc.wait(timeout=5)
                                except subprocess.TimeoutExpired:
                                    proc.kill()
                                    code = proc.wait()
                                break
        except OSError as exc:                      # the log file could not be opened
            log.exception("build %s: no log file", state["id"])
            state["error"] = f"{type(exc).__name__}: {exc}"
        state["exit_code"], state["seconds"] = code, round(time.monotonic() - t0, 2)
        state["finished_utc"] = sa.utc_now()
        lines = self.tail(folder, 400)
        pattern = re.compile(rf"^{re.escape(state['area'])} \[(?P<v>[^\]]+)\]: ")
        built = next((mt.group("v") for ln in lines if (mt := pattern.match(ln))), None)
        state["built_variant"] = built
        scene = for_root(self.root).scenes / state["area"] / (built or state["variant"]) / "scene.xml"
        verified = (scene_versions.verified_manifest(self.root, state["area"], state["variant"],
                                                     state["fingerprint"]) if state.get("fingerprint") else None)
        if ((code == 0 and scene.is_file() and (not state.get("fingerprint") or verified))
                or (cancelled and verified)):
            state["state"] = "completed"
            if built and built != state["variant"]:
                state["state"] = "failed"
                state["error"] = f"the script built {built}, the studio expected {state['variant']}"
        else:
            state["state"] = "cancelled" if cancelled else "failed"
            if state["error"] is None:
                state["error"] = "\n".join(lines[-12:]) or f"exit code {code}"
        self._write(folder, state)
        self._cancel.pop(state["id"], None)
        self._event(state)
        if state["state"] == "completed":
            self._import(folder, state)

    def _import(self, folder: Path, state: dict, resumed: bool = False) -> None:
        """The database import after a completed build (idempotent), recorded on the build."""
        if self.import_scenes is None:
            return
        state["import"] = {"state": "running", "started_utc": sa.utc_now(), **({"resumed": True} if resumed else {})}
        self._write(folder, state)
        try:
            result = self.import_scenes()
        except Exception as exc:
            log.exception("build %s: import failed", state["id"])
            result = {"state": "failed", "error": f"{type(exc).__name__}: {exc}"}
        state["import"] = {**result, "finished_utc": sa.utc_now(), **({"resumed": True} if resumed else {})}
        self._write(folder, state)
        self._event(state, "dataset.imported")

    def wait(self, build_id: str, timeout: float = 300.0) -> dict:
        thread = self.threads.get(build_id)
        if thread is not None:
            thread.join(timeout)
        return self.get(build_id)

    def reconcile(self) -> list[str]:
        """At start-up: a build left queued or running by a stopped server is settled (completed and imported when
        its script finished the scene, interrupted otherwise); one whose process is still alive is followed until it
        ends; an import left running is run again. Returns the ids settled or resumed now."""
        changed = []
        for b in self.all():
            if b["id"] in self.threads and self.threads[b["id"]].is_alive():
                continue
            folder = builds_dir(self.root) / b["id"]
            if b.get("state") == "completed" and (b.get("import") or {}).get("state") == "running":
                self._background(b["id"], self._import, folder, b, True)
                changed.append(b["id"])
            elif b.get("state") in ACTIVE:
                if _pid_alive(b.get("pid"), b.get("process_created")):
                    self._background(b["id"], self._follow_orphan, folder, b)
                    continue
                self._settle(folder, b)
                changed.append(b["id"])
        return changed

    def _background(self, build_id: str, target, *args) -> None:
        thread = threading.Thread(target=target, args=args, daemon=True, name=f"scene-build-{build_id[:8]}")
        self.threads[build_id] = thread
        thread.start()

    def _follow_orphan(self, folder: Path, b: dict) -> None:
        while _pid_alive(b.get("pid"), b.get("process_created")):
            time.sleep(0.5)
        self._settle(folder, b)

    def _finished_scene(self, folder: Path, b: dict) -> str | None:
        """The variant an orphaned build finished: its log's summary line (printed after every output is written)
        and that variant's scene.xml; None when the script did not get that far."""
        pattern = re.compile(rf"^{re.escape(b['area'])} \[(?P<v>[^\]]+)\]: ")
        built = next((mt.group("v") for ln in self.tail(folder, 400) if (mt := pattern.match(ln))), None)
        if b.get("fingerprint"):
            return (b["variant"] if scene_versions.verified_manifest(self.root, b["area"], b["variant"],
                                                                     b["fingerprint"]) else None)
        if built and (for_root(self.root).scenes / b["area"] / built / "scene.xml").is_file():
            return built
        return None

    def _settle(self, folder: Path, b: dict) -> None:
        built = self._finished_scene(folder, b)
        if built is None:
            self._interrupt(folder, b)
            return
        b.update(state="completed", finished_utc=sa.utc_now(), built_variant=built, variant=built,
                 note="the server stopped while this build ran; the script finished its scene (its exit code is "
                      "not known)")
        self._write(folder, b)
        self._event(b)
        self._import(folder, b)

    def _interrupt(self, folder: Path, b: dict) -> None:
        b.update(state="interrupted", finished_utc=sa.utc_now(),
                 error="the server stopped while this build ran and the script did not finish its scene; its exit "
                       "code is not known")
        self._write(folder, b)
        self._event(b)
