import datetime as dt

from smsf_auditor.documents import classify, extract, parsers
from smsf_auditor.synthetic import generator as g


def test_parse_money_variants():
    assert parsers.parse_money("1,234.50") == 1234.5
    assert parsers.parse_money("(1,234.50)") == -1234.5
    assert parsers.parse_money("200.00DR") == -200.0
    assert parsers.parse_money("$31,200 per annum") == 31200.0
    assert parsers.parse_money("n/a") is None


def test_parse_date_variants():
    assert parsers.parse_date("30/06/2026") == dt.date(2026, 6, 30)
    assert parsers.parse_date("1st July 2025") == dt.date(2025, 7, 1)
    assert parsers.parse_date("2026-06-30") == dt.date(2026, 6, 30)


def _doc(name):
    data = dict(g.documents())[name]
    return extract.extract(data, name)


def test_bank_statement_pdf_reconciles():
    doc = _doc("bank_statement_FY2026.pdf")
    assert classify.classify_by_rules(doc.text)[0] == "bank_statement"
    r = parsers.parse_bank_statement(doc)
    s = g.Scenario()
    assert len(r.data["transactions"]) == len(s.transactions)
    assert r.data["opening_balance"] == g.OPENING_CASH
    assert r.data["closing_balance"] == s.bank_closing
    total = round(r.data["opening_balance"] + sum(t["amount"] for t in r.data["transactions"]), 2)
    assert total == r.data["closing_balance"]
    loan = next(t for t in r.data["transactions"] if "J CHEN" in t["description"])
    assert loan["amount"] == -15000.0 and loan["page"] >= 1


def test_bank_statement_csv():
    csv = b"Date,Description,Debit,Credit,Balance\n01/07/2025,Opening,,,1000.00\n02/07/2025,ATO LEVY,259.00,,741.00\n"
    r = parsers.parse_bank_statement(extract.extract(csv, "bank.csv"))
    assert [t["amount"] for t in r.data["transactions"]] == [0.0, -259.0]


def test_financial_statements_and_members():
    r = parsers.parse_financial_statements(_doc("financial_statements_FY2026.pdf"))
    f = g.Scenario().financials()
    figs = r.data["figures"]
    for key in ("cash_at_bank", "total_assets", "net_assets", "pension_payments", "total_expenses"):
        assert figs[key]["current"] == f[key], key
    assert figs["net_assets"]["prior"] == g.PRIOR_NET_ASSETS
    names = {m["name"]: m for m in r.data["members"]}
    assert names["Margaret Chen"]["phase"] == "retirement"
    assert names["Margaret Chen"]["pension_balance_1_july"] == g.MARGARET_OPENING


def test_asset_register_and_valuation():
    assets = parsers.parse_asset_register(_doc("investment_schedule_FY2026.pdf")).data["assets"]
    prop = next(a for a in assets if a["asset_class"] == "property")
    assert prop["reported_value"] == 750000.0 and prop["leased_to_related_party"] is False
    v = parsers.parse_valuation_report(_doc("valuation_report_Balmain_2022.pdf")).data
    assert v["market_value"] == 610000.0 and v["valuation_date"] == dt.date(2022, 5, 12)
    assert v["market_rent"] == 31200.0
