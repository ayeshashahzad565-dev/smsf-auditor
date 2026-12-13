"""Make the audit trail append-only and stop it cascading from audits.

Database triggers refuse any UPDATE or DELETE on ``audit_log``. Its link to ``audits`` no
longer cascades, so an audit with history cannot be deleted and deleting a document never
erases history. The table is rebuilt in SQL because SQLite cannot alter a foreign key in
place (and a database adopted from ``create_all`` has an unnamed one).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-13
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

APPEND_ONLY = (
    "CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log BEGIN "
    "SELECT RAISE(ABORT, 'The audit trail is append-only: entries cannot be changed.'); END",
    "CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log BEGIN "
    "SELECT RAISE(ABORT, 'The audit trail is append-only: entries cannot be deleted.'); END",
)


def _rebuild(on_delete: str) -> None:
    op.execute(
        "CREATE TABLE audit_log_new (id INTEGER NOT NULL, audit_id INTEGER, actor VARCHAR(200) NOT NULL, "
        "action VARCHAR(100) NOT NULL, detail JSON NOT NULL, created_at DATETIME NOT NULL, "
        "CONSTRAINT pk_audit_log PRIMARY KEY (id), "
        f"CONSTRAINT fk_audit_log_audit_id_audits FOREIGN KEY(audit_id) REFERENCES audits (id){on_delete})")
    op.execute("INSERT INTO audit_log_new (id, audit_id, actor, action, detail, created_at) "
               "SELECT id, audit_id, actor, action, detail, created_at FROM audit_log ORDER BY id")
    op.execute("DROP TABLE audit_log")
    op.execute("ALTER TABLE audit_log_new RENAME TO audit_log")


def upgrade() -> None:
    _rebuild("")
    for sql in APPEND_ONLY:
        op.execute(sql)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_log_no_update")
    op.execute("DROP TRIGGER IF EXISTS audit_log_no_delete")
    _rebuild(" ON DELETE CASCADE")
