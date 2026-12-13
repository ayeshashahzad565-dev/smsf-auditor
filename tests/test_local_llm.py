"""Local-only AI: the Ollama client, the loopback-address check, approved firm rules,
parallel and on-demand explanations. No network: HTTP calls are faked."""
import json

import httpx
import pytest

from smsf_auditor import models
from smsf_auditor.ai import guardrails, llm as llm_mod
from smsf_auditor.ai.llm import OfflineClient, OllamaClient, get_llm, is_local_endpoint
from smsf_auditor.config import get_settings
from smsf_auditor.db import SessionLocal
from smsf_auditor.findings import engine


@pytest.mark.parametrize("url,expected", [
    ("http://localhost:11434", True),
    ("http://127.0.0.1:11434", True),
    ("http://[::1]:11434", True),
    # Other machines are refused, even on a private network: everything runs on this Mac.
    ("http://192.168.1.20:11434", False),
    ("http://10.0.0.5:11434", False),
    ("http://100.101.102.103:11434", False),   # Tailscale
    ("http://macbook.local:11434", False),
    ("http://macbook.tail1234.ts.net:11434", False),
    ("http://8.8.8.8:11434", False),
    ("https://api.groq.com", False),
    ("not a url", False),
])
def test_local_endpoint(url, expected, monkeypatch):
    # No name lookups are made: a name that resolved to 127.0.0.1 would still be refused.
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("127.0.0.1", 0))])
    assert is_local_endpoint(url) is expected


def test_ollama_serves_client_data_only_when_local(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "ollama")
    monkeypatch.setattr(s, "ollama_base_url", "http://localhost:11434")
    client_llm = get_llm("client")
    assert isinstance(client_llm, OllamaClient) and client_llm.name == f"ollama:{s.ollama_model}"
    monkeypatch.setattr(s, "ollama_base_url", "http://8.8.8.8:11434")
    assert isinstance(get_llm("client"), OfflineClient)
    assert isinstance(get_llm("synthetic"), OfflineClient)


def test_ollama_request_shape(monkeypatch):
    sent = {}

    def fake_post(url, json=None, timeout=None, **kw):
        sent.update(url=url, body=json)
        return httpx.Response(200, json={"message": {"content": '{"doc_type": "bank_statement"}'}},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(llm_mod.httpx, "post", fake_post)
    client = OllamaClient("http://localhost:11434/", "gemma4:e4b-it-qat", 30)
    out = client.complete("classify", system="sys", json_mode=True)
    assert json.loads(out)["doc_type"] == "bank_statement"
    assert sent["url"] == "http://localhost:11434/api/chat"
    body = sent["body"]
    assert body["stream"] is False and body["format"] == "json" and body["keep_alive"]
    assert body["messages"][0] == {"role": "system", "content": "sys"}


def test_ollama_down_raises_llm_error(monkeypatch):
    def refuse(url, **kw):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(llm_mod.httpx, "post", refuse)
    with pytest.raises(llm_mod.LLMError, match="Ollama request failed"):
        OllamaClient("http://localhost:11434", "m", 5).complete("hi")


def test_rules_reach_prompt_only_once_approved(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "knowledge_dir", tmp_path)
    (tmp_path / "firm").mkdir()
    path = tmp_path / "firm" / "approved_rules.md"
    assert guardrails.approved_rules().status == "missing"
    assert guardrails.system_prompt() == guardrails.SYSTEM_PROMPT

    path.write_text("---\nstatus: draft\nversion: 0.1\n---\n# Rules\n\n1. Do not quote caps.\n")
    assert not guardrails.approved_rules().in_prompts
    assert "Do not quote caps" not in guardrails.system_prompt()

    path.write_text("---\nstatus: approved\nversion: 1.0\nreviewed_by: A. Auditor (SAN 100000000)\n"
                    "reviewed_on: 2027-01-15\n---\n# Rules\n\n1. Do not quote caps.\n")
    rules = guardrails.approved_rules()
    assert rules.in_prompts and rules.version == "1.0" and rules.reviewed_on == "2027-01-15"
    prompt = guardrails.system_prompt()
    assert prompt.startswith(guardrails.SYSTEM_PROMPT) and "version 1.0" in prompt and "Do not quote caps" in prompt


def test_shipped_rules_file_is_a_draft():
    rules = guardrails.approved_rules()
    assert rules.status == "draft" and not rules.in_prompts


class SlowFakeLLM:
    name = "fake-local"
    available = True

    def __init__(self):
        self.calls = 0

    def complete(self, prompt, system="", json_mode=False):
        self.calls += 1
        return "The test found a potential exception. The auditor may wish to obtain further evidence."


def _seeded_audit(client):
    return client.post("/demo/seed").json()


def test_on_demand_and_cached_explanations(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "explain_on_run", False)
    seeded = _seeded_audit(client)
    audit_id = seeded["audit_id"]
    findings = client.get(f"/audits/{audit_id}/findings").json()
    assert findings and all(f["ai_provider"] == "template" for f in findings)

    fake = SlowFakeLLM()
    monkeypatch.setattr(engine, "get_llm", lambda classification: fake)
    r = client.post(f"/findings/{findings[0]['id']}/explain")
    assert r.status_code == 200 and r.json()["ai_provider"] == "fake-local"
    assert fake.calls == 1

    # A re-run with explanations on asks the model only about findings it has not explained.
    monkeypatch.setattr(s, "explain_on_run", True)
    client.post(f"/audits/{audit_id}/run")
    first_round = fake.calls
    assert first_round >= 1
    client.post(f"/audits/{audit_id}/run")
    with SessionLocal() as db:
        audit = db.get(models.Audit, audit_id)
        active = [f for f in audit.findings if f.active]
    assert fake.calls == first_round  # nothing changed, nothing re-explained
    assert all(f.ai_provider in ("fake-local", "template") for f in active)


def test_explanations_run_in_parallel(monkeypatch):
    import threading
    import time

    s = get_settings()
    monkeypatch.setattr(s, "llm_concurrency", 3)
    active, peak, lock = 0, 0, threading.Lock()

    class Concurrent:
        name, available = "c", True

        def complete(self, prompt, system="", json_mode=False):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            return "A potential exception may need further evidence."

    items = [models.Finding(fingerprint=str(i), rule_id="R", module="compliance", part="B", title="t",
                            severity="low", description="d", citations=[]) for i in range(6)]
    engine.explain_findings(Concurrent(), items)
    assert peak == 3
    assert all(f.ai_provider == "c" for f in items)
