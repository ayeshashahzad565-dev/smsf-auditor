from smsf_auditor.ai.guardrails import REPLACEMENT, screen
from smsf_auditor.ai.llm import OfflineClient, get_llm
from smsf_auditor.config import get_settings
from smsf_auditor.rag.knowledge import get_kb


def test_guardrails_remove_opinions():
    text = ("The valuation is four years old. Therefore the fund is compliant with reg 8.02B. "
            "An unqualified opinion is appropriate. The auditor may wish to obtain a current valuation.")
    out, removed = screen(text)
    assert removed == 2
    assert "compliant" not in out and "unqualified" not in out
    assert REPLACEMENT in out and "may wish to obtain" in out


def test_client_data_never_goes_to_external_llm(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "groq")
    monkeypatch.setattr(s, "groq_api_key", "test-key")
    monkeypatch.setattr(s, "llm_approved_for_client_data", False)
    assert isinstance(get_llm("client"), OfflineClient)
    assert get_llm("synthetic").name.startswith("groq")


def test_citations_lead_with_tested_provision():
    kb = get_kb()
    for prov in ("SISA s66", "SISR reg 13.18AA", "SISA s82-85", "SISR reg 1.06(9A)"):
        cites = kb.citations_for(prov, "test query")
        assert cites and cites[0]["reference"] == prov
    assert kb.by_reference("SISR reg 13.14")[0].reference.startswith("SISR reg 13.12")
