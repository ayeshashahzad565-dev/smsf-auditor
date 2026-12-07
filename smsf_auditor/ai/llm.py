"""LLM provider abstraction: Gemini, Groq, or offline.

Calls go over plain HTTPS (httpx), so there is no SDK to pin. The offline client makes
no network calls; with it the system still runs end to end, and findings are explained
from deterministic templates instead of generated text.

Data protection: ``get_llm(data_classification="client")`` returns the offline client
unless ``LLM_APPROVED_FOR_CLIENT_DATA`` is set, so real client records do not leave the
system by default.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Protocol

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


def get_llm(data_classification: str = "synthetic") -> LLMClient:
    s = get_settings()
    if data_classification == "client" and not s.llm_approved_for_client_data:
        return OfflineClient()
    provider = s.llm_provider.lower()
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
