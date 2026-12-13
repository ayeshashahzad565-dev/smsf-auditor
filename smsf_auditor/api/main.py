"""FastAPI application.

Authentication is not implemented in this MVP: the ``X-User`` header names the actor in
the audit trail. Add real authentication (e.g. OIDC) and role-based access before any
client data is loaded.
"""
from __future__ import annotations

import datetime as dt
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..ai import assist, claude_gate
from ..ai.guardrails import approved_rules
from ..ai.llm import get_llm
from ..compliance.rules import RULES
from ..config import get_settings
from ..db import engine, get_db
from ..documents import ingest as ingest_mod
from ..documents.classify import DOC_TYPES
from ..documents.extract import ocr_available
from ..findings.engine import run_audit
from ..findings.summary import audit_summary
from ..integrity import evidence_problems
from ..migrate import ensure_ready
from ..rag.knowledge import get_kb
from . import schemas as s

MAX_UPLOAD_BYTES = 25 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Creates an empty database; refuses to start on an old schema or a failed integrity check.
    ensure_ready(engine)
    get_settings().storage_dir.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title="SMSF Audit Assistant API",
    version="0.1.0",
    description="AI-assisted SMSF audit support for approved SMSF auditors. The system identifies potential "
                "issues and gathers evidence; it never forms an audit opinion.",
    lifespan=lifespan,
)


def actor(x_user: str | None = Header(default=None)) -> str:
    return x_user or "auditor"


def _audit(db: Session, audit_id: int) -> models.Audit:
    audit = db.get(models.Audit, audit_id)
    if audit is None:
        raise HTTPException(404, "Audit not found")
    return audit


def _guard_signed(audit: models.Audit) -> None:
    if audit.signed_off_at:
        raise HTTPException(409, "This audit has been signed off and is locked.")


# --------------------------------------------------------------------------- system


@app.get("/health")
def health():
    st = get_settings()
    llm = client_llm = get_llm("client")  # the same local (or offline) model for every fund
    rules = approved_rules()
    return {"status": "ok", "llm_provider": llm.name, "llm_available": llm.available,
            "llm_for_client_data": client_llm.name, "llm_concurrency": st.llm_concurrency,
            "explain_on_run": st.explain_on_run,
            "approved_rules": {"status": rules.status, "version": rules.version, "reviewed_by": rules.reviewed_by,
                               "reviewed_on": rules.reviewed_on, "in_prompts": rules.in_prompts},
            "ocr_available": ocr_available(), "rag_backend": "bm25",
            "knowledge_passages": len(get_kb().passages),
            "claude_research": {"enabled": st.claude_enabled and bool(claude_gate.model_for("research"))
                                and st.claude_monthly_token_limit > 0, "fund_data": False}}


@app.get("/system/backup-status")
def backup_status():
    """Key, activation, last backup, off-Mac copy and restore drill, with what needs attention."""
    from .. import backup

    return backup.status(backup.Paths.from_settings())


# --------------------------------------------------------------------------- Claude (research only)


@app.get("/research/status")
def research_status(db: Session = Depends(get_db)):
    """Whether Claude may be used, the model per task, limits and this month's usage."""
    return claude_gate.status(db)


@app.post("/research/preview")
def research_preview(body: s.ResearchIn, db: Session = Depends(get_db)):
    """Exactly what would be sent to Claude, and whether it may be. Sends nothing."""
    try:
        return claude_gate.preview(db, body.purpose, body.text, body.released)
    except claude_gate.GateError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/research/ask")
def research_ask(body: s.ResearchIn, db: Session = Depends(get_db), who: str = Depends(actor)):
    """Send a previewed, released research request to Claude. Refused (nothing sent) unless every check passes."""
    if not body.payload_sha256:
        raise HTTPException(422, "Preview the request first, then send it with its payload_sha256.")
    try:
        return claude_gate.send(db, body.purpose, body.text, body.released, body.payload_sha256, who)
    except claude_gate.GateError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/research/disclosures")
def research_disclosures(limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)):
    """The disclosure log: every request to Claude, sent or refused, newest first."""
    rows = db.scalars(select(models.AIDisclosure).order_by(models.AIDisclosure.id.desc()).limit(limit))
    return [{"id": d.id, "created_at": d.created_at, "actor": d.actor, "purpose": d.purpose, "outcome": d.outcome,
             "model": d.model, "payload_sha256": d.payload_sha256, "sources": d.sources, "problems": d.problems,
             "input_tokens": d.input_tokens, "output_tokens": d.output_tokens, "cost": d.cost,
             "request_id": d.request_id} for d in rows]


@app.get("/reference/doc-types")
def doc_types():
    return DOC_TYPES


@app.get("/reference/rules")
def list_rules():
    return [{"id": r.id, "title": r.title, "provisions": r.provisions, "description": r.description} for r in RULES]


# --------------------------------------------------------------------------- funds


@app.post("/funds", response_model=s.FundOut, status_code=201)
def create_fund(body: s.FundIn, db: Session = Depends(get_db), who: str = Depends(actor)):
    return _create_fund(body, db, who)


def _create_fund(body: s.FundIn, db: Session, who: str, classification: str = "client") -> models.Fund:
    data = {**body.model_dump(exclude={"members", "trustees"}), "data_classification": classification}
    fund = models.Fund(**data, trustees=[t.model_dump(mode="json") for t in body.trustees])
    fund.members = [models.Member(**m.model_dump()) for m in body.members]
    db.add(fund)
    db.flush()
    models.log(db, None, who, "fund.created", fund_id=fund.id, name=fund.name,
               classification=fund.data_classification)
    db.commit()
    db.refresh(fund)
    return fund


@app.get("/funds", response_model=list[s.FundOut])
def list_funds(db: Session = Depends(get_db)):
    return db.scalars(select(models.Fund).order_by(models.Fund.name)).all()


@app.get("/funds/{fund_id}", response_model=s.FundOut)
def get_fund(fund_id: int, db: Session = Depends(get_db)):
    fund = db.get(models.Fund, fund_id)
    if not fund:
        raise HTTPException(404, "Fund not found")
    return fund


@app.post("/funds/{fund_id}/members", response_model=s.MemberOut, status_code=201)
def add_member(fund_id: int, body: s.MemberIn, db: Session = Depends(get_db), who: str = Depends(actor)):
    if not db.get(models.Fund, fund_id):
        raise HTTPException(404, "Fund not found")
    m = models.Member(fund_id=fund_id, **body.model_dump())
    db.add(m)
    models.log(db, None, who, "member.added", fund_id=fund_id, name=m.name)
    db.commit()
    return m


@app.patch("/members/{member_id}", response_model=s.MemberOut)
def update_member(member_id: int, body: s.MemberIn, db: Session = Depends(get_db), who: str = Depends(actor)):
    m = db.get(models.Member, member_id)
    if not m:
        raise HTTPException(404, "Member not found")
    for k, v in body.model_dump().items():
        setattr(m, k, v)
    models.log(db, None, who, "member.updated", member_id=member_id)
    db.commit()
    return m


# --------------------------------------------------------------------------- audits


@app.post("/audits", response_model=s.AuditOut, status_code=201)
def create_audit(body: s.AuditIn, db: Session = Depends(get_db), who: str = Depends(actor)):
    if not db.get(models.Fund, body.fund_id):
        raise HTTPException(404, "Fund not found")
    audit = models.Audit(fund_id=body.fund_id, financial_year=body.financial_year, materiality_pct=body.materiality_pct)
    db.add(audit)
    db.flush()
    models.log(db, audit.id, who, "audit.created", fund_id=body.fund_id, financial_year=body.financial_year)
    db.commit()
    return audit


@app.get("/audits", response_model=list[s.AuditOut])
def list_audits(fund_id: int | None = None, db: Session = Depends(get_db)):
    q = select(models.Audit).order_by(models.Audit.created_at.desc())
    if fund_id:
        q = q.where(models.Audit.fund_id == fund_id)
    return db.scalars(q).all()


@app.get("/audits/{audit_id}", response_model=s.AuditOut)
def get_audit(audit_id: int, db: Session = Depends(get_db)):
    return _audit(db, audit_id)


@app.patch("/audits/{audit_id}", response_model=s.AuditOut)
def update_audit(audit_id: int, body: s.AuditPatch, db: Session = Depends(get_db), who: str = Depends(actor)):
    audit = _audit(db, audit_id)
    _guard_signed(audit)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(audit, k, v)
    models.log(db, audit.id, who, "audit.updated", **changes)
    db.commit()
    return audit


@app.put("/audits/{audit_id}/financials", response_model=s.AuditOut)
def correct_financials(audit_id: int, body: s.FinancialsPatch, db: Session = Depends(get_db),
                       who: str = Depends(actor)):
    audit = _audit(db, audit_id)
    _guard_signed(audit)
    figs = dict(audit.reported_financials or {})
    for key, value in body.figures.items():
        old = (figs.get(key) or {}).get("current")
        figs[key] = {**(figs.get(key) or {}), "current": value, "corrected_by": who}
        models.log(db, audit.id, who, "financials.corrected", key=key, old=old, new=value)
    audit.reported_financials = figs
    if body.confirm:
        audit.financials_confirmed = True
        models.log(db, audit.id, who, "financials.confirmed")
    db.commit()
    return audit


@app.post("/audits/{audit_id}/run")
def run_tests(audit_id: int, explain: bool | None = None, db: Session = Depends(get_db), who: str = Depends(actor)):
    """Run the deterministic tests (committed first), then, if ``explain`` (default
    ``EXPLAIN_ON_RUN``), let the model rewrite the explanation text of new or changed findings."""
    audit = _audit(db, audit_id)
    _guard_signed(audit)
    result = run_audit(db, audit, actor=who)
    if get_settings().explain_on_run if explain is None else explain:
        assist.explain_findings(db, audit, actor=who)
    return result


@app.get("/audits/{audit_id}/summary")
def summary(audit_id: int, db: Session = Depends(get_db)):
    return audit_summary(_audit(db, audit_id))


@app.get("/audits/{audit_id}/checks", response_model=list[s.CheckOut])
def checks(audit_id: int, module: str | None = None, outcome: str | None = None, db: Session = Depends(get_db)):
    items = _audit(db, audit_id).check_results
    return [c for c in items if (not module or c.module == module) and (not outcome or c.outcome == outcome)]


@app.get("/audits/{audit_id}/findings", response_model=list[s.FindingOut])
def findings(audit_id: int, include_inactive: bool = False, db: Session = Depends(get_db)):
    order = {"high": 0, "medium": 1, "low": 2}
    items = [f for f in _audit(db, audit_id).findings if include_inactive or f.active]
    return sorted(items, key=lambda f: (order.get(f.severity, 3), f.part, f.rule_id))


@app.patch("/findings/{finding_id}", response_model=s.FindingOut)
def review_finding(finding_id: int, body: s.FindingReview, db: Session = Depends(get_db), who: str = Depends(actor)):
    f = db.get(models.Finding, finding_id)
    if not f:
        raise HTTPException(404, "Finding not found")
    _guard_signed(f.audit)
    old = f.status
    f.status = body.status
    if body.auditor_notes is not None:
        f.auditor_notes = body.auditor_notes
    if body.severity:
        f.severity = body.severity
    f.reviewed_by, f.reviewed_at = who, dt.datetime.now(dt.timezone.utc)
    models.log(db, f.audit_id, who, "finding.reviewed", finding_id=f.id, rule_id=f.rule_id, old=old, new=f.status,
               notes=body.auditor_notes)
    db.commit()
    return f


@app.post("/findings/{finding_id}/explain", response_model=s.FindingOut)
def explain(finding_id: int, db: Session = Depends(get_db), who: str = Depends(actor)):
    """Ask the model for (a fresh) explanation of one finding."""
    f = db.get(models.Finding, finding_id)
    if not f:
        raise HTTPException(404, "Finding not found")
    _guard_signed(f.audit)
    return assist.explain_one(db, f, actor=who)


@app.get("/audits/{audit_id}/transactions", response_model=list[s.TransactionOut])
def transactions(audit_id: int, db: Session = Depends(get_db)):
    return sorted(_audit(db, audit_id).transactions, key=lambda t: (t.txn_date, t.id))


@app.patch("/transactions/{txn_id}", response_model=s.TransactionOut)
def recategorise(txn_id: int, body: s.TransactionPatch, db: Session = Depends(get_db), who: str = Depends(actor)):
    t = db.get(models.Transaction, txn_id)
    if not t:
        raise HTTPException(404, "Transaction not found")
    models.log(db, t.audit_id, who, "transaction.recategorised", txn_id=t.id, old=t.category, new=body.category)
    t.category = body.category
    db.commit()
    return t


@app.get("/audits/{audit_id}/assets", response_model=list[s.AssetOut])
def assets(audit_id: int, db: Session = Depends(get_db)):
    return _audit(db, audit_id).assets


@app.patch("/assets/{asset_id}", response_model=s.AssetOut)
def update_asset(asset_id: int, body: s.AssetPatch, db: Session = Depends(get_db), who: str = Depends(actor)):
    a = db.get(models.Asset, asset_id)
    if not a:
        raise HTTPException(404, "Asset not found")
    _guard_signed(a.audit)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(a, k, v)
    models.log(db, a.audit_id, who, "asset.updated", asset_id=a.id, **changes)
    db.commit()
    return a


@app.get("/audits/{audit_id}/members")
def member_balances(audit_id: int, db: Session = Depends(get_db)):
    audit = _audit(db, audit_id)
    out = []
    for m in audit.fund.members:
        b = next((x for x in audit.member_balances if x.member_id == m.id), None)
        out.append({"member": s.MemberOut.model_validate(m).model_dump(mode="json"),
                    "balance": {c.name: getattr(b, c.name) for c in models.MemberBalance.__table__.columns} if b else None})
    return out


@app.get("/audits/{audit_id}/log", response_model=list[s.LogOut])
def audit_log(audit_id: int, db: Session = Depends(get_db)):
    q = select(models.AuditLogEntry).where(models.AuditLogEntry.audit_id == audit_id).order_by(models.AuditLogEntry.id)
    return db.scalars(q).all()


@app.get("/audits/{audit_id}/integrity")
def integrity(audit_id: int, db: Session = Depends(get_db)):
    """Every document and page cited by a test result or active finding still exists, and each
    stored file still matches the SHA-256 recorded at upload."""
    problems = evidence_problems(db, _audit(db, audit_id))
    return {"ok": not problems, "problems": problems}


@app.post("/audits/{audit_id}/sign-off", response_model=s.AuditOut)
def sign_off(audit_id: int, body: s.SignOffIn, db: Session = Depends(get_db), who: str = Depends(actor)):
    """Record the approved auditor's own opinions. The system checks readiness; it does not choose the opinion."""
    audit = _audit(db, audit_id)
    _guard_signed(audit)
    problems = []
    if not body.declaration:
        problems.append("The auditor declaration must be accepted.")
    if not audit.independence_confirmed:
        problems.append("Independence has not been confirmed for this engagement.")
    if not audit.last_run_at:
        problems.append("Automated tests have not been run.")
    elif audit.documents and max(d.uploaded_at for d in audit.documents).replace(tzinfo=dt.timezone.utc) > \
            audit.last_run_at.replace(tzinfo=dt.timezone.utc):
        problems.append("Documents were uploaded after the last test run; re-run the tests.")
    open_high = [f for f in audit.findings if f.active and f.status == "open" and f.severity == "high"]
    if open_high:
        problems.append(f"{len(open_high)} high-severity finding(s) have not been reviewed.")
    if not audit.financials_confirmed:
        problems.append("Extracted financial statement figures have not been confirmed.")
    held = [d for d in audit.documents if d.extraction_review in ingest_mod.AWAITING_REVIEW]
    if held:
        problems.append(f"{len(held)} document(s) have figures read by AI or OCR that the auditor has not yet "
                        "accepted, corrected or rejected (Documents).")
    broken = evidence_problems(db, audit)
    if broken:
        problems.append(f"{len(broken)} evidence reference(s) are broken (see Integrity); re-run the tests or "
                        "restore the missing documents.")
    if problems:
        raise HTTPException(422, {"message": "Audit is not ready for sign-off.", "problems": problems})
    audit.auditor_name, audit.auditor_san = body.auditor_name, body.auditor_san
    audit.part_a_opinion, audit.part_b_opinion = body.part_a_opinion, body.part_b_opinion
    audit.opinion_basis = body.opinion_basis
    audit.signed_off_by, audit.signed_off_at = body.auditor_name, dt.datetime.now(dt.timezone.utc)
    audit.status = "signed_off"
    models.log(db, audit.id, who, "audit.signed_off", auditor=body.auditor_name, san=body.auditor_san,
               part_a=body.part_a_opinion, part_b=body.part_b_opinion)
    db.commit()
    return audit


# --------------------------------------------------------------------------- documents


@app.post("/audits/{audit_id}/documents", response_model=s.DocumentOut, status_code=201)
async def upload(audit_id: int, file: UploadFile = File(...), doc_type: str | None = Form(default=None),
                 db: Session = Depends(get_db), who: str = Depends(actor)):
    audit = _audit(db, audit_id)
    _guard_signed(audit)
    if doc_type and doc_type not in DOC_TYPES:
        raise HTTPException(422, f"Unknown doc_type. Use one of: {', '.join(DOC_TYPES)}")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File too large (25 MB limit).")
    try:
        doc = ingest_mod.ingest(db, audit, file.filename or "upload", data, file.content_type, doc_type, actor=who)
    except ingest_mod.DuplicateDocument as exc:
        raise HTTPException(409, str(exc)) from exc
    return assist.after_upload(db, audit, doc, actor=who)


@app.get("/audits/{audit_id}/documents", response_model=list[s.DocumentOut])
def list_documents(audit_id: int, db: Session = Depends(get_db)):
    return _audit(db, audit_id).documents


@app.get("/documents/{doc_id}", response_model=s.DocumentDetail)
def get_document(doc_id: int, db: Session = Depends(get_db)):
    d = db.get(models.Document, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    return d


@app.get("/documents/{doc_id}/file")
def document_file(doc_id: int, db: Session = Depends(get_db)):
    from ..storage import resolve

    d = db.get(models.Document, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    return Response(resolve(d.storage_path).read_bytes(), media_type=d.content_type or "application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{d.filename}"'})


@app.post("/documents/{doc_id}/reclassify", response_model=s.DocumentOut)
def reclassify(doc_id: int, body: s.ReclassifyIn, db: Session = Depends(get_db), who: str = Depends(actor)):
    d = db.get(models.Document, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    if body.doc_type not in DOC_TYPES:
        raise HTTPException(422, "Unknown doc_type")
    _guard_signed(d.audit)
    doc = ingest_mod.reprocess(db, d.audit, d, body.doc_type, actor=who)
    return assist.after_upload(db, d.audit, doc, actor=who)


@app.get("/documents/{doc_id}/extraction-review", response_model=s.ExtractionReviewOut)
def extraction_review(doc_id: int, db: Session = Depends(get_db)):
    """Figures read by AI or OCR, as proposed, with the bank statement control totals."""
    d = db.get(models.Document, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    return {"document_id": d.id, "status": d.extraction_review, "parse_method": d.parse_method,
            "extraction_method": d.extraction_method, "figures": d.extracted or {},
            "proposed": d.extraction_proposed, "control_totals": ingest_mod.control_totals(d),
            "reviewed_by": d.extraction_reviewed_by, "reviewed_at": d.extraction_reviewed_at,
            "note": d.extraction_review_note}


@app.post("/documents/{doc_id}/extraction-review", response_model=s.DocumentOut)
def review_extraction(doc_id: int, body: s.ExtractionReviewIn, db: Session = Depends(get_db),
                      who: str = Depends(actor)):
    """Accept, correct or reject figures read by AI or OCR. Recorded in the audit trail."""
    d = db.get(models.Document, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    _guard_signed(d.audit)
    try:
        return ingest_mod.review_extraction(db, d.audit, d, body.decision, who, body.figures, body.note)
    except ingest_mod.ReviewError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int, db: Session = Depends(get_db), who: str = Depends(actor)):
    d = db.get(models.Document, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    audit = d.audit
    _guard_signed(audit)
    ingest_mod.remove_derived(db, audit, d)
    models.log(db, audit.id, who, "document.deleted", document_id=d.id, filename=d.filename, sha256=d.sha256)
    db.delete(d)
    db.commit()


# --------------------------------------------------------------------------- reports


REPORT_KINDS = {
    "audit-report": "draft_audit_report",
    "acr": "draft_acr",
    "management-letter": "draft_management_letter",
    "working-papers": "working_papers",
}


@app.get("/audits/{audit_id}/reports/{kind}.pdf")
def report(audit_id: int, kind: str, db: Session = Depends(get_db), who: str = Depends(actor)):
    from ..reporting import pdf

    if kind not in REPORT_KINDS:
        raise HTTPException(404, f"Unknown report. Use one of: {', '.join(REPORT_KINDS)}")
    audit = _audit(db, audit_id)
    content = getattr(pdf, REPORT_KINDS[kind])(audit, audit_summary(audit))
    models.log(db, audit.id, who, "report.generated", kind=kind)
    db.commit()
    name = f"{kind}_{audit.fund.name.replace(' ', '_')}_FY{audit.financial_year}.pdf"
    return Response(content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/audits/{audit_id}/exports/{kind}.xlsx")
def excel_export(audit_id: int, kind: str, db: Session = Depends(get_db), who: str = Depends(actor)):
    """Working papers, findings register or financial schedules as an Excel workbook (values as at the last run)."""
    import hashlib

    from ..reporting import excel

    if kind not in excel.KINDS:
        raise HTTPException(404, f"Unknown export. Use one of: {', '.join(excel.KINDS)}")
    audit = _audit(db, audit_id)
    content = excel.export(kind, audit, audit_summary(audit))
    models.log(db, audit.id, who, "export.generated", kind=kind, format="xlsx",
               sha256=hashlib.sha256(content).hexdigest())
    db.commit()
    name = f"{kind}_{audit.fund.name.replace(' ', '_')}_FY{audit.financial_year}.xlsx"
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/audits/{audit_id}/working-papers")
def working_papers_json(audit_id: int, db: Session = Depends(get_db)):
    from ..workpapers.generator import build_working_papers

    audit = _audit(db, audit_id)
    return build_working_papers(audit, audit_summary(audit))


# --------------------------------------------------------------------------- knowledge base


@app.get("/knowledge/search")
def kb_search(q: str = Query(min_length=2), k: int = 5):
    return get_kb().search(q, k=k)


@app.post("/knowledge/documents", status_code=201)
async def kb_add(file: UploadFile = File(...), who: str = Depends(actor), db: Session = Depends(get_db)):
    data = await file.read()
    name = file.filename or "document"
    if name.lower().endswith(".pdf"):
        from ..documents.extract import extract_pdf

        text = extract_pdf(data).text
    else:
        text = data.decode("utf-8", errors="replace")
    added = get_kb().add_document(name, text)
    models.log(db, None, who, "knowledge.added", filename=name, passages=added)
    db.commit()
    return {"filename": name, "passages_added": added}


# --------------------------------------------------------------------------- demo


@app.post("/demo/seed")
def seed_demo(db: Session = Depends(get_db), who: str = Depends(actor)):
    """Create the synthetic Harbourview fund, upload its documents and run the tests."""
    from ..synthetic import generator as g

    fields = {k: v for k, v in g.FUND.items() if k != "data_classification"}
    fund = _create_fund(s.FundIn(**fields, members=[s.MemberIn(**m) for m in g.MEMBERS]), db, who,
                        classification=g.FUND["data_classification"])
    audit = create_audit(s.AuditIn(fund_id=fund.id, financial_year=g.FY), db, who)
    for name, data in g.documents():
        doc = ingest_mod.ingest(db, audit, name, data, "application/pdf", actor=who)
        assist.after_upload(db, audit, doc, actor=who)
    result = run_audit(db, audit, actor=who)
    if get_settings().explain_on_run:
        assist.explain_findings(db, audit, actor=who)
    return {"fund_id": fund.id, "audit_id": audit.id, **result}
