"""The model that may read fund data: a local Ollama model on this Mac, or none (offline).

Anything to do with a fund (explanations, document types, proposed figures) goes only to
Ollama at a loopback address, whatever the fund's classification. There is no cloud model
here: the cloud providers (Gemini, Groq) were removed (D2). Claude is reachable only
through ``claude_gate`` and only with released regulatory or general research material,
never fund data. The offline client makes no network calls; with it the system still runs
end to end, and findings are explained from deterministic templates.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Protocol

import httpx

from ..config import get_settings
from ..net import is_loopback_url

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    name: str
    available: bool

    def complete(self, prompt: str, system: str = "", json_mode: bool = False) -> str: ...


class OfflineClient:
    name = "offline"
    available = False

    def complete(self, prompt: str, system: str = "", json_mode: bool = False) -> str:
        raise LLMError("No LLM provider configured (LLM_PROVIDER=offline).")


class OllamaClient:
    """A model served by Ollama on this Mac (native /api/chat, loopback only)."""

    available = True
    local = True

    def __init__(self, base_url: str, model: str, timeout: float, keep_alive: str = "30m"):
        self.base_url, self.model, self.timeout, self.keep_alive = base_url.rstrip("/"), model, timeout, keep_alive
        self.name = f"ollama:{model}"

    def complete(self, prompt: str, system: str = "", json_mode: bool = False) -> str:
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        body: dict = {"model": self.model, "messages": messages, "stream": False,
                      "keep_alive": self.keep_alive, "options": {"temperature": 0.1}}
        if json_mode:
            body["format"] = "json"
        try:
            r = httpx.post(f"{self.base_url}/api/chat", json=body, timeout=self.timeout)
            r.raise_for_status()
            return r.json()["message"]["content"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise LLMError(f"Ollama request failed ({self.base_url}, model {self.model}): {exc}") from exc


def is_local_endpoint(url: str) -> bool:
    """True only when ``url`` points at this Mac (loopback). Other machines on the network,
    including Tailscale and ``.local`` names, are refused."""
    return is_loopback_url(url)


def get_llm(data_classification: str = "client") -> LLMClient:
    """The model for fund work. Local or offline for every classification: synthetic data is
    handled exactly like client data, so no habit forms of sending fund material elsewhere."""
    s = get_settings()
    provider = s.llm_provider.lower()
    if provider == "ollama":
        if not is_local_endpoint(s.ollama_base_url):
            logger.warning("OLLAMA_BASE_URL=%s is not a loopback address on this Mac; running offline.",
                           s.ollama_base_url)
            return OfflineClient()
        return OllamaClient(s.ollama_base_url, s.ollama_model, s.llm_timeout_seconds, s.ollama_keep_alive)
    if provider not in {"offline", ""}:
        logger.warning("LLM_PROVIDER=%s is not supported for fund data (ollama or offline only); running offline.",
                       provider)
    return OfflineClient()


def parse_json(text: str) -> dict:
    """Parse a JSON object from model output, tolerating code fences and stray prose."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise
