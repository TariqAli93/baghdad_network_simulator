"""Read-only discovery of the legacy data: what a migration would import, with checksums.

Nothing is written, moved or opened for writing. Every file is identified by its path relative to
the project root and its SHA-256, so a later import can prove it read exactly these bytes and a
repeated import can recognise what it already holds (idempotence). An inventory for counts only
(discover(checksums=False), the storage panel) computes no checksum, and incomplete() lists the run
folders without a manifest without reading any manifest: hashing every run's files was most of the
time of those requests (docs/web-studio/phase6-backend.md).

Manifest generations (manifests carry no schema field; docs/web-studio/phase0-baseline.md §5):
  workspace-mixed   source "workspace" with network_carriers (mixed-generation networks, 2026-11-27 evening on)
  workspace         source "workspace", before network_carriers
  classified        a "classification" key (scripts, 2026-11-27 on: compass bearings 0/120/240)
  pre-classification  older runs (yaw 0/120/240 rad convention; classified "Configuration not recorded")
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

RUN_ARRAYS = {"single_site": "bands.npz", "multi_site": "network.npz", "site_plan": "plan.npz"}


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


@dataclass
class FileRecord:
    path: str
    bytes: int
    sha256: str | None              # None: an inventory for counts only (discover(checksums=False))


@dataclass
class RunRecord:
    path: str
    kind: str
    generation: str
    experiment_id: str | None
    created_utc: str | None
    classification: str | None
    files: int
    bytes: int
    manifest: FileRecord
    arrays: FileRecord | None
    missing: list[str] = field(default_factory=list)


@dataclass
class Inventory:
    root: str
    experiments: list[FileRecord] = field(default_factory=list)
    deleted_experiments: list[FileRecord] = field(default_factory=list)
    runs: list[RunRecord] = field(default_factory=list)
    validations: list[RunRecord] = field(default_factory=list)
    other_result_folders: list[str] = field(default_factory=list)   # convergence, height sensitivity, Phase 0 E1-E5
    # run folders that lost their manifest (e.g. only the git-ignored cells_*.csv left): reported, never
    # reconstructed; a migration imports nothing from them
    incomplete_runs: list[dict] = field(default_factory=list)
    app_runs: dict = field(default_factory=dict)
    pathgain_cache: dict = field(default_factory=dict)
    scenes: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "experiments": len(self.experiments), "deleted_experiments": len(self.deleted_experiments),
            "runs": len(self.runs), "runs_by_kind": dict(Counter(r.kind for r in self.runs)),
            "runs_by_generation": dict(Counter(r.generation for r in self.runs)),
            "runs_with_missing_files": sum(1 for r in self.runs if r.missing),
            "validations": len(self.validations), "other_result_folders": len(self.other_result_folders),
            "incomplete_runs": len(self.incomplete_runs),
            "app_runs": self.app_runs,
            "pathgain_cache": self.pathgain_cache, "scenes": len(self.scenes), "warnings": len(self.warnings)}

    def to_dict(self) -> dict:
        return {"summary": self.summary(), **asdict(self)}


def _record(root: Path, path: Path, checksums: bool = True) -> FileRecord:
    return FileRecord(path.relative_to(root).as_posix(), path.stat().st_size, sha256(path) if checksums else None)


def generation(manifest: dict) -> str:
    if manifest.get("source") == "workspace":
        return "workspace-mixed" if "network_carriers" in manifest else "workspace"
    return "classified" if "classification" in manifest else "pre-classification"


def _run(root: Path, folder: Path, inv: Inventory, checksums: bool = True) -> RunRecord | None:
    mpath = folder / "manifest.json"
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        inv.warnings.append(f"{folder.relative_to(root).as_posix()}: unreadable manifest ({exc})")
        return None
    kind = manifest.get("kind") or "single_site"         # single-site manifests have no kind
    files = [p for p in folder.rglob("*") if p.is_file()]
    arrays_name = RUN_ARRAYS.get(kind)
    arrays = folder / arrays_name if arrays_name else None
    # kinds without an array file (antenna_placement) keep their results in the manifest
    missing = [n for n in ("summary.json", arrays_name) if arrays_name and n and not (folder / n).exists()]
    cls = manifest.get("classification")
    return RunRecord(
        path=folder.relative_to(root).as_posix(), kind=kind, generation=generation(manifest),
        experiment_id=manifest["experiment"].get("id") if isinstance(manifest.get("experiment"), dict) else None,
        created_utc=manifest.get("created_utc"),
        classification=(cls.get("result") if isinstance(cls, dict) else cls) if cls else None,
        files=len(files), bytes=sum(p.stat().st_size for p in files),
        manifest=_record(root, mpath, checksums),
        arrays=_record(root, arrays, checksums) if arrays is not None and arrays.exists() else None, missing=missing)


def incomplete(root: Path) -> tuple[list[dict], list[str], list[str]]:
    """(run folders without a manifest, other result folders, their warnings) under outputs/runs; no file is read."""
    root = Path(root).resolve()
    runs, other, warnings = [], [], []
    for folder in sorted((root / "outputs" / "runs").glob("*/*")):
        if not folder.is_dir() or (folder / "manifest.json").exists():
            continue
        rel = folder.relative_to(root).as_posix()
        if folder.parent.name in ("development", "research"):
            present = sorted(p.name for p in folder.iterdir() if p.is_file())
            runs.append({"path": rel, "files_present": present})
            warnings.append(f"{rel}: no manifest.json (present: {', '.join(present) or 'nothing'})")
        else:
            other.append(rel)
    return runs, other, warnings


def discover(root: Path, *, checksums: bool = True) -> Inventory:
    """The inventory; checksums=False: the same inventory without any file's SHA-256 (counts only)."""
    root = Path(root).resolve()
    inv = Inventory(root=str(root))
    exp_dir = root / "outputs" / "experiments"
    inv.experiments = [_record(root, p, checksums) for p in sorted(exp_dir.glob("*.json"))]
    inv.deleted_experiments = [_record(root, p, checksums) for p in sorted((exp_dir / ".deleted").glob("*.json"))]
    for manifest in sorted((root / "outputs" / "runs").glob("*/*/manifest.json")):
        if (r := _run(root, manifest.parent, inv, checksums)) is not None:
            inv.runs.append(r)
    inv.incomplete_runs, inv.other_result_folders, warnings = incomplete(root)
    inv.warnings.extend(warnings)
    for manifest in sorted((root / "outputs" / "validation").glob("*/manifest.json")):
        if (r := _run(root, manifest.parent, inv, checksums)) is not None:
            inv.validations.append(r)
    app_runs = root / "outputs" / "app_runs"
    inv.app_runs = {"workspace": len(list((app_runs / "workspace").glob("*/request.json"))),
                    "script": len(list(app_runs.glob("*/request.json")))}
    cache = root / "data" / "cache" / "pathgain"
    entries = list(cache.glob("*/*.npz"))
    orphans = sum(1 for m in cache.glob("*/*.json") if not m.with_suffix(".npz").exists())
    inv.pathgain_cache = {"entries": len(entries), "bytes": sum(p.stat().st_size for p in entries),
                          "orphan_metadata": orphans}
    work = root / "data" / "cache" / "work"
    leftovers = [p.name for p in work.glob("run-*")] if work.exists() else []
    if leftovers:
        inv.warnings.append(f"data/cache/work holds {len(leftovers)} work folder(s) of interrupted runs: {leftovers}")
    for scene in sorted((root / "data" / "scenes").glob("*/*/scene.xml")):
        inv.scenes.append({"area": scene.parent.parent.name, "variant": scene.parent.name,
                           "quality_report": (scene.parent / "quality_report.json").exists()})
    return inv


if __name__ == "__main__":
    import argparse
    import sys

    from bns.runtime import PROJECT_ROOT

    ap = argparse.ArgumentParser(description="Read-only inventory of the legacy data (JSON on stdout or --out)")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    data = discover(PROJECT_ROOT).to_dict()
    text = json.dumps(data, indent=1, ensure_ascii=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(json.dumps(data["summary"], indent=1), file=sys.stdout)
