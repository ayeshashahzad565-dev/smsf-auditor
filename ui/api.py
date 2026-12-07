"""Thin HTTP client for the FastAPI backend."""
from __future__ import annotations

import os

import httpx
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")


class APIError(RuntimeError):
    def __init__(self, status: int, detail):
        self.status, self.detail = status, detail
        super().__init__(f"{status}: {detail}")


def _headers() -> dict:
    return {"X-User": st.session_state.get("user") or "auditor"}


def _handle(r: httpx.Response):
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise APIError(r.status_code, detail)
    if r.status_code == 204:
        return None
    ctype = r.headers.get("content-type", "")
    return r.json() if "json" in ctype else r.content


def get(path: str, **params):
    return _handle(httpx.get(f"{API_URL}{path}", params=params, headers=_headers(), timeout=60))


def post(path: str, json=None, files=None, data=None, timeout=300, **params):
    return _handle(httpx.post(f"{API_URL}{path}", json=json, files=files, data=data, params=params,
                              headers=_headers(), timeout=timeout))


def patch(path: str, json):
    return _handle(httpx.patch(f"{API_URL}{path}", json=json, headers=_headers(), timeout=60))


def put(path: str, json):
    return _handle(httpx.put(f"{API_URL}{path}", json=json, headers=_headers(), timeout=60))


def delete(path: str):
    return _handle(httpx.delete(f"{API_URL}{path}", headers=_headers(), timeout=60))
