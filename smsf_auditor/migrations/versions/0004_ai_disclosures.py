"""Disclosure log for requests to Claude (D2, D6).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-13
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_disclosures",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sa.String(length=200), nullable=False),
        sa.Column("purpose", sa.String(length=40), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("problems", sa.JSON(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cost", sa.Float(), nullable=True),
        sa.Column("request_id", sa.String(length=100), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_disclosures")),
    )
    # Like the audit trail, the disclosure log is append-only.
    op.execute("CREATE TRIGGER ai_disclosures_no_update BEFORE UPDATE ON ai_disclosures BEGIN "
               "SELECT RAISE(ABORT, 'The disclosure log is append-only.'); END")
    op.execute("CREATE TRIGGER ai_disclosures_no_delete BEFORE DELETE ON ai_disclosures BEGIN "
               "SELECT RAISE(ABORT, 'The disclosure log is append-only.'); END")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS ai_disclosures_no_delete")
    op.execute("DROP TRIGGER IF EXISTS ai_disclosures_no_update")
    op.drop_table("ai_disclosures")
