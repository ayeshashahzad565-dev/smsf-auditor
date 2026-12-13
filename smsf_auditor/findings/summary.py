"""Dashboard and report summaries built from stored results."""
from __future__ import annotations

import math
from collections import Counter

from .. import models
from ..compliance.acr import screen
from ..compliance.reference import PART_B_PROVISIONS, fy_bounds
from ..rag.knowledge import ref_keys

SEVERITY_WEIGHT = {"high": 12, "medium": 5, "low": 1}
EXPECTED_DOC_TYPES = ["financial_statements", "bank_statement", "investment_statement", "asset_register",
                      "valuation_report", "investment_strategy", "trustee_minutes", "trustee_declaration",
                      "invoice", "engagement_letter", "representation_letter"]


def risk_indicator(findings: list[models.Finding]) -> dict:
    """A prioritisation aid for the auditor (0-100). It is not an assessment of compliance."""
    open_f = [f for f in findings if f.active and f.status in {"open", "confirmed"}]
    raw = sum(SEVERITY_WEIGHT.get(f.severity, 1) for f in open_f)
    # Saturating curve: keeps funds with many findings distinguishable instead of all pinning at 100.
    score = round(100 * (1 - math.exp(-raw / 60)))
    label = "Low" if score < 25 else "Moderate" if score < 50 else "Elevated" if score < 75 else "High"
    return {"score": score, "label": label, "open_findings": len(open_f),
            "basis": "100 x (1 - exp(-w / 60)), where w is the weighted count of open and confirmed findings "
                     "(high 12, medium 5, low 1)."}


def provision_matrix(checks: list[models.CheckResult]) -> list[dict]:
    rows = []
    rank = {"exception": 3, "insufficient_evidence": 2, "no_exception": 1, "not_applicable": 0}
    for ref, title in PART_B_PROVISIONS:
        act, nums = ref_keys(ref)
        related = []
        for c in checks:
            for prov in (c.provisions or "").split(";"):
                c_act, c_nums = ref_keys(prov)
                if c_act == act and nums & c_nums:
                    related.append(c)
                    break
        if related:
            worst = max(related, key=lambda c: rank.get(c.outcome, 0)).outcome
        else:
            worst = "not_tested"
        rows.append({"provision": ref, "title": title, "automated_result": worst,
                     "tests": sorted({c.rule_id for c in related}),
                     "exceptions": sum(1 for c in related if c.outcome == "exception")})
    return rows


def audit_summary(audit: models.Audit) -> dict:
    checks = list(audit.check_results)
    findings = [f for f in audit.findings if f.active]
    present = Counter(d.doc_type for d in audit.documents)
    fin = audit.reported_financials or {}
    fy_start, fy_end = fy_bounds(audit.financial_year)
    fund_age = ((fy_end - audit.fund.establishment_date).days / 365.25) if audit.fund.establishment_date else None
    total_assets = (fin.get("total_assets") or {}).get("current") or sum(a.reported_value or 0 for a in audit.assets)
    acr_summary, _ = screen([{"fingerprint": f.fingerprint, "part": f.part, "kind": f.kind, "provisions": f.provisions,
                              "amount": f.amount, "status": f.status} for f in findings],
                            total_assets, fund_age, audit.prior_year_unrectified_contraventions)
    asset_mix: dict[str, float] = {}
    for a in audit.assets:
        asset_mix[a.asset_class] = asset_mix.get(a.asset_class, 0) + (a.reported_value or 0)
    return {
        "audit_id": audit.id, "fund": audit.fund.name, "financial_year": audit.financial_year,
        "period": f"{fy_start} to {fy_end}", "status": audit.status,
        "last_run_at": audit.last_run_at.isoformat() if audit.last_run_at else None,
        "risk": risk_indicator(findings),
        "findings": {
            "active": len(findings),
            "by_severity": dict(Counter(f.severity for f in findings)),
            "by_status": dict(Counter(f.status for f in findings)),
            "by_part": dict(Counter(f.part for f in findings)),
            "by_module": dict(Counter(f.module for f in findings)),
            "insufficient_evidence": sum(1 for f in findings if f.kind == "insufficient_evidence"),
            "awaiting_review": sum(1 for f in findings if f.status == "open"),
        },
        "checks": {
            "total": len(checks),
            "by_outcome": dict(Counter(c.outcome for c in checks)),
            "by_module": {m: dict(Counter(c.outcome for c in checks if c.module == m))
                          for m in ("financial", "compliance", "anomaly")},
        },
        "documents": {"total": len(audit.documents), "by_type": dict(present),
                      "missing_types": [t for t in EXPECTED_DOC_TYPES if t not in present],
                      "evidence_coverage": round(sum(1 for t in EXPECTED_DOC_TYPES if t in present)
                                                 / len(EXPECTED_DOC_TYPES), 3),
                      "needs_confirmation": sum(1 for d in audit.documents
                                                if d.extraction_review in {"pending", "unverified"})},
        "financials": {"total_assets": total_assets,
                       "net_assets": (fin.get("net_assets") or {}).get("current"),
                       "performance_materiality": round(abs((fin.get("net_assets") or {}).get("current") or 0)
                                                        * (audit.materiality_pct or 0.01), 2),
                       "confirmed": audit.financials_confirmed},
        "asset_mix": asset_mix,
        "transactions": len(audit.transactions),
        "provision_matrix": provision_matrix(checks),
        "acr_screening": acr_summary,
        "sign_off": {"signed_off_by": audit.signed_off_by,
                     "signed_off_at": audit.signed_off_at.isoformat() if audit.signed_off_at else None,
                     "part_a_opinion": audit.part_a_opinion, "part_b_opinion": audit.part_b_opinion},
    }
