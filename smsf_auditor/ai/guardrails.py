"""Guardrails on generated text.

The system must never state, or appear to state, an audit conclusion. Generated text is
screened for opinion-like statements; any sentence that contains one is replaced with a
notice that the conclusion is the approved auditor's to form.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..config import get_settings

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



@dataclass(frozen=True)
class ApprovedRules:
    """The firm's rules for AI assistance, reviewed by the registered SMSF auditor."""

    status: str = "missing"
    version: str | None = None
    reviewed_by: str | None = None
    reviewed_on: str | None = None
    text: str = ""

    @property
    def in_prompts(self) -> bool:
        return self.status == "approved" and bool(self.text)


def approved_rules_path() -> Path:
    return get_settings().knowledge_dir / "firm" / "approved_rules.md"


@lru_cache(maxsize=4)
def _load_rules(path: str, mtime_ns: int, size: int) -> ApprovedRules:
    raw = Path(path).read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    body = raw
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", raw, re.S)
    if m:
        for line in m.group(1).splitlines():
            key, _, value = line.partition(":")
            meta[key.strip().lower()] = value.strip()
        body = raw[m.end():]
    return ApprovedRules(status=meta.get("status", "draft").lower(), version=meta.get("version") or None,
                         reviewed_by=meta.get("reviewed_by") or None, reviewed_on=meta.get("reviewed_on") or None,
                         text=body.strip())


def approved_rules() -> ApprovedRules:
    path = approved_rules_path()
    if not path.exists():
        return ApprovedRules()
    st = path.stat()
    return _load_rules(str(path), st.st_mtime_ns, st.st_size)


def system_prompt() -> str:
    """The base prompt, plus the auditor-approved firm rules once they are approved."""
    rules = approved_rules()
    if not rules.in_prompts:
        return SYSTEM_PROMPT
    return (f"{SYSTEM_PROMPT}\n\nFirm rules approved by the reviewing SMSF auditor "
            f"(version {rules.version or 'unversioned'}). Follow them:\n\n{rules.text}")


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
    # Shorter forms seen from models ("This is compliant." "No contravention.").
    r"\b(is|are|was|were|remains?) (fully |now |therefore )?compliant\b",
    r"^\W*no (contraventions?|breach(es)?|issues?|exceptions?)\b",
    r"\b(close|dismiss|clear|resolve) (this|the) finding\b",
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
