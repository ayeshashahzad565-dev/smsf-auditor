"""Database engine and sessions. SQLite is the only database: one file on this Mac.

Every connection sets four options:

* ``foreign_keys = ON``: SQLite ignores foreign keys unless told, so the delete rules in
  the models would not be enforced.
* ``journal_mode = WAL``: readers and the writer do not block each other, and the online
  backup can run while the app is open.
* ``synchronous = FULL``: a committed write survives a power loss.
* ``busy_timeout = 5000``: a brief lock waits up to 5 s instead of failing.

The schema is created and changed only by the Alembic migrations in
``smsf_auditor/migrations`` (see ``smsf_auditor/migrate.py``), never by ``create_all``.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings

# Named constraints, so later migrations can alter them in SQLite batch mode.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

PRAGMAS = (("foreign_keys", "ON"), ("journal_mode", "WAL"), ("synchronous", "FULL"), ("busy_timeout", "5000"))


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UnsupportedDatabase(RuntimeError):
    pass


def sqlite_path(url: str) -> Path | None:
    """The file behind a ``sqlite:///`` URL (None for in-memory databases)."""
    path = url.split("///", 1)[-1]
    return Path(path) if path and path != ":memory:" else None


def _set_pragmas(dbapi_conn, _record) -> None:
    cur = dbapi_conn.cursor()
    for name, value in PRAGMAS:
        cur.execute(f"PRAGMA {name}={value}")
    cur.close()


def make_engine(url: str) -> Engine:
    if not url.startswith("sqlite"):
        raise UnsupportedDatabase(
            f"DATABASE_URL={url.split('://', 1)[0]}://... is not supported: SQLite is the only database. "
            "If that database holds audit records, copy them first with "
            "scripts/migrate_postgres_to_sqlite.py (see docs/MAC_SETUP.md). Otherwise set "
            "DATABASE_URL=sqlite:///./data/smsf_auditor.db in .env.")
    path = sqlite_path(url)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(url, connect_args={"check_same_thread": False})
    event.listen(eng, "connect", _set_pragmas)
    return eng


engine = make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
