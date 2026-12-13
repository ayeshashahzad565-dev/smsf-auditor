"""Integrity checks: the SQLite file itself, its foreign keys, and the evidence references.

* ``database_problems`` runs ``PRAGMA integrity_check`` and ``PRAGMA foreign_key_check``.
  The API runs it at start-up and refuses to start on a failure; backups run it on the
  snapshot before encrypting.
* ``evidence_problems`` confirms that every document and page cited by a test result or an
  active finding still exists, that the stored file is present, and (optionally) that its
  SHA-256 still matches the hash recorded at upload. Sign-off is refused while any fail.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from . import models
from .storage import resolve


def database_problems(engine: Engine) -> list[str]:
    problems: list[str] = []
    with engine.connect() as conn:
        rows = [r[0] for r in conn.execute(text("PRAGMA integrity_check"))]
        if rows != ["ok"]:
            problems += [f"integrity_check: {r}" for r in rows[:20]]
        for table, rowid, parent, _fk in conn.execute(text("PRAGMA foreign_key_check")).fetchall()[:20]:
            problems.append(f"foreign_key_check: {table} row {rowid} refers to a missing row in {parent}")
    return problems


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def evidence_problems(db: Session, audit: models.Audit, verify_files: bool = True) -> list[dict]:
    docs = {d.id: d for d in audit.documents}
    problems: list[dict] = []

    def check(source: str, label: str, items: list[dict] | None) -> None:
        for e in items or []:
            doc_id = e.get("document_id")
            if doc_id is None:
                continue  # evidence from records the auditor entered, not from a document
            where = f"{source} {label}"
            doc = docs.get(doc_id)
            if doc is None:
                problems.append({"where": where, "problem": f"cites document #{doc_id} ({e.get('filename')}), "
                                                            "which no longer exists in this audit"})
                continue
            page = e.get("page")
            if page and doc.page_count and not 1 <= int(page) <= doc.page_count:
                problems.append({"where": where, "problem": f"cites page {page} of {doc.filename}, "
                                                            f"which has {doc.page_count} page(s)"})

    for c in audit.check_results:
        check("Test result", c.rule_id, c.evidence)
    for f in audit.findings:
        if f.active:
            check("Finding", f"{f.rule_id} (#{f.id})", f.evidence)
    for d in audit.documents:
        path = resolve(d.storage_path)
        if not path.is_file():
            problems.append({"where": f"Document {d.filename}", "problem": "the stored file is missing"})
        elif verify_files and file_sha256(path) != d.sha256:
            problems.append({"where": f"Document {d.filename}",
                             "problem": "the stored file no longer matches the SHA-256 recorded at upload"})
    return problems


def all_evidence_problems(db: Session, verify_files: bool = True) -> dict[int, list[dict]]:
    out = {}
    for audit in db.scalars(select(models.Audit)):
        problems = evidence_problems(db, audit, verify_files)
        if problems:
            out[audit.id] = problems
    return out
