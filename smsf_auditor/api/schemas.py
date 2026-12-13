"""Request and response models."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TrusteeIn(BaseModel):
    name: str
    is_member: bool = True
    appointed_date: dt.date | None = None
    declaration_signed_date: dt.date | None = None
    disqualified: bool = False


class MemberIn(BaseModel):
    name: str
    date_of_birth: dt.date | None = None
    tfn_provided: bool = True
    condition_of_release_met: bool | None = None
    is_trustee: bool = True


class MemberOut(MemberIn, ORM):
    id: int


class FundIn(BaseModel):
    name: str
    abn: str | None = None
    trustee_type: Literal["individual", "corporate"] = "individual"
    corporate_trustee_name: str | None = None
    establishment_date: dt.date | None = None
    trustees: list[TrusteeIn] = []
    related_parties: list[str] = []
    # Every fund created through the API is client data. "synthetic" is accepted only from the
    # synthetic data generator (Demo), so real records can never be labelled synthetic.
    data_classification: Literal["client"] = "client"
    members: list[MemberIn] = []


class FundOut(ORM):
    id: int
    name: str
    abn: str | None
    trustee_type: str
    corporate_trustee_name: str | None
    establishment_date: dt.date | None
    trustees: list[dict]
    related_parties: list[str]
    data_classification: str
    members: list[MemberOut]


class AuditIn(BaseModel):
    fund_id: int
    financial_year: int = Field(ge=2000, le=2100, description="Year in which 30 June falls (2026 = 2025-26)")
    materiality_pct: float = Field(0.01, gt=0, lt=0.2)


class AuditPatch(BaseModel):
    auditor_name: str | None = None
    auditor_san: str | None = None
    independence_confirmed: bool | None = None
    independence_notes: str | None = None
    engagement_letter_received: bool | None = None
    representation_letter_received: bool | None = None
    prior_year_unrectified_contraventions: bool | None = None
    materiality_pct: float | None = Field(None, gt=0, lt=0.2)
    status: Literal["planning", "fieldwork", "review"] | None = None


class AuditOut(ORM):
    id: int
    fund_id: int
    financial_year: int
    status: str
    auditor_name: str | None
    auditor_san: str | None
    independence_confirmed: bool
    independence_notes: str | None
    engagement_letter_received: bool
    representation_letter_received: bool
    prior_year_unrectified_contraventions: bool
    materiality_pct: float
    reported_financials: dict
    financials_confirmed: bool
    part_a_opinion: str | None
    part_b_opinion: str | None
    opinion_basis: str | None
    signed_off_by: str | None
    signed_off_at: dt.datetime | None
    last_run_at: dt.datetime | None
    created_at: dt.datetime


class FinancialsPatch(BaseModel):
    """Auditor corrections to extracted financial statement figures: {key: value}."""
    figures: dict[str, float]
    confirm: bool = True


class DocumentOut(ORM):
    id: int
    audit_id: int
    filename: str
    doc_type: str
    classification_method: str | None
    page_count: int
    extraction_method: str | None
    parse_method: str | None
    parse_messages: list
    sha256: str
    uploaded_at: dt.datetime
    extraction_review: str | None = None
    extraction_reviewed_by: str | None = None
    extraction_reviewed_at: dt.datetime | None = None


class DocumentDetail(DocumentOut):
    extracted: dict
    pages: list


class ReclassifyIn(BaseModel):
    doc_type: str


class ExtractionReviewIn(BaseModel):
    """accept | correct (give ``figures``, the extracted fields as they should be) | reject."""
    decision: Literal["accept", "correct", "reject"]
    figures: dict | None = None
    note: str | None = Field(default=None, max_length=2000)


class ExtractionReviewOut(BaseModel):
    document_id: int
    status: str | None
    parse_method: str | None
    extraction_method: str | None
    figures: dict
    proposed: dict | None
    control_totals: dict
    reviewed_by: str | None
    reviewed_at: dt.datetime | None
    note: str | None


class TransactionOut(ORM):
    id: int
    document_id: int | None
    page: int | None
    txn_date: dt.date
    description: str
    amount: float
    balance: float | None
    category: str
    counterparty: str | None


class TransactionPatch(BaseModel):
    category: str


class AssetOut(ORM):
    id: int
    name: str
    asset_class: str
    reported_value: float
    prior_year_value: float | None
    valuation_value: float | None
    valuation_date: dt.date | None
    valuation_source: str | None
    valuation_document_id: int | None
    registered_owner: str | None
    related_party: bool
    in_house_asset: bool
    acquisition_date: dt.date | None
    acquired_from_related_party: bool
    leased_to_related_party: bool
    business_real_property: bool
    annual_rent: float | None
    market_rent: float | None
    storage_location: str | None
    insured_in_fund_name: bool | None
    used_by_related_party: bool
    encumbered: bool
    lrba: bool
    source_document_id: int | None
    notes: str | None


class AssetPatch(BaseModel):
    """Facts the auditor has verified. Only the fields sent are changed."""
    model_config = ConfigDict(extra="forbid")
    asset_class: str | None = None
    reported_value: float | None = None
    prior_year_value: float | None = None
    registered_owner: str | None = None
    related_party: bool | None = None
    in_house_asset: bool | None = None
    acquired_from_related_party: bool | None = None
    leased_to_related_party: bool | None = None
    business_real_property: bool | None = None
    annual_rent: float | None = None
    market_rent: float | None = None
    storage_location: str | None = None
    insured_in_fund_name: bool | None = None
    used_by_related_party: bool | None = None
    encumbered: bool | None = None
    lrba: bool | None = None
    notes: str | None = None


class CheckOut(ORM):
    id: int
    module: str
    rule_id: str
    title: str
    part: str
    provisions: str | None
    outcome: str
    summary: str
    amount: float | None
    details: dict
    evidence: list


class FindingOut(ORM):
    id: int
    fingerprint: str
    rule_id: str
    module: str
    part: str
    title: str
    severity: str
    kind: str
    provisions: str | None
    description: str
    amount: float | None
    evidence: list
    citations: list
    suggested_procedures: str | None
    ai_explanation: str | None
    ai_provider: str | None
    acr_screening: dict
    status: str
    auditor_notes: str | None
    reviewed_by: str | None
    reviewed_at: dt.datetime | None
    active: bool


class FindingReview(BaseModel):
    status: Literal["open", "confirmed", "dismissed", "rectified"]
    auditor_notes: str | None = None
    severity: Literal["high", "medium", "low"] | None = None


class SignOffIn(BaseModel):
    auditor_name: str
    auditor_san: str = Field(pattern=r"^\d{9}$", description="SMSF Auditor Number (9 digits)")
    part_a_opinion: Literal["unmodified", "qualified", "adverse", "disclaimer"]
    part_b_opinion: Literal["unmodified", "qualified", "adverse", "disclaimer"]
    opinion_basis: str = Field(min_length=10)
    declaration: bool = Field(description="I am the approved SMSF auditor and these opinions are my own.")


class LogOut(ORM):
    id: int
    actor: str
    action: str
    detail: dict
    created_at: dt.datetime


class ResearchIn(BaseModel):
    """A research question, or regulatory text to summarise, that the auditor releases to Claude.

    ``released`` is the auditor's statement that the text is non-confidential regulatory or
    general research material and contains no client, member or fund information."""
    purpose: Literal["research", "summary"] = "research"
    text: str = Field(max_length=40_000)
    released: bool = False
    payload_sha256: str | None = None
