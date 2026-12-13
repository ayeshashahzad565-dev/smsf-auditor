"""ORM models.

Conventions
-----------
* ``financial_year`` is the year in which 30 June falls: 2026 = 1 July 2025 to 30 June 2026.
* Money is stored as NUMERIC(14, 2) and handled as float in Python, rounded to cents
  before comparisons.
* Nothing in this schema holds an "audit opinion" written by the system. The opinion
  fields on ``Audit`` are written only by the sign-off endpoint, with the approved
  SMSF auditor's name and SMSF Auditor Number (SAN).
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

Money = Numeric(14, 2, asdecimal=False)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class Fund(Base):
    __tablename__ = "funds"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    abn: Mapped[str | None] = mapped_column(String(20))
    trustee_type: Mapped[str] = mapped_column(String(20), default="individual")  # individual | corporate
    corporate_trustee_name: Mapped[str | None] = mapped_column(String(200))
    establishment_date: Mapped[dt.date | None] = mapped_column(Date)
    # [{name, is_member, appointed_date, declaration_signed_date, disqualified}]
    trustees: Mapped[list] = mapped_column(JSON, default=list)
    # Names of relatives and related entities (companies, trusts) for related-party matching.
    related_parties: Mapped[list] = mapped_column(JSON, default=list)
    # synthetic | client. Client data is never sent to an external LLM unless approved in config.
    # "client" unless made by the synthetic data generator; set once, never changed.
    data_classification: Mapped[str] = mapped_column(String(20), default="client")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    members: Mapped[list[Member]] = relationship(back_populates="fund", cascade="all, delete-orphan")
    audits: Mapped[list[Audit]] = relationship(back_populates="fund", cascade="all, delete-orphan")


class Member(Base):
    __tablename__ = "members"

    id: Mapped[int] = mapped_column(primary_key=True)
    fund_id: Mapped[int] = mapped_column(ForeignKey("funds.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    date_of_birth: Mapped[dt.date | None] = mapped_column(Date)
    tfn_provided: Mapped[bool] = mapped_column(Boolean, default=True)
    # True / False when evidenced; None when no evidence has been sighted.
    condition_of_release_met: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_trustee: Mapped[bool] = mapped_column(Boolean, default=True)

    fund: Mapped[Fund] = relationship(back_populates="members")


class Audit(Base):
    """One audit engagement: a fund for one financial year."""

    __tablename__ = "audits"

    id: Mapped[int] = mapped_column(primary_key=True)
    fund_id: Mapped[int] = mapped_column(ForeignKey("funds.id", ondelete="CASCADE"))
    financial_year: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="planning")  # planning|fieldwork|review|signed_off

    auditor_name: Mapped[str | None] = mapped_column(String(200))
    auditor_san: Mapped[str | None] = mapped_column(String(20))
    independence_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    independence_notes: Mapped[str | None] = mapped_column(Text)
    engagement_letter_received: Mapped[bool] = mapped_column(Boolean, default=False)
    representation_letter_received: Mapped[bool] = mapped_column(Boolean, default=False)
    prior_year_unrectified_contraventions: Mapped[bool] = mapped_column(Boolean, default=False)
    # Performance materiality for Part A, as a fraction of net assets.
    materiality_pct: Mapped[float] = mapped_column(Float, default=0.01)

    # Figures from the financial statements (extracted, then confirmed by the auditor).
    reported_financials: Mapped[dict] = mapped_column(JSON, default=dict)
    financials_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)

    # Written only by the human sign-off endpoint.
    part_a_opinion: Mapped[str | None] = mapped_column(String(30))
    part_b_opinion: Mapped[str | None] = mapped_column(String(30))
    opinion_basis: Mapped[str | None] = mapped_column(Text)
    signed_off_by: Mapped[str | None] = mapped_column(String(200))
    signed_off_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    last_run_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    fund: Mapped[Fund] = relationship(back_populates="audits")
    documents: Mapped[list[Document]] = relationship(back_populates="audit", cascade="all, delete-orphan")
    transactions: Mapped[list[Transaction]] = relationship(back_populates="audit", cascade="all, delete-orphan")
    assets: Mapped[list[Asset]] = relationship(back_populates="audit", cascade="all, delete-orphan")
    member_balances: Mapped[list[MemberBalance]] = relationship(back_populates="audit", cascade="all, delete-orphan")
    check_results: Mapped[list[CheckResult]] = relationship(back_populates="audit", cascade="all, delete-orphan")
    findings: Mapped[list[Finding]] = relationship(back_populates="audit", cascade="all, delete-orphan")


class MemberBalance(Base):
    """A member's account movements for the audit year (from member statements / FS notes)."""

    __tablename__ = "member_balances"

    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audits.id", ondelete="CASCADE"))
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    phase: Mapped[str] = mapped_column(String(20), default="accumulation")  # accumulation | retirement
    opening_balance: Mapped[float] = mapped_column(Money, default=0)
    concessional_contributions: Mapped[float] = mapped_column(Money, default=0)
    non_concessional_contributions: Mapped[float] = mapped_column(Money, default=0)
    investment_earnings: Mapped[float] = mapped_column(Money, default=0)
    lump_sum_benefits: Mapped[float] = mapped_column(Money, default=0)
    pension_payments: Mapped[float] = mapped_column(Money, default=0)
    taxes_and_expenses: Mapped[float] = mapped_column(Money, default=0)
    closing_balance: Mapped[float] = mapped_column(Money, default=0)
    pension_balance_1_july: Mapped[float | None] = mapped_column(Money, nullable=True)
    pension_commenced: Mapped[dt.date | None] = mapped_column(Date)
    total_super_balance_prior_30_june: Mapped[float | None] = mapped_column(Money, nullable=True)

    audit: Mapped[Audit] = relationship(back_populates="member_balances")
    member: Mapped[Member] = relationship()


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audits.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str | None] = mapped_column(String(100))
    sha256: Mapped[str] = mapped_column(String(64))
    storage_path: Mapped[str] = mapped_column(String(500))
    doc_type: Mapped[str] = mapped_column(String(40), default="unknown")
    classification_method: Mapped[str | None] = mapped_column(String(20))  # rules | llm | manual
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    extraction_method: Mapped[str | None] = mapped_column(String(20))  # text | ocr | csv | mixed
    pages: Mapped[list] = mapped_column(JSON, default=list)  # page texts
    extracted: Mapped[dict] = mapped_column(JSON, default=dict)  # structured fields
    parse_method: Mapped[str | None] = mapped_column(String(20))  # deterministic | llm | none
    parse_messages: Mapped[list] = mapped_column(JSON, default=list)
    # Figures read by AI or OCR are provisional (D3): None = not needed (deterministic parse of a
    # text layer or CSV) | pending (held: not used by the tests) | accepted | corrected | rejected |
    # unverified (applied before this review step existed; blocks sign-off until reviewed).
    extraction_review: Mapped[str | None] = mapped_column(String(20))
    extraction_proposed: Mapped[dict | None] = mapped_column(JSON)  # the proposal as first read, kept as evidence
    extraction_reviewed_by: Mapped[str | None] = mapped_column(String(200))
    extraction_reviewed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    extraction_review_note: Mapped[str | None] = mapped_column(Text)
    uploaded_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    audit: Mapped[Audit] = relationship(back_populates="documents")


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audits.id", ondelete="CASCADE"))
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page: Mapped[int | None] = mapped_column(Integer)
    txn_date: Mapped[dt.date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(500))
    amount: Mapped[float] = mapped_column(Money)  # + credit (money in), - debit (money out)
    balance: Mapped[float | None] = mapped_column(Money, nullable=True)
    category: Mapped[str] = mapped_column(String(40), default="uncategorised")
    counterparty: Mapped[str | None] = mapped_column(String(200))
    account_number: Mapped[str | None] = mapped_column(String(40))

    audit: Mapped[Audit] = relationship(back_populates="transactions")


class Asset(Base):
    """An investment held by the fund at year end, with the facts the audit tests rely on."""

    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audits.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(300))
    # cash | listed_shares | managed_fund | property | collectable | loan | unlisted | crypto | other
    asset_class: Mapped[str] = mapped_column(String(30), default="other")
    reported_value: Mapped[float] = mapped_column(Money, default=0)
    prior_year_value: Mapped[float | None] = mapped_column(Money, nullable=True)
    valuation_value: Mapped[float | None] = mapped_column(Money, nullable=True)
    valuation_date: Mapped[dt.date | None] = mapped_column(Date)
    valuation_source: Mapped[str | None] = mapped_column(String(60))
    valuation_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    registered_owner: Mapped[str | None] = mapped_column(String(300))
    related_party: Mapped[bool] = mapped_column(Boolean, default=False)
    in_house_asset: Mapped[bool] = mapped_column(Boolean, default=False)
    acquisition_date: Mapped[dt.date | None] = mapped_column(Date)
    acquired_from_related_party: Mapped[bool] = mapped_column(Boolean, default=False)
    cost: Mapped[float | None] = mapped_column(Money, nullable=True)
    leased_to_related_party: Mapped[bool] = mapped_column(Boolean, default=False)
    business_real_property: Mapped[bool] = mapped_column(Boolean, default=False)
    annual_rent: Mapped[float | None] = mapped_column(Money, nullable=True)
    market_rent: Mapped[float | None] = mapped_column(Money, nullable=True)
    storage_location: Mapped[str | None] = mapped_column(String(300))
    insured_in_fund_name: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    used_by_related_party: Mapped[bool] = mapped_column(Boolean, default=False)
    encumbered: Mapped[bool] = mapped_column(Boolean, default=False)
    lrba: Mapped[bool] = mapped_column(Boolean, default=False)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(Text)

    audit: Mapped[Audit] = relationship(back_populates="assets")


class CheckResult(Base):
    """The outcome of one automated test. Outcomes never say "compliant"."""

    __tablename__ = "check_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audits.id", ondelete="CASCADE"))
    module: Mapped[str] = mapped_column(String(20))  # financial | compliance | anomaly
    rule_id: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(300))
    part: Mapped[str] = mapped_column(String(10))  # A | B | analytics
    provisions: Mapped[str | None] = mapped_column(String(200))
    # exception | no_exception | insufficient_evidence | not_applicable
    outcome: Mapped[str] = mapped_column(String(30))
    summary: Mapped[str] = mapped_column(Text)
    amount: Mapped[float | None] = mapped_column(Money, nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    audit: Mapped[Audit] = relationship(back_populates="check_results")


class Finding(Base):
    """A matter for the auditor's judgement, raised from an exception or an evidence gap."""

    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audits.id", ondelete="CASCADE"))
    # Stable key so that re-running the tests keeps the auditor's review of a finding.
    fingerprint: Mapped[str] = mapped_column(String(200))
    rule_id: Mapped[str] = mapped_column(String(60))
    module: Mapped[str] = mapped_column(String(20))
    part: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(300))
    severity: Mapped[str] = mapped_column(String(10))  # high | medium | low
    kind: Mapped[str] = mapped_column(String(30), default="exception")  # exception | insufficient_evidence
    provisions: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    amount: Mapped[float | None] = mapped_column(Money, nullable=True)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    suggested_procedures: Mapped[str | None] = mapped_column(Text)
    ai_explanation: Mapped[str | None] = mapped_column(Text)
    ai_provider: Mapped[str | None] = mapped_column(String(40))
    acr_screening: Mapped[dict] = mapped_column(JSON, default=dict)
    # open | confirmed | dismissed | rectified ; set by the auditor
    status: Mapped[str] = mapped_column(String(20), default="open")
    auditor_notes: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[str | None] = mapped_column(String(200))
    reviewed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=True)  # False if the last run no longer raised it
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    audit: Mapped[Audit] = relationship(back_populates="findings")


class AuditLogEntry(Base):
    """Append-only trail of who (user, system or AI) did what, for ASA 230 documentation.

    Database triggers (migration 0002) refuse any update or delete, and the link to the
    audit does not cascade: an audit with history cannot be deleted."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int | None] = mapped_column(ForeignKey("audits.id"))
    actor: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(100))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AIDisclosure(Base):
    """Every request to an outside AI service (Claude), allowed or refused: what, why, and its cost.

    Kept locally; the request's exact text is kept so the firm can see what left the Mac."""

    __tablename__ = "ai_disclosures"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)
    actor: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(String(40))  # research | summary
    outcome: Mapped[str] = mapped_column(String(20))  # sent | refused | error
    model: Mapped[str | None] = mapped_column(String(100))
    payload_sha256: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)  # exactly what was (or would have been) sent
    sources: Mapped[list] = mapped_column(JSON, default=list)  # corpus references included
    problems: Mapped[list] = mapped_column(JSON, default=list)  # why it was refused
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[float | None] = mapped_column(Float)
    request_id: Mapped[str | None] = mapped_column(String(100))


def log(db, audit_id: int | None, actor: str, action: str, **detail) -> None:
    db.add(AuditLogEntry(audit_id=audit_id, actor=actor, action=action, detail=detail))
