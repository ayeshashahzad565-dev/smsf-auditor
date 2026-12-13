"""Runs every test for an audit and turns exceptions into findings for review.

Re-running is safe: findings are keyed by a fingerprint (rule + item), so the auditor's
status and notes on a finding survive, and findings that no longer arise are marked
inactive rather than deleted.

Deterministic: nothing here calls a model. New or changed findings get the template
explanation; ``smsf_auditor.ai.assist`` may replace that text afterwards, and can change
nothing else (no outcome, finding, severity, status or ACR screening).
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy.orm import Session

from .. import models
from ..anomaly import detect
from ..checks import Check, build_context
from ..compliance import acr, rules
from ..documents.ingest import link_valuations
from ..financial import reconcile
from ..rag.knowledge import get_kb
from .templates import finding_payload, template_explanation


def run_audit(db: Session, audit: models.Audit, actor: str = "user") -> dict:
    """Run every test and commit the results. New or changed findings get the template
    explanation; unchanged findings keep their stored explanation."""
    link_valuations(db, audit)
    db.flush()
    db.refresh(audit)
    ctx = build_context(db, audit)
    checks: list[Check] = reconcile.run(ctx) + rules.run(ctx) + detect.run(ctx)

    db.query(models.CheckResult).filter_by(audit_id=audit.id).delete()
    for c in checks:
        db.add(models.CheckResult(audit_id=audit.id, module=c.module, rule_id=c.rule_id, title=c.title, part=c.part,
                                  provisions=c.provisions, outcome=c.outcome, summary=c.summary, amount=c.amount,
                                  details=c.details, evidence=c.evidence))

    existing = {f.fingerprint: f for f in audit.findings}
    kb = get_kb()
    raised = set()
    new_count = 0
    # An anomaly about a transaction already raised by a compliance rule adds nothing new.
    compliance_keys = {c.key for c in checks if c.module == "compliance" and c.raises_finding and c.key}
    to_raise = [c for c in checks if c.raises_finding
                and not (c.module == "anomaly" and c.key.startswith("txn") and c.key in compliance_keys)]
    for c in to_raise:
        fp = c.fingerprint
        raised.add(fp)
        f = existing.get(fp)
        changed = f is None or f.description != c.summary
        if f is None:
            f = models.Finding(fingerprint=fp, status="open")
            audit.findings.append(f)
            new_count += 1
        f.rule_id, f.module, f.part, f.title = c.rule_id, c.module, c.part, c.title
        f.severity, f.provisions, f.description = c.severity, c.provisions, c.summary
        f.kind = "insufficient_evidence" if c.outcome == "insufficient_evidence" else "exception"
        f.amount, f.evidence, f.active = c.amount, c.evidence, True
        f.suggested_procedures = c.next_steps or None
        if changed or not f.citations:
            f.citations = kb.citations_for(c.provisions, f"{c.title} {c.summary}", k=3)
        if changed or not f.ai_explanation:
            f.ai_explanation, f.ai_provider = template_explanation(finding_payload(f), f.citations or []), "template"
    for fp, f in existing.items():
        if fp not in raised:
            f.active = False
    db.flush()

    # ACR screening across the active Part B exceptions.
    active = [f for f in audit.findings if f.active]
    fund_age = None
    if audit.fund.establishment_date:
        fund_age = (ctx.fy_end - audit.fund.establishment_date).days / 365.25
    summary, per = acr.screen(
        [{"fingerprint": f.fingerprint, "part": f.part, "kind": f.kind, "provisions": f.provisions,
          "amount": f.amount, "status": f.status} for f in active],
        ctx.total_assets, fund_age, audit.prior_year_unrectified_contraventions)
    for f in active:
        f.acr_screening = per.get(f.fingerprint, {})

    audit.last_run_at = dt.datetime.now(dt.timezone.utc)
    if audit.status == "planning":
        audit.status = "fieldwork"
    counts = {o: sum(1 for c in checks if c.outcome == o) for o in
              ("exception", "insufficient_evidence", "no_exception", "not_applicable")}
    models.log(db, audit.id, actor, "audit.tests_run", checks=len(checks), new_findings=new_count, **counts)
    db.commit()
    return {"checks": len(checks), "outcomes": counts, "new_findings": new_count,
            "active_findings": sum(1 for f in audit.findings if f.active), "acr_screening": summary}
