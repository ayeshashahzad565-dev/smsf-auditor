"""Part B compliance tests against SISA and SISR.

Each rule is a pure function of the audit context that returns ``Check`` results.
Outcomes are "exception", "no_exception", "insufficient_evidence" or
"not_applicable"; a rule never concludes that the fund complied. "no_exception" means
only that this automated test, on the evidence it had, found nothing.

Rules are registered with ``@rule`` and can be listed through the API, so the auditor
can see exactly which tests ran and what each one does.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

from ..checks import EXCEPTION, INSUFFICIENT, NO_EXCEPTION, NOT_APPLICABLE, AuditContext, Check, evidence
from ..financial.categorise import BENEFIT_CATEGORIES
from .reference import (CONTRIBUTION_AGE_LIMIT, FUND_CAPPED_MULTIPLE, IN_HOUSE_ASSET_LIMIT, MAX_SMSF_MEMBERS,
                        age_on, contribution_cutoff_for_age_75, minimum_pension)

MODULE = "compliance"


@dataclass
class Rule:
    id: str
    title: str
    provisions: str
    description: str
    fn: Callable[[AuditContext], list[Check]]


RULES: list[Rule] = []


def rule(id: str, title: str, provisions: str, description: str):
    def wrap(fn):
        RULES.append(Rule(id, title, provisions, description, fn))
        return fn
    return wrap


def _check(r_id, title, provisions, outcome, summary, **kw) -> Check:
    return Check(MODULE, r_id, title, "B", provisions, outcome, summary, **kw)


def _txn_evidence(ctx: AuditContext, rows: pd.DataFrame, limit: int = 10) -> list[dict]:
    return [evidence(ctx.doc(r.document_id), r.page, f"{r.date} {r.description}", r.amount)
            for r in rows.head(limit).itertuples()]


# --------------------------------------------------------------------------- fund structure


@rule("B-S17A", "SMSF definition: members and trustees", "SISA s17A",
      "At most six members; every member is a trustee/director and every trustee/director is a member.")
def smsf_definition(ctx: AuditContext) -> list[Check]:
    t, p = "SMSF definition: members and trustees", "SISA s17A"
    issues = []
    if len(ctx.members) > MAX_SMSF_MEMBERS:
        issues.append(f"{len(ctx.members)} members exceeds the maximum of {MAX_SMSF_MEMBERS}.")
    trustee_names = {tr.get("name", "").lower() for tr in ctx.fund.trustees or []}
    for m in ctx.members:
        if not m.is_trustee and m.name.lower() not in trustee_names:
            issues.append(f"Member {m.name} is not recorded as a trustee or director.")
    member_names = {m.name.lower() for m in ctx.members}
    for tr in ctx.fund.trustees or []:
        if tr.get("name") and tr["name"].lower() not in member_names:
            issues.append(f"Trustee/director {tr['name']} is not a member.")
    if not ctx.members:
        return [_check("B-S17A", t, p, INSUFFICIENT, "No member details recorded for the fund.",
                       next_steps="Record members and trustees from the trust deed and ASIC records.")]
    if issues:
        return [_check("B-S17A", t, p, EXCEPTION, " ".join(issues), severity="high",
                       next_steps="Confirm trustee structure against the trust deed and ASIC company extract.")]
    return [_check("B-S17A", t, p, NO_EXCEPTION,
                   f"{len(ctx.members)} member(s), each recorded as a trustee/director.", severity="low")]


@rule("B-S126K", "Disqualified persons", "SISA s126K",
      "No trustee or director is recorded as a disqualified person.")
def disqualified(ctx: AuditContext) -> list[Check]:
    t, p = "Disqualified persons", "SISA s126K"
    flagged = [tr["name"] for tr in ctx.fund.trustees or [] if tr.get("disqualified")]
    if flagged:
        return [_check("B-S126K", t, p, EXCEPTION, f"Recorded as disqualified: {', '.join(flagged)}.", severity="high")]
    return [_check("B-S126K", t, p, NO_EXCEPTION,
                   "No trustee recorded as disqualified. The auditor should search the ATO disqualified trustee "
                   "register and ASIC banned/disqualified register.", severity="low",
                   next_steps="Search the ATO disqualified trustee register.")]


@rule("B-S104A", "Trustee declarations", "SISA s104A",
      "Each trustee appointed after 30 June 2007 signed the ATO trustee declaration within 21 days.")
def trustee_declarations(ctx: AuditContext) -> list[Check]:
    t, p = "Trustee declarations", "SISA s104A"
    decl_docs = ctx.docs("trustee_declaration")
    out = []
    for tr in ctx.fund.trustees or []:
        name = tr.get("name", "")
        appointed = pd.to_datetime(tr.get("appointed_date")).date() if tr.get("appointed_date") else None
        if appointed and appointed <= dt.date(2007, 6, 30):
            continue
        doc = next((d for d in decl_docs if name and (d.extracted or {}).get("trustee_name", "")
                    and name.lower() in d.extracted["trustee_name"].lower()), None)
        signed = pd.to_datetime(doc.extracted.get("signed_date")).date() if doc and doc.extracted.get("signed_date") else None
        signed = signed or (pd.to_datetime(tr["declaration_signed_date"]).date() if tr.get("declaration_signed_date") else None)
        if not signed:
            out.append(_check("B-S104A", t, p, INSUFFICIENT, f"No signed trustee declaration sighted for {name}.",
                              key=name, next_steps="Obtain the signed ATO trustee declaration."))
        elif appointed and (signed - appointed).days > 21:
            out.append(_check("B-S104A", t, p, EXCEPTION,
                              f"{name} appointed {appointed} but signed the declaration {signed} "
                              f"({(signed - appointed).days} days later; limit 21).",
                              key=name, severity="medium", evidence=[evidence(doc, 1, "Trustee declaration", str(signed))]))
        else:
            out.append(_check("B-S104A", t, p, NO_EXCEPTION, f"Declaration for {name} signed {signed}.", key=name,
                              severity="low", evidence=[evidence(doc, 1, "Trustee declaration", str(signed))] if doc else []))
    return out or [_check("B-S104A", t, p, NOT_APPLICABLE, "No trustees recorded.")]


@rule("B-S103", "Minutes of trustee decisions", "SISA s103",
      "Minutes or resolutions are held for the year (for example, adopting accounts, investment decisions, pensions).")
def minutes(ctx: AuditContext) -> list[Check]:
    t, p = "Minutes of trustee decisions", "SISA s103"
    docs = ctx.docs("trustee_minutes")
    in_year = [d for d in docs if (d.extracted or {}).get("meeting_date")
               and ctx.fy_start <= pd.to_datetime(d.extracted["meeting_date"]).date() <= ctx.fy_end + dt.timedelta(days=270)]
    if not docs:
        return [_check("B-S103", t, p, INSUFFICIENT, "No trustee minutes or resolutions provided for the year.",
                       severity="medium", next_steps="Request minutes/resolutions for decisions made during the year.")]
    if not in_year:
        return [_check("B-S103", t, p, INSUFFICIENT, "Minutes provided, but none dated in or after the audit year.",
                       evidence=[evidence(d, 1, "Minutes", (d.extracted or {}).get("meeting_date")) for d in docs])]
    return [_check("B-S103", t, p, NO_EXCEPTION, f"{len(in_year)} set(s) of minutes sighted for the year.", severity="low",
                   evidence=[evidence(d, 1, "Minutes", d.extracted.get("meeting_date")) for d in in_year])]


@rule("B-S35B", "Financial statements prepared", "SISA s35B; SISA s35AE",
      "A statement of financial position and operating statement exist for the year.")
def financial_statements(ctx: AuditContext) -> list[Check]:
    t, p = "Financial statements prepared", "SISA s35B; SISA s35AE"
    docs = ctx.docs("financial_statements")
    if not docs:
        return [_check("B-S35B", t, p, INSUFFICIENT, "Financial statements have not been provided.", severity="high")]
    return [_check("B-S35B", t, p, NO_EXCEPTION,
                   "Financial statements provided. The auditor should confirm they are signed by all trustees/directors.",
                   severity="low", evidence=[evidence(d, 1, "Financial statements") for d in docs],
                   next_steps="Confirm trustee signatures on the statements.")]


# --------------------------------------------------------------------------- investments


@rule("B-S65", "Loans or financial assistance to members and relatives", "SISA s65",
      "Payments to members/relatives that are not benefits, and loans receivable from related parties.")
def loans_to_members(ctx: AuditContext) -> list[Check]:
    t, p = "Loans or financial assistance to members and relatives", "SISA s65"
    out = []
    tx = ctx.txns
    if not tx.empty:
        susp = tx[(tx["amount"] < 0) & tx["related_party"].notna() & ~tx["category"].isin(BENEFIT_CATEGORIES)]
        for r in susp.itertuples():
            loanish = r.category in {"loan", "transfer", "uncategorised", "personal_expense"}
            if not loanish:
                continue
            out.append(_check("B-S65", t, p, EXCEPTION,
                              f"Payment of {-r.amount:,.2f} on {r.date} to {r.related_party} ('{r.description}') "
                              "is not recorded as a benefit payment and may be a loan or financial assistance.",
                              amount=-r.amount, severity="high", key=f"txn{r.id}",
                              evidence=_txn_evidence(ctx, susp[susp["id"] == r.id]),
                              next_steps="Obtain the trustees' explanation, any loan agreement and evidence of repayment."))
    for a in ctx.assets:
        if a.asset_class == "loan" and a.related_party:
            out.append(_check("B-S65", t, p, EXCEPTION,
                              f"Loan receivable '{a.name}' ({a.reported_value:,.2f}) is recorded as a related-party loan.",
                              amount=a.reported_value, severity="high", key=f"asset{a.id}",
                              evidence=[evidence(ctx.doc(a.source_document_id), None, f"Asset: {a.name}", a.reported_value)],
                              next_steps="Identify the borrower; loans to members or relatives are prohibited."))
    return out or [_check("B-S65", t, p, NO_EXCEPTION,
                          "No payments to identified members/relatives outside benefit payments, and no related-party loans.",
                          severity="low")]


@rule("B-S66", "Acquisition of assets from related parties", "SISA s66",
      "Assets acquired from related parties must fall within an exception (listed securities or business real "
      "property at market value, or in-house assets within the 5% limit).")
def related_acquisitions(ctx: AuditContext) -> list[Check]:
    t, p = "Acquisition of assets from related parties", "SISA s66"
    out = []
    for a in ctx.assets:
        if not a.acquired_from_related_party:
            continue
        in_year = a.acquisition_date and ctx.fy_start <= a.acquisition_date <= ctx.fy_end
        excepted = a.asset_class == "listed_shares" or (a.asset_class == "property" and a.business_real_property)
        ev = [evidence(ctx.doc(a.source_document_id), None, f"Asset: {a.name}", a.cost or a.reported_value)]
        if excepted:
            out.append(_check("B-S66", t, p, INSUFFICIENT if in_year else NO_EXCEPTION,
                              f"'{a.name}' acquired from a related party; it may fall within an exception "
                              f"({'listed security' if a.asset_class == 'listed_shares' else 'business real property'}) "
                              "if acquired at market value.", key=f"asset{a.id}", evidence=ev, severity="medium",
                              next_steps="Obtain evidence that the acquisition price was market value."))
        elif a.in_house_asset:
            out.append(_check("B-S66", t, p, INSUFFICIENT,
                              f"'{a.name}' acquired from a related party as an in-house asset; the exception applies "
                              "only at market value and within the 5% limit (see in-house asset test).",
                              key=f"asset{a.id}", evidence=ev, severity="medium"))
        else:
            out.append(_check("B-S66", t, p, EXCEPTION,
                              f"'{a.name}' ({a.asset_class}) was acquired from a related party"
                              f"{' during the year' if in_year else ''} and no s66 exception is apparent.",
                              amount=a.cost or a.reported_value, key=f"asset{a.id}", evidence=ev, severity="high",
                              next_steps="Obtain the contract of sale and title search; confirm the vendor and the exception relied on."))
    return out or [_check("B-S66", t, p, NO_EXCEPTION, "No assets recorded as acquired from related parties.",
                          severity="low")]


@rule("B-S67", "Borrowing", "SISA s67; SISA s67A",
      "No borrowings other than a compliant LRBA; no overdrawn bank balances.")
def borrowing(ctx: AuditContext) -> list[Check]:
    t, p = "Borrowing", "SISA s67; SISA s67A"
    out = []
    borrowings = ctx.fig("borrowings") or 0
    lrba_assets = [a for a in ctx.assets if a.lrba]
    if borrowings and not lrba_assets:
        out.append(_check("B-S67", t, p, EXCEPTION,
                          f"Financial statements show borrowings of {borrowings:,.2f} with no LRBA asset recorded.",
                          amount=borrowings, severity="high", key="fs", evidence=[ctx.fig_evidence("borrowings")],
                          next_steps="Obtain loan agreements; determine whether an exception in s67(2) or s67A applies."))
    elif borrowings and lrba_assets:
        out.append(_check("B-S67", t, p, INSUFFICIENT,
                          f"Borrowings of {borrowings:,.2f} recorded under an LRBA over "
                          f"{', '.join(a.name for a in lrba_assets)}. Confirm s67A requirements.",
                          key="lrba", evidence=[ctx.fig_evidence("borrowings")],
                          next_steps="Obtain the holding trust deed and loan agreement; compare related-party terms with PCG 2016/5."))
    if not ctx.txns.empty:
        od = ctx.txns[ctx.txns["balance"].notna() & (ctx.txns["balance"] < 0)]
        if not od.empty:
            out.append(_check("B-S67", t, p, EXCEPTION,
                              f"Bank account overdrawn on {len(od)} occasion(s); lowest balance {od['balance'].min():,.2f}. "
                              "An overdraft can be a borrowing.", amount=float(-od["balance"].min()), severity="medium",
                              key="overdraft", evidence=_txn_evidence(ctx, od),
                              next_steps="Determine whether the overdraft falls within the short-term exceptions in s67(2)."))
    return out or [_check("B-S67", t, p, NO_EXCEPTION, "No borrowings or overdrawn balances identified.", severity="low")]


@rule("B-IHA", "In-house assets within 5%", "SISA s82-85",
      "Market value of in-house assets at year end does not exceed 5% of total assets.")
def in_house_assets(ctx: AuditContext) -> list[Check]:
    t, p = "In-house assets within 5%", "SISA s82-85"
    iha, inferred = [], []
    for a in ctx.assets:
        if a.in_house_asset:
            iha.append(a)
        elif a.leased_to_related_party and not a.business_real_property:
            iha.append(a)
            inferred.append(f"'{a.name}' is leased to a related party and is not recorded as business real property")
        elif a.related_party and a.asset_class in {"loan", "unlisted"}:
            iha.append(a)
            inferred.append(f"'{a.name}' is a related-party {a.asset_class.replace('_', ' ')}")
    if not ctx.assets:
        return [_check("B-IHA", t, p, INSUFFICIENT, "No investment schedule recorded; in-house assets cannot be assessed.",
                       next_steps="Obtain an investment schedule identifying related-party investments.")]
    total = ctx.total_assets
    value = sum(a.reported_value or 0 for a in iha)
    ratio = value / total if total else 0
    ev = [evidence(ctx.doc(a.source_document_id), None, f"In-house asset: {a.name}", a.reported_value) for a in iha]
    ev.append(ctx.fig_evidence("total_assets"))
    details = {"in_house_value": value, "total_assets": total, "ratio": round(ratio, 4), "limit": IN_HOUSE_ASSET_LIMIT,
               "treated_as_in_house": inferred}
    basis = (" Treated as in-house assets although not flagged as such: " + "; ".join(inferred) + "."
             if inferred else "")
    if ratio > IN_HOUSE_ASSET_LIMIT:
        excess = value - IN_HOUSE_ASSET_LIMIT * total
        return [_check("B-IHA", t, p, EXCEPTION,
                       f"In-house assets {value:,.2f} are {ratio:.2%} of total assets {total:,.2f} (limit 5%). "
                       f"Excess over the limit: {excess:,.2f}." + basis, amount=round(excess, 2), severity="high",
                       details=details, evidence=ev,
                       next_steps="Check for a written plan to dispose of the excess before the end of the next year (s82); "
                                  "check no further in-house assets were acquired (s83).")]
    return [_check("B-IHA", t, p, NO_EXCEPTION, f"In-house assets are {ratio:.2%} of total assets." + basis, details=details,
                   evidence=ev, severity="low")]


@rule("B-S109", "Arm's length dealings", "SISA s109; ITAA 1997 s295-550",
      "Related-party leases and dealings on terms no more favourable than arm's length.")
def arms_length(ctx: AuditContext) -> list[Check]:
    t, p = "Arm's length dealings", "SISA s109; ITAA 1997 s295-550"
    out = []
    for a in ctx.assets:
        if not a.leased_to_related_party:
            continue
        ev = [evidence(ctx.doc(a.source_document_id), None, f"Lease of {a.name}", a.annual_rent)]
        if a.annual_rent is None or a.market_rent is None:
            out.append(_check("B-S109", t, p, INSUFFICIENT,
                              f"'{a.name}' is leased to a related party but rent or market rent evidence is missing.",
                              key=f"asset{a.id}", evidence=ev,
                              next_steps="Obtain the lease and an independent market rent assessment."))
        elif a.annual_rent < a.market_rent * 0.9:
            shortfall = a.market_rent - a.annual_rent
            out.append(_check("B-S109", t, p, EXCEPTION,
                              f"'{a.name}' is leased to a related party at {a.annual_rent:,.2f} a year against market rent "
                              f"of {a.market_rent:,.2f} ({a.annual_rent / a.market_rent:.0%} of market). Annual shortfall "
                              f"{shortfall:,.2f}. This may also give rise to non-arm's length income.",
                              amount=shortfall, severity="high", key=f"asset{a.id}", evidence=ev,
                              next_steps="Obtain the lease, market rent evidence and trustee explanation."))
        else:
            out.append(_check("B-S109", t, p, NO_EXCEPTION, f"Related-party rent for '{a.name}' is consistent with market rent.",
                              key=f"asset{a.id}", evidence=ev, severity="low"))
    return out or [_check("B-S109", t, p, NO_EXCEPTION, "No related-party leases recorded.", severity="low")]


@rule("B-S62", "Sole purpose test", "SISA s62",
      "No payment of personal expenses, and no use of fund assets by members or related parties.")
def sole_purpose(ctx: AuditContext) -> list[Check]:
    t, p = "Sole purpose test", "SISA s62"
    out = []
    if not ctx.txns.empty:
        personal = ctx.txns[(ctx.txns["category"] == "personal_expense") & (ctx.txns["amount"] < 0)]
        if not personal.empty:
            total = float(-personal["amount"].sum())
            out.append(_check("B-S62", t, p, EXCEPTION,
                              f"{len(personal)} payment(s) totalling {total:,.2f} appear to be personal expenses "
                              f"(e.g. '{personal.iloc[0]['description']}').", amount=total, severity="high",
                              key="personal", evidence=_txn_evidence(ctx, personal),
                              next_steps="Obtain invoices and the trustees' explanation; check whether amounts were repaid."))
    for a in ctx.assets:
        if a.used_by_related_party:
            out.append(_check("B-S62", t, p, EXCEPTION, f"'{a.name}' is recorded as used by a related party.",
                              amount=a.reported_value, severity="high", key=f"asset{a.id}",
                              evidence=[evidence(ctx.doc(a.source_document_id), None, f"Asset: {a.name}", a.reported_value)]))
    return out or [_check("B-S62", t, p, NO_EXCEPTION,
                          "No personal expenses or related-party use of assets identified by the automated tests.",
                          severity="low")]


@rule("B-R4.09", "Investment strategy", "SISR reg 4.09",
      "A strategy exists, was reviewed during the year, covers the reg 4.09(2) matters, and addresses concentration.")
def investment_strategy(ctx: AuditContext) -> list[Check]:
    t, p = "Investment strategy", "SISR reg 4.09"
    docs = ctx.docs("investment_strategy")
    if not docs:
        return [_check("B-R4.09", t, p, INSUFFICIENT, "No investment strategy provided.", severity="high",
                       next_steps="Obtain the current investment strategy and evidence of its review.")]
    d = max(docs, key=lambda x: str((x.extracted or {}).get("review_date") or ""))
    ex = d.extracted or {}
    issues = []
    review = pd.to_datetime(ex["review_date"]).date() if ex.get("review_date") else None
    if not review:
        issues.append("the review date could not be determined")
    elif review < ctx.fy_start:
        issues.append(f"it was last reviewed on {review}, before the start of the audit year")
    missing = [lbl for k, lbl in [("considers_insurance", "insurance for members"),
                                  ("considers_diversification", "diversification"),
                                  ("considers_liquidity", "liquidity"),
                                  ("considers_risk_return", "risk and return")] if not ex.get(k)]
    if missing:
        issues.append("it does not appear to address " + ", ".join(missing))
    total = ctx.total_assets
    if total and ctx.assets:
        by_class: dict[str, float] = {}
        for a in ctx.assets:
            by_class[a.asset_class] = by_class.get(a.asset_class, 0) + (a.reported_value or 0)
        top_class, top_val = max(by_class.items(), key=lambda kv: kv[1])
        if top_val / total >= 0.8 and not ex.get("considers_diversification"):
            issues.append(f"{top_val / total:.0%} of assets are in {top_class} and concentration risk is not addressed")
    ev = [evidence(d, 1, "Investment strategy", str(review) if review else None)]
    if issues:
        return [_check("B-R4.09", t, p, EXCEPTION, "Investment strategy: " + "; ".join(issues) + ".", severity="medium",
                       evidence=ev, details={"review_date": str(review) if review else None, "missing": missing},
                       next_steps="Obtain evidence of review during the year and of the trustees' consideration of each matter.")]
    return [_check("B-R4.09", t, p, NO_EXCEPTION, f"Strategy reviewed {review} and covers the reg 4.09(2) matters.",
                   evidence=ev, severity="low")]


@rule("B-R4.09A", "Separation of fund assets", "SISR reg 4.09A",
      "Bank accounts and assets are held in the name of the trustee(s) for the fund.")
def separation(ctx: AuditContext) -> list[Check]:
    t, p = "Separation of fund assets", "SISR reg 4.09A"
    out = []
    fund_tokens = {w for w in ctx.fund.name.lower().split() if len(w) > 3 and w not in {"fund", "super", "superannuation"}}

    def held_for_fund(name: str | None) -> bool:
        n = (name or "").lower()
        return any(k in n for k in ("atf", "as trustee", "super fund", "superannuation fund", "sf")) or \
            (bool(fund_tokens) and fund_tokens <= set(n.replace(",", " ").split()))

    for d in ctx.docs("bank_statement"):
        acct_name = (d.extracted or {}).get("account_name")
        if acct_name and not held_for_fund(acct_name):
            out.append(_check("B-R4.09A", t, p, EXCEPTION, f"Bank account name '{acct_name}' does not identify the fund.",
                              key=f"doc{d.id}", severity="high", evidence=[evidence(d, 1, "Account name", acct_name)],
                              next_steps="Confirm the account is held by the trustees for the fund."))
    for a in ctx.assets:
        if a.registered_owner and not held_for_fund(a.registered_owner):
            out.append(_check("B-R4.09A", t, p, EXCEPTION,
                              f"'{a.name}' is registered to '{a.registered_owner}', which does not identify the fund.",
                              amount=a.reported_value, key=f"asset{a.id}", severity="high",
                              evidence=[evidence(ctx.doc(a.source_document_id), None, f"Registered owner of {a.name}",
                                                 a.registered_owner)],
                              next_steps="Obtain a title search / holding statement; arrange transfer into the trustees' names."))
    return out or [_check("B-R4.09A", t, p, NO_EXCEPTION, "Accounts and recorded assets are held in the fund's name.",
                          severity="low")]


@rule("B-R8.02B", "Assets valued at market value", "SISR reg 8.02B",
      "Each asset's reported value is supported by evidence of market value at year end.")
def market_value(ctx: AuditContext) -> list[Check]:
    t, p = "Assets valued at market value", "SISR reg 8.02B"
    out = []
    holdings = [h for d in ctx.docs("investment_statement") for h in (d.extracted or {}).get("holdings", [])]
    for a in ctx.assets:
        if a.asset_class == "cash":
            continue
        ev = [evidence(ctx.doc(a.source_document_id), None, f"Reported value of {a.name}", a.reported_value)]
        if a.asset_class in {"listed_shares", "managed_fund"}:
            if holdings or ctx.docs("investment_statement"):
                continue  # covered by the holding statement reconciliation (Part A)
            out.append(_check("B-R8.02B", t, p, INSUFFICIENT, f"No holding statement supports '{a.name}'.",
                              key=f"asset{a.id}", evidence=ev))
            continue
        vdoc = ctx.doc(a.valuation_document_id)
        vdate = a.valuation_date
        independent = (a.valuation_source or "").lower() not in {"", "trustee estimate", "trustee", "cost"}
        if vdoc:
            ev.append(evidence(vdoc, (vdoc.extracted or {}).get("page"), "Valuation evidence", a.valuation_value))
        age_months = (ctx.fy_end - vdate).days / 30.4 if vdate else None
        movement = ((a.reported_value - a.prior_year_value) / a.prior_year_value
                    if a.prior_year_value else None)
        detail = {"valuation_date": str(vdate) if vdate else None, "valuation_value": a.valuation_value,
                  "valuation_source": a.valuation_source, "prior_year_value": a.prior_year_value,
                  "movement": round(movement, 4) if movement is not None else None}
        problems = []
        if not vdoc:
            problems.append("no supporting valuation document was provided")
        elif age_months is not None and age_months > 12:
            problems.append(f"the latest valuation evidence is dated {vdate} ({age_months:.0f} months before year end)")
        if vdoc and a.valuation_value and abs(a.valuation_value - a.reported_value) > max(1.0, 0.01 * a.reported_value):
            problems.append(f"the reported value {a.reported_value:,.2f} differs from the valuation of "
                            f"{a.valuation_value:,.2f}")
        if not independent and a.reported_value >= 0.2 * (ctx.total_assets or 1):
            problems.append(f"the value is a {a.valuation_source or 'unstated'} source for an asset that is "
                            f"{a.reported_value / ctx.total_assets:.0%} of the fund")
        if movement is not None and abs(movement) >= 0.2:
            problems.append(f"the value moved {movement:+.0%} from the prior year ({a.prior_year_value:,.2f})")
        if problems:
            out.append(_check("B-R8.02B", t, p, INSUFFICIENT if (not vdoc or (age_months or 0) > 12) else EXCEPTION,
                              f"'{a.name}' reported at {a.reported_value:,.2f}: " + "; ".join(problems) + ".",
                              amount=a.reported_value, key=f"asset{a.id}", evidence=ev, details=detail,
                              severity="high" if a.reported_value >= ctx.performance_materiality * 5 else "medium",
                              next_steps="Obtain a current market valuation based on objective and supportable data "
                                         "(qualified independent valuer recommended for significant assets)."))
        else:
            out.append(_check("B-R8.02B", t, p, NO_EXCEPTION, f"'{a.name}' supported by valuation dated {vdate}.",
                              key=f"asset{a.id}", evidence=ev, details=detail, severity="low"))
    return out or [_check("B-R8.02B", t, p, NOT_APPLICABLE, "No non-cash assets requiring separate valuation evidence.")]


@rule("B-R13.18AA", "Collectables and personal use assets", "SISR reg 13.18AA",
      "Collectables are not stored at a related party's residence or used by related parties, and are insured in the fund's name.")
def collectables(ctx: AuditContext) -> list[Check]:
    t, p = "Collectables and personal use assets", "SISR reg 13.18AA"
    out = []
    for a in [a for a in ctx.assets if a.asset_class == "collectable"]:
        issues = []
        loc = (a.storage_location or "").lower()
        if any(k in loc for k in ("residence", "home", "house", "member")):
            issues.append(f"stored at '{a.storage_location}'")
        if a.used_by_related_party:
            issues.append("used by a related party")
        if a.insured_in_fund_name is False:
            issues.append("not insured in the fund's name")
        ev = [evidence(ctx.doc(a.source_document_id), None, f"Collectable: {a.name}", a.reported_value)]
        if issues:
            out.append(_check("B-R13.18AA", t, p, EXCEPTION, f"'{a.name}' is " + "; ".join(issues) + ".",
                              amount=a.reported_value, key=f"asset{a.id}", severity="high", evidence=ev,
                              next_steps="Obtain the written storage decision, insurance policy and evidence of location."))
        elif a.insured_in_fund_name is None or not a.storage_location:
            out.append(_check("B-R13.18AA", t, p, INSUFFICIENT,
                              f"Storage location or insurance for '{a.name}' has not been evidenced.",
                              key=f"asset{a.id}", evidence=ev))
        else:
            out.append(_check("B-R13.18AA", t, p, NO_EXCEPTION, f"Storage and insurance recorded for '{a.name}'.",
                              key=f"asset{a.id}", evidence=ev, severity="low"))
    return out or [_check("B-R13.18AA", t, p, NOT_APPLICABLE, "No collectables recorded.")]


@rule("B-R13.14", "Charges over fund assets", "SISR reg 13.14; SISR reg 13.13",
      "No fund asset is subject to a charge, other than as permitted for an LRBA.")
def charges(ctx: AuditContext) -> list[Check]:
    t, p = "Charges over fund assets", "SISR reg 13.14; SISR reg 13.13"
    out = [_check("B-R13.14", t, p, EXCEPTION, f"'{a.name}' is recorded as encumbered and is not an LRBA asset.",
                  amount=a.reported_value, key=f"asset{a.id}", severity="high",
                  evidence=[evidence(ctx.doc(a.source_document_id), None, f"Asset: {a.name}", a.reported_value)],
                  next_steps="Obtain a title search / PPSR search and details of the charge.")
           for a in ctx.assets if a.encumbered and not a.lrba]
    return out or [_check("B-R13.14", t, p, NO_EXCEPTION, "No charges recorded over fund assets.", severity="low")]


# --------------------------------------------------------------------------- members


@rule("B-R7.04", "Acceptance of contributions", "SISR reg 7.04",
      "No non-mandated contributions after the age-75 cut-off; member contributions only with a TFN; "
      "no single year's NCC above the fund-capped limit.")
def contributions(ctx: AuditContext) -> list[Check]:
    t, p = "Acceptance of contributions", "SISR reg 7.04"
    out = []
    ncc_cap = ctx.thresholds["non_concessional_cap"]
    for m in ctx.members:
        b = ctx.balance_for(m)
        if not b:
            continue
        cc, ncc = b.concessional_contributions or 0, b.non_concessional_contributions or 0
        if not (cc or ncc):
            continue
        if m.date_of_birth:
            cutoff = contribution_cutoff_for_age_75(m.date_of_birth)
            if cutoff < ctx.fy_end and ncc:
                out.append(_check("B-R7.04", t, p, EXCEPTION if cutoff < ctx.fy_start else INSUFFICIENT,
                                  f"{m.name} turned {CONTRIBUTION_AGE_LIMIT} (contribution cut-off {cutoff}) and "
                                  f"non-concessional contributions of {ncc:,.2f} were recorded for the year.",
                                  amount=ncc, key=f"age{m.id}", severity="high",
                                  next_steps="Check contribution dates against the cut-off; contributions accepted in "
                                             "breach must be returned within 30 days."))
        if ncc and not m.tfn_provided:
            out.append(_check("B-R7.04", t, p, EXCEPTION, f"Member contributions of {ncc:,.2f} accepted for {m.name} "
                              "with no TFN recorded.", amount=ncc, key=f"tfn{m.id}", severity="high"))
        if ncc > FUND_CAPPED_MULTIPLE * ncc_cap:
            out.append(_check("B-R7.04", t, p, EXCEPTION,
                              f"{m.name}: non-concessional contributions of {ncc:,.2f} exceed the fund-capped limit "
                              f"of {FUND_CAPPED_MULTIPLE * ncc_cap:,.0f}.", amount=ncc - FUND_CAPPED_MULTIPLE * ncc_cap,
                              key=f"fundcap{m.id}", severity="high"))
        # Caps: a member tax matter, reported for the auditor's information only.
        notes = []
        if cc > ctx.thresholds["concessional_cap"]:
            notes.append(f"concessional {cc:,.2f} exceeds the general cap of {ctx.thresholds['concessional_cap']:,.0f} "
                         "(carry-forward may apply)")
        tsb = b.total_super_balance_prior_30_june
        if ncc and tsb is not None and tsb >= ctx.thresholds["ncc_total_super_balance_threshold"]:
            notes.append(f"non-concessional {ncc:,.2f} with a total super balance of {tsb:,.2f}, at or above the "
                         f"{ctx.thresholds['ncc_total_super_balance_threshold']:,.0f} threshold")
        elif ncc_cap < ncc <= FUND_CAPPED_MULTIPLE * ncc_cap:
            notes.append(f"non-concessional {ncc:,.2f} exceeds the annual cap (bring-forward may apply)")
        if notes:
            out.append(Check(MODULE, "B-CAPS", f"Contribution caps - {m.name}", "analytics", "SISR reg 7.04",
                             EXCEPTION, f"{m.name}: " + "; ".join(notes) + ". Excess contributions are generally a member "
                             "tax matter rather than a fund contravention.", key=str(m.id), severity="low",
                             next_steps="Advise the trustees; the member may receive an excess contributions determination."))
    has_contrib = any((b.concessional_contributions or 0) + (b.non_concessional_contributions or 0) for b in ctx.member_balances)
    if not has_contrib:
        return [_check("B-R7.04", t, p, NOT_APPLICABLE, "No contributions recorded for the year.")]
    if not any(c.rule_id == "B-R7.04" for c in out):
        out.append(_check("B-R7.04", t, p, NO_EXCEPTION, "Contributions tested against age, TFN and fund-capped limits.",
                          severity="low"))
    return out


@rule("B-R6.17", "Payment standards (conditions of release)", "SISR reg 6.17; SISR reg 5.08",
      "Benefits are paid only to members who have satisfied a condition of release.")
def payment_standards(ctx: AuditContext) -> list[Check]:
    t, p = "Payment standards (conditions of release)", "SISR reg 6.17; SISR reg 5.08"
    out = []
    for m in ctx.members:
        b = ctx.balance_for(m)
        paid = (b.lump_sum_benefits or 0) + (b.pension_payments or 0) if b else 0
        if not paid:
            continue
        age = age_on(m.date_of_birth, ctx.fy_end) if m.date_of_birth else None
        if age is not None and age >= 65:
            out.append(_check("B-R6.17", t, p, NO_EXCEPTION, f"{m.name} (age {age}) has met the age-65 condition of release.",
                              key=str(m.id), severity="low"))
        elif m.condition_of_release_met is True:
            out.append(_check("B-R6.17", t, p, NO_EXCEPTION, f"Condition of release evidenced for {m.name}.",
                              key=str(m.id), severity="low"))
        elif m.condition_of_release_met is False:
            out.append(_check("B-R6.17", t, p, EXCEPTION, f"Benefits of {paid:,.2f} paid to {m.name} (age {age}) who has "
                              "not met a condition of release.", amount=paid, key=str(m.id), severity="high"))
        else:
            out.append(_check("B-R6.17", t, p, INSUFFICIENT, f"Benefits of {paid:,.2f} paid to {m.name} (age {age}); no "
                              "evidence of a condition of release has been recorded.", amount=paid, key=str(m.id),
                              severity="high", next_steps="Obtain a retirement declaration or other evidence of release."))
    if not ctx.txns.empty:
        unmatched = ctx.txns[ctx.txns["category"].isin(BENEFIT_CATEGORIES) & ctx.txns["related_party"].isna()]
        if not unmatched.empty:
            out.append(_check("B-R6.17", t, p, INSUFFICIENT,
                              f"{len(unmatched)} benefit payment(s) could not be matched to a member by name.",
                              key="unmatched", evidence=_txn_evidence(ctx, unmatched)))
    return out or [_check("B-R6.17", t, p, NOT_APPLICABLE, "No benefit payments recorded for the year.")]


@rule("B-R1.06", "Minimum pension payments", "SISR reg 1.06(9A)",
      "Each account-based pension paid at least the minimum for the member's age.")
def minimum_pensions(ctx: AuditContext) -> list[Check]:
    t, p = "Minimum pension payments", "SISR reg 1.06(9A)"
    out = []
    for m in ctx.members:
        b = ctx.balance_for(m)
        if not b or b.phase != "retirement":
            continue
        if b.pension_balance_1_july is None or not m.date_of_birth:
            out.append(_check("B-R1.06", t, p, INSUFFICIENT, f"Pension balance at 1 July or date of birth missing for {m.name}.",
                              key=str(m.id)))
            continue
        start_age = age_on(m.date_of_birth, b.pension_commenced if b.pension_commenced and b.pension_commenced > ctx.fy_start
                           else ctx.fy_start)
        minimum = minimum_pension(b.pension_balance_1_july, start_age, b.pension_commenced, ctx.fy)
        paid = b.pension_payments or 0
        detail = {"balance_1_july": b.pension_balance_1_july, "age": start_age, "minimum": minimum, "paid": paid}
        if paid + 0.005 < minimum:
            shortfall = round(minimum - paid, 2)
            within_relief = shortfall <= minimum / 12
            out.append(_check("B-R1.06", t, p, EXCEPTION,
                              f"{m.name}: pension payments of {paid:,.2f} are below the minimum of {minimum:,.2f} "
                              f"(balance {b.pension_balance_1_july:,.2f} at age {start_age}). Shortfall {shortfall:,.2f}"
                              + (" - within one-twelfth of the minimum, so ATO relief may be available if made up next year."
                                 if within_relief else "."),
                              amount=shortfall, key=str(m.id), severity="medium" if within_relief else "high", details=detail,
                              next_steps="Confirm payment dates; the pension may be treated as ceased for tax purposes, "
                                         "affecting exempt current pension income."))
        else:
            out.append(_check("B-R1.06", t, p, NO_EXCEPTION, f"{m.name}: paid {paid:,.2f}, minimum {minimum:,.2f}.",
                              key=str(m.id), details=detail, severity="low"))
    return out or [_check("B-R1.06", t, p, NOT_APPLICABLE, "No members in retirement phase.")]


@rule("B-S35C", "Audit documentation provided", "SISA s35C(2); ASA 580",
      "Key documents the auditor needs have been provided (engagement letter, representation letter).")
def documents_provided(ctx: AuditContext) -> list[Check]:
    t, p = "Audit documentation provided", "SISA s35C(2); ASA 580"
    missing = []
    if not (ctx.audit.engagement_letter_received or ctx.docs("engagement_letter")):
        missing.append("signed engagement letter")
    if not (ctx.audit.representation_letter_received or ctx.docs("representation_letter")):
        missing.append("trustee representation letter")
    if missing:
        return [_check("B-S35C", t, p, INSUFFICIENT, "Not yet received: " + ", ".join(missing) + ".", severity="low",
                       next_steps="Request outstanding documents; trustees must provide requested documents within 14 days.")]
    return [_check("B-S35C", t, p, NO_EXCEPTION, "Engagement and representation letters received.", severity="low")]


def run(ctx: AuditContext) -> list[Check]:
    results: list[Check] = []
    for r in RULES:
        results.extend(r.fn(ctx))
    return results
