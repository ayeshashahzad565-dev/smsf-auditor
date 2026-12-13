"""Hold AI- and OCR-read figures for the auditor's review (D3).

Adds the review columns to ``documents``. Documents already parsed by a model or read by
OCR before this step existed are marked ``unverified``: their figures stay where they are
(the auditor may have edited the transactions or assets made from them), and sign-off is
refused until each one is accepted, corrected or rejected.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-13
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

PARSED_TYPES = ("bank_statement", "investment_statement", "financial_statements", "asset_register",
                "valuation_report", "investment_strategy", "trustee_minutes", "trustee_declaration", "invoice")


def upgrade() -> None:
    # Plain ALTER TABLE: a batch rebuild would drop ``documents``, and with foreign keys
    # enforced that would cascade into the transactions made from them.
    op.add_column("documents", sa.Column("extraction_review", sa.String(length=20), nullable=True))
    op.add_column("documents", sa.Column("extraction_proposed", sa.JSON(), nullable=True))
    op.add_column("documents", sa.Column("extraction_reviewed_by", sa.String(length=200), nullable=True))
    op.add_column("documents", sa.Column("extraction_reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("documents", sa.Column("extraction_review_note", sa.Text(), nullable=True))
    types = ", ".join(f"'{t}'" for t in PARSED_TYPES)
    op.execute(
        "UPDATE documents SET extraction_review = 'unverified' "
        f"WHERE doc_type IN ({types}) AND (parse_method = 'llm' OR "
        "(parse_method = 'deterministic' AND extraction_method IN ('ocr', 'mixed')))")


def downgrade() -> None:
    for name in ("extraction_review_note", "extraction_reviewed_at", "extraction_reviewed_by",
                 "extraction_proposed", "extraction_review"):
        op.execute(f"ALTER TABLE documents DROP COLUMN {name}")  # SQLite 3.35+, no table rebuild
