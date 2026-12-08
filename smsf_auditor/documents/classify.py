"""Document classification: keyword rules first, LLM only when the rules are unsure."""
from __future__ import annotations

import re

DOC_TYPES: dict[str, str] = {
    "bank_statement": "Bank statement",
    "investment_statement": "Investment / holding statement",
    "financial_statements": "Financial statements",
    "asset_register": "Investment schedule / asset register",
    "valuation_report": "Valuation report",
    "investment_strategy": "Investment strategy",
    "trustee_minutes": "Trustee minutes / resolutions",
    "trustee_declaration": "ATO trustee declaration",
    "invoice": "Invoice / receipt",
    "tax_return": "SMSF annual return",
    "lease_agreement": "Lease agreement",
    "engagement_letter": "Audit engagement letter",
    "representation_letter": "Trustee representation letter",
    "member_statement": "Member statement",
    "unknown": "Unclassified",
}

# (pattern, weight). Patterns are matched case-insensitively against the first pages.
RULES: dict[str, list[tuple[str, int]]] = {
    "bank_statement": [(r"statement period", 3), (r"opening balance", 2), (r"closing balance", 2),
                       (r"\bbsb\b", 3), (r"account (number|no)", 1), (r"\bdebit\b.*\bcredit\b", 2)],
    "investment_statement": [(r"holding statement", 4), (r"portfolio (valuation|value)", 3), (r"\bunits\b", 1),
                             (r"market value", 1), (r"\bhin\b|\bsrn\b", 2), (r"unit price|last price", 2)],
    "financial_statements": [(r"statement of financial position", 4), (r"operating statement", 4),
                             (r"net assets available", 3), (r"member account", 1)],
    "asset_register": [(r"investment schedule|asset register", 5), (r"asset class", 2), (r"registered owner", 1)],
    "valuation_report": [(r"valuation report", 5), (r"date of valuation", 3), (r"valuer", 2),
                         (r"market value", 1), (r"certified practising valuer|api member", 2)],
    "investment_strategy": [(r"investment strategy", 5), (r"diversification", 2), (r"liquidity", 1),
                            (r"risk profile", 1), (r"asset allocation", 2)],
    "trustee_minutes": [(r"minutes of (a )?meeting", 5), (r"\bresolved\b", 2), (r"chairperson|chair\b", 1),
                        (r"trustee resolution", 3)],
    "trustee_declaration": [(r"trustee declaration", 5), (r"self-managed super fund trustee", 2)],
    "invoice": [(r"tax invoice", 5), (r"\binvoice (no|number)\b", 3), (r"amount due|total due", 2), (r"\bgst\b", 1)],
    "tax_return": [(r"annual return", 4), (r"self-managed superannuation fund annual return", 5),
                   (r"taxable income", 1)],
    "lease_agreement": [(r"lease agreement|residential tenancy|commercial lease", 5), (r"lessee|tenant", 2),
                        (r"lessor|landlord", 2)],
    "engagement_letter": [(r"engagement letter", 5), (r"terms of (the )?engagement", 3)],
    "representation_letter": [(r"representation letter", 5), (r"we confirm.*representations", 3)],
    "member_statement": [(r"member statement", 5), (r"preservation components", 2)],
}

CONFIDENT_SCORE = 5


def classify_by_rules(text: str, filename: str = "") -> tuple[str, int]:
    sample = (filename.replace("_", " ") + "\n" + text[:6000]).lower()
    scores = {
        doc_type: sum(w for pat, w in rules if re.search(pat, sample))
        for doc_type, rules in RULES.items()
    }
    best = max(scores, key=scores.get)
    return (best, scores[best]) if scores[best] > 0 else ("unknown", 0)


def classify(text: str, filename: str = "", llm=None) -> tuple[str, str]:
    """Return (doc_type, method). ``llm`` is an optional ``LLMClient``."""
    doc_type, score = classify_by_rules(text, filename)
    if score >= CONFIDENT_SCORE or llm is None or not llm.available:
        return doc_type, "rules"
    from ..ai.tasks import classify_document

    llm_type = classify_document(llm, text, list(DOC_TYPES))
    if llm_type in DOC_TYPES and llm_type != "unknown":
        return llm_type, "llm"
    return doc_type, "rules"
