"""Path-gain cache: one entry per propagation job key, published only from clean workers.

An entry is two files: <key>.npz (the path-gain map) and <key>.json (its
manifest, including the SHA-256 of the .npz). The manifest is written last, and
an entry counts only if both exist and the checksum matches, so a half-written
or damaged entry is never read. Numeric validity is also required: a checksum
alone cannot establish that the solver returned usable linear path gains.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile

import numpy as np

_SCENE_FILES = ("scene.xml",)


def scene_fingerprint(scene_dir: Path | None) -> str:
    """Hash of what the ray tracer reads: scene.xml and every mesh file."""
    if scene_dir is None:
        return "empty-scene"
    scene_dir = Path(scene_dir)
    digest = hashlib.sha256()
    files = [scene_dir / name for name in _SCENE_FILES] + sorted((scene_dir / "meshes").glob("*.ply"))
    for path in files:
        digest.update(path.relative_to(scene_dir).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class InvalidPathGain(ValueError):
    """The solver produced data outside the existing radio evaluator's domain."""


def validate_path_gain(values: np.ndarray) -> np.ndarray:
    gain = np.asarray(values, dtype=np.float64)
    if not np.all(np.isfinite(gain)):
        count = int(np.count_nonzero(~np.isfinite(gain)))
        raise InvalidPathGain(f"Path gain contains NaN or infinite values ({count} cells).")
    if np.any(gain < 0) or np.any(gain > 1):
        raise InvalidPathGain("Path gain must lie between 0 (no path) and 1.")
    return gain


def _read_entry(data: Path, meta: Path):
    """A missing, unreadable, checksum-invalid or numerically invalid entry is a cache miss."""
    try:
        manifest = json.loads(meta.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("npz_sha256") != _sha256(data):
            return None
        with np.load(data, allow_pickle=False) as archive:
            gain = validate_path_gain(archive["path_gain"])
        return gain, manifest
    except (OSError, ValueError, TypeError, KeyError, EOFError, BadZipFile):
        return None


class PathGainCache:
    def __init__(self, root: Path):
        self.root = Path(root)

    def paths(self, key: str) -> tuple[Path, Path]:
        folder = self.root / key[:2]
        return folder / f"{key}.npz", folder / f"{key}.json"

    def get(self, key: str):
        """(path gain, manifest) for a valid entry, else None."""
        data, meta = self.paths(key)
        if not (data.exists() and meta.exists()):
            return None
        return _read_entry(data, meta)

    def has(self, key: str) -> bool:
        return self.get(key) is not None

    @staticmethod
    def write_entry(folder: Path, key: str, path_gain: np.ndarray, manifest: dict) -> None:
        """Write an entry into a worker's staging folder (not yet visible in the cache)."""
        folder = Path(folder)
        # Reject invalid output before staging anything. No zero filling, clipping or imputation.
        gain = validate_path_gain(path_gain)
        np.savez_compressed(folder / f"{key}.npz", path_gain=gain)
        full = {**manifest, "key": key, "npz_sha256": _sha256(folder / f"{key}.npz")}
        (folder / f"{key}.json").write_text(json.dumps(full, indent=2), encoding="utf-8")

    def publish(self, staging: Path, keys: list[str]) -> None:
        """Move staged entries into the cache: data first, manifest last, each by atomic rename."""
        staging = Path(staging)
        for key in keys:
            for suffix in (".npz", ".json"):
                if not (staging / f"{key}{suffix}").exists():
                    raise FileNotFoundError(f"Entry {key} was not staged in {staging}.")
        # Validate the entire staged batch before publishing any of it.
        for key in keys:
            if _read_entry(staging / f"{key}.npz", staging / f"{key}.json") is None:
                raise InvalidPathGain(f"Invalid staged path-gain entry: {key}. No batch entries published.")
        for key in keys:
            data, meta = self.paths(key)
            if self.get(key) is not None:
                continue  # another worker may already have published a valid entry
            if data.exists() or meta.exists():
                # Preserve rejected legacy data outside the active cache for diagnosis.
                rejected = self.root.with_name(self.root.name + "-rejected") / key / uuid4().hex
                rejected.mkdir(parents=True, exist_ok=False)
                for old in (data, meta):
                    if old.exists():
                        shutil.copy2(old, rejected / old.name)
            data.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staging / f"{key}.npz", data)
            os.replace(staging / f"{key}.json", meta)
