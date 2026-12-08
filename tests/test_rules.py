"""Targeted rule tests on small in-memory scenarios."""
import datetime as dt

import pandas as pd

from smsf_auditor import models
from smsf_auditor.checks import AuditContext
from smsf_auditor.compliance import rules
from smsf_auditor.compliance.reference import thresholds_for


def ctx_with(assets=(), members=(), balances=(), financials=None, txns=None, fy=2026):
    fund = models.Fund(id=1, name="Test Super Fund", trustees=[], related_parties=[])
    audit = models.Audit(id=1, financial_year=fy, reported_financials=financials or {}, materiality_pct=0.01)
    audit.fund = fund
    return AuditContext(audit=audit, fund=fund, members=list(members), member_balances=list(balances), documents=[],
                        assets=list(assets),
                        txns=txns if txns is not None else pd.DataFrame(
                            columns=["id", "document_id", "page", "date", "description", "amount", "balance",
                                     "category", "counterparty", "related_party"]),
                        thresholds=thresholds_for(fy), fy_start=dt.date(fy - 1, 7, 1), fy_end=dt.date(fy, 6, 30))


def asset(**kw):
    base = dict(id=kw.pop("id", 1), name="Asset", asset_class="property", reported_value=100_000,
                related_party=False, in_house_asset=False, acquired_from_related_party=False,
                leased_to_related_party=False, business_real_property=False, used_by_related_party=False,
                encumbered=False, lrba=False)
    base.update(kw)
    return models.Asset(**base)


def test_s66_residential_from_related_party_is_exception():
    out = rules.related_acquisitions(ctx_with([asset(acquired_from_related_party=True,
                                                     acquisition_date=dt.date(2025, 9, 1))]))
    assert out[0].outcome == "exception"


def test_s66_business_real_property_needs_market_value_evidence():
    out = rules.related_acquisitions(ctx_with([asset(acquired_from_related_party=True, business_real_property=True,
                                                     acquisition_date=dt.date(2025, 9, 1))]))
    assert out[0].outcome == "insufficient_evidence"


def test_in_house_asset_inferred_from_related_party_lease():
    a = asset(name="House leased to son", leased_to_related_party=True, reported_value=600_000)
    b = asset(id=2, name="Shares", asset_class="listed_shares", reported_value=400_000)
    out = rules.in_house_assets(ctx_with([a, b]))
    assert out[0].outcome == "exception" and "leased to a related party" in out[0].summary


def test_business_real_property_lease_is_not_in_house():
    a = asset(leased_to_related_party=True, business_real_property=True, reported_value=600_000)
    out = rules.in_house_assets(ctx_with([a]))
    assert out[0].outcome == "no_exception"


def test_below_market_related_rent():
    a = asset(leased_to_related_party=True, business_real_property=True, annual_rent=20_000, market_rent=40_000)
    assert rules.arms_length(ctx_with([a]))[0].outcome == "exception"


def test_contribution_after_age_75():
    m = models.Member(id=1, name="Old Member", date_of_birth=dt.date(1948, 1, 10), tfn_provided=True, is_trustee=True)
    b = models.MemberBalance(member_id=1, non_concessional_contributions=10_000, concessional_contributions=0)
    out = rules.contributions(ctx_with(members=[m], balances=[b]))
    assert any(c.rule_id == "B-R7.04" and c.outcome == "exception" for c in out)


def test_benefit_without_condition_of_release():
    m = models.Member(id=1, name="Young Member", date_of_birth=dt.date(1980, 1, 1), condition_of_release_met=False,
                      is_trustee=True)
    b = models.MemberBalance(member_id=1, lump_sum_benefits=20_000, pension_payments=0)
    assert rules.payment_standards(ctx_with(members=[m], balances=[b]))[0].outcome == "exception"


def test_minimum_pension_small_shortfall_gets_relief_note():
    m = models.Member(id=1, name="Retiree", date_of_birth=dt.date(1955, 1, 1), is_trustee=True)
    b = models.MemberBalance(member_id=1, phase="retirement", pension_balance_1_july=500_000, pension_payments=24_000)
    out = rules.minimum_pensions(ctx_with(members=[m], balances=[b]))
    assert out[0].outcome == "exception" and out[0].severity == "medium" and "relief" in out[0].summary
