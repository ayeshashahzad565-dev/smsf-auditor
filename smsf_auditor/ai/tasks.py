"""The LLM tasks: classify, extract, explain. Each degrades gracefully without an LLM."""
from __future__ import annotations

import json
import logging

from .guardrails import screen, system_prompt
from .llm import LLMClient, LLMError, parse_json

logger = logging.getLogger(__name__)

MAX_DOC_CHARS = 24_000

EXTRACTION_SCHEMAS: dict[str, dict] = {
    "bank_statement": {
        "account_name": "string", "bsb": "string", "account_number": "string",
        "period_start": "YYYY-MM-DD", "period_end": "YYYY-MM-DD",
        "opening_balance": "number", "closing_balance": "number",
        "transactions": [{"date": "YYYY-MM-DD", "description": "string",
                          "amount": "number (positive = money in, negative = money out)",
                          "balance": "number or null", "page": "integer"}],
    },
    "investment_statement": {
        "as_at": "YYYY-MM-DD", "total_value": "number",
        "holdings": [{"code": "string", "name": "string", "units": "number", "price": "number",
                      "market_value": "number", "page": "integer"}],
    },
    "valuation_report": {
        "asset_name": "string (address or description)", "market_value": "number",
        "valuation_date": "YYYY-MM-DD", "valuer": "string", "market_rent": "number or null", "page": "integer",
    },
    "invoice": {"supplier": "string", "total": "number", "invoice_date": "YYYY-MM-DD", "billed_to": "string"},
    "investment_strategy": {"review_date": "YYYY-MM-DD", "considers_insurance": "boolean",
                            "considers_diversification": "boolean", "considers_liquidity": "boolean",
                            "considers_risk_return": "boolean"},
    "trustee_minutes": {"meeting_date": "YYYY-MM-DD", "resolutions": ["string"]},
}


def classify_document(llm: LLMClient, text: str, doc_types: list[str]) -> str | None:
    prompt = (f"Classify this document from an SMSF audit file as exactly one of: {', '.join(doc_types)}.\n"
              f'Reply as JSON: {{"doc_type": "..."}}\n\nDocument (start):\n{text[:4000]}')
    try:
        return parse_json(llm.complete(prompt, system=system_prompt(), json_mode=True)).get("doc_type")
    except (LLMError, ValueError) as exc:
        logger.info("LLM classification unavailable: %s", exc)
        return None


def extract_structured(llm: LLMClient, doc_type: str, text: str) -> dict | None:
    """Extract fields for ``doc_type`` from document text. Values not present must be null."""
    schema = EXTRACTION_SCHEMAS.get(doc_type)
    if not schema:
        return None
    prompt = (
        f"Extract data from this {doc_type.replace('_', ' ')} into JSON matching this shape:\n"
        f"{json.dumps(schema, indent=1)}\n"
        "Copy figures exactly as printed. Do not calculate, infer or fill in values that are not "
        "in the document: use null. Pages are separated by '=== Page N ==='.\n\n"
        f"{text[:MAX_DOC_CHARS]}"
    )
    try:
        return parse_json(llm.complete(prompt, system=system_prompt(), json_mode=True))
    except (LLMError, ValueError) as exc:
        logger.info("LLM extraction unavailable: %s", exc)
        return None


def explain_finding(llm: LLMClient, finding: dict, sources: list[dict]) -> tuple[str, str]:
    """Return (explanation, provider). Falls back to a template when no LLM is available."""
    if llm.available:
        src = "\n\n".join(f"[{s['reference']}] {s['title']}\n{s['text'][:1500]}" for s in sources)
        prompt = (
            "Explain this potential audit issue to the reviewing SMSF auditor in 3-6 sentences: "
            "what the test found, why it may matter under the cited provisions, and what further "
            "evidence the auditor may wish to obtain. Do not reach a conclusion.\n\n"
            f"Finding: {json.dumps(finding, default=str)}\n\nSources:\n{src}"
        )
        try:
            text, _ = screen(llm.complete(prompt, system=system_prompt()))
            if text:
                return text, llm.name
        except LLMError as exc:
            logger.info("LLM explanation unavailable, using template: %s", exc)
    return template_explanation(finding, sources), "template"


def template_explanation(finding: dict, sources: list[dict]) -> str:
    refs = ", ".join(f"[{s['reference']}]" for s in sources[:3])
    kind = finding.get("kind", "exception")
    lead = ("The automated test could not find sufficient evidence for this item."
            if kind == "insufficient_evidence" else "The automated test identified a potential exception.")
    parts = [lead, finding.get("description", "")]
    if refs:
        parts.append(f"Relevant guidance: {refs}.")
    if finding.get("next_steps"):
        parts.append("Suggested procedures: " + finding["next_steps"])
    parts.append("Whether this is a contravention, and its effect on the audit opinion, is for the approved auditor to determine.")
    return " ".join(p for p in parts if p)
