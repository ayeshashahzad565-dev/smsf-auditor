"""The only way to Claude, and what may pass (D2, D6).

Claude receives only material the auditor has explicitly released as non-confidential:
a regulatory or general research question, or regulatory text to summarise, plus passages
from the bundled regulatory corpus (legislation and published guidance shipped with the
app). Never fund data: not documents, figures, findings, names or anything from the
database, and not "anonymised" versions of them, which are not assumed to be safe.

How that is enforced:

- This is the only module that imports the Anthropic SDK (a test checks the whole package).
  Nothing that handles fund data calls it: the engine cannot import the AI package, and
  ``assist`` uses the local model only.
- Off by default. It needs ``CLAUDE_ENABLED=true``, a model named for the task, and a
  monthly token limit. No model id or price is assumed in code.
- Each request is built locally and shown first (``preview``): the exact text, the corpus
  passages, an estimate of its size, and any problems. ``send`` rebuilds it and refuses if
  it differs from what was previewed, if the auditor has not released it, or if anything
  in it looks like client information: names from the database (funds, members, trustees,
  counterparties, assets, related parties, documents), tax file numbers, ABNs, BSBs,
  account numbers, email addresses, phone numbers, street addresses or exact dates. A
  refusal sends nothing; the text is not redacted and sent anyway.
- Per-request input and output token limits, a monthly token limit and, if prices are set,
  a monthly budget. Usage is taken from Claude's response.
- Every request, sent or refused, is written to the append-only disclosure log (exact
  payload, SHA-256, purpose, model, tokens, cost, request id) and to the audit trail.
- The answer passes the same opinion screen as local explanations.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models
from ..config import get_settings
from ..rag.knowledge import get_kb
from .guardrails import screen

PURPOSES = {"research", "summary"}
MAX_TEXT_CHARS = {"research": 2_000, "summary": 40_000}
CORPUS_PASSAGES = 6
CHARS_PER_TOKEN = 3.0  # conservative local estimate (real counts come back with the response)

SYSTEM_PROMPT = (
    "You help an Australian SMSF audit firm with general regulatory research. You are given a "
    "question or a regulatory text, and passages of Australian superannuation law and published "
    "guidance. Answer from those passages, citing them by reference in square brackets, e.g. "
    "[SISA s66]. Say plainly when the passages do not answer the question. This is general "
    "information about the law, not about any particular fund: do not speculate about a fund's "
    "circumstances, and never state whether a fund is compliant or what an audit opinion should "
    "be. Be concise. Use Australian English."
)

_PATTERNS = {
    "a tax file number or other 8-9 digit number": r"\b\d{3}[ -]?\d{3}[ -]?\d{2,3}\b",
    "an ABN": r"\b\d{2}[ -]?\d{3}[ -]?\d{3}[ -]?\d{3}\b",
    "a BSB": r"\b\d{3}-\d{3}\b",
    "an account or reference number (6 or more digits)": r"\b\d{6,}\b",
    "an email address": r"[\w.+-]+@[\w-]+\.[\w.-]+",
    "a phone number": r"(?:\+?61[ -]?|\b0)[2-478](?:[ -]?\d){8}\b",
    "a street address": (r"\b\d+[A-Za-z]?(?:/\d+)?\s+(?:[A-Z][a-z]+\s+){1,3}(?:Street|St|Road|Rd|Avenue|Ave|"
                         r"Drive|Dr|Court|Ct|Place|Pl|Lane|Ln|Crescent|Cres|Parade|Pde|Highway|Hwy|Boulevard|"
                         r"Blvd|Terrace|Tce|Way|Close)\b"),
    "an exact date": r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b",
}
_COMMON = set("""self managed super superannuation fund funds trust trustee trustees pty ltd limited the
and smsf family investment investments property properties holdings group bank account cash
australia australian member members pension retirement corporate company services unit units""".split())


class GateError(RuntimeError):
    pass


@dataclass
class Request:
    purpose: str
    model: str | None
    payload: dict
    sources: list[str]
    problems: list[str] = field(default_factory=list)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(self.payload, sort_keys=True).encode()).hexdigest()

    @property
    def estimated_input_tokens(self) -> int:
        return int(len(json.dumps(self.payload)) / CHARS_PER_TOKEN) + 1


def model_for(purpose: str) -> str | None:
    s = get_settings()
    own = {"research": s.claude_model_research, "summary": s.claude_model_summary}.get(purpose, "")
    return (own or s.claude_model or "").strip() or None


def _month_start() -> dt.datetime:
    now = dt.datetime.now(dt.timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def usage(db: Session) -> dict:
    """This calendar month (UTC): tokens and cost of requests actually sent."""
    s = get_settings()
    row = db.execute(select(func.coalesce(func.sum(models.AIDisclosure.input_tokens), 0),
                            func.coalesce(func.sum(models.AIDisclosure.output_tokens), 0),
                            func.sum(models.AIDisclosure.cost), func.count())
                     .where(models.AIDisclosure.outcome == "sent",
                            models.AIDisclosure.created_at >= _month_start())).one()
    tokens = int(row[0]) + int(row[1])
    return {"month_start": _month_start().date().isoformat(), "requests": row[3], "input_tokens": int(row[0]),
            "output_tokens": int(row[1]), "tokens": tokens, "token_limit": s.claude_monthly_token_limit,
            "cost": round(row[2], 4) if row[2] is not None else None, "budget": s.claude_monthly_budget}


def status(db: Session) -> dict:
    s = get_settings()
    problems = []
    if not s.claude_enabled:
        problems.append("Claude is off (CLAUDE_ENABLED is not true).")
    if not any(model_for(p) for p in PURPOSES):
        problems.append("No Claude model is set (CLAUDE_MODEL): choose a current model id from Anthropic.")
    if s.claude_monthly_token_limit <= 0:
        problems.append("No monthly token limit is set (CLAUDE_MONTHLY_TOKEN_LIMIT).")
    return {"enabled": not problems, "problems": problems,
            "models": {p: model_for(p) for p in sorted(PURPOSES)},
            "max_input_tokens": s.claude_max_input_tokens, "max_output_tokens": s.claude_max_output_tokens,
            "prices_set": s.claude_price_input_per_mtok is not None and s.claude_price_output_per_mtok is not None,
            "usage": usage(db)}


def _names(db: Session) -> tuple[set[str], set[str]]:
    """Names the database knows about, none of which may leave the Mac: whole names (any
    entity, asset, counterparty or document), and the distinctive words of the names of
    people and entities (funds, members, trustees, related parties: surnames, trading names)."""
    people: set[str] = set()
    things: set[str] = set()
    for fund in db.scalars(select(models.Fund)):
        people.update([fund.name, fund.corporate_trustee_name or "", *(fund.related_parties or [])])
        people.update(str(t.get("name", "")) for t in fund.trustees or [] if isinstance(t, dict))
        people.update(m.name for m in fund.members)
    people.update(db.scalars(select(models.Audit.auditor_name).distinct()))
    people.update(db.scalars(select(models.Asset.registered_owner).distinct()))
    things.update(db.scalars(select(models.Transaction.counterparty).distinct()))
    things.update(db.scalars(select(models.Asset.name).distinct()))
    for filename in db.scalars(select(models.Document.filename)):
        things.add(re.sub(r"\.[a-z0-9]+$", "", filename or "", flags=re.I).replace("_", " "))
    whole = {n.strip() for n in people | things if n and len(n.strip()) >= 4 and n.strip().lower() not in _COMMON}
    words = {w for n in people if n for w in re.findall(r"[A-Za-z][A-Za-z'’-]{3,}", n) if w.lower() not in _COMMON}
    return whole, words


def screen_text(db: Session, text: str) -> list[str]:
    """What in ``text`` looks like client information. Empty means nothing was found."""
    problems = [f"It contains {label}." for label, pattern in _PATTERNS.items() if re.search(pattern, text)]
    lowered = text.lower()
    whole, words = _names(db)
    hits = sorted({n for n in whole | words if re.search(rf"(?<![\w]){re.escape(n.lower())}(?![\w])", lowered)})
    if hits:
        problems.append(f"It contains {len(hits)} name(s) found in the audit database (e.g. a fund, member, "
                        "trustee, counterparty, asset or document). Remove them.")
    return problems


def build(db: Session, purpose: str, text: str, released: bool) -> Request:
    s = get_settings()
    text = (text or "").strip()
    problems: list[str] = []
    if purpose not in PURPOSES:
        raise GateError(f"purpose must be one of {', '.join(sorted(PURPOSES))}")
    if not text:
        problems.append("There is nothing to send.")
    if len(text) > MAX_TEXT_CHARS[purpose]:
        problems.append(f"The text is longer than {MAX_TEXT_CHARS[purpose]:,} characters.")
    if not released:
        problems.append("The auditor has not released this text as non-confidential regulatory or general "
                        "research material.")
    problems += screen_text(db, text)

    # Corpus passages: only material shipped with the app (public law and guidance), never uploads.
    passages = [c for c in get_kb().search(text, k=CORPUS_PASSAGES * 2) if c["origin"] != "uploaded"]
    passages = passages[:CORPUS_PASSAGES]
    corpus = "\n\n".join(f"[{c['reference']}] {c['title']}\n{c['text']}" for c in passages)
    ask = ("Question:\n" if purpose == "research" else "Summarise this regulatory text for an SMSF auditor, "
           "with the points that matter for SMSF audits:\n")
    content = f"<passages>\n{corpus}\n</passages>\n\n{ask}{text}" if corpus else f"{ask}{text}"
    model = model_for(purpose)
    payload = {"model": model, "max_tokens": s.claude_max_output_tokens, "system": SYSTEM_PROMPT,
               "messages": [{"role": "user", "content": content}]}
    req = Request(purpose, model, payload, [c["reference"] for c in passages], problems)
    if req.estimated_input_tokens > s.claude_max_input_tokens:
        req.problems.append(f"About {req.estimated_input_tokens:,} input tokens: more than the "
                            f"{s.claude_max_input_tokens:,} allowed per request.")
    return req


def _limits(db: Session, req: Request) -> list[str]:
    s = get_settings()
    st = status(db)
    problems = list(st["problems"]) if not st["enabled"] else []
    if req.model is None and not problems:
        problems.append(f"No Claude model is set for {req.purpose} (CLAUDE_MODEL_{req.purpose.upper()} or CLAUDE_MODEL).")
    u = st["usage"]
    worst = req.estimated_input_tokens + s.claude_max_output_tokens
    if s.claude_monthly_token_limit > 0 and u["tokens"] + worst > s.claude_monthly_token_limit:
        problems.append(f"The monthly token limit would be exceeded ({u['tokens']:,} used of "
                        f"{s.claude_monthly_token_limit:,}; this request could use up to {worst:,}).")
    cost = _cost(req.estimated_input_tokens, s.claude_max_output_tokens)
    if s.claude_monthly_budget is not None:
        if cost is None:
            problems.append("A monthly budget is set but the prices are not (CLAUDE_PRICE_INPUT_PER_MTOK, "
                            "CLAUDE_PRICE_OUTPUT_PER_MTOK).")
        elif (u["cost"] or 0) + cost > s.claude_monthly_budget:
            problems.append(f"The monthly budget would be exceeded ({u['cost'] or 0:.2f} spent of "
                            f"{s.claude_monthly_budget:.2f}).")
    return problems


def _cost(input_tokens: int, output_tokens: int) -> float | None:
    s = get_settings()
    if s.claude_price_input_per_mtok is None or s.claude_price_output_per_mtok is None:
        return None
    return round(input_tokens / 1e6 * s.claude_price_input_per_mtok
                 + output_tokens / 1e6 * s.claude_price_output_per_mtok, 6)


def preview(db: Session, purpose: str, text: str, released: bool) -> dict:
    """Exactly what would be sent, and whether it may be. Sends nothing."""
    req = build(db, purpose, text, released)
    problems = req.problems + _limits(db, req)
    return {"allowed": not problems, "problems": problems, "purpose": purpose, "model": req.model,
            "payload": req.payload, "payload_sha256": req.sha256, "sources": req.sources,
            "estimated_input_tokens": req.estimated_input_tokens,
            "max_output_tokens": get_settings().claude_max_output_tokens}


def _record(db: Session, actor: str, req: Request, outcome: str, problems: list[str], **extra) -> models.AIDisclosure:
    d = models.AIDisclosure(actor=actor, purpose=req.purpose, outcome=outcome, model=req.model,
                            payload_sha256=req.sha256, payload=req.payload, sources=req.sources, problems=problems,
                            **extra)
    db.add(d)
    models.log(db, None, actor, f"claude.{outcome}", purpose=req.purpose, model=req.model,
               payload_sha256=req.sha256, sources=req.sources, problems=problems,
               input_tokens=extra.get("input_tokens", 0), output_tokens=extra.get("output_tokens", 0),
               request_id=extra.get("request_id"))
    db.commit()
    return d


def client(http_client=None):
    """The Anthropic client. Credentials come from ANTHROPIC_API_KEY (or an ``ant auth login`` profile)."""
    import anthropic  # the only import of the SDK in this package (see tests)

    return anthropic.Anthropic(timeout=get_settings().claude_timeout_seconds, max_retries=1, http_client=http_client)


def send(db: Session, purpose: str, text: str, released: bool, previewed_sha256: str, actor: str,
         http_client=None) -> dict:
    """Send what was previewed, if it may be sent. Raises ``GateError`` (nothing sent) otherwise."""
    req = build(db, purpose, text, released)
    problems = req.problems + _limits(db, req)
    if req.sha256 != previewed_sha256:
        problems.insert(0, "The request differs from the preview: preview it again before sending.")
    if problems:
        _record(db, actor, req, "refused", problems)
        raise GateError("; ".join(problems))

    import anthropic

    try:
        message = client(http_client).messages.create(**req.payload)
    except anthropic.APIError as exc:
        _record(db, actor, req, "error", [f"{type(exc).__name__}: {exc}"],
                request_id=getattr(exc, "request_id", None))
        raise GateError(f"Claude request failed: {exc}") from exc
    used_in, used_out = message.usage.input_tokens, message.usage.output_tokens
    text_out = "".join(b.text for b in message.content if getattr(b, "type", "") == "text")
    if message.stop_reason == "refusal":
        text_out = "Claude declined to answer this request."
    answer, removed = screen(text_out)
    _record(db, actor, req, "sent", [], input_tokens=used_in, output_tokens=used_out,
            cost=_cost(used_in, used_out), request_id=getattr(message, "_request_id", None))
    return {"answer": answer, "removed_sentences": removed, "model": message.model, "sources": req.sources,
            "stop_reason": message.stop_reason, "input_tokens": used_in, "output_tokens": used_out,
            "cost": _cost(used_in, used_out), "payload_sha256": req.sha256}
