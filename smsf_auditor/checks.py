"""Shared types for the analysis modules: the audit context and a check outcome."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import pandas as pd
from sqlalchemy.orm import Session

from . import models
from .compliance.reference import fy_bounds, thresholds_for
from .financial.categorise import match_related_party

EXCEPTION = "exception"
NO_EXCEPTION = "no_exception"
INSUFFICIENT = "insufficient_evidence"
NOT_APPLICABLE = "not_applicable"


@dataclass
class Check:
    module: str  # financial | compliance | anomaly
    rule_id: str
    title: str
    part: str  # A | B | analytics
    provisions: str | None
    outcome: str
    summary: str
    amount: float | None = None
    severity: str = "medium"
    details: dict = field(default_factory=dict)
    evidence: list[dict] = field(default_factory=list)
    key: str = ""  # distinguishes several results of one rule (e.g. one per asset)
    next_steps: str = ""

    @property
    def fingerprint(self) -> str:
        return f"{self.rule_id}:{self.key}" if self.key else self.rule_id

    @property
    def raises_finding(self) -> bool:
        return self.outcome in {EXCEPTION, INSUFFICIENT}


def evidence(doc: models.Document | None, page: int | None, description: str, value=None) -> dict:
    return {"document_id": doc.id if doc else None, "filename": doc.filename if doc else None,
            "page": page, "description": description, "value": value}


@dataclass
class AuditContext:
    audit: models.Audit
    fund: models.Fund
    members: list[models.Member]
    member_balances: list[models.MemberBalance]
    documents: list[models.Document]
    assets: list[models.Asset]
    txns: pd.DataFrame
    thresholds: dict
    fy_start: dt.date
    fy_end: dt.date

    @property
    def fy(self) -> int:
        return self.audit.financial_year

    @property
    def financials(self) -> dict:
        return self.audit.reported_financials or {}

    def fig(self, key: str) -> float | None:
        item = self.financials.get(key)
        return None if item is None else item.get("current")

    def fig_evidence(self, key: str, description: str | None = None) -> dict:
        item = self.financials.get(key) or {}
        return evidence(self.doc(item.get("document_id")), item.get("page"),
                        description or f"Financial statements: {item.get('label', key)}", item.get("current"))

    def docs(self, doc_type: str) -> list[models.Document]:
        return [d for d in self.documents if d.doc_type == doc_type]

    def doc(self, doc_id: int | None) -> models.Document | None:
        return next((d for d in self.documents if d.id == doc_id), None)

    @property
    def total_assets(self) -> float:
        ta = self.fig("total_assets")
        if ta is not None:
            return ta
        return float(sum(a.reported_value or 0 for a in self.assets))

    @property
    def net_assets(self) -> float:
        na = self.fig("net_assets")
        return na if na is not None else self.total_assets

    @property
    def performance_materiality(self) -> float:
        return round(abs(self.net_assets) * (self.audit.materiality_pct or 0.01), 2)

    @property
    def related_names(self) -> list[str]:
        names = [m.name for m in self.members]
        names += [t.get("name", "") for t in (self.fund.trustees or [])]
        names += list(self.fund.related_parties or [])
        return [n for n in dict.fromkeys(names) if n]

    @property
    def member_names(self) -> list[str]:
        return [m.name for m in self.members]

    def balance_for(self, member: models.Member) -> models.MemberBalance | None:
        return next((b for b in self.member_balances if b.member_id == member.id), None)


# Documents whose figures are held for review (D3) or were rejected: the tests do not see them.
# (Transactions and assets are only made from a document's figures once they are accepted.)
HELD = {"pending", "rejected"}


def build_context(db: Session, audit: models.Audit) -> AuditContext:
    fy_start, fy_end = fy_bounds(audit.financial_year)
    fund = audit.fund
    rows = [{
        "id": t.id, "document_id": t.document_id, "page": t.page, "date": t.txn_date, "description": t.description,
        "amount": float(t.amount), "balance": t.balance, "category": t.category, "counterparty": t.counterparty,
        "account_number": t.account_number,
    } for t in audit.transactions]
    txns = pd.DataFrame(rows, columns=["id", "document_id", "page", "date", "description", "amount", "balance",
                                       "category", "counterparty", "account_number"])
    ctx = AuditContext(audit=audit, fund=fund, members=list(fund.members), member_balances=list(audit.member_balances),
                       documents=[d for d in audit.documents if d.extraction_review not in HELD], assets=list(audit.assets), txns=txns,
                       thresholds=thresholds_for(audit.financial_year), fy_start=fy_start, fy_end=fy_end)
    if not txns.empty:
        related = ctx.related_names
        txns["related_party"] = [match_related_party(f"{d} {c or ''}", related)
                                 for d, c in zip(txns["description"], txns["counterparty"])]
    else:
        txns["related_party"] = pd.Series(dtype=object)
    return ctx
