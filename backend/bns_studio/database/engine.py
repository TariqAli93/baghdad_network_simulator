"""SQLite engine, sessions and schema migrations.

Every connection: WAL journal (readers never block the writer), foreign keys enforced, a busy timeout instead of
immediate "database is locked", synchronous=NORMAL (safe with WAL). Transactions are short: one unit of work per
`session()` block.

`upgrade(db)` brings the schema to the newest Alembic revision; when the database already exists and is behind, it
is first copied with the SQLite online backup API (bns_studio.backup.database_backup) into <data>/backups/. All
revisions then run in ONE transaction on a connection of their own (the driver's implicit transactions are off:
pysqlite would otherwise commit before every DDL statement), with foreign keys off while tables are rebuilt and
checked before the commit, so a failed upgrade leaves the database exactly as it was.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"
BUSY_TIMEOUT_MS = 10_000


def make_engine(path: Path) -> Engine:
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False,
                                                                       "timeout": BUSY_TIMEOUT_MS / 1000})

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return engine


class Database:
    """One engine and session factory per database file (the studio runs one server process)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.engine = make_engine(self.path)
        self.factory = sessionmaker(self.engine, expire_on_commit=False)

    @contextmanager
    def session(self) -> Iterator[Session]:
        """A short unit of work: committed on success, rolled back on any error."""
        s = self.factory()
        try:
            yield s
            s.commit()
        except BaseException:
            s.rollback()
            raise
        finally:
            s.close()

    def dispose(self) -> None:
        self.engine.dispose()


def _alembic_config(url: str):
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def current_revision(db: Database) -> str | None:
    from alembic.runtime.migration import MigrationContext

    with db.engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def head_revision() -> str | None:
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(_alembic_config("sqlite://")).get_current_head()


class MigrationError(RuntimeError):
    pass


def _migration_engine(path: Path) -> Engine:
    """Connections for schema changes: one explicit transaction (BEGIN IMMEDIATE, so no other writer interleaves)
    instead of the driver's implicit ones; foreign keys off (set before the transaction: inside one the pragma is
    ignored), so a rebuilt table never cascades deletes into the tables that reference it."""
    engine = create_engine(f"sqlite:///{path.as_posix()}", poolclass=NullPool,
                           connect_args={"check_same_thread": False, "timeout": BUSY_TIMEOUT_MS / 1000})

    @event.listens_for(engine, "connect")
    def _connect(dbapi_connection, _record):
        dbapi_connection.isolation_level = None
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=OFF")
        cur.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        cur.close()

    @event.listens_for(engine, "begin")
    def _begin(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


def _violations(conn: Connection) -> Counter:
    """Foreign key violations by (table, referenced table)."""
    return Counter((r[0], r[2]) for r in conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall())


def _check_foreign_keys(conn: Connection, before: Counter) -> None:
    """Refuse an upgrade that adds violations; ones that predate it are reported, not a reason to refuse."""
    after = _violations(conn)
    new = {f"{t} -> {parent}": n - before.get((t, parent), 0) for (t, parent), n in after.items()
           if n > before.get((t, parent), 0)}
    if new:
        raise MigrationError(f"the upgrade would add foreign key violations: {new}")


def upgrade(db: Database, backup_dir: Path | None = None) -> dict:
    """Migrate to the newest schema; back up first when an existing database is behind. Idempotent; atomic."""
    from alembic import command

    before, head = current_revision(db), head_revision()
    backup, old = None, Counter()
    if before != head and before is not None:
        from bns_studio.backup import database_backup

        backup = str(database_backup(db.path, backup_dir or db.path.parent / "backups"))
    if before != head:
        cfg = _alembic_config(f"sqlite:///{db.path.as_posix()}")
        engine = _migration_engine(db.path)
        try:
            with engine.connect() as conn:
                trans = conn.begin()
                try:
                    old = _violations(conn)
                    cfg.attributes["connection"] = conn
                    command.upgrade(cfg, "head")
                    _check_foreign_keys(conn, old)
                except BaseException:
                    trans.rollback()
                    raise
                trans.commit()
        finally:
            engine.dispose()
    return {"from": before, "to": head, "backup": backup, "preexisting_foreign_key_violations": sum(old.values())}


def integrity(db: Database) -> dict:
    """PRAGMA integrity_check and foreign_key_check results (empty lists mean sound)."""
    with db.engine.connect() as conn:
        ok = conn.exec_driver_sql("PRAGMA integrity_check").fetchall()
        fk = conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
        mode = conn.exec_driver_sql("PRAGMA journal_mode").scalar()
        fks = conn.exec_driver_sql("PRAGMA foreign_keys").scalar()
    return {"integrity": [r[0] for r in ok], "foreign_key_violations": [list(r) for r in fk],
            "journal_mode": mode, "foreign_keys": bool(fks)}
