"""Document ingestion: store, extract, classify, parse, persist.

Deterministic parsers run first. If one finds nothing and an LLM is allowed for the
fund's data classification, the LLM extracts the fields instead, and the document is
marked ``parse_method="llm"`` so the UI asks the auditor to check the figures.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
from difflib import SequenceMatcher
from pathlib import Path

from sqlalchemy.orm import Session

from .. import models
from ..ai.llm import get_llm
from ..ai.tasks import extract_structured
from ..config import get_settings
from ..financial.categorise import categorise, extract_counterparty
from ..storage import record, resolve
from . import classify, extract, parsers


class DuplicateDocument(ValueError):
    pass


def jsonable(value):
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [jsonable(v) for v in value]
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    return value


def _date(value) -> dt.date | None:
    if isinstance(value, dt.date):
        return value
    return parsers.parse_date(value) if value else None


def _store(audit: models.Audit, filename: str, data: bytes, sha: str) -> Path:
    folder = get_settings().storage_dir / f"audit_{audit.id}"
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name)[-120:]
    path = folder / f"{sha[:12]}_{safe}"
    path.write_bytes(data)
    return path


def ingest(db: Session, audit: models.Audit, filename: str, data: bytes, content_type: str | None = None,
           doc_type: str | None = None, actor: str = "user") -> models.Document:
    sha = hashlib.sha256(data).hexdigest()
    if any(d.sha256 == sha for d in audit.documents):
        raise DuplicateDocument(f"'{filename}' has already been uploaded to this audit.")
    path = _store(audit, filename, data, sha)
    extracted = extract.extract(data, filename, content_type)
    llm = get_llm(audit.fund.data_classification)
    if doc_type:
        method = "manual"
    else:
        doc_type, method = classify.classify(extracted.text, filename, llm)
    doc = models.Document(audit_id=audit.id, filename=filename, content_type=content_type, sha256=sha,
                          storage_path=record(path), doc_type=doc_type, classification_method=method,
                          page_count=len(extracted.pages), extraction_method=extracted.method,
                          pages=[p.text for p in extracted.pages])
    db.add(doc)
    db.flush()
    _parse_into(db, audit, doc, extracted, llm)
    models.log(db, audit.id, actor, "document.uploaded", document_id=doc.id, filename=filename, doc_type=doc_type,
               classification=method, extraction=extracted.method, parse=doc.parse_method, sha256=sha)
    db.commit()
    db.refresh(audit)
    return doc


def reprocess(db: Session, audit: models.Audit, doc: models.Document, doc_type: str, actor: str = "user") -> models.Document:
    """Re-parse a document as ``doc_type`` (used when the auditor corrects a classification)."""
    remove_derived(db, audit, doc)
    data = resolve(doc.storage_path).read_bytes()
    extracted = extract.extract(data, doc.filename, doc.content_type)
    old = doc.doc_type
    doc.doc_type, doc.classification_method = doc_type, "manual"
    _parse_into(db, audit, doc, extracted, get_llm(audit.fund.data_classification))
    models.log(db, audit.id, actor, "document.reclassified", document_id=doc.id, old=old, new=doc_type)
    db.commit()
    db.refresh(audit)
    return doc


def remove_derived(db: Session, audit: models.Audit, doc: models.Document) -> None:
    db.query(models.Transaction).filter_by(document_id=doc.id).delete()
    db.query(models.Asset).filter_by(source_document_id=doc.id).delete()
    for a in audit.assets:
        if a.valuation_document_id == doc.id:
            a.valuation_document_id = a.valuation_value = a.valuation_date = None
    if doc.doc_type == "financial_statements":
        audit.reported_financials = {k: v for k, v in (audit.reported_financials or {}).items()
                                     if v.get("document_id") != doc.id}
        audit.financials_confirmed = False
        db.query(models.MemberBalance).filter_by(audit_id=audit.id).delete()
    db.flush()
    db.expire(audit)


def _parse_into(db, audit, doc, extracted, llm) -> None:
    result = parsers.parse(doc.doc_type, extracted)
    data, method, messages = result.data, "deterministic", list(result.messages)
    if result.empty and llm.available and doc.doc_type in parsers.PARSERS:
        text = "\n".join(f"=== Page {p.number} ===\n{p.text}" for p in extracted.pages)
        llm_data = extract_structured(llm, doc.doc_type, text)
        if llm_data:
            data, method = llm_data, "llm"
            messages.append(f"Extracted by {llm.name}; figures should be checked against the document.")
    if not data or (result.empty and method != "llm"):
        method = "none" if doc.doc_type in parsers.PARSERS else None
        if doc.doc_type in parsers.PARSERS:
            messages.append("No structured data could be extracted. Check the document or classification.")
    doc.extracted, doc.parse_method, doc.parse_messages = jsonable(data or {}), method, messages
    apply_extracted(db, audit, doc)


def apply_extracted(db: Session, audit: models.Audit, doc: models.Document) -> None:
    ex = doc.extracted or {}
    if doc.doc_type == "bank_statement":
        for t in ex.get("transactions", []):
            d = _date(t.get("date"))
            if d is None or t.get("amount") is None:
                continue
            amount = float(t["amount"])
            db.add(models.Transaction(
                audit_id=audit.id, document_id=doc.id, page=t.get("page"), txn_date=d,
                description=str(t.get("description", ""))[:500], amount=amount, balance=t.get("balance"),
                category=categorise(t.get("description", ""), amount),
                counterparty=extract_counterparty(t.get("description", "")), account_number=ex.get("account_number")))
    elif doc.doc_type == "financial_statements":
        figs = dict(audit.reported_financials or {})
        for key, item in (ex.get("figures") or {}).items():
            figs[key] = {**item, "document_id": doc.id}
        audit.reported_financials = figs
        audit.financials_confirmed = False
        _apply_members(db, audit, ex.get("members") or [])
    elif doc.doc_type == "asset_register":
        for a in ex.get("assets", []):
            fields = {k: v for k, v in a.items() if hasattr(models.Asset, k) and k not in {"id", "page"}}
            for k in parsers.DATE_FIELDS:
                if k in fields:
                    fields[k] = _date(fields[k])
            if fields.get("asset_class") not in {"cash", "listed_shares", "managed_fund", "property", "collectable",
                                                 "loan", "unlisted", "crypto", "other"}:
                fields["asset_class"] = "other"
            fields.setdefault("reported_value", 0)
            db.add(models.Asset(audit_id=audit.id, source_document_id=doc.id, **fields))
    elif doc.doc_type == "engagement_letter":
        audit.engagement_letter_received = True
    elif doc.doc_type == "representation_letter":
        audit.representation_letter_received = True
    db.flush()
    db.expire(audit)
    link_valuations(db, audit)


def _apply_members(db, audit, members: list[dict]) -> None:
    fund = audit.fund
    for m in members:
        name = m.get("name")
        if not name:
            continue
        member = next((x for x in fund.members if x.name.lower() == name.lower()), None)
        if member is None:
            member = models.Member(fund_id=fund.id, name=name)
            db.add(member)
            db.flush()
        bal = db.query(models.MemberBalance).filter_by(audit_id=audit.id, member_id=member.id).one_or_none()
        if bal is None:
            bal = models.MemberBalance(audit_id=audit.id, member_id=member.id)
            db.add(bal)
        bal.phase = "retirement" if m.get("phase") in {"retirement", "pension"} else "accumulation"
        for f in parsers.MEMBER_FIELDS.values():
            if m.get(f) is not None:
                setattr(bal, f, m[f])
        if m.get("pension_commenced"):
            bal.pension_commenced = _date(m["pension_commenced"])


def _similar(a: str, b: str) -> float:
    a, b = re.sub(r"[^a-z0-9 ]", "", a.lower()), re.sub(r"[^a-z0-9 ]", "", b.lower())
    return 1.0 if a in b or b in a else SequenceMatcher(None, a, b).ratio()


def link_valuations(db: Session, audit: models.Audit) -> None:
    """Attach each valuation report to the asset it values (best name match)."""
    vals = [d for d in audit.documents if d.doc_type == "valuation_report" and (d.extracted or {}).get("asset_name")]
    for v in vals:
        ex = v.extracted
        candidates = [a for a in audit.assets if a.asset_class in {"property", "collectable", "unlisted", "other"}]
        if not candidates:
            continue
        best = max(candidates, key=lambda a: _similar(a.name, ex["asset_name"]))
        if _similar(best.name, ex["asset_name"]) < 0.6:
            continue
        vdate = _date(ex.get("valuation_date"))
        if best.valuation_date and vdate and best.valuation_date > vdate and best.valuation_document_id:
            continue  # keep the more recent valuation
        best.valuation_document_id = v.id
        best.valuation_value = ex.get("market_value")
        best.valuation_date = vdate
        if ex.get("valuer"):
            best.valuation_source = f"Valuation report ({ex['valuer']})"
        if ex.get("market_rent") and best.market_rent is None:
            best.market_rent = ex["market_rent"]
    db.flush()
