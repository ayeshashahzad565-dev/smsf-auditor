"""Claude: released regulatory research only, through one gate (step 7, D2, D6).

Every test here uses a fake HTTP transport inside the Anthropic SDK: nothing leaves the machine,
and the exact request Claude would have received is inspected.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import anthropic
import httpx2
import pytest
from sqlalchemy import text

from smsf_auditor import models
from smsf_auditor.ai import claude_gate as gate
from smsf_auditor.ai.llm import OfflineClient, get_llm
from smsf_auditor.config import get_settings
from smsf_auditor.db import SessionLocal

PACKAGE = Path(__file__).resolve().parent.parent / "smsf_auditor"
CLEAN = "Under SISA s66, when may an SMSF acquire an asset from a related party of the fund?"


class FakeClaude:
    """Records each request; answers like the Messages API."""

    def __init__(self, reply="The fund is compliant. A related-party acquisition is generally prohibited "
                             "unless an exception applies [SISA s66]."):
        self.requests: list[dict] = []
        self.reply = reply

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        return httpx2.Response(200, headers={"request-id": "req_test_123"}, json={
            "id": "msg_test", "type": "message", "role": "assistant", "model": self.requests[-1]["model"],
            "content": [{"type": "text", "text": self.reply}], "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 1234, "output_tokens": 56}})


@pytest.fixture
def claude(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "claude_enabled", True)
    monkeypatch.setattr(s, "claude_model", "test-model")
    monkeypatch.setattr(s, "claude_monthly_token_limit", 10_000_000)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    fake = FakeClaude()
    real_client = gate.client
    monkeypatch.setattr(gate, "client", lambda http_client=None: real_client(
        anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(fake.handler))))
    return fake


def _ask(client, text_, released=True, purpose="research"):
    p = client.post("/research/preview", json={"purpose": purpose, "text": text_, "released": released}).json()
    r = client.post("/research/ask", json={"purpose": purpose, "text": text_, "released": released,
                                           "payload_sha256": p["payload_sha256"]})
    return p, r


def test_only_the_gate_imports_the_anthropic_sdk():
    importers = []
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            if any(n.split(".")[0] == "anthropic" for n in names):
                importers.append(path.relative_to(PACKAGE).as_posix())
    assert set(importers) == {"ai/claude_gate.py"}


def test_fund_work_never_uses_a_cloud_model(monkeypatch):
    s = get_settings()
    for provider in ("claude", "anthropic", "gemini", "groq", "openai"):
        monkeypatch.setattr(s, "llm_provider", provider)
        assert isinstance(get_llm("client"), OfflineClient)
        assert isinstance(get_llm("synthetic"), OfflineClient)
    assert not hasattr(s, "gemini_api_key") and not hasattr(s, "groq_api_key")


def test_off_until_enabled_with_a_model_and_a_limit(client, demo):
    st = client.get("/research/status").json()
    assert st["enabled"] is False and len(st["problems"]) == 3
    p, r = _ask(client, CLEAN)
    assert p["allowed"] is False and r.status_code == 422
    with SessionLocal() as db:
        last = db.query(models.AIDisclosure).order_by(models.AIDisclosure.id.desc()).first()
        assert last.outcome == "refused" and last.input_tokens == 0


@pytest.mark.parametrize("question, problem", [
    ("What are Margaret Chen's options for a pension under SISR reg 1.06?", "name(s) found in the audit database"),
    ("Does the Chen family need a new investment strategy?", "name(s) found in the audit database"),
    ("Is Harbourview Family Super Fund allowed to lend to members?", "name(s) found in the audit database"),
    ("What does a member with TFN 123 456 782 need to report?", "tax file number"),
    ("Which ABN rules apply to 51 824 753 556?", "ABN"),
    ("Pay to BSB 062-000 account 12345678?", "BSB"),
    ("Email the trustee at someone@example.com about s66", "email address"),
    ("Call 0412 345 678 about the valuation", "phone number"),
    ("Is the property at 12 Smith Street a business real property?", "street address"),
    ("Was the contribution on 01/07/2025 within the cap?", "exact date"),
])
def test_client_information_is_refused_and_nothing_is_sent(client, demo, claude, question, problem):
    p, r = _ask(client, question)
    assert p["allowed"] is False and any(problem in x for x in p["problems"]), p["problems"]
    assert r.status_code == 422
    assert claude.requests == []


def test_text_must_be_released_and_match_the_preview(client, demo, claude):
    p, r = _ask(client, CLEAN, released=False)
    assert r.status_code == 422 and "not released" in r.text
    r = client.post("/research/ask", json={"text": CLEAN, "released": True, "payload_sha256": "0" * 64})
    assert r.status_code == 422 and "differs from the preview" in r.text
    assert claude.requests == []


def test_a_released_question_is_sent_exactly_as_previewed(client, demo, claude):
    p, r = _ask(client, CLEAN)
    assert p["allowed"] is True, p["problems"]
    assert r.status_code == 200, r.text
    assert len(claude.requests) == 1
    sent = claude.requests[0]
    assert sent == {"model": "test-model", "max_tokens": p["payload"]["max_tokens"], "system": p["payload"]["system"],
                    "messages": p["payload"]["messages"]}
    body = json.dumps(sent).lower()
    with SessionLocal() as db:
        whole, words = gate._names(db)
        # A name may appear only where it is an ordinary word of the bundled public corpus
        # ("safe harbour", "held on trust"), never from the database.
        corpus = " ".join(f.read_text() for f in (PACKAGE.parent / "knowledge").glob("*.md")).lower()
        assert not [n for n in whole | words if n.lower() in body and n.lower() not in corpus]
        descriptions = [d for (d,) in db.execute(text("SELECT DISTINCT description FROM transactions"))]
        pages = [pg for (ps,) in db.execute(text("SELECT pages FROM documents")) for pg in json.loads(ps)]
    assert descriptions and not [d for d in descriptions if d.lower() in body]
    assert pages and not [pg for pg in pages if pg.strip() and pg.strip().lower()[:80] in body]
    assert "sisa s66" in body  # the corpus passage on the question

    out = r.json()
    assert "compliant" not in out["answer"] and "[SISA s66]" in out["answer"]  # opinion screen applied
    assert (out["input_tokens"], out["output_tokens"]) == (1234, 56)
    with SessionLocal() as db:
        d = db.query(models.AIDisclosure).order_by(models.AIDisclosure.id.desc()).first()
        assert (d.outcome, d.model, d.request_id, d.payload_sha256) == ("sent", "test-model", "req_test_123",
                                                                         p["payload_sha256"])
        assert d.payload == p["payload"] and d.cost is None  # no prices set: tokens only
    disclosures = client.get("/research/disclosures").json()
    assert disclosures[0]["outcome"] == "sent" and disclosures[0]["request_id"] == "req_test_123"
    assert client.get("/research/status").json()["usage"]["tokens"] >= 1290
    with SessionLocal() as db:
        entry = db.query(models.AuditLogEntry).filter_by(action="claude.sent").order_by(models.AuditLogEntry.id.desc()).first()
        assert entry.detail["payload_sha256"] == p["payload_sha256"]


def test_uploaded_knowledge_is_never_sent(client, demo, claude):
    client.post("/knowledge/documents", files={"file": ("firm_memo.txt", b"QUOKKAZEBRA internal memo on s66 "
                                                                         b"practice at the firm.", "text/plain")})
    p, r = _ask(client, "What does QUOKKAZEBRA say about SISA s66 acquisitions?")
    assert r.status_code == 200, r.text
    assert "internal memo" not in json.dumps(claude.requests[-1])


def test_monthly_token_limit_and_budget(client, demo, claude, monkeypatch):
    s = get_settings()
    used = client.get("/research/status").json()["usage"]["tokens"]
    monkeypatch.setattr(s, "claude_monthly_token_limit", used + 100)
    p, r = _ask(client, CLEAN)
    assert r.status_code == 422 and "monthly token limit" in r.text
    monkeypatch.setattr(s, "claude_monthly_token_limit", 10_000_000)
    monkeypatch.setattr(s, "claude_monthly_budget", 0.0001)
    p, r = _ask(client, CLEAN)
    assert r.status_code == 422 and "prices are not" in r.text
    monkeypatch.setattr(s, "claude_price_input_per_mtok", 1.0)
    monkeypatch.setattr(s, "claude_price_output_per_mtok", 5.0)
    p, r = _ask(client, CLEAN)
    assert r.status_code == 422 and "monthly budget" in r.text
    monkeypatch.setattr(s, "claude_monthly_budget", 100.0)
    p, r = _ask(client, CLEAN)
    assert r.status_code == 200 and r.json()["cost"] == pytest.approx(1234 / 1e6 * 1 + 56 / 1e6 * 5)
    assert len(claude.requests) == 1


def test_per_request_input_limit(client, demo, claude, monkeypatch):
    monkeypatch.setattr(get_settings(), "claude_max_input_tokens", 50)
    p, r = _ask(client, CLEAN)
    assert r.status_code == 422 and "allowed per request" in r.text and claude.requests == []


def test_the_disclosure_log_is_append_only(client, demo):
    _ask(client, CLEAN)
    with SessionLocal() as db:
        with pytest.raises(Exception, match="append-only"):
            db.execute(text("UPDATE ai_disclosures SET outcome = 'sent'"))
        db.rollback()
        with pytest.raises(Exception, match="append-only"):
            db.execute(text("DELETE FROM ai_disclosures"))
        db.rollback()


def test_new_funds_are_client_data(client, demo):
    assert client.post("/funds", json={"name": "New Fund"}).json()["data_classification"] == "client"
    r = client.post("/funds", json={"name": "Labelled Fund", "data_classification": "synthetic"})
    assert r.status_code == 422
    funds = {f["id"]: f for f in client.get("/funds").json()}
    assert funds[demo["fund_id"]]["data_classification"] == "synthetic"  # only the generator makes these
