"""Every service binds to 127.0.0.1 and local AI must be on this Mac (loopback only)."""
import ast
import json
import re
from pathlib import Path

import pytest

from smsf_auditor.ai.llm import OfflineClient, get_llm
from smsf_auditor.config import get_settings
from smsf_auditor.net import LOOPBACK_HOST, is_loopback_url

ROOT = Path(__file__).resolve().parent.parent
RUNNABLE = [*ROOT.glob("smsf_auditor/**/*.py"), *ROOT.glob("scripts/**/*.sh"), *ROOT.glob("scripts/*.py"),
            ROOT / "web/package.json", ROOT / "web/next.config.ts",
            ROOT / ".env.example"]


def test_loopback_host_constant():
    assert LOOPBACK_HOST == "127.0.0.1"


def test_no_wildcard_bind_anywhere():
    for path in RUNNABLE:
        if path.exists():
            assert "0.0.0.0" not in path.read_text(), f"{path.relative_to(ROOT)} binds beyond this Mac"


def test_api_entry_point_binds_loopback():
    tree = ast.parse((ROOT / "smsf_auditor/api/__main__.py").read_text())
    call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "run")
    host = next(k.value for k in call.keywords if k.arg == "host")
    assert isinstance(host, ast.Name) and host.id == "LOOPBACK_HOST"


def test_next_scripts_bind_loopback():
    scripts = json.loads((ROOT / "web/package.json").read_text())["scripts"]
    for name in ("dev", "start"):
        assert "-H 127.0.0.1" in scripts[name], name


def test_no_other_ui_server_remains():
    """The Streamlit prototype (port 8501) was retired: the web UI is the only UI server."""
    assert not (ROOT / ".streamlit").exists() and not (ROOT / "ui").exists()
    reqs = (ROOT / "requirements.txt").read_text().lower()
    assert "streamlit" not in reqs and "streamlit" not in (ROOT / "scripts/mac/start.sh").read_text()


def test_mac_scripts_bind_every_server_to_host():
    common = (ROOT / "scripts/mac/common.sh").read_text()
    assert re.search(r'^HOST="127\.0\.0\.1"$', common, re.M)
    start = (ROOT / "scripts/mac/start.sh").read_text()
    assert '--host "$HOST"' in start and '-H "$HOST"' in start
    for port in ('"$API_PORT"', '"$UI_PORT"', "11434"):
        assert re.search(rf'^assert_loopback_only "[^"]+" {re.escape(port)}$', start, re.M), port


@pytest.mark.parametrize("url", ["http://192.168.1.20:11434", "http://100.101.102.103:11434",
                                 "http://studio.local:11434", "https://ollama.example.com"])
def test_non_loopback_ollama_runs_offline(url, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "ollama")
    monkeypatch.setattr(s, "ollama_base_url", url)
    assert not is_loopback_url(url)
    assert isinstance(get_llm("client"), OfflineClient)
