"""Part A financial tests: reconciliations and financial statement integrity (pandas).

Every difference above the rounding tolerance is reported. Severity depends on whether
the difference exceeds performance materiality (ASA 320), but the auditor sees all of
them.
"""
from __future__ import annotations

import pandas as pd

from ..checks import EXCEPTION, INSUFFICIENT, NO_EXCEPTION, NOT_APPLICABLE, AuditContext, Check, evidence
from ..config import get_settings
from .categorise import BENEFIT_CATEGORIES

MODULE = "financial"


def _tol() -> float:
    return get_settings().reconciliation_tolerance


def _severity(diff: float, ctx: AuditContext) -> str:
    return "high" if abs(diff) >= ctx.performance_materiality else ("medium" if abs(diff) >= 100 else "low")


def _diff_check(ctx, rule_id, title, provisions, a, b, a_label, b_label, ev, key="", next_steps="") -> Check:
    if a is None or b is None:
        missing = a_label if a is None else b_label
        return Check(MODULE, rule_id, title, "A", provisions, INSUFFICIENT,
                     f"Cannot reconcile: {missing} not available.", evidence=ev, key=key, severity="medium",
                     next_steps=next_steps or f"Obtain {missing}.")
    diff = round(a - b, 2)
    if abs(diff) <= _tol():
        return Check(MODULE, rule_id, title, "A", provisions, NO_EXCEPTION,
                     f"{a_label} ({a:,.2f}) agrees to {b_label} ({b:,.2f}).", evidence=ev, key=key, severity="low")
    return Check(MODULE, rule_id, title, "A", provisions, EXCEPTION,
                 f"{a_label} ({a:,.2f}) differs from {b_label} ({b:,.2f}) by {diff:,.2f}.",
                 amount=abs(diff), severity=_severity(diff, ctx), evidence=ev, key=key,
                 details={"a": a, "b": b, "difference": diff, "performance_materiality": ctx.performance_materiality},
                 next_steps=next_steps or "Obtain the trustee's reconciliation and supporting documents for the difference.")


def bank_statement_integrity(ctx: AuditContext) -> list[Check]:
    out = []
    for doc in ctx.docs("bank_statement"):
        ex = doc.extracted or {}
        t = ctx.txns[ctx.txns["document_id"] == doc.id]
        ob, cb = ex.get("opening_balance"), ex.get("closing_balance")
        ev = [evidence(doc, 1, "Statement opening and closing balances", {"opening": ob, "closing": cb})]
        if ob is None or cb is None or t.empty:
            out.append(Check(MODULE, "FIN-BANK-INTEGRITY", f"Bank statement arithmetic - {doc.filename}", "A",
                             "ASA 500", INSUFFICIENT, "Opening/closing balance or transactions could not be read.",
                             evidence=ev, key=str(doc.id), next_steps="Check the extraction or obtain a clearer statement."))
            continue
        computed = round(ob + t["amount"].sum(), 2)
        chk = _diff_check(ctx, "FIN-BANK-INTEGRITY", f"Bank statement arithmetic - {doc.filename}", "ASA 500",
                          computed, cb, "Opening balance plus transactions", "stated closing balance", ev, key=str(doc.id),
                          next_steps="Check for missing pages or transactions not captured.")
        # Running-balance breaks pinpoint where lines are missing or altered.
        breaks, prev = [], ob
        for _, r in t.sort_values(["date", "id"]).iterrows():
            if pd.notna(r["balance"]):
                if abs(round(prev + r["amount"], 2) - r["balance"]) > _tol():
                    breaks.append({"date": str(r["date"]), "description": r["description"], "page": r["page"],
                                   "expected": round(prev + r["amount"], 2), "stated": r["balance"]})
                prev = r["balance"]
            else:
                prev = round(prev + r["amount"], 2)
        if breaks:
            chk.outcome = EXCEPTION
            chk.summary += f" {len(breaks)} running-balance break(s) found."
            chk.details["running_balance_breaks"] = breaks[:20]
            chk.evidence += [evidence(doc, b["page"], f"Running balance break at {b['date']}: {b['description']}",
                                      b["stated"]) for b in breaks[:5]]
        out.append(chk)
    return out


def bank_period_coverage(ctx: AuditContext) -> list[Check]:
    docs = ctx.docs("bank_statement")
    if not docs:
        return [Check(MODULE, "FIN-BANK-COVERAGE", "Bank statements cover the full financial year", "A", "SISA s35AE",
                      INSUFFICIENT, "No bank statements have been provided.", severity="high",
                      next_steps="Request bank statements for all fund accounts for the full year.")]
    out = []
    by_account: dict[str, list] = {}
    for d in docs:
        by_account.setdefault((d.extracted or {}).get("account_number") or d.filename, []).append(d)
    for acct, ds in by_account.items():
        starts = [pd.to_datetime(d.extracted.get("period_start")).date() for d in ds if d.extracted.get("period_start")]
        ends = [pd.to_datetime(d.extracted.get("period_end")).date() for d in ds if d.extracted.get("period_end")]
        ev = [evidence(d, 1, "Statement period", f"{d.extracted.get('period_start')} to {d.extracted.get('period_end')}")
              for d in ds]
        if not starts or not ends:
            out.append(Check(MODULE, "FIN-BANK-COVERAGE", f"Bank statement period - account {acct}", "A", "SISA s35AE",
                             INSUFFICIENT, "Statement period could not be determined.", evidence=ev, key=acct))
        elif min(starts) > ctx.fy_start or max(ends) < ctx.fy_end:
            out.append(Check(MODULE, "FIN-BANK-COVERAGE", f"Bank statement period - account {acct}", "A", "SISA s35AE",
                             EXCEPTION, f"Statements cover {min(starts)} to {max(ends)}, not the full year "
                             f"{ctx.fy_start} to {ctx.fy_end}.", evidence=ev, key=acct, severity="medium",
                             next_steps="Request the missing statement periods."))
        else:
            out.append(Check(MODULE, "FIN-BANK-COVERAGE", f"Bank statement period - account {acct}", "A", "SISA s35AE",
                             NO_EXCEPTION, f"Statements cover {min(starts)} to {max(ends)}.", evidence=ev, key=acct,
                             severity="low"))
    return out


def cash_reconciliation(ctx: AuditContext) -> list[Check]:
    docs = [d for d in ctx.docs("bank_statement") if (d.extracted or {}).get("closing_balance") is not None]
    latest: dict[str, object] = {}
    for d in docs:
        acct = d.extracted.get("account_number") or d.filename
        if acct not in latest or str(d.extracted.get("period_end")) > str(latest[acct].extracted.get("period_end")):
            latest[acct] = d
    bank_total = round(sum(d.extracted["closing_balance"] for d in latest.values()), 2) if latest else None
    ev = [evidence(d, 1, "Bank closing balance at year end", d.extracted["closing_balance"]) for d in latest.values()]
    ev.append(ctx.fig_evidence("cash_at_bank"))
    return [_diff_check(ctx, "FIN-CASH-REC", "Cash at bank agrees to bank statements", "ASA 500; SISR reg 8.02B",
                        bank_total, ctx.fig("cash_at_bank"), "Bank statement closing balances",
                        "cash at bank in the financial statements", ev,
                        next_steps="Obtain the year-end bank reconciliation; check unpresented items and other accounts.")]


def investment_reconciliation(ctx: AuditContext) -> list[Check]:
    out = []
    stmts = ctx.docs("investment_statement")
    fs_listed = (ctx.fig("listed_shares") or 0) + (ctx.fig("managed_funds") or 0)
    if not stmts:
        if fs_listed:
            out.append(Check(MODULE, "FIN-INVEST-REC", "Listed investments agree to holding statements", "A",
                             "ASA 500; SISR reg 8.02B", INSUFFICIENT,
                             f"Financial statements report listed investments of {fs_listed:,.2f} but no holding statement was provided.",
                             evidence=[ctx.fig_evidence("listed_shares")], severity="high",
                             next_steps="Obtain the broker/registry holding statement at 30 June."))
        return out
    total = round(sum((d.extracted or {}).get("total_value") or sum(h["market_value"] for h in d.extracted.get("holdings", []))
                      for d in stmts), 2)
    ev = [evidence(d, 1, "Holding statement total at 30 June", (d.extracted or {}).get("total_value")) for d in stmts]
    ev.append(ctx.fig_evidence("listed_shares"))
    out.append(_diff_check(ctx, "FIN-INVEST-REC", "Listed investments agree to holding statements",
                           "ASA 500; SISR reg 8.02B", total, fs_listed or None,
                           "Holding statement total", "listed investments in the financial statements", ev))
    return out


def asset_register_to_fs(ctx: AuditContext) -> list[Check]:
    if not ctx.assets or ctx.fig("total_assets") is None:
        return []
    register_total = round(sum(a.reported_value or 0 for a in ctx.assets), 2)
    ev = [ctx.fig_evidence("total_assets")]
    src = ctx.doc(ctx.assets[0].source_document_id)
    ev.append(evidence(src, None, "Investment schedule total", register_total))
    return [_diff_check(ctx, "FIN-REGISTER-REC", "Investment schedule agrees to total assets", "ASA 500",
                        register_total, ctx.fig("total_assets"), "Investment schedule total",
                        "total assets in the financial statements", ev)]


def statement_of_financial_position(ctx: AuditContext) -> list[Check]:
    f = ctx.fig
    if f("total_assets") is None or f("net_assets") is None:
        return [Check(MODULE, "FIN-SOFP", "Statement of financial position integrity", "A", "SISA s35B", INSUFFICIENT,
                      "Financial statements not provided or key totals not extracted.", severity="high",
                      next_steps="Upload the signed financial statements.")]
    out = []
    asset_keys = ["cash_at_bank", "listed_shares", "managed_funds", "property", "collectables",
                  "related_trust_units", "loans_receivable", "receivables"]
    lines = round(sum(f(k) or 0 for k in asset_keys), 2)
    out.append(_diff_check(ctx, "FIN-SOFP-ASSETS", "Asset lines sum to total assets", "SISA s35B", lines,
                           f("total_assets"), "Sum of asset lines", "total assets", [ctx.fig_evidence("total_assets")]))
    liabilities = f("total_liabilities") or 0
    out.append(_diff_check(ctx, "FIN-SOFP-NET", "Total assets less liabilities equals net assets", "SISA s35B",
                           round(f("total_assets") - liabilities, 2), f("net_assets"), "Total assets less liabilities",
                           "net assets", [ctx.fig_evidence("net_assets")]))
    if ctx.member_balances:
        members_total = round(sum(b.closing_balance or 0 for b in ctx.member_balances), 2)
        out.append(_diff_check(ctx, "FIN-MEMBERS-NET", "Member balances equal net assets", "SISA s35B; SISR reg 5.03",
                               members_total, f("net_assets"), "Sum of member closing balances", "net assets",
                               [ctx.fig_evidence("net_assets")],
                               next_steps="Check allocation of earnings, tax and expenses to member accounts."))
    return out


def operating_statement(ctx: AuditContext) -> list[Check]:
    f = ctx.fig
    na, opening = f("net_assets"), (ctx.financials.get("net_assets") or {}).get("prior")
    if na is None or opening is None:
        return []
    revenue = sum(f(k) or 0 for k in ["employer_contributions", "member_contributions", "dividends", "interest", "rent",
                                       "trust_distributions", "market_value_changes"])
    if f("total_revenue") is not None:
        revenue = f("total_revenue")
    expenses = f("total_expenses")
    if expenses is None:
        expenses = sum(f(k) or 0 for k in ["accounting_fees", "audit_fees", "ato_levy", "investment_expenses",
                                            "insurance", "other_expenses"])
    benefits = (f("pension_payments") or 0) + (f("lump_sum_benefits") or 0)
    tax = f("income_tax_expense") or 0
    computed = round(opening + revenue - expenses - benefits - tax, 2)
    return [_diff_check(ctx, "FIN-OPERATING", "Operating statement reconciles opening to closing net assets", "SISA s35B",
                        computed, na, "Opening net assets + revenue - expenses - benefits - tax",
                        "closing net assets", [ctx.fig_evidence("net_assets")])]


def member_roll_forward(ctx: AuditContext) -> list[Check]:
    out = []
    for b in ctx.member_balances:
        computed = round((b.opening_balance or 0) + (b.concessional_contributions or 0) +
                         (b.non_concessional_contributions or 0) + (b.investment_earnings or 0) -
                         (b.lump_sum_benefits or 0) - (b.pension_payments or 0) - (b.taxes_and_expenses or 0), 2)
        out.append(_diff_check(ctx, "FIN-MEMBER-ROLL", f"Member balance roll-forward - {b.member.name}",
                               "SISR reg 5.03", computed, b.closing_balance, "Computed closing balance",
                               "reported closing balance", [], key=str(b.member_id)))
    return out


def _bank_sum(ctx: AuditContext, categories: set[str]) -> float | None:
    if ctx.txns.empty:
        return None
    t = ctx.txns[ctx.txns["category"].isin(categories)]
    return round(t["amount"].sum(), 2)


def flows_to_bank(ctx: AuditContext) -> list[Check]:
    out = []
    if ctx.txns.empty:
        return out
    fs_contrib = (ctx.fig("employer_contributions") or 0) + (ctx.fig("member_contributions") or 0)
    bank_contrib = _bank_sum(ctx, {"contribution"})
    t = ctx.txns[ctx.txns["category"] == "contribution"]
    ev = [evidence(ctx.doc(r.document_id), r.page, r.description, r.amount) for r in t.itertuples()][:10]
    out.append(_diff_check(ctx, "FIN-CONTRIB-REC", "Contributions agree to bank deposits", "ASA 500; SISR reg 7.04",
                           bank_contrib, round(fs_contrib, 2), "Contributions banked", "contributions reported", ev,
                           next_steps="Check contributions received in other accounts, accruals and allocation to members."))
    fs_benefits = (ctx.fig("pension_payments") or 0) + (ctx.fig("lump_sum_benefits") or 0)
    bank_benefits = -(_bank_sum(ctx, BENEFIT_CATEGORIES) or 0)
    t = ctx.txns[ctx.txns["category"].isin(BENEFIT_CATEGORIES)]
    ev = [evidence(ctx.doc(r.document_id), r.page, r.description, r.amount) for r in t.itertuples()][:10]
    out.append(_diff_check(ctx, "FIN-BENEFIT-REC", "Benefit payments agree to bank", "ASA 500; SISR reg 6.17",
                           round(bank_benefits, 2), round(fs_benefits, 2), "Benefits paid per bank", "benefits reported", ev))
    if ctx.fig("rent") is not None:
        bank_rent = _bank_sum(ctx, {"rent"})
        out.append(_diff_check(ctx, "FIN-RENT-REC", "Rental income agrees to bank", "ASA 500", bank_rent, ctx.fig("rent"),
                               "Rent banked", "rental income reported", [ctx.fig_evidence("rent")],
                               next_steps="Obtain the agent's statement; check for agent fees netted from rent."))
    return out


ALL_TESTS = [bank_statement_integrity, bank_period_coverage, cash_reconciliation, investment_reconciliation,
             asset_register_to_fs, statement_of_financial_position, operating_statement, member_roll_forward,
             flows_to_bank]


def run(ctx: AuditContext) -> list[Check]:
    results: list[Check] = []
    for test in ALL_TESTS:
        results.extend(test(ctx))
    if not results:
        results.append(Check(MODULE, "FIN-NONE", "Financial tests", "A", None, NOT_APPLICABLE, "No data to test."))
    return results
