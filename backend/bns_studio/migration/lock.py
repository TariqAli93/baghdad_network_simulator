"""One import into a database at a time, across processes.

The server's import (API and start-up), the import of a finished job's run and the command line can each write the
same database; the importer's own lock serialises threads of one process only. This lock is an exclusive OS lock on
`<database>.import-lock` (msvcrt on Windows, flock elsewhere): the operating system releases it when the holding
process ends, so a killed import never leaves a stale lock. Threads of the process that holds it share it (they are
serialised by the importer's lock); another process gets ImportBusy.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

POLL_SECONDS = 0.2


class ImportBusy(RuntimeError):
    """Another process is importing into this database."""


class _Held:
    def __init__(self) -> None:
        self.count = 0
        self.file = None


_guard = threading.Lock()
_held: dict[str, _Held] = {}


def lock_path(db_path: Path) -> Path:
    db_path = Path(db_path)
    return db_path.with_name(db_path.name + ".import-lock")


def _try_lock(f) -> bool:
    f.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(f) -> None:
    f.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


def _acquire(db_path: Path, wait: float) -> str:
    key = str(Path(db_path).resolve()).lower() if os.name == "nt" else str(Path(db_path).resolve())
    deadline = time.monotonic() + wait
    while True:
        with _guard:
            held = _held.setdefault(key, _Held())
            if held.count:
                held.count += 1
                return key
            path = lock_path(db_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            f = open(path, "a+b")
            if _try_lock(f):
                held.file, held.count = f, 1
                return key
            f.close()
        if time.monotonic() >= deadline:
            raise ImportBusy(f"another process is importing into {Path(db_path).name}")
        time.sleep(POLL_SECONDS)


def _release(key: str) -> None:
    with _guard:
        held = _held.get(key)
        if held is None or not held.count:
            return
        held.count -= 1
        if not held.count and held.file is not None:
            _unlock(held.file)
            held.file.close()
            held.file = None


@contextmanager
def import_lock(db_path: Path, *, wait: float = 0.0) -> Iterator[None]:
    """Hold the database's import lock; ImportBusy when another process holds it for longer than `wait` seconds."""
    key = _acquire(db_path, wait)
    try:
        yield
    finally:
        _release(key)


def busy(db_path: Path) -> bool:
    """Whether another process holds the lock now (this process's own imports do not count)."""
    try:
        with import_lock(db_path):
            return False
    except ImportBusy:
        return True
