"""Alembic environment. Run through ``smsf_auditor.migrate`` (or ``alembic`` with alembic.ini)."""
from alembic import context

from smsf_auditor import models  # noqa: F401  (registers every table)
from smsf_auditor.db import Base, engine as app_engine

config = context.config
target_metadata = Base.metadata


def run_migrations() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    with app_engine.connect() as conn:
        _run(conn)
        conn.commit()


def _run(connection) -> None:
    # Batch mode: SQLite cannot alter most columns in place, so Alembic rebuilds the table.
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True,
                      compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline (SQL script) migrations are not used: run them against the database.")
run_migrations()
