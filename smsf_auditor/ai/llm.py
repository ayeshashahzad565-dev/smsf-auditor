"""LLM provider abstraction: a local Ollama model, Gemini, Groq, or offline.

Calls go over plain HTTP(S) (httpx), so there is no SDK to pin. The offline client makes
no network calls; with it the system still runs end to end, and findings are explained
from deterministic templates instead of generated text.

Data protection (local only): ``get_llm("client")`` returns a model only when it runs on
this machine or the firm's private network (Ollama at a loopback, private or Tailscale
address). Cloud providers (Gemini, Groq) are used for synthetic funds only; for a client
fund they are replaced by the offline client, whatever the configuration says.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import socket
from functools import lru_cache
from typing import Protocol
from urllib.parse import urlparse

import httpx

from ..config import get_settings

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


class GeminiClient:
    name = "gemini"
    available = True
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, api_key: str, model: str, timeout: float):
        self.api_key, self.model, self.timeout = api_key, model, timeout
        self.name = f"gemini:{model}"

    def complete(self, prompt: str, system: str = "", json_mode: bool = False) -> str:
        body: dict = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                      "generationConfig": {"temperature": 0.1}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        try:
            r = httpx.post(self.URL.format(model=self.model), json=body, timeout=self.timeout,
                           headers={"x-goog-api-key": self.api_key})
            r.raise_for_status()
            data = r.json()
            return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        except (httpx.HTTPError, KeyError, IndexError) as exc:
            raise LLMError(f"Gemini request failed: {exc}") from exc


class GroqClient:
    name = "groq"
    available = True
    URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, api_key: str, model: str, timeout: float):
        self.api_key, self.model, self.timeout = api_key, model, timeout
        self.name = f"groq:{model}"

    def complete(self, prompt: str, system: str = "", json_mode: bool = False) -> str:
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        body: dict = {"model": self.model, "messages": messages, "temperature": 0.1}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            r = httpx.post(self.URL, json=body, timeout=self.timeout,
                           headers={"Authorization": f"Bearer {self.api_key}"})
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError) as exc:
            raise LLMError(f"Groq request failed: {exc}") from exc


class OllamaClient:
    """A model served by Ollama on this machine or the private network (native /api/chat)."""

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


# Tailscale hands out addresses from the carrier-grade NAT range.
_TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def _is_private_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return addr.is_loopback or addr.is_private or addr.is_link_local or addr in _TAILSCALE


@lru_cache(maxsize=32)
def is_private_endpoint(url: str) -> bool:
    """True when ``url`` points at this machine or a private network, never the internet."""
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False
    if host == "localhost" or host.endswith((".local", ".ts.net")):
        return True
    try:
        return _is_private_ip(host)
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return bool(infos) and all(_is_private_ip(info[4][0]) for info in infos)


def get_llm(data_classification: str = "synthetic") -> LLMClient:
    s = get_settings()
    provider = s.llm_provider.lower()
    if provider == "ollama":
        if not is_private_endpoint(s.ollama_base_url):
            logger.warning("OLLAMA_BASE_URL=%s is not a local or private address; running offline.",
                           s.ollama_base_url)
            return OfflineClient()
        return OllamaClient(s.ollama_base_url, s.ollama_model, s.llm_timeout_seconds, s.ollama_keep_alive)
    if data_classification == "client":
        # Local only: client records never go to a cloud model.
        return OfflineClient()
    if provider == "gemini" and s.gemini_api_key:
        return GeminiClient(s.gemini_api_key, s.gemini_model, s.llm_timeout_seconds)
    if provider == "groq" and s.groq_api_key:
        return GroqClient(s.groq_api_key, s.groq_model, s.llm_timeout_seconds)
    if provider not in {"offline", ""}:
        logger.warning("LLM_PROVIDER=%s but no API key set; running offline.", provider)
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
