"""Where the AI meets the audit: called by the API *after* the deterministic step has committed.

The deterministic engine (tests, findings, ACR screening, document parsing) never imports
this package. What a model may do here, and nothing more:

- write the explanation text of a finding (``ai_explanation`` / ``ai_provider``);
- suggest a document type for a document the keyword rules could not place (the document
  is then parsed by the deterministic parsers, and shown as classified by AI);
- propose figures for a document the parsers could not read. The proposal is held: it
  makes no transactions, assets or reported figures, the tests do not see it, and sign-off
  is refused until the auditor accepts, corrects or rejects it (D3).

A model never sets a test outcome, a finding's existence, status, kind or severity, the
ACR screening, or an opinion.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from .. import models
from ..config import get_settings
from ..documents import classify, ingest, parsers
from ..documents.classify import DOC_TYPES
from ..findings.templates import finding_payload
from .llm import get_llm
from .tasks import classify_document, explain_finding, extract_structured


def _explain(llm, findings: list[models.Finding]) -> int:
    """Explanations from the model, several at a time (``LLM_CONCURRENCY``). Returns how many it wrote."""
    if not findings:
        return 0
    jobs = [(finding_payload(f), f.citations or []) for f in findings]
    with ThreadPoolExecutor(max_workers=max(1, get_settings().llm_concurrency)) as pool:
        results = list(pool.map(lambda job: explain_finding(llm, *job), jobs))
    written = 0
    for f, (text, provider) in zip(findings, results):
        f.ai_explanation, f.ai_provider = text, provider
        written += provider != "template"
    return written


def explain_findings(db: Session, audit: models.Audit, actor: str = "user") -> int:
    """After a test run: explain the active findings that still carry the template text."""
    llm = get_llm(audit.fund.data_classification)
    if not llm.available:
        return 0
    todo = [f for f in audit.findings if f.active and f.ai_provider == "template"]
    written = _explain(llm, todo)
    if written:
        models.log(db, audit.id, actor, "findings.explained", count=written, llm=llm.name)
    db.commit()
    return written


def explain_one(db: Session, finding: models.Finding, actor: str = "user") -> models.Finding:
    """(Re)generate one finding's explanation on request, e.g. when the auditor opens it."""
    _explain(get_llm(finding.audit.fund.data_classification), [finding])
    models.log(db, finding.audit_id, actor, "finding.explained", finding_id=finding.id, llm=finding.ai_provider)
    db.commit()
    return finding


def _text(doc: models.Document) -> str:
    return "\n".join(f"=== Page {n} ===\n{text}" for n, text in enumerate(doc.pages or [], start=1))


def after_upload(db: Session, audit: models.Audit, doc: models.Document, actor: str = "user") -> models.Document:
    """After a document is stored and parsed: a type suggestion and held figures, where needed."""
    llm = get_llm(audit.fund.data_classification)
    if not llm.available:
        return doc
    text = "\n".join(doc.pages or [])
    if doc.classification_method == "rules" and not classify.is_confident(text, doc.filename):
        suggested = classify_document(llm, text, list(DOC_TYPES))
        if suggested in DOC_TYPES and suggested not in {"unknown", doc.doc_type}:
            doc = ingest.reprocess(db, audit, doc, suggested, actor=actor, method="llm")
    if doc.parse_method == "none" and doc.doc_type in parsers.PARSERS:
        data = extract_structured(llm, doc.doc_type, _text(doc))
        if data:
            ingest.propose_extraction(db, audit, doc, data, source=llm.name, actor=actor)
            db.commit()
    db.refresh(doc)
    return doc
