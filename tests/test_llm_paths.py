"""LLM code paths, exercised with a fake provider (no network)."""
import json

from smsf_auditor import models
from smsf_auditor.ai.tasks import explain_finding
from smsf_auditor.db import SessionLocal
from smsf_auditor.documents import ingest


class FakeLLM:
    name = "fake"
    available = True

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def complete(self, prompt, system="", json_mode=False):
        self.prompts.append((prompt, system))
        return self.reply


def test_explanation_is_screened_and_grounded():
    llm = FakeLLM("The valuation is from 2022 [SISR reg 8.02B]. The fund is compliant. "
                  "The auditor may wish to obtain a current valuation.")
    text, provider = explain_finding(llm, {"title": "Valuation", "description": "Old valuation"},
                                     [{"reference": "SISR reg 8.02B", "title": "Market value", "text": "..."}])
    assert provider == "fake"
    assert "compliant" not in text and "[SISR reg 8.02B]" in text
    prompt, system = llm.prompts[0]
    assert "Never state or imply that the fund is compliant" in system and "SISR reg 8.02B" in prompt


def test_llm_fallback_extraction_for_unrecognised_layout(client, monkeypatch):
    fund = client.post("/funds", json={"name": "Layout Test Fund"}).json()
    audit = client.post("/audits", json={"fund_id": fund["id"], "financial_year": 2026}).json()
    reply = json.dumps({"opening_balance": 100.0, "closing_balance": 50.0, "transactions": [
        {"date": "2025-08-01", "description": "ATO SUPERVISORY LEVY", "amount": -50.0, "balance": 50.0, "page": 1}]})
    monkeypatch.setattr(ingest, "get_llm", lambda classification: FakeLLM(reply))
    text = b"Some Bank\nStatement period 1 Jul 2025 - 30 Jun 2026\nOn the first of August we took fifty dollars for the levy."
    with SessionLocal() as db:
        a = db.get(models.Audit, audit["id"])
        doc = ingest.ingest(db, a, "odd_statement.txt", text, "text/plain", doc_type="bank_statement")
        assert doc.parse_method == "llm"
        assert any("checked against the document" in m for m in doc.parse_messages)
        assert [t.amount for t in a.transactions] == [-50.0]
        assert a.transactions[0].category == "tax"
