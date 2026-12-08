"""PDF reports (ReportLab). Every page carries a DRAFT watermark unless the approved
auditor has signed off, and the opinion sections show only what that auditor recorded.
"""
from __future__ import annotations

import datetime as dt
import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .. import models
from ..workpapers.generator import OUTCOME_LABEL, build_working_papers

NAVY = colors.HexColor("#1f2a44")
STYLES = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=STYLES["Heading1"], textColor=NAVY, fontSize=16, spaceAfter=6)
H2 = ParagraphStyle("H2", parent=STYLES["Heading2"], textColor=NAVY, fontSize=12, spaceBefore=10, spaceAfter=4)
BODY = ParagraphStyle("Body", parent=STYLES["BodyText"], fontSize=9, leading=12)
SMALL = ParagraphStyle("Small", parent=BODY, fontSize=7.5, leading=9.5, textColor=colors.HexColor("#444444"))
NOTICE = ParagraphStyle("Notice", parent=BODY, backColor=colors.HexColor("#fff4e5"), borderPadding=6,
                        borderColor=colors.HexColor("#f0a030"), borderWidth=0.5, spaceBefore=6, spaceAfter=8)
CENTER = ParagraphStyle("Center", parent=BODY, alignment=TA_CENTER)

AI_NOTICE = ("Prepared with automated assistance. The system identifies potential issues and collates evidence. "
             "It does not form, and must not be read as, an audit opinion or a conclusion that the fund has or has "
             "not complied with the SIS legislation. Only an ASIC-registered approved SMSF auditor may form those "
             "opinions and sign the approved-form audit report.")


def P(text, style=BODY) -> Paragraph:
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)


def _money(v) -> str:
    return "" if v is None else f"${v:,.2f}"


def _table(rows, widths, header=True) -> Table:
    data = [[c if isinstance(c, Paragraph) else P(c, SMALL) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c8ccd4")),
             ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8ebf2"))]
    t.setStyle(TableStyle(style))
    return t


def _build(story, audit: models.Audit, title: str) -> bytes:
    buf = io.BytesIO()
    draft = audit.signed_off_at is None
    generated = dt.datetime.now(dt.timezone.utc).strftime("%d/%m/%Y %H:%M UTC")

    def on_page(c, doc):
        c.saveState()
        if draft:
            c.setFont("Helvetica-Bold", 54)
            c.setFillColor(colors.Color(0.85, 0.2, 0.2, alpha=0.12))
            c.translate(A4[0] / 2, A4[1] / 2)
            c.rotate(40)
            c.drawCentredString(0, 0, "DRAFT - NOT AN AUDIT OPINION")
            c.rotate(-40)
            c.translate(-A4[0] / 2, -A4[1] / 2)
        c.setFillColor(colors.HexColor("#666666"))
        c.setFont("Helvetica", 7)
        c.drawString(18 * mm, 10 * mm, f"{audit.fund.name} - FY{audit.financial_year} - {title}")
        c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Generated {generated} - page {doc.page}")
        if audit.fund.data_classification == "synthetic":
            c.drawCentredString(A4[0] / 2, 6 * mm, "SYNTHETIC DATA - NOT A REAL FUND")
        c.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title=title)
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()


def _fund_block(audit: models.Audit) -> Table:
    f = audit.fund
    trustee = f.corporate_trustee_name or ", ".join(t.get("name", "") for t in f.trustees or [])
    rows = [["Fund", f.name], ["ABN", f.abn or "-"], ["Trustee", trustee or "-"],
            ["Year ended", f"30 June {audit.financial_year}"],
            ["Approved SMSF auditor", audit.auditor_name or "[auditor name]"],
            ["SMSF Auditor Number (SAN)", audit.auditor_san or "[SAN]"]]
    return _table(rows, [55 * mm, 119 * mm], header=False)


def _opinion(audit: models.Audit, part: str) -> str:
    op = audit.part_a_opinion if part == "A" else audit.part_b_opinion
    if not op:
        return "[To be formed by the approved SMSF auditor. Not determined by this system.]"
    return f"{op.capitalize()} - as recorded by {audit.signed_off_by} on {audit.signed_off_at:%d/%m/%Y}."


def draft_audit_report(audit: models.Audit, summary: dict) -> bytes:
    findings = [f for f in audit.findings if f.active and f.status != "dismissed"]
    story = [P("Self-managed superannuation fund independent auditor's report", H1),
             P("Working draft for the approved SMSF auditor. The final report must be issued in the ATO approved "
               "form (NAT 11466) and signed by the approved auditor.", SMALL),
             P(AI_NOTICE, NOTICE), _fund_block(audit), Spacer(1, 6)]

    story += [P("Part A - Financial audit", H2),
              P("Engagement: audit of the special purpose financial report under Australian Auditing Standards.", BODY),
              P(f"Opinion: {_opinion(audit, 'A')}", BODY)]
    part_a = [f for f in findings if f.part in {"A", "analytics"}]
    if part_a:
        story.append(P("Matters identified by automated testing for the auditor's consideration:", BODY))
        story.append(_table([["#", "Matter", "Amount", "Severity / review status"]] +
                            [[str(f.id), f"{f.title}: {f.description}", _money(f.amount), f"{f.severity} / {f.status}"]
                             for f in part_a], [10 * mm, 112 * mm, 24 * mm, 28 * mm]))
    else:
        story.append(P("No Part A matters were raised by the automated tests.", BODY))

    story += [P("Part B - Compliance engagement", H2),
              P("Engagement: reasonable assurance compliance engagement under ASAE 3100 on the provisions below.", BODY),
              P(f"Opinion: {_opinion(audit, 'B')}", BODY), Spacer(1, 4)]
    story.append(_table([["Provision", "Subject", "Automated result", "Tests"]] +
                        [[r["provision"], r["title"], OUTCOME_LABEL.get(r["automated_result"], r["automated_result"]),
                          ", ".join(r["tests"]) or "-"] for r in summary["provision_matrix"]],
                        [30 * mm, 70 * mm, 38 * mm, 36 * mm]))
    story.append(P("'No exception identified' means the automated test found no exception on the evidence it had. "
                   "It is not a conclusion that the provision was complied with. 'Not tested by automation' "
                   "provisions need the auditor's own procedures.", SMALL))
    part_b = [f for f in findings if f.part == "B"]
    if part_b:
        story.append(P("Potential contraventions and evidence gaps:", H2))
        story.append(_table([["#", "Provision", "Matter", "Amount", "Status"]] +
                            [[str(f.id), f.provisions or "", f.description, _money(f.amount), f.status] for f in part_b],
                            [10 * mm, 28 * mm, 94 * mm, 22 * mm, 20 * mm]))
    if audit.opinion_basis:
        story += [P("Basis for opinion (auditor)", H2), P(audit.opinion_basis)]
    story += [Spacer(1, 16), P("Signature of approved SMSF auditor: ______________________    Date: __________", BODY)]
    return _build(story, audit, "Draft audit report")


def draft_acr(audit: models.Audit, summary: dict) -> bytes:
    acr = summary["acr_screening"]
    candidates = [f for f in audit.findings if f.active and f.part == "B" and f.kind == "exception"
                  and f.status != "dismissed"]
    story = [P("Potential auditor contravention report - draft for auditor review", H1),
             P("This draft lists potential contraventions and screens them against ACR-style criteria. The approved "
               "auditor decides whether a contravention has occurred and whether to report it, applying the ATO's "
               "current ACR instructions. Lodge through ATO online services within the required timeframe.", NOTICE),
             _fund_block(audit), Spacer(1, 6), P("Screening summary", H2)]
    rows = [["Potential contraventions (Part B exceptions)", str(acr["candidate_count"])],
            ["Total value", _money(acr["total_value"])],
            ["Proportion of total assets", f"{acr['pct_of_total_assets']:.1%}"],
            ["Suggest auditor considers an ACR", "Yes" if acr["suggest_auditor_consider_acr"] else "No criteria met"]]
    rows += [["Fund-level criterion met", c] for c in acr["fund_level_criteria"]]
    story.append(_table(rows, [80 * mm, 94 * mm], header=False))
    story.append(P("Thresholds used (configurable, verify against current ATO instructions): "
                   + ", ".join(f"{k} = {v}" for k, v in acr["thresholds"].items()), SMALL))
    story.append(P("Potential contraventions", H2))
    for f in candidates:
        sc = f.acr_screening or {}
        story.append(_table([
            ["Finding", f"#{f.id} {f.title}"], ["Provision(s)", f.provisions or ""],
            ["Description", f.description], ["Amount", _money(f.amount)],
            ["Criteria met", "; ".join(sc.get("criteria_met", [])) or "None"],
            ["Auditor review status", f"{f.status}{' - ' + f.auditor_notes if f.auditor_notes else ''}"],
            ["Evidence", "; ".join(f"{e.get('filename') or 'record'} p.{e.get('page') or '-'}" for e in f.evidence[:6])],
            ["Rectification", "[Auditor to record whether and when the contravention was rectified]"],
        ], [40 * mm, 134 * mm], header=False))
        story.append(Spacer(1, 6))
    if not candidates:
        story.append(P("No Part B exceptions are currently open or confirmed."))
    return _build(story, audit, "Draft ACR")


def draft_management_letter(audit: models.Audit, summary: dict) -> bytes:
    findings = sorted([f for f in audit.findings if f.active and f.status in {"open", "confirmed"}],
                      key=lambda f: ({"high": 0, "medium": 1}.get(f.severity, 2), f.id))
    trustee = audit.fund.corporate_trustee_name or "the trustees"
    story = [P("Management letter - draft", H1), P(AI_NOTICE, NOTICE), _fund_block(audit), Spacer(1, 6),
             P(f"To the directors of {trustee}," if audit.fund.trustee_type == "corporate" else "To the trustees,"),
             P(f"During the audit of the fund for the year ended 30 June {audit.financial_year}, the following matters "
               "were identified for your attention. Some matters require further information before the audit can "
               "be completed."), Spacer(1, 4)]
    for i, f in enumerate(findings, start=1):
        story.append(P(f"{i}. {f.title} ({f.severity} priority)", H2))
        story.append(P(f.description))
        if f.suggested_procedures:
            story.append(P(f"Information requested / recommended action: {f.suggested_procedures}"))
        refs = ", ".join(c["reference"] for c in f.citations or [])
        if refs:
            story.append(P(f"Reference: {refs}", SMALL))
    if not findings:
        story.append(P("No matters are currently open."))
    story += [Spacer(1, 14), P("Yours faithfully,"), Spacer(1, 18), P(audit.auditor_name or "[Approved SMSF auditor]"),
              P(f"SAN {audit.auditor_san or '[SAN]'}", SMALL)]
    return _build(story, audit, "Draft management letter")


def working_papers(audit: models.Audit, summary: dict) -> bytes:
    wp = build_working_papers(audit, summary)
    story = [P("Audit working papers", H1), P(AI_NOTICE, NOTICE), _fund_block(audit), Spacer(1, 6),
             P(f"Prepared by: {wp['prepared_by']} on {wp['prepared_at']}. Reviewed by: ________________  "
               "Date: ________", SMALL), P("Index", H2),
             _table([["Ref", "Working paper"]] + [[p["ref"], p["title"]] for p in wp["papers"]], [16 * mm, 158 * mm]),
             PageBreak()]
    for paper in wp["papers"]:
        story += [P(f"{paper['ref']}  {paper['title']}", H2), P(f"Objective: {paper['objective']}"),
                  P("Procedures performed (automated): " + "; ".join(paper["procedures"]), SMALL)]
        if paper.get("automated_result"):
            story.append(P(f"Automated result: {paper['automated_result']}", BODY))
        rows = [["Test / item", "Result", "Detail", "Evidence"]]
        for r in paper["results"]:
            detail = r.get("summary", "") + (f" ({_money(r['amount'])})" if r.get("amount") else "")
            rows.append([r.get("title", ""), r.get("outcome", ""), detail, "\n".join(r.get("evidence", [])[:5])])
        if len(rows) > 1:
            story.append(_table(rows, [42 * mm, 26 * mm, 66 * mm, 40 * mm]))
        story += [P("Auditor conclusion: ______________________________________________   Reviewed: ______", SMALL),
                  Spacer(1, 8)]
    return _build(story, audit, "Working papers")
