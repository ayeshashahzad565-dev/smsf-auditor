"""Regulatory reference data used by the deterministic checks.

Every figure here must be confirmed against the current ATO publication before it is
relied on. Thresholds are kept in one place, keyed by financial year, so a change in
the law is a data change and not a code change.
"""
from __future__ import annotations

import datetime as dt
import warnings

# Year in which 30 June falls. 2026 = 2025-26.
FY_THRESHOLDS: dict[int, dict] = {
    2025: {
        "concessional_cap": 30_000,
        "non_concessional_cap": 120_000,
        "general_transfer_balance_cap": 1_900_000,
        # NCC cap is nil where total super balance at prior 30 June >= this amount.
        "ncc_total_super_balance_threshold": 1_900_000,
    },
    2026: {
        "concessional_cap": 30_000,
        "non_concessional_cap": 120_000,
        "general_transfer_balance_cap": 2_000_000,
        "ncc_total_super_balance_threshold": 2_000_000,
    },
}

# Minimum annual pension payment factors (SISR Schedule 7), by age at 1 July
# (or at commencement). The amount is rounded to the nearest $10.
MIN_PENSION_FACTORS: list[tuple[int, float]] = [
    (0, 0.04),    # under 65
    (65, 0.05),   # 65-74
    (75, 0.06),   # 75-79
    (80, 0.07),   # 80-84
    (85, 0.09),   # 85-89
    (90, 0.11),   # 90-94
    (95, 0.14),   # 95+
]

IN_HOUSE_ASSET_LIMIT = 0.05  # 5% of total market value of fund assets (SISA Pt 8)
MAX_SMSF_MEMBERS = 6  # from 1 July 2021 (SISA s17A)
CONTRIBUTION_AGE_LIMIT = 75  # SISR reg 7.04: accept non-mandated contributions until
                             # 28 days after the end of the month the member turns 75
FUND_CAPPED_MULTIPLE = 3  # reg 7.04: NCC above 3x the NCC cap must be returned

# Screening criteria for the auditor contravention report (ACR). These mirror the
# kinds of tests in the ATO's ACR instructions, but are a screening aid only: the
# approved auditor decides whether to report, and must check the current instructions.
ACR_SCREENING = {
    "minimum_value": 2_000,
    "total_value_threshold": 30_000,
    "pct_of_total_assets_threshold": 0.05,
    "new_fund_years": 2,
}

# Provisions on which the approved auditor gives the Part B opinion (approved form
# NAT 11466) and which are reportable on an ACR.
PART_B_PROVISIONS: list[tuple[str, str]] = [
    ("SISA s17A", "Definition of an SMSF"),
    ("SISA s35AE", "Keeping and retaining accounting records"),
    ("SISA s35B", "Preparing, signing and retaining financial statements"),
    ("SISA s35C(2)", "Giving the auditor documents within 14 days"),
    ("SISA s62", "Sole purpose test"),
    ("SISA s65", "Prohibition on lending or financial assistance to members and relatives"),
    ("SISA s66", "Prohibition on acquiring assets from related parties"),
    ("SISA s67", "Prohibition on borrowing"),
    ("SISA s67A", "Limited recourse borrowing arrangements"),
    ("SISA s67B", "Limited recourse borrowing arrangements - replacement assets"),
    ("SISA s82-85", "In-house asset rules"),
    ("SISA s103", "Keeping minutes and records of trustee decisions"),
    ("SISA s104", "Keeping records of changes of trustees"),
    ("SISA s104A", "Trustee declarations"),
    ("SISA s105", "Keeping copies of member reports"),
    ("SISA s109", "Arm's length investments"),
    ("SISA s126K", "Disqualified persons acting as trustee"),
    ("SISR reg 1.06(9A)", "Minimum pension payment standards"),
    ("SISR reg 4.09", "Investment strategy"),
    ("SISR reg 4.09A", "Separation of fund assets"),
    ("SISR reg 5.03", "Allocation of investment returns"),
    ("SISR reg 5.08", "Preservation of benefits"),
    ("SISR reg 6.17", "Payment standards (conditions of release)"),
    ("SISR reg 7.04", "Acceptance of contributions"),
    ("SISR reg 8.02B", "Valuing assets at market value"),
    ("SISR reg 13.12", "Assignment of a member's interest"),
    ("SISR reg 13.13", "Charges over a member's benefits"),
    ("SISR reg 13.14", "Charges over fund assets"),
    ("SISR reg 13.18AA", "Collectables and personal use assets"),
]


def thresholds_for(fy: int) -> dict:
    if fy in FY_THRESHOLDS:
        return {**FY_THRESHOLDS[fy], "financial_year": fy, "assumed": False}
    nearest = max(y for y in FY_THRESHOLDS if y <= fy) if any(y <= fy for y in FY_THRESHOLDS) else min(FY_THRESHOLDS)
    warnings.warn(f"No thresholds configured for FY{fy}; using FY{nearest}. Verify against ATO rates.")
    return {**FY_THRESHOLDS[nearest], "financial_year": fy, "assumed": True, "assumed_from": nearest}


def fy_bounds(fy: int) -> tuple[dt.date, dt.date]:
    return dt.date(fy - 1, 7, 1), dt.date(fy, 6, 30)


def age_on(dob: dt.date, on: dt.date) -> int:
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def min_pension_factor(age: int) -> float:
    factor = MIN_PENSION_FACTORS[0][1]
    for threshold, f in MIN_PENSION_FACTORS:
        if age >= threshold:
            factor = f
    return factor


def minimum_pension(balance_1_july: float, age: int, commenced: dt.date | None = None, fy: int | None = None) -> float:
    """Minimum annual payment, pro-rated by days if the pension started during the year.

    A pension commencing on or after 1 June has no minimum for that year.
    """
    amount = balance_1_july * min_pension_factor(age)
    if commenced and fy:
        start, end = fy_bounds(fy)
        if commenced > start:
            if commenced >= dt.date(fy, 6, 1):
                return 0.0
            days_total = (end - start).days + 1
            days_remaining = (end - commenced).days + 1
            amount *= days_remaining / days_total
    return float(round(amount / 10) * 10)


def contribution_cutoff_for_age_75(dob: dt.date) -> dt.date:
    """Last day a non-mandated contribution can be accepted: 28 days after the end of
    the month in which the member turns 75."""
    turns_75 = dt.date(dob.year + 75, dob.month, min(dob.day, 28) if dob.month == 2 else dob.day)
    if turns_75.month == 12:
        month_end = dt.date(turns_75.year, 12, 31)
    else:
        month_end = dt.date(turns_75.year, turns_75.month + 1, 1) - dt.timedelta(days=1)
    return month_end + dt.timedelta(days=28)
