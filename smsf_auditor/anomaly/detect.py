"""Anomaly detection: unusual transactions, missing evidence and discrepancies.

The methods are deliberately simple and explainable (robust z-scores, matching rules,
document checklists) rather than black-box models. An auditor has to be able to say
why an item was selected for testing.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from ..checks import EXCEPTION, INSUFFICIENT, NO_EXCEPTION, AuditContext, Check, evidence
from ..financial.categorise import BENEFIT_CATEGORIES, EXPENSE_CATEGORIES

MODULE = "anomaly"
ROBUST_Z_THRESHOLD = 3.5
INVOICE_EVIDENCE_THRESHOLD = 500.0
CUTOFF_DAYS = 7


def _check(rule_id, title, outcome, summary, provisions="ASA 500; ASA 520", **kw) -> Check:
    return Check(MODULE, rule_id, title, "analytics", provisions, outcome, summary, **kw)


def _ev(ctx, rows: pd.DataFrame, limit=10):
    return [evidence(ctx.doc(r.document_id), r.page, f"{r.date} {r.description}", r.amount)
            for r in rows.head(limit).itertuples()]


def robust_z(values: pd.Series) -> pd.Series:
    med = values.median()
    mad = (values - med).abs().median()
    if not mad:
        return pd.Series(np.zeros(len(values)), index=values.index)
    return 0.6745 * (values - med) / mad


def unusual_amounts(ctx: AuditContext) -> list[Check]:
    t = ctx.txns
    if len(t) < 8:
        return []
    outflows = t[t["amount"] < 0].copy()
    if outflows.empty:
        return []
    outflows["z"] = robust_z(outflows["amount"].abs())
    floor = max(ctx.performance_materiality, 1000)
    hits = outflows[(outflows["z"] > ROBUST_Z_THRESHOLD) & (outflows["amount"].abs() >= floor)
                    & ~outflows["category"].isin({"investment_purchase", "tax"} | BENEFIT_CATEGORIES)]
    out = []
    for r in hits.itertuples():
        out.append(_check("AN-UNUSUAL", "Unusually large payment", EXCEPTION,
                          f"Payment of {-r.amount:,.2f} on {r.date} ('{r.description}', category {r.category}) is "
                          f"{r.z:.1f} robust standard deviations above the fund's typical payment.",
                          amount=-r.amount, key=f"txn{r.id}", severity="medium",
                          evidence=_ev(ctx, hits[hits["id"] == r.id]),
                          next_steps="Vouch to supporting documents and confirm the nature of the payment."))
    return out


def duplicate_payments(ctx: AuditContext) -> list[Check]:
    t = ctx.txns[ctx.txns["amount"] < 0].sort_values("date")
    out, seen = [], set()
    for amount, grp in t.groupby(t["amount"].round(2)):
        if len(grp) < 2 or abs(amount) < 100:
            continue
        rows = list(grp.itertuples())
        for i in range(len(rows) - 1):
            a, b = rows[i], rows[i + 1]
            days = (pd.Timestamp(b.date) - pd.Timestamp(a.date)).days
            same_payee = a.description.split()[:3] == b.description.split()[:3]
            if days <= 14 and same_payee and (a.id, b.id) not in seen:
                seen.add((a.id, b.id))
                out.append(_check("AN-DUPLICATE", "Possible duplicate payment", EXCEPTION,
                                  f"Two payments of {-amount:,.2f} to '{' '.join(a.description.split()[:4])}' "
                                  f"{days} day(s) apart ({a.date} and {b.date}).", amount=-amount, key=f"txn{b.id}",
                                  severity="medium", evidence=_ev(ctx, grp[grp["id"].isin([a.id, b.id])]),
                                  next_steps="Check whether both invoices exist or a refund was received."))
    return out


def round_sum_transfers(ctx: AuditContext) -> list[Check]:
    t = ctx.txns
    if t.empty:
        return []
    hits = t[(t["amount"] <= -1000) & ((t["amount"].abs() % 1000) == 0)
             & t["category"].isin({"transfer", "uncategorised", "loan"})]
    if hits.empty:
        return []
    return [_check("AN-ROUND", "Round-sum transfers out", EXCEPTION,
                   f"{len(hits)} round-sum transfer(s) out totalling {-hits['amount'].sum():,.2f} without an "
                   "identified purpose.", amount=float(-hits["amount"].sum()), severity="low", evidence=_ev(ctx, hits),
                   next_steps="Identify the payee and purpose of each transfer.")]


def year_end_cutoff(ctx: AuditContext) -> list[Check]:
    t = ctx.txns
    if t.empty:
        return []
    lo, hi = ctx.fy_end - dt.timedelta(days=CUTOFF_DAYS), ctx.fy_end + dt.timedelta(days=CUTOFF_DAYS)
    dates = pd.to_datetime(t["date"]).dt.date
    hits = t[(dates >= lo) & (dates <= hi) & (t["amount"].abs() >= max(ctx.performance_materiality, 1000))]
    if hits.empty:
        return []
    return [_check("AN-CUTOFF", "Large transactions around year end", EXCEPTION,
                   f"{len(hits)} transaction(s) of at least performance materiality within {CUTOFF_DAYS} days of 30 June.",
                   amount=float(hits["amount"].abs().sum()), severity="low", evidence=_ev(ctx, hits),
                   next_steps="Confirm each is recorded in the correct financial year.")]


def related_party_flows(ctx: AuditContext) -> list[Check]:
    t = ctx.txns
    if t.empty:
        return []
    expected = {"contribution", "refund_or_reversal"} | BENEFIT_CATEGORIES
    hits = t[t["related_party"].notna() & ~t["category"].isin(expected) & (t["amount"] > 0)]
    if hits.empty:
        return []
    return [_check("AN-RP-IN", "Receipts from related parties not recorded as contributions", EXCEPTION,
                   f"{len(hits)} receipt(s) from related parties totalling {hits['amount'].sum():,.2f} are not classified "
                   "as contributions (possible loan repayments, rent from related parties or unrecorded contributions).",
                   amount=float(hits["amount"].sum()), severity="medium", evidence=_ev(ctx, hits),
                   provisions="SISA s65; SISA s109; SISR reg 7.04")]


def expense_evidence(ctx: AuditContext) -> list[Check]:
    t = ctx.txns
    if t.empty:
        return []
    invoices = [d for d in ctx.docs("invoice") if (d.extracted or {}).get("total")]
    exp = t[(t["amount"] <= -INVOICE_EVIDENCE_THRESHOLD) &
            t["category"].isin(EXPENSE_CATEGORIES - {"tax"} | {"personal_expense", "uncategorised"})]
    unmatched, used = [], set()
    for r in exp.itertuples():  # each invoice supports one payment only
        match = next((d for d in invoices if d.id not in used and abs(d.extracted["total"] - (-r.amount)) <= 1.0), None)
        if match is None:
            unmatched.append(r.id)
        else:
            used.add(match.id)
    if exp.empty:
        return []
    rows = exp[exp["id"].isin(unmatched)]
    if rows.empty:
        return [_check("AN-EVIDENCE", "Supporting invoices for expenses", NO_EXCEPTION,
                       f"All {len(exp)} expense payment(s) of {INVOICE_EVIDENCE_THRESHOLD:,.0f} or more matched to an invoice.",
                       severity="low")]
    return [_check("AN-EVIDENCE", "Supporting invoices for expenses", INSUFFICIENT,
                   f"{len(rows)} of {len(exp)} expense payment(s) of {INVOICE_EVIDENCE_THRESHOLD:,.0f} or more have no "
                   f"matching invoice (total {-rows['amount'].sum():,.2f}).", amount=float(-rows["amount"].sum()),
                   severity="medium", evidence=_ev(ctx, rows), details={"transaction_ids": unmatched},
                   next_steps="Request invoices; confirm each expense was incurred by the fund.")]


EXPECTED_DOCUMENTS = [
    ("financial_statements", "Signed financial statements", "high"),
    ("bank_statement", "Bank statements for the year", "high"),
    ("investment_strategy", "Investment strategy", "high"),
    ("trustee_minutes", "Trustee minutes / resolutions", "medium"),
    ("asset_register", "Investment schedule", "medium"),
]


def missing_documents(ctx: AuditContext) -> list[Check]:
    present = {d.doc_type for d in ctx.documents}
    out = []
    for doc_type, label, sev in EXPECTED_DOCUMENTS:
        if doc_type not in present:
            out.append(_check("AN-MISSING-DOC", f"Missing document: {label}", INSUFFICIENT,
                              f"No {label.lower()} has been uploaded.", key=doc_type, severity=sev,
                              provisions="SISA s35C(2); ASA 500", next_steps=f"Request the {label.lower()} from the trustees."))
    for a in ctx.assets:
        if a.asset_class == "property" and not a.valuation_document_id:
            out.append(_check("AN-MISSING-DOC", f"Missing document: valuation for {a.name}", INSUFFICIENT,
                              f"No valuation evidence uploaded for property '{a.name}' ({a.reported_value:,.2f}).",
                              key=f"valuation{a.id}", severity="high", amount=a.reported_value,
                              provisions="SISR reg 8.02B; ASA 500"))
        if a.leased_to_related_party and not ctx.docs("lease_agreement"):
            out.append(_check("AN-MISSING-DOC", f"Missing document: lease for {a.name}", INSUFFICIENT,
                              f"'{a.name}' is leased to a related party but no lease agreement was uploaded.",
                              key=f"lease{a.id}", severity="medium", provisions="SISA s109; ASA 500"))
    return out


def expense_ratio(ctx: AuditContext) -> list[Check]:
    te, na = ctx.fig("total_expenses"), ctx.net_assets
    if not te or not na:
        return []
    ratio = te / na
    if ratio > 0.02:
        return [_check("AN-EXPENSE-RATIO", "Expense ratio", EXCEPTION,
                       f"Total expenses of {te:,.2f} are {ratio:.2%} of net assets, above the 2% analytical threshold.",
                       amount=te, severity="low", provisions="ASA 520",
                       next_steps="Analyse expenses by type against the prior year.")]
    return []


ALL = [unusual_amounts, duplicate_payments, round_sum_transfers, year_end_cutoff, related_party_flows,
       expense_evidence, missing_documents, expense_ratio]


def run(ctx: AuditContext) -> list[Check]:
    out: list[Check] = []
    for fn in ALL:
        out.extend(fn(ctx))
    return out
