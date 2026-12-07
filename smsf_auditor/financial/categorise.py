"""Rule-based transaction categorisation and related-party name matching.

Categories drive the reconciliation and compliance tests, so they are deterministic and
explainable: each category comes from a keyword list the auditor can read and extend.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("contribution", [r"\bsuper ?guarantee\b", r"\bsg\b", r"contribution", r"\bclearing ?house\b", r"\bsuperstream\b",
                      r"salary sacrifice", r"\bconcessional\b"]),
    ("pension_payment", [r"\bpension\b", r"\bincome stream\b", r"\babp\b"]),
    ("lump_sum_benefit", [r"lump sum", r"benefit payment", r"commutation"]),
    ("rollover", [r"rollover|roll over"]),
    ("dividend", [r"\bdividend\b", r"\bdiv\b", r"\bdrp\b", r"\bfinal div|interim div"]),
    ("interest", [r"\binterest\b", r"\bint paid\b"]),
    ("rent", [r"\brent\b", r"rental", r"\btenant\b", r"property management"]),
    ("distribution", [r"distribution", r"\bdist\b"]),
    ("tax", [r"\bato\b", r"tax office", r"\bpayg\b", r"supervisory levy", r"income tax"]),
    ("audit_fee", [r"audit"]),
    ("accounting_fee", [r"accounting|accountant|bookkeeping|administration fee|admin fee"]),
    ("insurance", [r"insurance|insurer|premium"]),
    ("investment_purchase", [r"\bbuy\b|\bpurchase\b|application|settlement.*buy|commsec.*buy"]),
    ("investment_sale", [r"\bsell\b|\bsale\b|redemption|settlement.*sell"]),
    ("property_expense", [r"council rates|water rates|strata|land tax|repairs|maintenance|plumbing|electrical"]),
    ("personal_expense", [r"woolworths|coles|aldi|qantas|virgin australia|jetstar|holiday|flight centre|netflix|"
                          r"restaurant|cafe|harvey norman|jb hi-?fi|bunnings|school fees|medical|private health|"
                          r"utilities|energy australia|origin energy|agl\b|telstra|optus|car rego|myer|david jones"]),
    ("loan", [r"\bloan\b|advance|lend"]),
    ("transfer", [r"\btransfer\b|\btfr\b|\bxfer\b|osko|payid"]),
]

INCOME_CATEGORIES = {"dividend", "interest", "rent", "distribution"}
BENEFIT_CATEGORIES = {"pension_payment", "lump_sum_benefit"}
EXPENSE_CATEGORIES = {"audit_fee", "accounting_fee", "insurance", "property_expense", "tax"}


def categorise(description: str, amount: float) -> str:
    d = description.lower()
    for category, patterns in CATEGORY_RULES:
        if any(re.search(p, d) for p in patterns):
            # Money in tagged as a benefit or expense is more likely a refund; keep it visible.
            if amount > 0 and category in BENEFIT_CATEGORIES | {"personal_expense"}:
                return "refund_or_reversal"
            if amount < 0 and category in INCOME_CATEGORIES | {"contribution"}:
                return "transfer" if category == "contribution" else category
            return category
    return "uncategorised"


def extract_counterparty(description: str) -> str:
    m = re.search(r"\b(?:to|from|tfr to|transfer to|transfer from|payment to|pmt to)\s+(.+)$", description, re.I)
    text = m.group(1) if m else description
    text = re.sub(r"\b(ref|reference|inv|invoice)\b.*$", "", text, flags=re.I)
    return re.sub(r"\s{2,}", " ", text).strip(" -:")[:200]


def _name_tokens(name: str) -> list[str]:
    return [t for t in re.findall(r"[a-z]+", name.lower()) if t not in {"mr", "mrs", "ms", "dr", "pty", "ltd", "the"}]


def match_related_party(text: str, related_names: list[str]) -> str | None:
    """Return the related name ``text`` appears to refer to, if any.

    Matches a full name, an initial plus surname ("J Chen"), or a related entity name
    (similarity >= 0.85). A shared surname alone is not enough: it is too common.
    """
    t = text.lower()
    t_tokens = _name_tokens(text)
    for name in related_names:
        tokens = _name_tokens(name)
        if not tokens:
            continue
        if len(tokens) >= 2:
            first, last = tokens[0], tokens[-1]
            if re.search(rf"\b{first}\b.*\b{last}\b", t):
                return name
            if re.search(rf"\b{first[0]}\.?\s+{last}\b", t):
                return name
        if len(tokens) >= 3 or any(w in name.lower() for w in ("pty", "trust", "ltd", "company")):
            window = " ".join(t_tokens)
            if SequenceMatcher(None, " ".join(tokens), window).ratio() >= 0.85 or " ".join(tokens) in window:
                return name
    return None
