"""Loopback-only networking. Every service of this app runs on this Mac and listens on
127.0.0.1; local AI endpoints must be loopback addresses too. No name lookups: only
``localhost`` and literal loopback addresses count, so DNS cannot redirect a request."""
from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

LOOPBACK_HOST = "127.0.0.1"


def is_loopback_host(host: str) -> bool:
    host = (host or "").strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def is_loopback_url(url: str) -> bool:
    """True only when ``url`` points at this machine (localhost, 127.0.0.0/8 or ::1)."""
    try:
        host = urlparse(url).hostname or ""
    except ValueError:
        return False
    return is_loopback_host(host)
