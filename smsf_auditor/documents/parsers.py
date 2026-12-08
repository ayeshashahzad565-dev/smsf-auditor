"""Deterministic parsers: turn extracted text into structured audit data.

Each parser returns ``ParseResult(data, messages)``. A parser that recognises nothing
returns empty data, and ingestion may then fall back to LLM extraction. Every value a
parser records carries the page it came from, so findings can point at their evidence.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from .extract import ExtractedDocument, Line

MONEY_RE = r"\(?-?\$?\s?\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?\)?|\(?-?\$?\s?\d+(?:\.\d{1,2})?\)?"
DATE_PATTERNS = ["%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%d-%m-%Y", "%d.%m.%Y"]


@dataclass
class ParseResult:
    data: dict = field(default_factory=dict)
    messages: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not any(v for v in self.data.values())


def parse_money(raw: str | None) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip().replace("AUD", "").replace("$", "").replace(" ", "")
    if not s or s in {"-", "--", "nil", "Nil"}:
        return None
    upper = s.upper()
    neg = (s.startswith("(") and s.endswith(")")) or s.startswith("-") or upper.endswith("DR")
    s = re.sub(r"(?i)(DR|CR)$", "", s.strip("()").lstrip("-")).replace(",", "")
    try:
        value = float(s)
    except ValueError:
        # "31,200 per annum", "$610,000 (GST exclusive)": take the leading amount.
        m = re.match(r"^\(?-?\$?\s?(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)\b", str(raw).strip())
        if not m:
            return None
        value = float(m.group(1).replace(",", ""))
    return -value if neg else value


def parse_date(raw: str | None) -> dt.date | None:
    if not raw:
        return None
    s = re.sub(r"\s+", " ", str(raw).strip().rstrip("."))
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s)
    for fmt in DATE_PATTERNS:
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def find_date(text: str) -> dt.date | None:
    m = re.search(r"\b(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th)? [A-Z][a-z]+ \d{4})\b", text)
    return parse_date(m.group(1)) if m else None


def parse_bool(raw: str | None) -> bool | None:
    if raw is None:
        return None
    s = raw.strip().lower()
    if s in {"yes", "y", "true", "1"}:
        return True
    if s in {"no", "n", "false", "0"}:
        return False
    return None


def norm(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", label.lower()).strip()


def key_values(doc: ExtractedDocument) -> list[tuple[str, str, int]]:
    """All ``Label: value`` pairs, with the page each sits on."""
    out = []
    for page in doc.pages:
        for line in page.lines:
            m = re.match(r"^\s*([A-Za-z][A-Za-z0-9 ()'/&.,-]{1,60}?)\s*:\s*(.+?)\s*$", line.text)
            if m:
                out.append((m.group(1).strip(), m.group(2).strip(), page.number))
    return out


def _first(kvs, *labels) -> tuple[str, int] | tuple[None, None]:
    wanted = {norm(lbl) for lbl in labels}
    for k, v, p in kvs:
        if norm(k) in wanted:
            return v, p
    return None, None


# --------------------------------------------------------------------------- bank


def _column_positions(line: Line) -> dict[str, float] | None:
    cols = {}
    for w in line.words:
        t = w.text.lower().strip(":")
        if t in {"debit", "debits", "withdrawals", "withdrawal"}:
            cols["debit"] = (w.x0 + w.x1) / 2
        elif t in {"credit", "credits", "deposits", "deposit"}:
            cols["credit"] = (w.x0 + w.x1) / 2
        elif t == "balance":
            cols["balance"] = (w.x0 + w.x1) / 2
    return cols if {"debit", "credit", "balance"} <= cols.keys() else None


def parse_bank_statement(doc: ExtractedDocument) -> ParseResult:
    if doc.csv_rows is not None:
        return _parse_bank_csv(doc.csv_rows)
    res = ParseResult()
    kvs = key_values(doc)
    res.data["account_name"], _ = _first(kvs, "Account Name", "Account name")
    acct, _ = _first(kvs, "Account Number", "Account No")
    res.data["account_number"] = acct
    bsb, _ = _first(kvs, "BSB")
    if bsb and "account" in bsb.lower():  # "BSB: 062-000    Account Number: 1234"
        parts = re.split(r"\s{2,}", bsb)
        bsb = parts[0]
        for part in parts[1:]:
            if ":" in part:
                res.data["account_number"] = part.split(":", 1)[1].strip()
    res.data["bsb"] = bsb
    period, _ = _first(kvs, "Statement Period", "Period")
    if period:
        dates = re.findall(r"\d{1,2}/\d{1,2}/\d{4}|\d{1,2} [A-Z][a-z]+ \d{4}", period)
        if len(dates) >= 2:
            res.data["period_start"] = parse_date(dates[0])
            res.data["period_end"] = parse_date(dates[1])
    ob, _ = _first(kvs, "Opening Balance")
    cb, _ = _first(kvs, "Closing Balance")
    res.data["opening_balance"] = parse_money(ob)
    res.data["closing_balance"] = parse_money(cb)

    txns, cols = [], None
    date_re = re.compile(r"^(\d{1,2}/\d{1,2}/\d{2,4}|\d{1,2} [A-Z][a-z]{2} \d{4})$")
    for page in doc.pages:
        for line in page.lines:
            header = _column_positions(line)
            if header:
                cols = header
                continue
            if not line.words:
                continue
            # A date may be one word ("01/07/2025") or three ("01 Jul 2025").
            n_date = 1 if date_re.match(line.words[0].text) else (
                3 if len(line.words) >= 3 and date_re.match(" ".join(w.text for w in line.words[:3])) else 0)
            if not n_date:
                continue
            txn_date = parse_date(" ".join(w.text for w in line.words[:n_date]))
            rest = line.words[n_date:]
            amounts = []
            while rest and re.fullmatch(MONEY_RE, rest[-1].text) and any(ch.isdigit() for ch in rest[-1].text):
                amounts.insert(0, rest.pop())
            desc = " ".join(w.text for w in rest).strip()
            if not amounts or not desc or "opening balance" in desc.lower():
                continue
            debit = credit = balance = None
            if cols:
                for w in amounts:
                    xc = (w.x0 + w.x1) / 2
                    col = min(cols, key=lambda c: abs(cols[c] - xc))
                    val = parse_money(w.text)
                    if col == "debit":
                        debit = abs(val)
                    elif col == "credit":
                        credit = abs(val)
                    else:
                        balance = val
            else:  # no header: last number is the balance, the other a signed amount
                balance = parse_money(amounts[-1].text) if len(amounts) > 1 else None
                val = parse_money(amounts[0].text)
                if val is not None:
                    credit, debit = (val, None) if val >= 0 else (None, -val)
            if debit is None and credit is None:
                continue
            amount = (credit or 0) - (debit or 0)
            txns.append({"date": txn_date, "description": desc, "amount": round(amount, 2),
                         "balance": balance, "page": page.number})
    res.data["transactions"] = txns
    if not cols and txns:
        res.messages.append("No Debit/Credit/Balance header found; transaction signs inferred.")
    return res


def _parse_bank_csv(rows: list[dict]) -> ParseResult:
    res = ParseResult()
    txns = []
    for i, row in enumerate(rows, start=2):
        r = {norm(k): (v or "").strip() for k, v in row.items() if k}
        d = parse_date(r.get("date") or r.get("transaction date"))
        if not d:
            continue
        if "amount" in r:
            amount = parse_money(r["amount"]) or 0.0
        else:
            amount = (parse_money(r.get("credit")) or 0.0) - abs(parse_money(r.get("debit")) or 0.0)
        txns.append({"date": d, "description": r.get("description") or r.get("narrative") or "",
                     "amount": round(amount, 2), "balance": parse_money(r.get("balance")), "page": 1, "row": i})
    res.data["transactions"] = txns
    if txns and txns[0]["balance"] is not None:
        res.data["opening_balance"] = round(txns[0]["balance"] - txns[0]["amount"], 2)
        res.data["closing_balance"] = txns[-1]["balance"]
        res.data["period_start"], res.data["period_end"] = txns[0]["date"], txns[-1]["date"]
    return res


# --------------------------------------------------------------------------- holdings


def parse_investment_statement(doc: ExtractedDocument) -> ParseResult:
    res = ParseResult()
    kvs = key_values(doc)
    as_at, _ = _first(kvs, "As at", "Valuation date", "Holdings as at")
    if not as_at:
        m = re.search(r"as at (\d{1,2} [A-Z][a-z]+ \d{4}|\d{1,2}/\d{1,2}/\d{4})", doc.text, re.I)
        as_at = m.group(1) if m else None
    res.data["as_at"] = parse_date(as_at)
    total, _ = _first(kvs, "Total Portfolio Value", "Total Market Value", "Portfolio Value")
    res.data["total_value"] = parse_money(total)
    holdings = []
    row = re.compile(r"^([A-Z0-9]{3,6})\s+(.+?)\s+([\d,]+(?:\.\d+)?)\s+\$?([\d,]+\.\d{2,4})\s+\$?([\d,]+\.\d{2})$")
    for page in doc.pages:
        for line in page.lines:
            m = row.match(re.sub(r"\s{2,}", " ", line.text.strip()))
            if m:
                holdings.append({"code": m.group(1), "name": m.group(2).strip(),
                                 "units": parse_money(m.group(3)), "price": parse_money(m.group(4)),
                                 "market_value": parse_money(m.group(5)), "page": page.number})
    res.data["holdings"] = holdings
    if holdings and res.data["total_value"]:
        diff = round(sum(h["market_value"] for h in holdings) - res.data["total_value"], 2)
        if abs(diff) > 1:
            res.messages.append(f"Holdings sum differs from stated portfolio total by {diff:,.2f}.")
    return res


# --------------------------------------------------------------------------- financial statements

FS_LABELS: dict[str, list[str]] = {
    "cash_at_bank": ["cash at bank", "cash and cash equivalents", "cash"],
    "listed_shares": ["listed shares", "shares in listed companies", "australian listed shares"],
    "managed_funds": ["managed funds", "units in managed funds"],
    "property": ["direct property", "real property", "investment property"],
    "collectables": ["collectables", "artwork", "collectables and personal use assets"],
    "related_trust_units": ["units in related unit trust", "units in related trust", "unlisted unit trust"],
    "loans_receivable": ["loans receivable", "loans"],
    "receivables": ["receivables", "sundry debtors", "income receivable"],
    "total_assets": ["total assets"],
    "borrowings": ["borrowings", "limited recourse borrowing", "loan payable"],
    "payables": ["payables", "sundry creditors", "accrued expenses"],
    "income_tax_payable": ["income tax payable", "tax payable"],
    "total_liabilities": ["total liabilities"],
    "net_assets": ["net assets available to pay benefits", "net assets", "liability for accrued benefits"],
    "employer_contributions": ["employer contributions", "concessional contributions"],
    "member_contributions": ["member contributions", "non concessional contributions", "personal contributions"],
    "dividends": ["dividends", "dividend income"],
    "interest": ["interest", "interest income"],
    "rent": ["rental income", "rent"],
    "trust_distributions": ["trust distributions", "distributions"],
    "market_value_changes": ["changes in market value", "unrealised gains", "net change in market value"],
    "total_revenue": ["total revenue", "total income"],
    "accounting_fees": ["accounting fees", "accountancy fees"],
    "audit_fees": ["audit fees", "auditor fees"],
    "ato_levy": ["ato supervisory levy", "supervisory levy"],
    "investment_expenses": ["investment expenses", "property expenses"],
    "insurance": ["insurance premiums", "insurance"],
    "other_expenses": ["other expenses", "sundry expenses"],
    "total_expenses": ["total expenses"],
    "pension_payments": ["pension payments", "pensions paid"],
    "lump_sum_benefits": ["lump sum benefits", "benefits paid"],
    "income_tax_expense": ["income tax expense", "tax expense"],
    "net_change": ["net change in net assets", "increase in net assets", "net increase"],
    "opening_net_assets": ["opening net assets", "net assets at beginning of year"],
}
_LABEL_LOOKUP = {norm(syn): key for key, syns in FS_LABELS.items() for syn in syns}

MEMBER_FIELDS = {
    "opening balance": "opening_balance",
    "concessional contributions": "concessional_contributions",
    "non concessional contributions": "non_concessional_contributions",
    "investment earnings": "investment_earnings",
    "lump sum benefits": "lump_sum_benefits",
    "pension payments": "pension_payments",
    "taxes and expenses": "taxes_and_expenses",
    "closing balance": "closing_balance",
    "pension account balance at 1 july": "pension_balance_1_july",
    "total super balance at prior 30 june": "total_super_balance_prior_30_june",
}


def _label_amounts(text: str) -> tuple[str, list[float]] | None:
    parts = re.split(r"\s{2,}", text.strip())
    if len(parts) < 2:
        return None
    nums, label_parts = [], []
    for part in parts:
        val = parse_money(part) if re.fullmatch(MONEY_RE, part.strip()) else None
        if val is not None and any(c.isdigit() for c in part):
            nums.append(val)
        elif not nums:
            label_parts.append(part)
    return (" ".join(label_parts), nums) if label_parts and nums else None


def parse_financial_statements(doc: ExtractedDocument) -> ParseResult:
    res = ParseResult()
    figures: dict[str, dict] = {}
    members: list[dict] = []
    current: dict | None = None
    for page in doc.pages:
        for line in page.lines:
            text = line.text
            m = re.match(r"^\s*Member Account:\s*(.+?)\s*\((\w+) phase\)\s*$", text, re.I)
            if m:
                current = {"name": m.group(1).strip(), "phase": m.group(2).lower(), "page": page.number}
                members.append(current)
                continue
            m = re.match(r"^\s*Pension commenced:\s*(.+)$", text, re.I)
            if m and current is not None:
                current["pension_commenced"] = parse_date(m.group(1))
                continue
            la = _label_amounts(text)
            if not la:
                continue
            label, nums = la
            key = norm(label)
            if current is not None and key in MEMBER_FIELDS:
                current[MEMBER_FIELDS[key]] = nums[0]
                continue
            if key in _LABEL_LOOKUP and _LABEL_LOOKUP[key] not in figures:
                figures[_LABEL_LOOKUP[key]] = {"current": nums[0], "prior": nums[1] if len(nums) > 1 else None,
                                               "page": page.number, "label": label}
    res.data["figures"] = figures
    res.data["members"] = members
    if figures and "net_assets" not in figures:
        res.messages.append("Net assets figure not found in the financial statements.")
    return res


# --------------------------------------------------------------------------- asset register

ASSET_KEYS = {
    "class": "asset_class", "asset class": "asset_class",
    "reported value": "reported_value", "market value": "reported_value",
    "prior year value": "prior_year_value",
    "cost": "cost", "acquisition date": "acquisition_date",
    "acquired from related party": "acquired_from_related_party",
    "registered owner": "registered_owner",
    "related party": "related_party", "in house asset": "in_house_asset",
    "leased to related party": "leased_to_related_party",
    "business real property": "business_real_property",
    "annual rent": "annual_rent", "market rent": "market_rent",
    "valuation source": "valuation_source", "valuation date": "valuation_date",
    "storage location": "storage_location", "insured in fund name": "insured_in_fund_name",
    "used by related party": "used_by_related_party",
    "encumbered": "encumbered", "lrba": "lrba", "notes": "notes",
}
MONEY_FIELDS = {"reported_value", "prior_year_value", "cost", "annual_rent", "market_rent"}
BOOL_FIELDS = {"acquired_from_related_party", "related_party", "in_house_asset", "leased_to_related_party",
               "business_real_property", "insured_in_fund_name", "used_by_related_party", "encumbered", "lrba"}
DATE_FIELDS = {"acquisition_date", "valuation_date"}


def parse_asset_register(doc: ExtractedDocument) -> ParseResult:
    res = ParseResult()
    assets, current = [], None
    for k, v, page in key_values(doc):
        key = norm(k)
        if key == "asset":
            current = {"name": v, "page": page}
            assets.append(current)
            continue
        if current is None or key not in ASSET_KEYS:
            continue
        field_ = ASSET_KEYS[key]
        if field_ in MONEY_FIELDS:
            current[field_] = parse_money(v)
        elif field_ in BOOL_FIELDS:
            current[field_] = parse_bool(v)
        elif field_ in DATE_FIELDS:
            current[field_] = parse_date(v)
        elif field_ == "asset_class":
            current[field_] = norm(v).replace(" ", "_")
        else:
            current[field_] = v
    res.data["assets"] = assets
    return res


# --------------------------------------------------------------------------- other documents


def parse_valuation_report(doc: ExtractedDocument) -> ParseResult:
    res = ParseResult()
    kvs = key_values(doc)
    prop, p1 = _first(kvs, "Property", "Property address", "Subject property", "Asset")
    value, p2 = _first(kvs, "Market Value", "Assessed market value", "Valuation")
    vdate, _ = _first(kvs, "Date of Valuation", "Valuation date", "Date of inspection")
    valuer, _ = _first(kvs, "Valuer", "Prepared by")
    rent, _ = _first(kvs, "Market Rent", "Assessed market rent")
    res.data.update(asset_name=prop, market_value=parse_money(value), valuation_date=parse_date(vdate),
                    valuer=valuer, market_rent=parse_money(rent), page=p2 or p1 or 1)
    return res


def parse_investment_strategy(doc: ExtractedDocument) -> ParseResult:
    res = ParseResult()
    text = doc.text.lower()
    kvs = key_values(doc)
    review, _ = _first(kvs, "Date reviewed", "Review date", "Date of review", "Date adopted", "Adopted")
    res.data.update(
        review_date=parse_date(review) if review else find_date(doc.text),
        considers_insurance="insurance" in text,
        considers_diversification="diversification" in text or "diversify" in text,
        considers_liquidity="liquidity" in text,
        considers_risk_return="risk" in text and "return" in text,
    )
    return res


def parse_minutes(doc: ExtractedDocument) -> ParseResult:
    res = ParseResult()
    kvs = key_values(doc)
    meeting, _ = _first(kvs, "Date", "Date of meeting", "Meeting date")
    resolutions = [line.text.strip() for p in doc.pages for line in p.lines
                   if re.search(r"\bresolved\b", line.text, re.I)]
    res.data.update(meeting_date=parse_date(meeting) if meeting else find_date(doc.text), resolutions=resolutions)
    return res


def parse_trustee_declaration(doc: ExtractedDocument) -> ParseResult:
    res = ParseResult()
    kvs = key_values(doc)
    name, _ = _first(kvs, "Trustee name", "Name", "Director name")
    signed, _ = _first(kvs, "Date signed", "Signed on", "Date")
    res.data.update(trustee_name=name, signed_date=parse_date(signed))
    return res


def parse_invoice(doc: ExtractedDocument) -> ParseResult:
    res = ParseResult()
    kvs = key_values(doc)
    supplier, _ = _first(kvs, "From", "Supplier", "Issued by")
    if not supplier and doc.pages and doc.pages[0].lines:
        supplier = doc.pages[0].lines[0].text.strip()
    total, _ = _first(kvs, "Total", "Amount due", "Total due", "Total (inc GST)", "Total inc GST")
    date, _ = _first(kvs, "Date", "Invoice date", "Issue date")
    billed, _ = _first(kvs, "Bill to", "Billed to", "To")
    res.data.update(supplier=supplier, total=parse_money(total), invoice_date=parse_date(date), billed_to=billed)
    return res


PARSERS = {
    "bank_statement": parse_bank_statement,
    "investment_statement": parse_investment_statement,
    "financial_statements": parse_financial_statements,
    "asset_register": parse_asset_register,
    "valuation_report": parse_valuation_report,
    "investment_strategy": parse_investment_strategy,
    "trustee_minutes": parse_minutes,
    "trustee_declaration": parse_trustee_declaration,
    "invoice": parse_invoice,
}


def parse(doc_type: str, doc: ExtractedDocument) -> ParseResult:
    parser = PARSERS.get(doc_type)
    return parser(doc) if parser else ParseResult()
