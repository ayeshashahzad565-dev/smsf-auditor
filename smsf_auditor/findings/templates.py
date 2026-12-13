"""The deterministic explanation every finding gets before (or instead of) a model's."""
from __future__ import annotations


def finding_payload(f) -> dict:
    """What an explanation is written from: the finding's own deterministic wording."""
    return {"title": f.title, "provisions": f.provisions, "description": f.description, "amount": f.amount,
            "kind": f.kind, "next_steps": f.suggested_procedures}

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
