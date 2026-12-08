"""Audit working papers (ASA 230): each paper states its objective, the automated
procedures performed, the results with links to evidence, and leaves the conclusion and
review sign-off to the auditor."""
from __future__ import annotations

import datetime as dt

from .. import models

FINANCIAL_SECTIONS = [
    ("B1", "Cash and bank", "Cash at bank exists, is complete and agrees to independent bank evidence.",
     ["FIN-BANK-INTEGRITY", "FIN-BANK-COVERAGE", "FIN-CASH-REC"]),
    ("B2", "Investments", "Investments exist, are owned by the fund and are valued at market value.",
     ["FIN-INVEST-REC", "FIN-REGISTER-REC", "B-R8.02B"]),
    ("B3", "Financial statements", "The statement of financial position and operating statement are internally "
     "consistent.", ["FIN-SOFP", "FIN-SOFP-ASSETS", "FIN-SOFP-NET", "FIN-OPERATING"]),
    ("B4", "Member accounts", "Member balances are correctly rolled forward and equal net assets.",
     ["FIN-MEMBER-ROLL", "FIN-MEMBERS-NET"]),
    ("B5", "Contributions, income and benefits", "Contributions, income and benefits are complete and agree to bank.",
     ["FIN-CONTRIB-REC", "FIN-BENEFIT-REC", "FIN-RENT-REC"]),
]

OUTCOME_LABEL = {"exception": "Exception", "insufficient_evidence": "Insufficient evidence",
                 "no_exception": "No exception identified", "not_applicable": "Not applicable",
                 "not_tested": "Not tested by automation"}


def _check_rows(checks: list[models.CheckResult]) -> list[dict]:
    return [{"rule_id": c.rule_id, "title": c.title, "outcome": OUTCOME_LABEL.get(c.outcome, c.outcome),
             "summary": c.summary, "amount": c.amount,
             "evidence": [f"{e.get('filename') or 'record'}{' p.' + str(e['page']) if e.get('page') else ''}: "
                          f"{e.get('description')}" for e in c.evidence or []]} for c in checks]


def build_working_papers(audit: models.Audit, summary: dict) -> dict:
    checks = list(audit.check_results)
    prepared = (audit.last_run_at or dt.datetime.now(dt.timezone.utc)).strftime("%d/%m/%Y %H:%M UTC")
    papers = []

    fin = summary["financials"]
    papers.append({"ref": "A1", "title": "Engagement, independence and planning", "objective":
                   "Engagement accepted on appropriate terms; independence confirmed; materiality set.",
                   "procedures": ["Recorded engagement letter and representation letter status.",
                                  "Recorded auditor independence confirmation.",
                                  "Calculated performance materiality from net assets."],
                   "results": [
                       {"title": "Engagement letter received", "outcome": "Yes" if audit.engagement_letter_received else "No"},
                       {"title": "Representation letter received",
                        "outcome": "Yes" if audit.representation_letter_received else "No"},
                       {"title": "Independence confirmed by auditor",
                        "outcome": "Yes" if audit.independence_confirmed else "Not yet confirmed",
                        "summary": audit.independence_notes or ""},
                       {"title": "Performance materiality",
                        "outcome": f"{fin['performance_materiality']:,.2f} ({audit.materiality_pct:.1%} of net assets "
                                   f"{(fin['net_assets'] or 0):,.2f})"},
                   ]})
    papers.append({"ref": "A2", "title": "Documents received", "objective": "Record the evidence obtained.",
                   "procedures": ["Classified and extracted each uploaded document; recorded a SHA-256 hash for integrity."],
                   "results": [{"title": d.filename, "outcome": d.doc_type,
                                "summary": f"{d.page_count} page(s); extraction {d.extraction_method}; parse "
                                           f"{d.parse_method or 'n/a'}; sha256 {d.sha256[:16]}..."} for d in audit.documents]})

    for ref, title, objective, rule_ids in FINANCIAL_SECTIONS:
        related = [c for c in checks if c.rule_id in rule_ids]
        papers.append({"ref": ref, "title": f"Part A - {title}", "objective": objective,
                       "procedures": sorted({c.title.split(" - ")[0] for c in related}) or ["No automated test applied."],
                       "results": _check_rows(related)})

    for i, row in enumerate(summary["provision_matrix"], start=1):
        related = [c for c in checks if c.rule_id in row["tests"]]
        papers.append({"ref": f"C{i}", "title": f"Part B - {row['provision']} {row['title']}",
                       "objective": f"Evidence of compliance with {row['provision']} ({row['title'].lower()}).",
                       "procedures": sorted({c.title for c in related}) or
                       ["No automated test. Auditor to perform and document procedures (see GS 009)."],
                       "results": _check_rows(related),
                       "automated_result": OUTCOME_LABEL.get(row["automated_result"], row["automated_result"])})

    anomalies = [c for c in checks if c.module == "anomaly"]
    papers.append({"ref": "D1", "title": "Analytical review and anomaly detection",
                   "objective": "Identify unusual transactions, missing evidence and discrepancies for follow-up.",
                   "procedures": ["Robust z-score outlier test on payments", "Duplicate payment test",
                                  "Round-sum transfer test", "Year-end cut-off scan", "Related-party receipts scan",
                                  "Invoice matching for expenses", "Expected document checklist", "Expense ratio"],
                   "results": _check_rows(anomalies)})

    findings = sorted([f for f in audit.findings if f.active], key=lambda f: ({"high": 0, "medium": 1}.get(f.severity, 2), f.id))
    papers.append({"ref": "E1", "title": "Schedule of findings", "objective": "Matters for the auditor's judgement.",
                   "procedures": ["Each exception and evidence gap raised as a finding with evidence and citations."],
                   "results": [{"title": f"#{f.id} {f.title}", "outcome": f"{f.severity} / {f.status}",
                                "summary": f.description, "amount": f.amount,
                                "evidence": [c["reference"] for c in f.citations or []]} for f in findings]})
    acr = summary["acr_screening"]
    papers.append({"ref": "E2", "title": "Contravention reporting screening", "objective":
                   "Screen potential contraventions against ACR-style criteria for the auditor's consideration.",
                   "procedures": ["Applied configured screening thresholds to Part B exceptions not dismissed."],
                   "results": [{"title": "Potential contraventions (Part B exceptions)", "outcome": str(acr["candidate_count"]),
                                "summary": f"Total value {acr['total_value']:,.2f} "
                                           f"({acr['pct_of_total_assets']:.1%} of total assets)."},
                               *[{"title": "Criterion", "outcome": "Met", "summary": c} for c in acr["fund_level_criteria"]]]})
    return {"fund": audit.fund.name, "financial_year": audit.financial_year, "prepared_by": "System (automated tests)",
            "prepared_at": prepared, "reviewed_by": None, "papers": papers}
