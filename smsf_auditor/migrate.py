"""Schema migrations (Alembic) and the start-up readiness check.

The API calls ``ensure_ready`` at start-up:

* an empty database is created by running every migration;
* a database at the current revision passes, after ``PRAGMA integrity_check`` and
  ``PRAGMA foreign_key_check``;
* a database behind the code, ahead of it, or created before migrations existed stops the
  start with a plain message. Upgrading is a separate, deliberate step that the Mac start
  script runs only after an encrypted backup.

Command line (``python -m smsf_auditor.migrate ...``):

    status    the database's revision and the code's
    upgrade   apply pending migrations (take a backup first; start.sh does)
    adopt     take over a database built by the old create_all, after comparing its schema
    check     integrity, foreign keys and every evidence reference (with file hashes)
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from .db import Base, make_engine
from .integrity import database_problems

MIGRATIONS = Path(__file__).resolve().parent / "migrations"
BASELINE = "0001"


class DatabaseNotReady(RuntimeError):
    pass


def _config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    return cfg


def head_revision() -> str:
    return ScriptDirectory.from_config(_config()).get_current_head()


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def state(engine: Engine) -> str:
    """empty | legacy | behind | current | ahead"""
    tables = set(inspect(engine).get_table_names())
    if not tables:
        return "empty"
    if "alembic_version" not in tables:
        return "legacy"
    cur, head = current_revision(engine), head_revision()
    if cur == head:
        return "current"
    known = {s.revision for s in ScriptDirectory.from_config(_config()).walk_revisions()}
    return "behind" if cur is None or cur in known else "ahead"


def _run(engine: Engine, fn, *args) -> None:
    cfg = _config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        fn(cfg, *args)


def upgrade(engine: Engine, revision: str = "head") -> None:
    _run(engine, command.upgrade, revision)


def schema_differences(engine: Engine) -> list:
    """Differences between the database and the models (empty when they agree)."""
    with engine.connect() as conn:
        return compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)


def _schema(engine: Engine) -> dict:
    insp = inspect(engine)
    out = {}
    for table in sorted(insp.get_table_names()):
        if table == "alembic_version":
            continue
        cols = [(c["name"], str(c["type"]), c["nullable"]) for c in insp.get_columns(table)]
        fks = sorted((tuple(f["constrained_columns"]), f["referred_table"], tuple(f["referred_columns"]),
                      (f.get("options") or {}).get("ondelete")) for f in insp.get_foreign_keys(table))
        out[table] = {"columns": cols, "foreign_keys": fks}
    return out


def adopt(engine: Engine) -> None:
    """Stamp a database built by the old ``create_all`` at the baseline, then upgrade it.

    Refused unless its tables, columns and foreign keys match the baseline exactly."""
    if state(engine) != "legacy":
        raise DatabaseNotReady(f"Nothing to adopt: the database is {state(engine)}.")
    with tempfile.TemporaryDirectory() as tmp:
        ref = make_engine(f"sqlite:///{tmp}/baseline.db")
        upgrade(ref, BASELINE)
        expected = _schema(ref)
        ref.dispose()
    actual = _schema(engine)
    if actual != expected:
        diffs = [t for t in sorted(set(actual) | set(expected)) if actual.get(t) != expected.get(t)]
        raise DatabaseNotReady("The database does not match the baseline schema, so it was not adopted. "
                               f"Tables that differ: {', '.join(diffs)}.")
    _run(engine, command.stamp, BASELINE)
    upgrade(engine)


def ensure_ready(engine: Engine) -> str:
    """Create an empty database, or confirm an existing one is current and intact."""
    st = state(engine)
    if st == "empty":
        upgrade(engine)
    elif st == "legacy":
        raise DatabaseNotReady("The database was created before migrations were introduced. Back it up, then run: "
                               "python -m smsf_auditor.migrate adopt")
    elif st == "behind":
        raise DatabaseNotReady(f"The database is at revision {current_revision(engine)}; this code needs "
                               f"{head_revision()}. Start with scripts/mac/start.sh (it backs up, then migrates), "
                               "or back up and run: python -m smsf_auditor.migrate upgrade")
    elif st == "ahead":
        raise DatabaseNotReady(f"The database (revision {current_revision(engine)}) is newer than this code "
                               f"({head_revision()}). Update the code with git pull.")
    problems = database_problems(engine)
    if problems:
        raise DatabaseNotReady("The database failed its integrity check: " + "; ".join(problems))
    return st


def main(argv: list[str]) -> int:
    from .db import SessionLocal, engine
    from .integrity import all_evidence_problems

    cmd = argv[0] if argv else "status"
    if cmd == "status":
        print(f"database: {state(engine)} (revision {current_revision(engine) if state(engine) != 'empty' else '-'}); "
              f"code: {head_revision()}")
    elif cmd == "needs-upgrade":
        return 0 if state(engine) in {"behind", "legacy"} else 1
    elif cmd == "upgrade":
        if state(engine) == "legacy":
            print("This database predates migrations: run 'adopt' instead.", file=sys.stderr)
            return 2
        before = current_revision(engine) if state(engine) != "empty" else None
        upgrade(engine)
        print(f"Upgraded from {before or 'empty'} to {head_revision()}.")
    elif cmd == "adopt":
        adopt(engine)
        print(f"Adopted the existing database and upgraded it to {head_revision()}.")
    elif cmd == "check":
        problems = database_problems(engine)
        for p in problems:
            print("DATABASE:", p)
        with SessionLocal() as db:
            for audit_id, items in all_evidence_problems(db).items():
                for item in items:
                    print(f"AUDIT {audit_id}: {item['where']}: {item['problem']}")
                    problems.append(item)
        print("OK: integrity, foreign keys and evidence references." if not problems else
              f"{len(problems)} problem(s) found.")
        return 1 if problems else 0
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
