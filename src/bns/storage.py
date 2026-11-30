"""Where user data lives: the one resolver of workspace storage paths.

The application (code, `configs/` research configuration, the hashed research raw data under `data/raw/`) is
immutable at run time. Everything users create (database, study-area records, raw building data they import,
processed datasets, scenes, runs, caches, maps, exports, backups) lives in a *workspace*.

Two layouts:

- ``legacy`` (default, nothing configured): the workspace is the repository itself, with the paths every component
  used before this module existed (outputs/studio, data/scenes, outputs/runs, ...). Existing installations keep
  working unchanged; this is the compatibility layer. Study areas created in the studio are written to
  outputs/studio/areas/study_area.yaml (git-ignored; Task 06), never to the tracked configs/study_area.yaml; areas
  earlier versions appended there are still read.
- ``workspace`` (``BNS_WORKSPACE`` = an absolute folder, anywhere, spaces and Arabic allowed): one folder per kind
  directly under it. Nothing is written into the repository; user study areas go to the workspace's own
  ``study_areas/study_area.yaml`` (same schema), read together with the research configuration by
  `bns.geospatial.study_area.load_area_configs`. Raw data is read from the workspace first, then from the
  committed research data (`find_raw`).

A component that is given a tree as its root (tests, archives, `Settings.root`) uses that tree's legacy layout
(`for_root`); the application root maps to the configured workspace. No other module builds these paths.
This module imports only the standard library (bns.runtime and the studio import it).
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

ENV = "BNS_WORKSPACE"
LEGACY = "legacy"
WORKSPACE = "workspace"
APP_ROOT = Path(__file__).resolve().parents[2]

# kind -> path relative to the workspace root, per layout
_LAYOUT: dict[str, dict[str, str]] = {
    LEGACY: {
        "studio_dir": "outputs/studio", "study_areas": "outputs/studio/areas", "raw": "data/raw",
        "datasets": "outputs/datasets", "scenes": "data/scenes", "runs": "outputs/runs", "cache": "data/cache",
        "maps": "data/tiles", "exports": "outputs/studio/artifacts", "backups": "outputs/studio/backups",
        "experiments": "outputs/experiments", "app_runs": "outputs/app_runs", "app_state": "outputs/app_state",
        "validation": "outputs/validation",
    },
    WORKSPACE: {
        "studio_dir": "studio", "study_areas": "study_areas", "raw": "raw", "datasets": "datasets",
        "scenes": "scenes", "runs": "runs", "cache": "cache", "maps": "maps", "exports": "studio/artifacts",
        "backups": "studio/backups", "experiments": "experiments", "app_runs": "app_runs", "app_state": "app_state",
        "validation": "validation",
    },
}
# parts of the application that are never a workspace (code, research configuration, research raw data)
_PROTECTED = ("src", "backend", "frontend", "scripts", "configs", "tests", "data/raw", "docs", "validation")
_RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(\..*)?$")
_FORBIDDEN = set('<>:"|?*')


class WorkspaceError(ValueError):
    """The configured workspace cannot be used (a technical problem: the run or server stops)."""


def validate_root(value: str | os.PathLike) -> Path:
    """An absolute folder that Windows can create and that is not part of the application; spaces and any script
    (Arabic included) are allowed. Returns the resolved path; creates nothing."""
    text = os.fspath(value)
    if not text.strip():
        raise WorkspaceError("The workspace path is empty")
    if any(ord(c) < 32 for c in text):
        raise WorkspaceError("The workspace path contains a control character")
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise WorkspaceError(f"The workspace must be an absolute path, not {text!r}")
    parts = path.parts[1:] if path.anchor else path.parts
    for part in parts:
        if _RESERVED.match(part):
            raise WorkspaceError(f"{part!r} is a reserved Windows device name and cannot be a folder")
        if _FORBIDDEN & set(part):
            raise WorkspaceError(f"{part!r} contains a character Windows does not allow in a folder name")
        if part != part.rstrip(" ."):
            raise WorkspaceError(f"{part!r} ends with a space or a dot, which Windows removes")
    resolved = path.resolve()
    if resolved.exists() and not resolved.is_dir():
        raise WorkspaceError(f"{resolved} exists and is not a folder")
    if resolved == APP_ROOT or any(resolved.is_relative_to(APP_ROOT / p) for p in _PROTECTED):
        raise WorkspaceError(f"{resolved} is part of the application; choose a folder outside its code and "
                             "research configuration")
    return resolved


@dataclass(frozen=True)
class Workspace:
    root: Path
    layout: str = LEGACY
    app_root: Path = field(default_factory=lambda: APP_ROOT)

    def __post_init__(self):
        if self.layout not in _LAYOUT:
            raise WorkspaceError(f"Unknown workspace layout {self.layout!r}")
        object.__setattr__(self, "root", Path(self.root))
        object.__setattr__(self, "app_root", Path(self.app_root))

    def _path(self, kind: str) -> Path:
        return self.root.joinpath(*_LAYOUT[self.layout][kind].split("/"))

    # ---- storage kinds
    @property
    def studio_dir(self) -> Path:
        """The studio's data folder: database, job state, import reports, locks."""
        return self._path("studio_dir")

    @property
    def database(self) -> Path:
        return self.studio_dir / "bns.sqlite"

    @property
    def study_areas(self) -> Path:
        """Study-area creation records (outline, how the boundary was given)."""
        return self._path("study_areas")

    @property
    def raw(self) -> Path:
        """Raw building data written by this workspace (OSM snapshots, height datasets)."""
        return self._path("raw")

    @property
    def datasets(self) -> Path:
        """Processed datasets (quality reports, evaluations)."""
        return self._path("datasets")

    @property
    def scenes(self) -> Path:
        return self._path("scenes")

    @property
    def runs(self) -> Path:
        return self._path("runs")

    @property
    def cache(self) -> Path:
        return self._path("cache")

    @property
    def pathgain_cache(self) -> Path:
        return self.cache / "pathgain"

    @property
    def kernel_cache(self) -> Path:
        return self.cache / "drjit"

    @property
    def work_dir(self) -> Path:
        return self.cache / "work"

    @property
    def maps(self) -> Path:
        """Offline map archives (*.pmtiles)."""
        return self._path("maps")

    @property
    def exports(self) -> Path:
        """Exported files and stored artifacts (the studio's artifact store: data_dir/artifacts)."""
        return self._path("exports")

    @property
    def backups(self) -> Path:
        """Database and configuration backups (the studio's data_dir/backups)."""
        return self._path("backups")

    @property
    def experiments(self) -> Path:
        return self._path("experiments")

    @property
    def app_runs(self) -> Path:
        """Run-control folders of runs started from the application."""
        return self._path("app_runs")

    @property
    def app_state(self) -> Path:
        return self._path("app_state")

    @property
    def validation(self) -> Path:
        return self._path("validation")

    # ---- immutable research configuration, and the user records kept beside it
    def research_config(self, name: str) -> Path:
        return self.app_root / "configs" / name

    @property
    def user_area_config(self) -> Path:
        """Where a study area created by a user is written: study_areas/study_area.yaml of the workspace, in both
        layouts (outputs/studio/areas/study_area.yaml in the repository's, git-ignored). The tracked research
        configuration is never written (Task 06); areas appended to it by earlier versions are still read."""
        return self.study_areas / "study_area.yaml"

    @property
    def area_configs(self) -> tuple[Path, ...]:
        """The study-area files to read, research configuration first."""
        return tuple(dict.fromkeys((self.research_config("study_area.yaml"), self.user_area_config)))

    # ---- lookups
    @property
    def raw_dirs(self) -> tuple[Path, ...]:
        """Raw data folders to read, this workspace's first, then the committed research data."""
        return tuple(dict.fromkeys((self.raw, self.app_root / "data" / "raw")))

    def find_raw(self, *parts: str) -> Path:
        """The first existing raw file; otherwise where this workspace would write it."""
        for base in self.raw_dirs:
            candidate = base.joinpath(*parts)
            if candidate.exists():
                return candidate
        return self.raw.joinpath(*parts)

    def scene_dir(self, area: str, variant: str) -> Path:
        return self.scenes / area / variant

    def rel(self, path: os.PathLike | str) -> str:
        """A portable name for messages and records: relative to the workspace or the application, else absolute."""
        p = Path(path)
        for base in (self.root, self.app_root):
            try:
                return p.relative_to(base).as_posix()
            except ValueError:
                continue
        return p.as_posix()

    def record_key(self, path: os.PathLike | str) -> str:
        """The layout-independent name of a file in records (database rows, import keys): the name the legacy
        layout gives it (data/scenes/..., outputs/runs/...), so records stay valid when a workspace moves.
        Files of the application (configs/, research data/raw/) keep their application-relative name."""
        p = Path(path)
        for kind in sorted(_LAYOUT[self.layout], key=lambda k: -len(_LAYOUT[self.layout][k])):
            try:
                rest = p.relative_to(self._path(kind)).as_posix()
            except ValueError:
                continue
            base = _LAYOUT[LEGACY][kind]
            return f"{base}/{rest}" if rest != "." else base
        return self.rel(p)

    def recorded(self, key: str) -> Path:
        """The file a record key names in this workspace (the inverse of record_key); raw data falls back to the
        application's research data, anything else outside the storage kinds is application-relative."""
        key = Path(key).as_posix()
        for kind in sorted(_LAYOUT[LEGACY], key=lambda k: -len(_LAYOUT[LEGACY][k])):
            base = _LAYOUT[LEGACY][kind]
            if key == base or key.startswith(base + "/"):
                rest = key[len(base) + 1:]
                if kind == "raw":
                    return self.find_raw(*rest.split("/")) if rest else self.raw
                return self._path(kind).joinpath(*rest.split("/")) if rest else self._path(kind)
        return self.app_root.joinpath(*key.split("/"))

    def ensure(self) -> Workspace:
        """Create the storage folders (never files; existing content is not touched)."""
        for kind in _LAYOUT[self.layout]:
            self._path(kind).mkdir(parents=True, exist_ok=True)
        return self

    def describe(self) -> dict[str, str]:
        out = {"layout": self.layout, "root": str(self.root), "app_root": str(self.app_root),
               "database": str(self.database)}
        out.update({kind: str(self._path(kind)) for kind in _LAYOUT[self.layout]})
        return out


def open_workspace(root: os.PathLike | str) -> Workspace:
    """A workspace-layout folder (validated; nothing created)."""
    return Workspace(root=validate_root(root), layout=WORKSPACE)


def resolve(env: Mapping[str, str] | None = None) -> Workspace:
    """The configured workspace: BNS_WORKSPACE, else the repository's legacy layout."""
    value = (os.environ if env is None else env).get(ENV, "")
    if not value.strip():
        return Workspace(root=APP_ROOT, layout=LEGACY)
    return open_workspace(value)


def for_root(root: os.PathLike | str) -> Workspace:
    """The workspace of a component given `root`: the configured one for the application root, otherwise the
    legacy layout of that tree (tests, archives and temporary roots keep their own self-contained layout)."""
    path = Path(root)
    try:
        if path.resolve() == APP_ROOT:
            return resolve()
    except OSError:
        pass
    return Workspace(root=path, layout=LEGACY, app_root=path)
