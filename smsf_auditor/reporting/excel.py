"""Excel exports (D5): working papers, findings register and financial schedules.

Values, not formulas: each workbook is a record of the results as at the last test run, so
it reads the same in any spreadsheet program and needs no recalculation. Conclusions and
review sign-off cells are left for the auditor.

Firm templates: if ``EXCEL_TEMPLATE_DIR`` holds ``<kind>.xlsx`` (e.g. the firm's cover
sheet, logo and styles), the export starts from that workbook and adds its sheets after the
template's own. None was available when this was written, so the default layout is plain.
"""
from __future__ import annotations

import datetime as dt
import io
from collections.abc import Iterable

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .. import models
from ..config import get_settings
from ..workpapers.generator import build_working_papers

KINDS = {"working-papers": "Working papers", "findings-register": "Findings register",
         "financial-schedules": "Financial schedules"}
MONEY = "#,##0.00;[Red]-#,##0.00"
DATE = "dd/mm/yyyy"
BOLD = Font(bold=True)
HEAD_FILL = PatternFill("solid", fgColor="DDE3EA")
INPUT_FILL = PatternFill("solid", fgColor="FFF6D5")  # cells for the auditor to complete
WRAP = Alignment(wrap_text=True, vertical="top")
HELD = {"pending", "unverified"}


def _workbook(kind: str) -> Workbook:
    template = get_settings().excel_template_dir / f"{kind}.xlsx"
    if template.is_file():
        return load_workbook(template)
    wb = Workbook()
    wb.remove(wb.active)
    return wb


def _title(ws: Worksheet, audit: models.Audit, title: str) -> int:
    """Header block; returns the next free row."""
    run = audit.last_run_at.strftime("%d/%m/%Y %H:%M UTC") if audit.last_run_at else "tests not yet run"
    rows = [(f"{audit.fund.name}: {title}", True), (f"Financial year ended 30 June {audit.financial_year}", False),
            (f"Results as at the last test run: {run}. Prepared by the system; conclusions and review are "
             "for the approved SMSF auditor.", False)]
    if audit.fund.data_classification == "synthetic":
        rows.append(("SYNTHETIC DATA: not a real fund.", True))
    for i, (text, bold) in enumerate(rows, start=1):
        ws.cell(i, 1, text).font = Font(bold=bold, size=13 if i == 1 else 11)
    return len(rows) + 2


def _table(ws: Worksheet, row: int, headers: list[str], data: Iterable[list], money: Iterable[int] = (),
           dates: Iterable[int] = (), widths: dict[int, int] | None = None) -> int:
    """Write a table at ``row``; columns are 1-based. Returns the next free row."""
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row, c, h)
        cell.font, cell.fill, cell.alignment = BOLD, HEAD_FILL, WRAP
    first = row
    money, dates = set(money), set(dates)
    for r, values in enumerate(data, start=row + 1):
        for c, v in enumerate(values, start=1):
            cell = ws.cell(r, c, v)
            cell.alignment = WRAP
            if c in money:
                cell.number_format = MONEY
            elif c in dates:
                cell.number_format = DATE
        row = r
    if ws.freeze_panes is None:
        ws.freeze_panes = ws.cell(first + 1, 1)
    for c, w in (widths or {}).items():
        ws.column_dimensions[get_column_letter(c)].width = w
    return row + 2


def _bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------- working papers


def working_papers(audit: models.Audit, summary: dict) -> bytes:
    wp = build_working_papers(audit, summary)
    wb = _workbook("working-papers")
    index = wb.create_sheet("Index")
    row = _title(index, audit, "Working papers")
    _table(index, row, ["Ref", "Working paper", "Objective", "Automated result", "Conclusion (auditor)",
                        "Prepared by", "Reviewed by"],
           [[p["ref"], p["title"], p["objective"], p.get("automated_result", ""), "", wp["prepared_by"], ""]
            for p in wp["papers"]], widths={1: 7, 2: 46, 3: 60, 4: 24, 5: 40, 6: 24, 7: 20})
    for p in wp["papers"]:
        ws = wb.create_sheet(p["ref"][:31])
        row = _title(ws, audit, f"{p['ref']} {p['title']}")
        for label, value in (("Objective", p["objective"]), ("Procedures performed (automated)",
                                                              "\n".join(f"- {x}" for x in p["procedures"]))):
            ws.cell(row, 1, label).font = BOLD
            ws.cell(row, 2, value).alignment = WRAP
            row += 1
        row += 1
        row = _table(ws, row, ["Test / item", "Result", "Summary", "Amount", "Evidence"],
                     [[r.get("title"), r.get("outcome"), r.get("summary", ""), r.get("amount"),
                       "\n".join(r.get("evidence") or [])] for r in p["results"]],
                     money=[4], widths={1: 44, 2: 26, 3: 70, 4: 16, 5: 50})
        for label in ("Conclusion (auditor)", "Prepared by", "Reviewed by", "Date"):
            ws.cell(row, 1, label).font = BOLD
            ws.cell(row, 2).fill = INPUT_FILL
            row += 1
    return _bytes(wb)


# --------------------------------------------------------------------------- findings register


def findings_register(audit: models.Audit, summary: dict) -> bytes:
    wb = _workbook("findings-register")
    ws = wb.create_sheet("Findings")
    row = _title(ws, audit, "Findings register")
    order = {"high": 0, "medium": 1, "low": 2}
    findings = sorted(audit.findings, key=lambda f: (not f.active, order.get(f.severity, 3), f.part, f.rule_id, f.id))
    _table(ws, row, ["No.", "Active", "Part", "Rule", "Provisions", "Finding", "Severity", "Kind", "Status",
                     "Amount", "Description", "Evidence", "Citations", "ACR screening", "Explanation (AI or template)",
                     "Explained by", "Auditor notes", "Reviewed by", "Reviewed at"],
           [[f.id, "Yes" if f.active else "No (no longer raised)", f.part, f.rule_id, f.provisions, f.title,
             f.severity, f.kind.replace("_", " "), f.status, f.amount, f.description,
             "\n".join(f"{e.get('filename') or 'record'}{' p.' + str(e['page']) if e.get('page') else ''}: "
                       f"{e.get('description')}" for e in f.evidence or []),
             "\n".join(c["reference"] for c in f.citations or []),
             _acr(f.acr_screening), f.ai_explanation, f.ai_provider, f.auditor_notes, f.reviewed_by,
             f.reviewed_at.replace(tzinfo=None) if f.reviewed_at else None] for f in findings],
           money=[10], dates=[19],
           widths={1: 6, 2: 10, 3: 6, 4: 16, 5: 18, 6: 40, 7: 10, 8: 14, 9: 12, 10: 14, 11: 60, 12: 50, 13: 24,
                   14: 30, 15: 60, 16: 18, 17: 40, 18: 18, 19: 14})
    acr = summary["acr_screening"]
    s = wb.create_sheet("ACR screening")
    row = _title(s, audit, "Contravention reporting screening (for the auditor's consideration)")
    _table(s, row, ["Measure", "Value"],
           [["Potential contraventions (Part B exceptions)", acr["candidate_count"]],
            ["Total value", acr["total_value"]], ["Share of total assets", acr["pct_of_total_assets"]],
            *[["Fund-level criterion met", c] for c in acr["fund_level_criteria"]]], widths={1: 50, 2: 60})
    return _bytes(wb)


def _acr(screening: dict | None) -> str:
    if not screening:
        return ""
    met = screening.get("criteria_met") or []
    head = ("Auditor may wish to consider reporting" if screening.get("suggest_auditor_consider_acr")
            else "Screening criteria not met")
    return head + (": " + "; ".join(map(str, met)) if met else "")


# --------------------------------------------------------------------------- financial schedules


def _date(value):
    """ISO date strings from extracted data as real dates (sortable in Excel)."""
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value[:10])
        except ValueError:
            return value
    return value


def _held_note(audit: models.Audit) -> list[list]:
    return [[d.filename, d.doc_type, d.extraction_review, "AI" if d.parse_method == "llm" else "OCR"]
            for d in audit.documents if d.extraction_review in HELD]


def financial_schedules(audit: models.Audit, summary: dict) -> bytes:
    wb = _workbook("financial-schedules")
    docs = {d.id: d for d in audit.documents}

    # Bank lead schedule: per statement, the statement's own balances against its transactions.
    ws = wb.create_sheet("Bank lead")
    row = _title(ws, audit, "Cash at bank: lead schedule")
    rows = []
    for d in sorted((d for d in audit.documents if d.doc_type == "bank_statement"), key=lambda d: d.filename):
        ex = d.extracted or {}
        txns = [t for t in audit.transactions if t.document_id == d.id]
        receipts = round(sum(t.amount for t in txns if t.amount > 0), 2)
        payments = round(sum(t.amount for t in txns if t.amount < 0), 2)
        ob, cb = ex.get("opening_balance"), ex.get("closing_balance")
        computed = round(ob + receipts + payments, 2) if ob is not None else None
        status = d.extraction_review or "read from text"
        rows.append([ex.get("account_name"), ex.get("account_number"), _date(ex.get("period_start")),
                     _date(ex.get("period_end")),
                     ob, receipts, payments, computed, cb,
                     round(computed - cb, 2) if computed is not None and cb is not None else None,
                     len(txns), d.filename, status])
    row = _table(ws, row, ["Account", "Account no.", "Period start", "Period end", "Opening balance", "Receipts",
                           "Payments", "Opening + movements", "Closing per statement", "Difference",
                           "Transactions", "Statement", "Figures"], rows, money=range(5, 11), dates=[3, 4],
                 widths={1: 30, 2: 16, 3: 12, 4: 12, 5: 16, 6: 16, 7: 16, 8: 18, 9: 18, 10: 14, 11: 12, 12: 34, 13: 16})
    fin = audit.reported_financials or {}
    cash = next((v for k, v in fin.items() if k in {"cash", "cash_at_bank"}), None)
    if cash:
        ws.cell(row, 1, "Cash at bank per financial statements").font = BOLD
        ws.cell(row, 5, cash.get("current")).number_format = MONEY

    t = wb.create_sheet("Transactions")
    row = _title(t, audit, "Bank transactions")
    _table(t, row, ["Date", "Description", "Amount", "Balance", "Category", "Counterparty", "Account no.",
                    "Statement", "Page"],
           [[x.txn_date, x.description, x.amount, x.balance, x.category, x.counterparty, x.account_number,
             docs[x.document_id].filename if x.document_id in docs else "", x.page]
            for x in sorted(audit.transactions, key=lambda x: (x.txn_date, x.id))],
           money=[3, 4], dates=[1], widths={1: 12, 2: 50, 3: 14, 4: 14, 5: 18, 6: 30, 7: 16, 8: 34, 9: 6})

    inv = wb.create_sheet("Investments")
    row = _title(inv, audit, "Investments and other assets")
    assets = sorted(audit.assets, key=lambda a: (a.asset_class, a.name))
    row = _table(inv, row, ["Asset", "Class", "Reported value", "Prior year", "Valuation", "Valuation date",
                            "Valuation source", "Reported less valuation", "Registered owner", "Related party",
                            "In-house asset", "Source"],
                 [[a.name, a.asset_class, a.reported_value, a.prior_year_value, a.valuation_value, a.valuation_date,
                   a.valuation_source,
                   round(a.reported_value - a.valuation_value, 2) if a.valuation_value is not None else None,
                   a.registered_owner, "Yes" if a.related_party else "", "Yes" if a.in_house_asset else "",
                   docs[a.source_document_id].filename if a.source_document_id in docs else ""] for a in assets],
                 money=[3, 4, 5, 8], dates=[6],
                 widths={1: 40, 2: 14, 3: 16, 4: 16, 5: 16, 6: 13, 7: 28, 8: 18, 9: 28, 10: 10, 11: 10, 12: 34})
    inv.cell(row, 1, "Total reported value").font = BOLD
    inv.cell(row, 3, round(sum(a.reported_value for a in assets), 2)).number_format = MONEY

    m = wb.create_sheet("Members")
    row = _title(m, audit, "Member balances: roll-forward")
    fields = ["opening_balance", "concessional_contributions", "non_concessional_contributions", "investment_earnings",
              "lump_sum_benefits", "pension_payments", "taxes_and_expenses", "closing_balance"]
    rows = []
    for b in sorted(audit.member_balances, key=lambda b: b.member.name):
        v = [float(getattr(b, f) or 0) for f in fields]
        rolled = round(v[0] + v[1] + v[2] + v[3] - v[4] - v[5] - v[6], 2)
        rows.append([b.member.name, b.phase, *v, rolled, round(rolled - v[7], 2)])
    _table(m, row, ["Member", "Phase", "Opening", "Concessional", "Non-concessional", "Earnings", "Lump sums",
                    "Pension payments", "Taxes and expenses", "Closing per statements", "Rolled forward", "Difference"],
           rows, money=range(3, 13), widths={1: 28, 2: 14, **{c: 16 for c in range(3, 13)}})

    r = wb.create_sheet("Reported figures")
    row = _title(r, audit, "Figures from the financial statements")
    row = _table(r, row, ["Item", "Current year", "Prior year", "Page", "Corrected by", "Statement"],
                 [[k.replace("_", " "), v.get("current"), v.get("prior"), v.get("page"), v.get("corrected_by"),
                   docs[v["document_id"]].filename if v.get("document_id") in docs else ""]
                  for k, v in sorted(fin.items())], money=[2, 3], widths={1: 36, 2: 16, 3: 16, 4: 6, 5: 18, 6: 34})
    r.cell(row, 1, "Confirmed by the auditor").font = BOLD
    r.cell(row, 2, "Yes" if audit.financials_confirmed else "Not yet")

    held = _held_note(audit)
    if held:
        h = wb.create_sheet("Held for review", 0)
        row = _title(h, audit, "Figures not yet reviewed")
        h.cell(row - 1, 1, "These documents' figures were read by AI or OCR. Pending ones are excluded from the "
                           "tests and these schedules until accepted; unverified ones (read before the review step) "
                           "are included but must be reviewed before sign-off.").alignment = WRAP
        _table(h, row + 1, ["Document", "Type", "Review status", "Read by"], held, widths={1: 40, 2: 22, 3: 16, 4: 10})
    return _bytes(wb)


BUILDERS = {"working-papers": working_papers, "findings-register": findings_register,
            "financial-schedules": financial_schedules}


def export(kind: str, audit: models.Audit, summary: dict) -> bytes:
    return BUILDERS[kind](audit, summary)

