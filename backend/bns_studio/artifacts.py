"""Atomic publication of files the studio creates (reports, exports, later imported uploads).

    path = store.stage("report", "Run summary.html")     # write the file there
    artifact = store.publish(path, expected_sha256=...)  # checksum, verify, os.replace, record

Layout under settings.data_dir / "artifacts":

    .staging/<token>-<kind>-<filename>        files being written (token: 32 hex digits)
    <kind>/<sha256[:2]>/<sha256>-<filename>   published files (content-addressed, never rewritten)
    .orphaned/                                staged leftovers older than an hour (moved by reconcile, never deleted)
    index.json                                the records (written atomically)

An artifact's id is "<kind>-<sha256>": the same content published twice under one kind is one artifact (the first
file name is kept). The index sits behind `JsonIndex.record / lookup / all`; the database's artifacts table
replaces it by passing another index object. No path ever comes from a client: downloads go by id, and the id
only selects a record, whose stored kind, checksum and file name rebuild the path.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import threading
import time
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

KIND = re.compile(r"[a-z][a-z0-9_]{0,31}")
SHA256 = re.compile(r"[0-9a-f]{64}")
ARTIFACT_ID = re.compile(r"(?P<kind>[a-z][a-z0-9_]{0,31})-(?P<sha>[0-9a-f]{64})")
TOKEN = re.compile(r"[0-9a-f]{32}")
STAGED = re.compile(r"(?P<token>[0-9a-f]{32})-(?P<kind>[a-z][a-z0-9_]{0,31})-(?P<filename>.+)")
PUBLISHED = re.compile(r"(?P<sha>[0-9a-f]{64})-(?P<filename>.+)")
ORPHAN_AGE_S = 3600.0
MAX_NAME = 120
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


class ArtifactError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def safe_filename(name: str) -> str:
    """A file name safe on every platform: the last path part, letters/digits/._- only, no leading dot, no
    Windows device name, at most MAX_NAME characters (extension kept)."""
    name = unicodedata.normalize("NFKC", str(name)).replace("\\", "/").rsplit("/", 1)[-1]
    out = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in name)
    out = re.sub(r"_+", "_", out).strip(" .")
    out = out.lstrip(".-")
    if not out:
        out = "artifact"
    stem, dot, ext = out.rpartition(".")
    if not dot:
        stem, ext = out, ""
    if stem.split(".")[0].upper() in _RESERVED:
        stem = "_" + stem
    ext = ext[:16]
    stem = stem[:MAX_NAME - len(ext) - 1] if ext else stem[:MAX_NAME]
    return f"{stem}.{ext}" if ext else stem


def check_kind(kind: str) -> str:
    if not KIND.fullmatch(kind or ""):
        raise ArtifactError("invalid_kind", f"Not an artifact kind: {kind!r}")
    return kind


@dataclass(frozen=True)
class Artifact:
    kind: str
    sha256: str
    bytes: int
    filename: str
    media_type: str
    created: str
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def id(self) -> str:
        """kind-<SHA-256 of the content's SHA-256, the file name and the metadata>: identical bytes published for
        another run or under another name are another record (the file on disk is shared when the name is too)."""
        return f"{self.kind}-{record_key(self.sha256, self.filename, self.meta)}"

    @property
    def relative_path(self) -> str:
        return f"{self.kind}/{self.sha256[:2]}/{self.sha256}-{self.filename}"

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, **asdict(self)}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Artifact:
        return cls(kind=d["kind"], sha256=d["sha256"], bytes=int(d["bytes"]), filename=d["filename"],
                   media_type=d.get("media_type") or "application/octet-stream", created=d.get("created", ""),
                   meta=dict(d.get("meta") or {}))


class Index(Protocol):
    def record(self, artifact: Artifact) -> None: ...
    def lookup(self, artifact_id: str) -> Artifact | None: ...
    def all(self) -> list[Artifact]: ...
    def remove(self, artifact_id: str) -> None: ...


class JsonIndex:
    """artifacts/index.json, rewritten atomically (temporary file, fsync, os.replace) under a lock."""

    _locks: dict[str, threading.Lock] = {}
    _guard = threading.Lock()

    def __init__(self, path: Path):
        self.path = Path(path)
        with self._guard:
            self.lock = self._locks.setdefault(str(self.path), threading.Lock())

    def _read(self) -> dict[str, dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        items = data.get("artifacts") if isinstance(data, dict) else None
        if not isinstance(items, dict):
            raise ArtifactError("index_unreadable", f"{self.path} is not an artifact index")
        return items

    def _write(self, items: dict[str, dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex}.partial")
        with open(partial, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "artifacts": items}, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(partial, self.path)

    def record(self, artifact: Artifact) -> None:
        with self.lock:
            items = self._read()
            items[artifact.id] = artifact.as_dict()
            self._write(items)

    def lookup(self, artifact_id: str) -> Artifact | None:
        with self.lock:
            entry = self._read().get(artifact_id)
        return Artifact.from_dict(entry) if entry else None

    def all(self) -> list[Artifact]:
        with self.lock:
            items = self._read()
        return sorted((Artifact.from_dict(v) for v in items.values()), key=lambda a: (a.created, a.id))

    def remove(self, artifact_id: str) -> None:
        with self.lock:
            items = self._read()
            if items.pop(artifact_id, None) is not None:
                self._write(items)


@dataclass
class ReconcileReport:
    checked_at: str
    orphaned: list[str] = field(default_factory=list)       # staged leftovers moved to .orphaned/
    in_progress: list[str] = field(default_factory=list)    # staged files younger than an hour (left alone)
    missing: list[str] = field(default_factory=list)        # ids whose file is missing (record kept)
    damaged: list[str] = field(default_factory=list)        # ids whose file has another size (left alone)
    reindexed: list[str] = field(default_factory=list)      # published files without a record, re-recorded
    unrecognised: list[str] = field(default_factory=list)   # other files under artifacts/ (left alone)
    verified: int = 0                                       # records whose file was hashed (verify=True)
    checksum_failed: list[str] = field(default_factory=list)   # ids whose file has another SHA-256 (left alone)


@dataclass
class VerifyReport:
    """The SHA-256 of every (or every named) artifact against its record; nothing is deleted or forgotten."""
    checked_at: str
    checked: int = 0
    ok: list[str] = field(default_factory=list)
    damaged: list[dict] = field(default_factory=list)       # id, expected/actual sha256, bytes
    missing: list[str] = field(default_factory=list)        # recorded, file absent
    unknown: list[str] = field(default_factory=list)        # ids asked for that have no record


def record_key(sha256: str, filename: str, meta: dict[str, Any] | None) -> str:
    """The record part of an artifact id (see Artifact.id)."""
    body = json.dumps([sha256, filename, meta or {}], sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      default=str)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_of(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


class ArtifactStore:
    def __init__(self, data_dir: Path, index: Index | None = None):
        self.root = Path(data_dir) / "artifacts"
        self.staging = self.root / ".staging"
        self.orphans = self.root / ".orphaned"
        self.index: Index = index or JsonIndex(self.root / "index.json")

    # ------------------------------------------------------------ publication
    def stage(self, kind: str, filename: str) -> Path:
        """A fresh path in the staging folder for the caller to write (the folder is created)."""
        check_kind(kind)
        self.staging.mkdir(parents=True, exist_ok=True)
        return self.staging / f"{uuid.uuid4().hex}-{kind}-{safe_filename(filename)}"

    def _parse_staged(self, staged: Path) -> tuple[str, str]:
        staged = Path(staged)
        m = STAGED.fullmatch(staged.name)
        if os.path.abspath(staged.parent) != os.path.abspath(self.staging) or not m:
            raise ArtifactError("not_staged", "Only files from ArtifactStore.stage can be published")
        return m["kind"], m["filename"]

    def publish(self, staged: Path, expected_sha256: str | None = None, *, media_type: str | None = None,
                meta: dict[str, Any] | None = None) -> Artifact:
        """Checksum the staged file, verify it, move it into place atomically and record it."""
        kind, filename = self._parse_staged(staged)
        if expected_sha256 is not None and not SHA256.fullmatch(expected_sha256.lower()):
            raise ArtifactError("invalid_checksum", "expected_sha256 must be 64 hexadecimal digits")
        try:
            with open(staged, "rb+") as f:           # durable before it becomes visible
                os.fsync(f.fileno())
        except FileNotFoundError as exc:
            raise ArtifactError("not_staged", "The staged file does not exist (never written, or published)") from exc
        digest, size = sha256_of(staged)
        if expected_sha256 is not None and digest != expected_sha256.lower():
            raise ArtifactError("checksum_mismatch",
                                f"SHA-256 of the staged file is {digest}, not {expected_sha256.lower()}")
        existing = self.index.lookup(f"{kind}-{record_key(digest, filename, dict(meta or {}))}")
        if existing is not None and self.path_of(existing).is_file():
            os.remove(staged)                        # the same content, name and metadata already published
            return existing
        artifact = Artifact(kind=kind, sha256=digest, bytes=size, filename=filename,
                            media_type=media_type or mimetypes.guess_type(filename)[0] or "application/octet-stream",
                            created=_now(), meta=dict(meta or {}))
        target = self.path_of(artifact)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staged, target)
        self.index.record(artifact)
        return artifact

    def verify(self, ids: list[str] | None = None) -> VerifyReport:
        """Hash every recorded file (or the named ones) and compare with its record. Damaged or missing files are
        reported, never deleted, moved or re-recorded."""
        report = VerifyReport(checked_at=_now())
        records = self.index.all() if ids is None else []
        if ids is not None:
            for artifact_id in ids:
                a = self.lookup(artifact_id)
                (records.append(a) if a is not None else report.unknown.append(artifact_id))
        for a in records:
            path = self.path_of(a)
            report.checked += 1
            try:
                digest, size = sha256_of(path)
            except OSError:
                report.missing.append(a.id)
                continue
            if digest == a.sha256 and size == a.bytes:
                report.ok.append(a.id)
            else:
                report.damaged.append({"id": a.id, "expected_sha256": a.sha256, "actual_sha256": digest,
                                       "bytes": size, "expected_bytes": a.bytes})
        return report

    def retire(self, artifact_id: str, folder: Path) -> Path:
        """Move a published file out of the store (into `folder`, e.g. a recycle folder) and forget its record; the
        caller keeps the record to bring it back with restore(). Returns the moved file's path."""
        a = self.lookup(artifact_id)
        if a is None:
            raise ArtifactError("not_found", f"No artifact {artifact_id!r}")
        target = Path(folder) / a.relative_path
        if target.exists():
            raise ArtifactError("exists", f"{target} exists; a retired file never overwrites another")
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(self.path_of(a), target)
        self.index.remove(a.id)
        return target

    def restore(self, artifact: Artifact, moved: Path) -> Artifact:
        """Bring a retired file back to its published place with its record (checksum verified first)."""
        digest, size = sha256_of(moved)
        if digest != artifact.sha256 or size != artifact.bytes:
            raise ArtifactError("checksum_mismatch", f"{moved} is not the retired artifact {artifact.id}")
        target = self.path_of(artifact)
        if target.exists():
            raise ArtifactError("exists", f"{target} exists")
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(moved, target)
        self.index.record(artifact)
        return artifact

    def discard(self, staged: Path) -> None:
        """Remove a staged file the caller gave up on (only a staged file; published files are never removed)."""
        self._parse_staged(staged)
        Path(staged).unlink(missing_ok=True)

    # ------------------------------------------------------------ reading
    def path_of(self, artifact: Artifact) -> Path:
        return self.root / artifact.kind / artifact.sha256[:2] / f"{artifact.sha256}-{artifact.filename}"

    def lookup(self, artifact_id: str) -> Artifact | None:
        """The record of a valid id (anything else is None before the index is read)."""
        if not ARTIFACT_ID.fullmatch(artifact_id or ""):
            return None
        return self.index.lookup(artifact_id)

    def all(self) -> list[Artifact]:
        return self.index.all()

    # ------------------------------------------------------------ start-up check
    def reconcile(self, now: float | None = None, orphan_age_s: float = ORPHAN_AGE_S,
                  verify: bool = False) -> ReconcileReport:
        """Moves staged leftovers older than orphan_age_s to .orphaned/, reports missing files and files of another
        size, re-records published files whose record was lost (after verifying their checksum), and with `verify`
        hashes every recorded file against its SHA-256 (checksum_failed). Deletes nothing. The start-up check reads
        sizes only (fast); every SHA-256 is verified after start-up in the background (bns_studio.api.data)."""
        now = time.time() if now is None else now
        report = ReconcileReport(checked_at=_now())
        if not self.root.is_dir():
            return report
        try:
            staged = list(os.scandir(self.staging))
        except OSError:
            staged = []
        for e in staged:
            if not e.is_file(follow_symlinks=False):
                continue
            try:
                age = now - e.stat(follow_symlinks=False).st_mtime
            except OSError:
                continue
            if age < orphan_age_s:
                report.in_progress.append(e.name)
                continue
            self.orphans.mkdir(parents=True, exist_ok=True)
            target = self.orphans / e.name
            n = 1
            while target.exists():
                target = self.orphans / f"{e.name}.{n}"
                n += 1
            os.replace(e.path, target)
            report.orphaned.append(e.name)

        records = {a.id: a for a in self.index.all()}
        files_recorded = {(a.kind, a.sha256, a.filename) for a in records.values()}   # one file, possibly many records
        for artifact in records.values():
            path = self.path_of(artifact)
            try:
                size = path.stat().st_size
            except OSError:
                report.missing.append(artifact.id)
                continue
            if size != artifact.bytes:
                report.damaged.append(artifact.id)
                continue
            if verify:
                report.verified += 1
                if sha256_of(path)[0] != artifact.sha256:
                    report.checksum_failed.append(artifact.id)

        for kind_dir in self._dirs(self.root):
            if not KIND.fullmatch(kind_dir.name):
                continue
            for prefix in self._dirs(Path(kind_dir.path)):
                for e in self._files(Path(prefix.path)):
                    m = PUBLISHED.fullmatch(e.name)
                    if not m or m["sha"][:2] != prefix.name:
                        report.unrecognised.append(f"{kind_dir.name}/{prefix.name}/{e.name}")
                        continue
                    if (kind_dir.name, m["sha"], m["filename"]) in files_recorded:
                        continue
                    digest, size = sha256_of(Path(e.path))
                    if digest != m["sha"]:
                        report.unrecognised.append(f"{kind_dir.name}/{prefix.name}/{e.name}")
                        continue
                    filename = m["filename"]
                    restored = Artifact(
                        kind=kind_dir.name, sha256=digest, bytes=size, filename=filename,
                        media_type=mimetypes.guess_type(filename)[0] or "application/octet-stream",
                        created=datetime.fromtimestamp(e.stat().st_mtime, UTC).replace(microsecond=0)
                        .isoformat().replace("+00:00", "Z"),
                        meta={"reindexed": report.checked_at})
                    self.index.record(restored)
                    report.reindexed.append(restored.id)
        return report

    @staticmethod
    def _dirs(folder: Path) -> list[os.DirEntry]:
        try:
            with os.scandir(folder) as it:
                return [e for e in it if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")]
        except OSError:
            return []

    @staticmethod
    def _files(folder: Path) -> list[os.DirEntry]:
        try:
            with os.scandir(folder) as it:
                return [e for e in it if e.is_file(follow_symlinks=False)]
        except OSError:
            return []
