"""Baseline: the ten tables exactly as ``create_all`` built them before migrations.

A database created by the old ``create_all`` is adopted by stamping it at this revision,
after its schema has been compared with this one (``smsf_auditor.migrate.adopt``).

Revision ID: 0001
Revises:
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa


revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('funds',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('abn', sa.String(length=20), nullable=True),
    sa.Column('trustee_type', sa.String(length=20), nullable=False),
    sa.Column('corporate_trustee_name', sa.String(length=200), nullable=True),
    sa.Column('establishment_date', sa.Date(), nullable=True),
    sa.Column('trustees', sa.JSON(), nullable=False),
    sa.Column('related_parties', sa.JSON(), nullable=False),
    sa.Column('data_classification', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_funds'))
    )
    op.create_table('audits',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('fund_id', sa.Integer(), nullable=False),
    sa.Column('financial_year', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('auditor_name', sa.String(length=200), nullable=True),
    sa.Column('auditor_san', sa.String(length=20), nullable=True),
    sa.Column('independence_confirmed', sa.Boolean(), nullable=False),
    sa.Column('independence_notes', sa.Text(), nullable=True),
    sa.Column('engagement_letter_received', sa.Boolean(), nullable=False),
    sa.Column('representation_letter_received', sa.Boolean(), nullable=False),
    sa.Column('prior_year_unrectified_contraventions', sa.Boolean(), nullable=False),
    sa.Column('materiality_pct', sa.Float(), nullable=False),
    sa.Column('reported_financials', sa.JSON(), nullable=False),
    sa.Column('financials_confirmed', sa.Boolean(), nullable=False),
    sa.Column('part_a_opinion', sa.String(length=30), nullable=True),
    sa.Column('part_b_opinion', sa.String(length=30), nullable=True),
    sa.Column('opinion_basis', sa.Text(), nullable=True),
    sa.Column('signed_off_by', sa.String(length=200), nullable=True),
    sa.Column('signed_off_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_run_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['fund_id'], ['funds.id'], name=op.f('fk_audits_fund_id_funds'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audits'))
    )
    op.create_table('members',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('fund_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('date_of_birth', sa.Date(), nullable=True),
    sa.Column('tfn_provided', sa.Boolean(), nullable=False),
    sa.Column('condition_of_release_met', sa.Boolean(), nullable=True),
    sa.Column('is_trustee', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['fund_id'], ['funds.id'], name=op.f('fk_members_fund_id_funds'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_members'))
    )
    op.create_table('audit_log',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('audit_id', sa.Integer(), nullable=True),
    sa.Column('actor', sa.String(length=200), nullable=False),
    sa.Column('action', sa.String(length=100), nullable=False),
    sa.Column('detail', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['audit_id'], ['audits.id'], name=op.f('fk_audit_log_audit_id_audits'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_log'))
    )
    op.create_table('check_results',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('audit_id', sa.Integer(), nullable=False),
    sa.Column('module', sa.String(length=20), nullable=False),
    sa.Column('rule_id', sa.String(length=60), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('part', sa.String(length=10), nullable=False),
    sa.Column('provisions', sa.String(length=200), nullable=True),
    sa.Column('outcome', sa.String(length=30), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=True),
    sa.Column('details', sa.JSON(), nullable=False),
    sa.Column('evidence', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['audit_id'], ['audits.id'], name=op.f('fk_check_results_audit_id_audits'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_check_results'))
    )
    op.create_table('documents',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('audit_id', sa.Integer(), nullable=False),
    sa.Column('filename', sa.String(length=300), nullable=False),
    sa.Column('content_type', sa.String(length=100), nullable=True),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('storage_path', sa.String(length=500), nullable=False),
    sa.Column('doc_type', sa.String(length=40), nullable=False),
    sa.Column('classification_method', sa.String(length=20), nullable=True),
    sa.Column('page_count', sa.Integer(), nullable=False),
    sa.Column('extraction_method', sa.String(length=20), nullable=True),
    sa.Column('pages', sa.JSON(), nullable=False),
    sa.Column('extracted', sa.JSON(), nullable=False),
    sa.Column('parse_method', sa.String(length=20), nullable=True),
    sa.Column('parse_messages', sa.JSON(), nullable=False),
    sa.Column('uploaded_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['audit_id'], ['audits.id'], name=op.f('fk_documents_audit_id_audits'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_documents'))
    )
    op.create_table('findings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('audit_id', sa.Integer(), nullable=False),
    sa.Column('fingerprint', sa.String(length=200), nullable=False),
    sa.Column('rule_id', sa.String(length=60), nullable=False),
    sa.Column('module', sa.String(length=20), nullable=False),
    sa.Column('part', sa.String(length=10), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('severity', sa.String(length=10), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('provisions', sa.String(length=200), nullable=True),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=True),
    sa.Column('evidence', sa.JSON(), nullable=False),
    sa.Column('citations', sa.JSON(), nullable=False),
    sa.Column('suggested_procedures', sa.Text(), nullable=True),
    sa.Column('ai_explanation', sa.Text(), nullable=True),
    sa.Column('ai_provider', sa.String(length=40), nullable=True),
    sa.Column('acr_screening', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('auditor_notes', sa.Text(), nullable=True),
    sa.Column('reviewed_by', sa.String(length=200), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['audit_id'], ['audits.id'], name=op.f('fk_findings_audit_id_audits'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_findings'))
    )
    op.create_table('member_balances',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('audit_id', sa.Integer(), nullable=False),
    sa.Column('member_id', sa.Integer(), nullable=False),
    sa.Column('phase', sa.String(length=20), nullable=False),
    sa.Column('opening_balance', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=False),
    sa.Column('concessional_contributions', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=False),
    sa.Column('non_concessional_contributions', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=False),
    sa.Column('investment_earnings', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=False),
    sa.Column('lump_sum_benefits', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=False),
    sa.Column('pension_payments', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=False),
    sa.Column('taxes_and_expenses', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=False),
    sa.Column('closing_balance', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=False),
    sa.Column('pension_balance_1_july', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=True),
    sa.Column('pension_commenced', sa.Date(), nullable=True),
    sa.Column('total_super_balance_prior_30_june', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=True),
    sa.ForeignKeyConstraint(['audit_id'], ['audits.id'], name=op.f('fk_member_balances_audit_id_audits'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], name=op.f('fk_member_balances_member_id_members'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_member_balances'))
    )
    op.create_table('assets',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('audit_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=300), nullable=False),
    sa.Column('asset_class', sa.String(length=30), nullable=False),
    sa.Column('reported_value', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=False),
    sa.Column('prior_year_value', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=True),
    sa.Column('valuation_value', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=True),
    sa.Column('valuation_date', sa.Date(), nullable=True),
    sa.Column('valuation_source', sa.String(length=60), nullable=True),
    sa.Column('valuation_document_id', sa.Integer(), nullable=True),
    sa.Column('registered_owner', sa.String(length=300), nullable=True),
    sa.Column('related_party', sa.Boolean(), nullable=False),
    sa.Column('in_house_asset', sa.Boolean(), nullable=False),
    sa.Column('acquisition_date', sa.Date(), nullable=True),
    sa.Column('acquired_from_related_party', sa.Boolean(), nullable=False),
    sa.Column('cost', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=True),
    sa.Column('leased_to_related_party', sa.Boolean(), nullable=False),
    sa.Column('business_real_property', sa.Boolean(), nullable=False),
    sa.Column('annual_rent', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=True),
    sa.Column('market_rent', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=True),
    sa.Column('storage_location', sa.String(length=300), nullable=True),
    sa.Column('insured_in_fund_name', sa.Boolean(), nullable=True),
    sa.Column('used_by_related_party', sa.Boolean(), nullable=False),
    sa.Column('encumbered', sa.Boolean(), nullable=False),
    sa.Column('lrba', sa.Boolean(), nullable=False),
    sa.Column('source_document_id', sa.Integer(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['audit_id'], ['audits.id'], name=op.f('fk_assets_audit_id_audits'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['source_document_id'], ['documents.id'], name=op.f('fk_assets_source_document_id_documents'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['valuation_document_id'], ['documents.id'], name=op.f('fk_assets_valuation_document_id_documents'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_assets'))
    )
    op.create_table('transactions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('audit_id', sa.Integer(), nullable=False),
    sa.Column('document_id', sa.Integer(), nullable=True),
    sa.Column('page', sa.Integer(), nullable=True),
    sa.Column('txn_date', sa.Date(), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=False),
    sa.Column('balance', sa.Numeric(precision=14, scale=2, asdecimal=False), nullable=True),
    sa.Column('category', sa.String(length=40), nullable=False),
    sa.Column('counterparty', sa.String(length=200), nullable=True),
    sa.Column('account_number', sa.String(length=40), nullable=True),
    sa.ForeignKeyConstraint(['audit_id'], ['audits.id'], name=op.f('fk_transactions_audit_id_audits'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['document_id'], ['documents.id'], name=op.f('fk_transactions_document_id_documents'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_transactions'))
    )


def downgrade() -> None:
    op.drop_table('transactions')
    op.drop_table('assets')
    op.drop_table('member_balances')
    op.drop_table('findings')
    op.drop_table('documents')
    op.drop_table('check_results')
    op.drop_table('audit_log')
    op.drop_table('members')
    op.drop_table('audits')
    op.drop_table('funds')
