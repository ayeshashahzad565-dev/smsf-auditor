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


def test_client_data_never_goes_to_a_cloud_llm(monkeypatch):
    """Fund data, client or synthetic, only ever reaches the local model (Gemini and Groq removed, D2)."""
    s = get_settings()
    for provider in ("groq", "gemini", "claude"):
        monkeypatch.setattr(s, "llm_provider", provider)
        assert isinstance(get_llm("client"), OfflineClient)
        assert isinstance(get_llm("synthetic"), OfflineClient)


def test_citations_lead_with_tested_provision():
    kb = get_kb()
    for prov in ("SISA s66", "SISR reg 13.18AA", "SISA s82-85", "SISR reg 1.06(9A)"):
        cites = kb.citations_for(prov, "test query")
        assert cites and cites[0]["reference"] == prov
    assert kb.by_reference("SISR reg 13.14")[0].reference.startswith("SISR reg 13.12")


def test_short_opinion_forms_are_screened():
    out, removed = screen("This is compliant. No contravention. Close this finding. "
                          "The valuation is dated 2022. Whether this is a contravention is for the auditor.")
    assert removed == 3
    assert "The valuation is dated 2022." in out and "Whether this is a contravention" in out
