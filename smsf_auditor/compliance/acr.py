"""Screening of potential contraventions against ACR-style reporting criteria.

This produces a suggestion for the auditor to consider. It is not a decision to report:
the approved auditor decides, applying the ATO's current ACR instructions.
"""
from __future__ import annotations

from .reference import ACR_SCREENING

REPORTABLE_PREFIXES = ("SISA", "SISR")


def screen(findings: list[dict], total_assets: float, fund_age_years: float | None,
           prior_unrectified: bool) -> tuple[dict, dict[str, dict]]:
    """Return (summary, per-finding screening keyed by fingerprint).

    ``findings`` are dicts with fingerprint, part, kind, provisions, amount, status.
    Only Part B exceptions not dismissed by the auditor are counted.
    """
    candidates = [f for f in findings if f["part"] == "B" and f["kind"] == "exception"
                  and f.get("status") != "dismissed"
                  and any(p.strip().startswith(REPORTABLE_PREFIXES) for p in (f.get("provisions") or "").split(";"))]
    total_value = sum(f.get("amount") or 0 for f in candidates)
    pct = total_value / total_assets if total_assets else 0
    fund_criteria = []
    if prior_unrectified:
        fund_criteria.append("A contravention reported previously has not been rectified")
    if fund_age_years is not None and fund_age_years < ACR_SCREENING["new_fund_years"] and candidates:
        fund_criteria.append(f"Fund is in its first {ACR_SCREENING['new_fund_years']} years of operation")
    if total_value > ACR_SCREENING["total_value_threshold"]:
        fund_criteria.append(f"Total value of potential contraventions ({total_value:,.2f}) exceeds "
                             f"{ACR_SCREENING['total_value_threshold']:,.0f}")
    if pct > ACR_SCREENING["pct_of_total_assets_threshold"]:
        fund_criteria.append(f"Total value of potential contraventions is {pct:.1%} of total assets "
                             f"(threshold {ACR_SCREENING['pct_of_total_assets_threshold']:.0%})")
    per_finding = {}
    for f in candidates:
        crit = list(fund_criteria)
        if "s65" in (f.get("provisions") or ""):
            crit.append("Involves a loan or financial assistance to a member or relative (s65)")
        amount = f.get("amount") or 0
        below_min = amount and amount < ACR_SCREENING["minimum_value"] and not crit
        per_finding[f["fingerprint"]] = {
            "criteria_met": crit,
            "suggest_auditor_consider_acr": bool(crit) and not below_min,
            "note": "Screening aid only. The approved auditor decides whether to report, under the ATO's current "
                    "ACR instructions.",
        }
    summary = {
        "candidate_count": len(candidates), "total_value": round(total_value, 2),
        "pct_of_total_assets": round(pct, 4), "fund_level_criteria": fund_criteria,
        "suggest_auditor_consider_acr": any(v["suggest_auditor_consider_acr"] for v in per_finding.values()),
        "thresholds": ACR_SCREENING,
    }
    return summary, per_finding
