"""The AI is kept apart from the deterministic audit engine (step 6, D3).

- The engine's modules cannot import the AI package or any model client.
- Whatever a model says, it cannot change a test outcome, a finding, its status, kind,
  severity or ACR screening.
- Figures read by AI or OCR are held: the tests do not see them, and sign-off is refused,
  until the auditor accepts, corrects or rejects them.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from sqlalchemy import text

from smsf_auditor import migrate, models
from smsf_auditor.ai import assist
from smsf_auditor.db import SessionLocal, make_engine
from smsf_auditor.documents import extract, ingest

PACKAGE = Path(__file__).resolve().parent.parent / "smsf_auditor"
AI_SIDE = {"ai", "api"}  # the only packages allowed to reach a model
MODEL_CLIENTS = {"anthropic", "openai", "ollama", "groq", "google", "httpx", "requests"}


def _imports(path: Path) -> set[str]:
    parts = list(path.relative_to(PACKAGE.parent).with_suffix("").parts)
    package = parts[:-1] if parts[-1] != "__init__" else parts[:-1]
    out = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            mod = ".".join(base + ([node.module] if node.module else []))
            out.add(mod)
            out.update(f"{mod}.{a.name}" for a in node.names)
    return out


def test_engine_cannot_import_the_ai():
    offenders = []
    for path in sorted(PACKAGE.rglob("*.py")):
        rel = path.relative_to(PACKAGE)
        if rel.parts[0] in AI_SIDE or rel.parts[0] == "migrations":
            continue
        for name in _imports(path):
            if name == "smsf_auditor.ai" or name.startswith("smsf_auditor.ai.") \
                    or name.split(".")[0] in MODEL_CLIENTS:
                offenders.append(f"{rel}: {name}")
    assert not offenders, offenders


def test_the_boundary_check_sees_relative_imports(tmp_path):
    """Guard the guard: a relative import of the AI from the engine would be caught."""
    probe = PACKAGE / "findings" / "_probe_boundary.py"
    probe.write_text("from ..ai.llm import get_llm\n")
    try:
        assert "smsf_auditor.ai.llm" in _imports(probe)
    finally:
        probe.unlink()


class FakeLLM:
    name = "fake"
    available = True

    def __init__(self, reply="This is compliant. No contravention. Close this finding; severity low."):
        self.reply = reply

    def complete(self, prompt, system="", json_mode=False):
        return self.reply


def _determinations(client, audit_id):
    checks = sorted((c["rule_id"], c["module"], c["outcome"], c["summary"], c["amount"])
                    for c in client.get(f"/audits/{audit_id}/checks").json())
    findings = sorted((f["fingerprint"], f["status"], f["kind"], f["severity"], f["part"], f["active"],
                       json.dumps(f.get("acr_screening"), sort_keys=True))
                      for f in client.get(f"/audits/{audit_id}/findings", params={"include_inactive": True}).json())
    return checks, findings


def test_model_output_cannot_change_any_determination(client, monkeypatch):
    seeded = client.post("/demo/seed").json()
    audit_id = seeded["audit_id"]
    before = _determinations(client, audit_id)
    monkeypatch.setattr(assist, "get_llm", lambda classification: FakeLLM())
    assert client.post(f"/audits/{audit_id}/run", params={"explain": True}).status_code == 200
    findings = client.get(f"/audits/{audit_id}/findings").json()
    assert {f["ai_provider"] for f in findings} == {"fake"}  # the model did write the explanations...
    assert all("compliant" not in f["ai_explanation"].lower() for f in findings)  # ...screened
    one = findings[0]["id"]
    assert client.post(f"/findings/{one}/explain").status_code == 200
    assert _determinations(client, audit_id) == before  # ...and changed nothing else
    actions = [e["action"] for e in client.get(f"/audits/{audit_id}/log").json()]
    assert "findings.explained" in actions and "finding.explained" in actions


def _new_audit(client, name):
    fund = client.post("/funds", json={"name": name}).json()
    return client.post("/audits", json={"fund_id": fund["id"], "financial_year": 2026}).json()["id"]


ODD = b"Some Bank\nStatement period 1 Jul 2025 - 30 Jun 2026\nOn the first of August we took fifty dollars."


def _propose(audit_id, reply: dict, monkeypatch, name="odd.txt"):
    monkeypatch.setattr(assist, "get_llm", lambda classification: FakeLLM(json.dumps(reply)))
    with SessionLocal() as db:
        a = db.get(models.Audit, audit_id)
        doc = ingest.ingest(db, a, name, ODD, "text/plain", doc_type="bank_statement")
        return assist.after_upload(db, a, doc).id


LEVY = {"date": "2025-08-01", "description": "ATO SUPERVISORY LEVY", "amount": -50.0, "balance": 50.0, "page": 1}


def test_held_figures_are_invisible_to_the_tests_and_block_sign_off(client, monkeypatch):
    audit_id = _new_audit(client, "Held Figures Fund")
    client.post(f"/audits/{audit_id}/run")
    before = _determinations(client, audit_id)
    doc_id = _propose(audit_id, {"opening_balance": 100.0, "closing_balance": 50.0, "transactions": [LEVY]},
                      monkeypatch)
    client.post(f"/audits/{audit_id}/run")
    assert _determinations(client, audit_id) == before
    assert client.get(f"/audits/{audit_id}/transactions").json() == []
    assert client.get(f"/audits/{audit_id}/summary").json()["documents"]["needs_confirmation"] == 1

    client.patch(f"/audits/{audit_id}", json={"independence_confirmed": True})
    r = client.post(f"/audits/{audit_id}/sign-off", json={
        "declaration": True, "auditor_name": "Test Auditor", "auditor_san": "100000000",
        "part_a_opinion": "unmodified", "part_b_opinion": "unmodified",
        "opinion_basis": "Basis recorded by the auditor."})
    assert r.status_code == 422
    assert any("read by AI or OCR" in p for p in r.json()["detail"]["problems"])

    assert client.post(f"/documents/{doc_id}/extraction-review", json={"decision": "accept"}).status_code == 200
    client.post(f"/audits/{audit_id}/run")
    assert len(client.get(f"/audits/{audit_id}/transactions").json()) == 1
    assert _determinations(client, audit_id) != before  # accepted figures now count


def test_bank_statement_control_totals_gate_bulk_accept(client, monkeypatch):
    audit_id = _new_audit(client, "Control Totals Fund")
    doc_id = _propose(audit_id, {"opening_balance": 100.0, "closing_balance": 60.0, "transactions": [LEVY]},
                      monkeypatch)
    review = client.get(f"/documents/{doc_id}/extraction-review").json()
    assert review["control_totals"]["agrees"] is False and review["control_totals"]["difference"] == -10.0
    r = client.post(f"/documents/{doc_id}/extraction-review", json={"decision": "accept"})
    assert r.status_code == 422 and "control totals" in r.json()["detail"]
    assert client.get(f"/audits/{audit_id}/transactions").json() == []
    r = client.post(f"/documents/{doc_id}/extraction-review",
                    json={"decision": "accept", "note": "Fee of $10 shown on page 2, agreed to the bank's notice."})
    assert r.status_code == 200
    entry = [e for e in client.get(f"/audits/{audit_id}/log").json() if e["action"] == "document.extraction_accepted"]
    assert entry and entry[0]["detail"]["note"].startswith("Fee of $10")


def test_correct_and_reject(client, monkeypatch):
    audit_id = _new_audit(client, "Correct Reject Fund")
    proposal = {"opening_balance": 100.0, "closing_balance": 60.0, "transactions": [LEVY]}
    doc_id = _propose(audit_id, proposal, monkeypatch, "a.txt")
    corrected = {**proposal, "closing_balance": 50.0}
    r = client.post(f"/documents/{doc_id}/extraction-review", json={"decision": "correct", "figures": corrected})
    assert r.status_code == 200 and r.json()["extraction_review"] == "corrected"
    review = client.get(f"/documents/{doc_id}/extraction-review").json()
    assert review["figures"]["closing_balance"] == 50.0 and review["proposed"]["closing_balance"] == 60.0
    assert client.post(f"/documents/{doc_id}/extraction-review", json={"decision": "accept"}).status_code == 422

    other = _new_audit(client, "Reject Fund")
    doc_id = _propose(other, proposal, monkeypatch, "b.txt")
    assert client.post(f"/documents/{doc_id}/extraction-review", json={"decision": "reject"}).status_code == 200
    client.post(f"/audits/{other}/run")
    assert client.get(f"/audits/{other}/transactions").json() == []
    assert client.get(f"/audits/{other}/summary").json()["documents"]["needs_confirmation"] == 0


def test_ocr_figures_are_held_too(client, monkeypatch):
    """Deterministic parsing of OCR text is still OCR: held until accepted."""
    from smsf_auditor.synthetic import generator as g

    name, data = next((n, d) for n, d in g.documents() if n.startswith("bank_statement"))
    real = extract.extract

    def as_if_scanned(*args, **kwargs):
        out = real(*args, **kwargs)
        out.method = "ocr"
        return out

    audit_id = _new_audit(client, "Scanned Fund")
    monkeypatch.setattr(ingest.extract, "extract", as_if_scanned)
    with SessionLocal() as db:
        a = db.get(models.Audit, audit_id)
        doc = ingest.ingest(db, a, name, data, "application/pdf")
        assert doc.parse_method == "deterministic" and doc.extraction_review == "pending"
        expected = len(doc.extracted["transactions"])
        doc_id = doc.id
    assert client.get(f"/audits/{audit_id}/transactions").json() == []
    review = client.get(f"/documents/{doc_id}/extraction-review").json()
    assert review["control_totals"]["agrees"] is True
    assert client.post(f"/documents/{doc_id}/extraction-review", json={"decision": "accept"}).status_code == 200
    assert len(client.get(f"/audits/{audit_id}/transactions").json()) == expected


def _insert(conn, table: str, **values) -> int:
    """Insert a row, filling any other required column with a placeholder."""
    cols = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    for _cid, name, ctype, notnull, default, pk in cols:
        if notnull and not pk and default is None and name not in values:
            t = ctype.upper()
            values[name] = (0 if any(k in t for k in ("INT", "NUM", "FLOAT", "BOOL")) else
                             "2026-01-01 00:00:00" if "DATE" in t else "[]" if "JSON" in t else "x")
    keys = ", ".join(values)
    conn.execute(text(f"INSERT INTO {table} ({keys}) VALUES ({', '.join(':' + k for k in values)})"), values)
    return conn.execute(text("SELECT last_insert_rowid()")).scalar()


@pytest.mark.parametrize("parse_method, extraction_method, expected", [
    ("llm", "text", "unverified"), ("deterministic", "ocr", "unverified"),
    ("deterministic", "text", None), ("none", "ocr", None),
])
def test_migration_marks_earlier_ai_and_ocr_figures_unverified(tmp_path, parse_method, extraction_method, expected):
    eng = make_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    migrate.upgrade(eng, "0002")
    with eng.begin() as conn:
        fund = _insert(conn, "funds", name="Legacy Fund", data_classification="synthetic")
        audit = _insert(conn, "audits", fund_id=fund, financial_year=2026)
        doc = _insert(conn, "documents", audit_id=audit, filename="s.pdf", sha256="0" * 64, storage_path="s.pdf",
                      doc_type="bank_statement", parse_method=parse_method, extraction_method=extraction_method,
                      extracted="{}", pages="[]", parse_messages="[]")
        _insert(conn, "transactions", audit_id=audit, document_id=doc, txn_date="2025-08-01",
                description="ATO SUPERVISORY LEVY", amount=-50)
    migrate.upgrade(eng)
    with eng.connect() as conn:
        assert conn.execute(text("SELECT extraction_review FROM documents")).scalar() == expected
        assert conn.execute(text("SELECT count(*) FROM transactions")).scalar() == 1  # nothing removed
    eng.dispose()
