"""Synthetic Australian SMSF audit file, rendered as PDFs.

Everything here is fictional: the fund, people, businesses, addresses and numbers.
The documents go through the same extraction pipeline as real uploads, so the demo
exercises the whole system.

Planted issues (what a working system should find):
  1. Property reported at $750,000 on a trustee estimate; latest valuation is $610,000
     from May 2022 (reg 8.02B evidence gap, +23% movement).
  2. $15,000 transfer to the members' son described as a loan (s65).
  3. Units in a related unit trust above 5% of total assets (in-house assets, s82-85).
  4. Flights and electrical goods paid from the fund account (s62).
  5. Retirement-phase member paid $5,000 below the minimum pension (reg 1.06(9A)).
  6. Cash in the financial statements $1,250 higher than the bank statement.
  7. Artwork stored at the members' home and not insured in the fund's name (reg 13.18AA).
  8. Accounting fee paid twice, with one invoice.
  9. Investment strategy last reviewed in 2023 and silent on insurance (reg 4.09).
 10. One director's trustee declaration not provided (s104A).
 11. A large share purchase two days before 30 June (cut-off).
"""
from __future__ import annotations

import datetime as dt
import io
from dataclasses import dataclass, field

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

FY = 2026
FUND = {
    "name": "Harbourview Family Super Fund",
    "abn": "00 000 000 000",
    "trustee_type": "corporate",
    "corporate_trustee_name": "Harbourview Super Pty Ltd",
    "establishment_date": "2012-08-01",
    "data_classification": "synthetic",
    "trustees": [
        {"name": "Margaret Chen", "is_member": True, "appointed_date": "2012-08-01"},
        {"name": "David Chen", "is_member": True, "appointed_date": "2012-08-01"},
    ],
    "related_parties": ["Jason Chen", "Chen Family Unit Trust", "Harbour Plumbing Pty Ltd"],
}
MEMBERS = [
    {"name": "Margaret Chen", "date_of_birth": "1955-03-14", "tfn_provided": True, "condition_of_release_met": True,
     "is_trustee": True},
    {"name": "David Chen", "date_of_birth": "1962-09-02", "tfn_provided": True, "condition_of_release_met": None,
     "is_trustee": True},
]
ACCOUNT_NAME = "Harbourview Super Pty Ltd ATF Harbourview Family Super Fund"
PROPERTY = "Unit 4, 18 Harbour Street, Balmain NSW 2041"
OPENING_CASH = 48_250.00
CASH_DIFFERENCE = 1_250.00
PRIOR_NET_ASSETS = 1_196_000.00
MARGARET_OPENING, MARGARET_EARNINGS = 820_000.00, 53_300.00
HOLDINGS = [
    ("BHP", "BHP Group Limited", 2500, 45.20),
    ("CBA", "Commonwealth Bank of Australia", 800, 165.40),
    ("CSL", "CSL Limited", 300, 280.50),
    ("VAS", "Vanguard Australian Shares Index ETF", 900, 102.30),
    ("WES", "Wesfarmers Limited", 250, 81.20),
]


def _d(day: int, month: int) -> dt.date:
    return dt.date(FY - 1 if month >= 7 else FY, month, day)


def bank_transactions() -> list[tuple[dt.date, str, float]]:
    tx: list[tuple[dt.date, str, float]] = []
    months = [7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6]
    interest = [48.12, 51.30, 47.85, 52.10, 49.95, 53.40, 50.20, 46.75, 51.80, 50.65, 54.10, 56.13]
    for i, m in enumerate(months):
        tx.append((_d(3, m), "BALMAIN PROPERTY MGMT - RENT", 2600.00))
        tx.append((_d(10, m), "QUICKSUPER CLEARING HOUSE SG CONTRIBUTION D CHEN", 1875.00))
        tx.append((_d(15, m), "PENSION PAYMENT - M CHEN", -3000.00))
        tx.append((_d(28, m), "CREDIT INTEREST", interest[i]))
    tx += [
        (_d(22, 9), "BHP GROUP DIVIDEND", 3125.00),
        (_d(2, 10), "CSL LTD FINAL DIV", 1260.40),
        (_d(1, 10), "CBA FINAL DIVIDEND", 2000.00),
        (_d(28, 3), "BHP GROUP DIVIDEND", 2750.00),
        (_d(30, 3), "CBA INTERIM DIVIDEND", 1800.00),
        (_d(16, 1), "VAS DISTRIBUTION REINVESTED NIL - CASH DIVIDEND", 2185.00),
        (_d(12, 4), "CSL LTD INTERIM DIV", 1000.00),
        (_d(30, 6), "WESFARMERS DIVIDEND", 700.00),
        (_d(15, 11), "SALARY SACRIFICE CONTRIBUTION HARBOUR PLUMBING", 5000.00),
        (_d(20, 5), "TRANSFER FROM D CHEN PERSONAL CONTRIBUTION", 20000.00),
        (_d(18, 8), "SMITH & CO ACCOUNTANTS INV 2291", -3300.00),
        (_d(21, 8), "SMITH & CO ACCOUNTANTS INV 2291", -3300.00),
        (_d(5, 9), "ACE SMSF AUDIT SERVICES", -770.00),
        (_d(30, 10), "ATO SUPERVISORY LEVY", -259.00),
        (_d(30, 10), "ATO INCOME TAX PAYMENT", -3912.00),
        (_d(7, 7), "ALLIANZ LANDLORD INSURANCE", -1450.00),
        (_d(1, 9), "INNER WEST COUNCIL RATES", -2180.00),
        (_d(1, 12), "STRATA PLAN 54321 LEVY", -4400.00),
        (_d(14, 2), "TRANSFER TO J CHEN - LOAN", -15000.00),
        (_d(9, 12), "QANTAS AIRWAYS SYDNEY", -4280.00),
        (_d(23, 1), "HARVEY NORMAN AUBURN", -2150.00),
        (_d(28, 6), "COMMSEC BUY 250 WES", -20300.00),
    ]
    return sorted(tx, key=lambda t: (t[0], -t[2]))


@dataclass
class Scenario:
    transactions: list = field(default_factory=bank_transactions)

    @property
    def bank_closing(self) -> float:
        return round(OPENING_CASH + sum(t[2] for t in self.transactions), 2)

    def total(self, *needles, sign=None) -> float:
        out = 0.0
        for _, desc, amt in self.transactions:
            if any(n in desc for n in needles) and (sign is None or (amt > 0) == (sign > 0)):
                out += amt
        return round(abs(out), 2)

    @property
    def shares(self) -> float:
        return round(sum(u * p for _, _, u, p in HOLDINGS), 2)

    def financials(self) -> dict:
        f: dict[str, float] = {}
        f["cash_at_bank"] = round(self.bank_closing + CASH_DIFFERENCE, 2)
        f["listed_shares"] = self.shares
        f["property"] = 750_000.00
        f["related_trust_units"] = 95_000.00
        f["collectables"] = 28_000.00
        f["receivables"] = 15_000.00
        f["total_assets"] = round(sum(f.values()), 2)
        f["income_tax_payable"] = 1_980.00
        f["total_liabilities"] = 1_980.00
        f["net_assets"] = round(f["total_assets"] - f["total_liabilities"], 2)
        f["employer_contributions"] = self.total("SG CONTRIBUTION", "SALARY SACRIFICE")
        f["member_contributions"] = self.total("PERSONAL CONTRIBUTION")
        f["dividends"] = self.total("DIVIDEND", " DIV")
        f["interest"] = self.total("CREDIT INTEREST")
        f["rent"] = self.total("- RENT")
        f["accounting_fees"] = 6_600.00
        f["audit_fees"] = 770.00
        f["ato_levy"] = 259.00
        f["insurance"] = 1_450.00
        f["investment_expenses"] = 6_580.00
        f["other_expenses"] = 6_430.00
        f["total_expenses"] = round(sum(f[k] for k in ("accounting_fees", "audit_fees", "ato_levy", "insurance",
                                                     "investment_expenses", "other_expenses")), 2)
        f["pension_payments"] = self.total("PENSION PAYMENT")
        f["income_tax_expense"] = 5_892.00
        income = f["employer_contributions"] + f["member_contributions"] + f["dividends"] + f["interest"] + f["rent"]
        f["market_value_changes"] = round(f["net_assets"] - PRIOR_NET_ASSETS - income + f["total_expenses"]
                                          + f["pension_payments"] + f["income_tax_expense"], 2)
        f["total_revenue"] = round(income + f["market_value_changes"], 2)
        f["net_change"] = round(f["net_assets"] - PRIOR_NET_ASSETS, 2)
        return f

    def members(self) -> list[dict]:
        f = self.financials()
        m_close = MARGARET_OPENING + MARGARET_EARNINGS - f["pension_payments"]
        d_open = PRIOR_NET_ASSETS - MARGARET_OPENING
        d_close = round(f["net_assets"] - m_close, 2)
        d_tax = f["income_tax_expense"]
        d_earn = round(d_close - d_open - f["employer_contributions"] - f["member_contributions"] + d_tax, 2)
        return [
            {"name": "Margaret Chen", "phase": "Retirement", "commenced": "01/07/2020", "opening": MARGARET_OPENING,
             "cc": 0.0, "ncc": 0.0, "earn": MARGARET_EARNINGS, "lump": 0.0, "pension": f["pension_payments"],
             "tax": 0.0, "close": m_close, "pension_1_july": MARGARET_OPENING, "tsb": MARGARET_OPENING},
            {"name": "David Chen", "phase": "Accumulation", "opening": d_open, "cc": f["employer_contributions"],
             "ncc": f["member_contributions"], "earn": d_earn, "lump": 0.0, "pension": 0.0, "tax": d_tax,
             "close": d_close, "pension_1_july": None, "tsb": d_open},
        ]


# --------------------------------------------------------------------------- PDF rendering


class Writer:
    """Minimal PDF writer: one text line at a time, with column support and page breaks."""

    def __init__(self, title: str):
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=A4, invariant=1)  # deterministic bytes
        self.c.setTitle(title)
        self.width, self.height = A4
        self.y = self.height - 60
        self.page = 1
        self.header: list | None = None

    def _new_page(self):
        self.c.setFont("Helvetica", 8)
        self.c.drawRightString(self.width - 50, 30, f"Page {self.page} - SYNTHETIC DATA FOR TESTING")
        self.c.showPage()
        self.page += 1
        self.y = self.height - 60
        if self.header:
            self.row(*self.header, bold=True)

    def gap(self, h=10):
        self.y -= h

    def text(self, s: str, size=10, bold=False, x=50):
        if self.y < 60:
            self._new_page()
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.c.drawString(x, self.y, s)
        self.y -= size + 6

    def row(self, *cells, cols=None, right=None, bold=False, size=9):
        """cells drawn at x positions ``cols``; indexes in ``right`` are right-aligned."""
        if self.y < 60:
            self._new_page()
        cols = cols or self._cols
        right = right if right is not None else self._right
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        for i, (cell, x) in enumerate(zip(cells, cols)):
            if cell in (None, ""):
                continue
            (self.c.drawRightString if i in right else self.c.drawString)(x, self.y, str(cell))
        self.y -= size + 6

    def table(self, header, cols, right, repeat=True):
        self._cols, self._right = cols, right
        self.row(*header, bold=True)
        self.header = list(header) if repeat else None

    def end_table(self):
        self.header = None

    def bytes(self) -> bytes:
        self.c.setFont("Helvetica", 8)
        self.c.drawRightString(self.width - 50, 30, f"Page {self.page} - SYNTHETIC DATA FOR TESTING")
        self.c.save()
        return self.buf.getvalue()


def money(v: float | None) -> str:
    return "" if v is None else f"{v:,.2f}"


def bank_statement(s: Scenario) -> bytes:
    w = Writer("Bank statement")
    w.text("Example Bank Limited - Business Transaction Account", 13, bold=True)
    w.text(f"Account Name: {ACCOUNT_NAME}")
    w.text("BSB: 000-000")
    w.text("Account Number: 1234 5678")
    w.text(f"Statement Period: 01/07/{FY - 1} to 30/06/{FY}")
    w.text(f"Opening Balance: ${OPENING_CASH:,.2f}")
    w.text(f"Closing Balance: ${s.bank_closing:,.2f}")
    w.gap()
    w.table(["Date", "Description", "Debit", "Credit", "Balance"], [50, 120, 400, 470, 545], {2, 3, 4})
    bal = OPENING_CASH
    w.row(f"01/07/{FY - 1}", "OPENING BALANCE", "", "", money(bal))
    for d, desc, amt in s.transactions:
        bal = round(bal + amt, 2)
        w.row(d.strftime("%d/%m/%Y"), desc, money(-amt) if amt < 0 else "", money(amt) if amt > 0 else "", money(bal))
    w.end_table()
    return w.bytes()


def holding_statement(s: Scenario) -> bytes:
    w = Writer("Holding statement")
    w.text("Example Broking - Holding Statement", 13, bold=True)
    w.text(f"Account Name: {ACCOUNT_NAME}")
    w.text("HIN: X0000000000")
    w.text(f"As at: 30/06/{FY}")
    w.gap()
    w.table(["Code", "Security", "Units", "Price", "Market Value"], [50, 100, 380, 450, 545], {2, 3, 4})
    for code, name, units, price in HOLDINGS:
        w.row(code, name, f"{units:,}", f"{price:.4f}", money(units * price))
    w.end_table()
    w.gap()
    w.text(f"Total Portfolio Value: ${s.shares:,.2f}", bold=True)
    return w.bytes()


def financial_statements(s: Scenario) -> bytes:
    f = s.financials()
    prior = {"net_assets": PRIOR_NET_ASSETS}
    w = Writer("Financial statements")
    w.text(FUND["name"], 14, bold=True)
    w.text(f"Special Purpose Financial Statements for the year ended 30 June {FY}")
    w.gap()
    w.text(f"Statement of Financial Position as at 30 June {FY}", 12, bold=True)
    cols, right = [50, 420, 530], {1, 2}
    w.table(["", str(FY), str(FY - 1)], cols, right, repeat=False)
    lines = [("Cash at bank", "cash_at_bank"), ("Listed shares", "listed_shares"), ("Direct property", "property"),
             ("Units in related unit trust", "related_trust_units"), ("Collectables", "collectables"),
             ("Receivables", "receivables"), ("Total assets", "total_assets"),
             ("Income tax payable", "income_tax_payable"), ("Total liabilities", "total_liabilities"),
             ("Net assets available to pay benefits", "net_assets")]
    for label, key in lines:
        w.row(label, money(f[key]), money(prior.get(key)), bold=key.startswith(("total", "net")))
    w.gap(14)
    w.text(f"Operating Statement for the year ended 30 June {FY}", 12, bold=True)
    w.table(["", str(FY), ""], cols, right, repeat=False)
    lines = [("Employer contributions", "employer_contributions"), ("Member contributions", "member_contributions"),
             ("Dividends", "dividends"), ("Interest", "interest"), ("Rental income", "rent"),
             ("Changes in market value", "market_value_changes"), ("Total revenue", "total_revenue"),
             ("Accounting fees", "accounting_fees"), ("Audit fees", "audit_fees"), ("ATO supervisory levy", "ato_levy"),
             ("Insurance premiums", "insurance"), ("Property expenses", "investment_expenses"),
             ("Other expenses", "other_expenses"), ("Total expenses", "total_expenses"),
             ("Pension payments", "pension_payments"), ("Income tax expense", "income_tax_expense"),
             ("Net change in net assets", "net_change")]
    for label, key in lines:
        w.row(label, money(f[key]), "", bold=key.startswith(("total", "net")))
    w.gap(14)
    w.text("Notes - Member Accounts", 12, bold=True)
    for m in s.members():
        w.gap(4)
        w.text(f"Member Account: {m['name']} ({m['phase']} phase)", 10, bold=True)
        if m.get("commenced"):
            w.text(f"Pension commenced: {m['commenced']}", 9)
        w._cols, w._right = cols, right
        for label, key in [("Opening balance", "opening"), ("Concessional contributions", "cc"),
                           ("Non-concessional contributions", "ncc"), ("Investment earnings", "earn"),
                           ("Lump sum benefits", "lump"), ("Pension payments", "pension"),
                           ("Taxes and expenses", "tax"), ("Closing balance", "close"),
                           ("Pension account balance at 1 July", "pension_1_july"),
                           ("Total super balance at prior 30 June", "tsb")]:
            if m.get(key) is not None:
                w.row(label, money(m[key]), "")
    w.gap(14)
    w.text("Signed by the directors of Harbourview Super Pty Ltd:  Margaret Chen    David Chen")
    return w.bytes()


def investment_schedule(s: Scenario) -> bytes:
    f = s.financials()
    w = Writer("Investment schedule")
    w.text(f"{FUND['name']} - Investment Schedule at 30 June {FY}", 13, bold=True)
    w.text("Prepared by the trustee for the auditor.")
    owner = ACCOUNT_NAME
    assets = [
        {"Asset": "Cash at bank - Example Bank 1234 5678", "Class": "cash", "Reported value": money(f["cash_at_bank"]),
         "Registered owner": owner},
        {"Asset": "Australian listed shares portfolio", "Class": "listed shares", "Reported value": money(s.shares),
         "Prior year value": money(s.shares - 20300 - 8_150), "Registered owner": owner,
         "Valuation source": "Broker holding statement", "Valuation date": f"30/06/{FY}"},
        {"Asset": PROPERTY, "Class": "property", "Reported value": "750,000.00", "Prior year value": "610,000.00",
         "Cost": "540,000.00", "Acquisition date": "15/03/2019", "Acquired from related party": "No",
         "Registered owner": owner, "Related party": "No", "Leased to related party": "No",
         "Business real property": "No", "Annual rent": "31,200.00", "Valuation source": "Trustee estimate",
         "Valuation date": f"30/06/{FY}", "Encumbered": "No", "LRBA": "No"},
        {"Asset": "Units in Chen Family Unit Trust", "Class": "unlisted", "Reported value": "95,000.00",
         "Prior year value": "95,000.00", "Registered owner": owner, "Related party": "Yes", "In-house asset": "Yes",
         "Valuation source": "Trust net asset statement", "Valuation date": f"30/06/{FY}"},
        {"Asset": "Brett Whiteley limited edition print", "Class": "collectable", "Reported value": "28,000.00",
         "Prior year value": "28,000.00", "Registered owner": owner, "Valuation source": "Trustee estimate",
         "Storage location": "Members' private residence, Balmain", "Insured in fund name": "No",
         "Used by related party": "No"},
    ]
    for a in assets:
        w.gap(6)
        for k, v in a.items():
            w.text(f"{k}: {v}", 10, bold=(k == "Asset"))
    return w.bytes()


def valuation_report() -> bytes:
    w = Writer("Valuation report")
    w.text("Example Valuers Pty Ltd - Valuation Report", 13, bold=True)
    w.text(f"Property: {PROPERTY}")
    w.text("Prepared for: Harbourview Super Pty Ltd")
    w.text("Date of Valuation: 12/05/2022")
    w.text("Market Value: $610,000")
    w.text("Market Rent: $31,200 per annum")
    w.text("Valuer: J. Example, Certified Practising Valuer")
    w.gap()
    w.text("The valuation has been prepared on a market value basis using comparable sales evidence.")
    return w.bytes()


def investment_strategy() -> bytes:
    w = Writer("Investment strategy")
    w.text(f"{FUND['name']} - Investment Strategy", 13, bold=True)
    w.text("Date reviewed: 15/09/2023")
    w.gap()
    for line in [
        "Objective: to achieve a return of CPI + 3% per annum over rolling five-year periods.",
        "Risk and return: the trustees accept a balanced risk profile with moderate volatility of returns.",
        "Diversification: the fund holds Australian shares and direct property. The trustees acknowledge",
        "the concentration in property and consider it appropriate given the long investment horizon.",
        "Liquidity: cash and listed shares are held to meet pension payments and expenses as they fall due.",
        "Asset allocation targets: Property 40-60%, Australian shares 20-40%, Cash 2-10%, Other 0-10%.",
    ]:
        w.text(line, 10)
    return w.bytes()


def minutes() -> bytes:
    w = Writer("Minutes")
    w.text("Minutes of Meeting of the Directors of Harbourview Super Pty Ltd", 13, bold=True)
    w.text(f"as trustee of the {FUND['name']}")
    w.text(f"Date: 20/07/{FY - 1}")
    w.text("Present: Margaret Chen (Chair), David Chen")
    w.gap()
    w.text(f"Pension: It was resolved to pay Margaret Chen a pension of $3,000 per month for {FY - 1}-{str(FY)[2:]}.")
    w.text("Contributions: It was resolved to accept contributions on behalf of David Chen.")
    w.text("Investments: It was resolved to retain the current investments.")
    return w.bytes()


def trustee_declaration(name: str, signed: str) -> bytes:
    w = Writer("Trustee declaration")
    w.text("Self-managed super fund trustee declaration", 13, bold=True)
    w.text(f"Fund name: {FUND['name']}")
    w.text(f"Trustee name: {name}")
    w.text(f"Date signed: {signed}")
    w.text("I understand my obligations as a trustee/director of the trustee company.")
    return w.bytes()


def invoice(supplier: str, number: str, date: str, total: float, desc: str) -> bytes:
    w = Writer("Tax invoice")
    w.text(supplier, 13, bold=True)
    w.text("Tax Invoice")
    w.text(f"Invoice number: {number}")
    w.text(f"Date: {date}")
    w.text(f"Bill to: {ACCOUNT_NAME}")
    w.gap()
    w.text(f"Description: {desc}")
    w.text(f"GST: {total / 11:,.2f}")
    w.text(f"Total: ${total:,.2f}", bold=True)
    return w.bytes()


def engagement_letter() -> bytes:
    w = Writer("Engagement letter")
    w.text("Audit Engagement Letter", 13, bold=True)
    w.text(f"To the trustee of the {FUND['name']}")
    w.text(f"Terms of engagement for the audit for the year ended 30 June {FY}, signed by the trustee.")
    return w.bytes()


def documents() -> list[tuple[str, bytes]]:
    s = Scenario()
    return [
        (f"bank_statement_FY{FY}.pdf", bank_statement(s)),
        (f"holding_statement_30Jun{FY}.pdf", holding_statement(s)),
        (f"financial_statements_FY{FY}.pdf", financial_statements(s)),
        (f"investment_schedule_FY{FY}.pdf", investment_schedule(s)),
        ("valuation_report_Balmain_2022.pdf", valuation_report()),
        ("investment_strategy.pdf", investment_strategy()),
        (f"trustee_minutes_Jul{FY - 1}.pdf", minutes()),
        ("trustee_declaration_M_Chen.pdf", trustee_declaration("Margaret Chen", "10/08/2012")),
        ("invoice_smith_co_2291.pdf", invoice("Smith & Co Accountants", "2291", f"10/08/{FY - 1}", 3300.00,
                                              f"Preparation of FY{FY - 1} financial statements and annual return")),
        ("invoice_ace_audit.pdf", invoice("Ace SMSF Audit Services", "A-118", f"01/09/{FY - 1}", 770.00,
                                          f"SMSF audit FY{FY - 1}")),
        ("invoice_allianz.pdf", invoice("Allianz Australia Insurance", "LL-55102", f"01/07/{FY - 1}", 1450.00,
                                        "Landlord insurance, Unit 4, 18 Harbour Street")),
        ("invoice_council_rates.pdf", invoice("Inner West Council", "R-77120", f"15/08/{FY - 1}", 2180.00,
                                              "Council rates")),
        ("invoice_strata.pdf", invoice("Strata Plan 54321", "SP-2025-4", f"15/11/{FY - 1}", 4400.00,
                                       "Strata levies")),
        ("engagement_letter.pdf", engagement_letter()),
    ]
