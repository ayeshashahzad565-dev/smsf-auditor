"""Guardrails on generated text.

The system must never state, or appear to state, an audit conclusion. Generated text is
screened for opinion-like statements; any sentence that contains one is replaced with a
notice that the conclusion is the approved auditor's to form.
"""
from __future__ import annotations

import re

SYSTEM_PROMPT = (
    "You assist an ASIC-registered approved SMSF auditor in Australia. You explain "
    "potential issues identified by deterministic tests, citing the legislation or guidance "
    "provided to you. Rules: (1) Never state or imply that the fund is compliant, that a "
    "contravention has or has not occurred, or what the audit opinion should be: those are "
    "the auditor's judgements. Use language such as 'may indicate', 'potential', 'the "
    "auditor may wish to obtain'. (2) Use only the facts and sources given; if something is "
    "not in them, say it was not provided. (3) Cite sources by their reference in square "
    "brackets, e.g. [SISA s66]. (4) Be concise and factual. Use Australian English."
)

OPINION_PATTERNS = [
    r"\b(the )?fund (is|was|remains) (fully )?compliant\b",
    r"\bin compliance with\b",
    r"\b(has|have) complied\b",
    r"\bno (contraventions?|breach(es)?) (exist|occurred|has occurred|have occurred)\b",
    r"\b(a|the) (contravention|breach) has occurred\b",
    r"\bunqualified opinion\b|\bunmodified opinion\b|\bqualified opinion\b|\badverse opinion\b",
    r"\b(we|i) (conclude|certify|opine)\b",
    r"\bthe audit (is|can be) (passed|approved|signed off)\b",
    r"\bmust be reported to the ato\b",
]
_OPINION_RE = re.compile("|".join(OPINION_PATTERNS), re.I)
REPLACEMENT = "[Removed: conclusions on compliance are for the approved SMSF auditor to form.]"


def screen(text: str) -> tuple[str, int]:
    """Return (screened text, number of sentences removed)."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    removed = 0
    out = []
    for s in sentences:
        if _OPINION_RE.search(s):
            removed += 1
            if not out or out[-1] != REPLACEMENT:
                out.append(REPLACEMENT)
        else:
            out.append(s)
    return " ".join(out), removed
