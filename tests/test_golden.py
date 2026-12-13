"""Regression oracle: the synthetic audit must reproduce the snapshot recorded before the
architecture simplification (tests/golden/synthetic_audit.json). Runs in a subprocess so it
gets its own fresh database."""
import difflib
import json
import subprocess
import sys
from pathlib import Path

from tests.golden_snapshot import GOLDEN

ROOT = Path(__file__).resolve().parent.parent


def test_synthetic_audit_matches_golden_snapshot():
    out = subprocess.run([sys.executable, "-W", "ignore", "-m", "tests.golden_snapshot"], cwd=ROOT,
                         capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-3000:]
    expected = json.loads(GOLDEN.read_text())
    actual = json.loads(out.stdout)
    if actual != expected:
        a = json.dumps(expected, indent=1, sort_keys=True).splitlines()
        b = json.dumps(actual, indent=1, sort_keys=True).splitlines()
        diff = "\n".join(list(difflib.unified_diff(a, b, "golden", "now", lineterm="", n=2))[:120])
        raise AssertionError(f"The synthetic audit no longer matches the golden snapshot:\n{diff}")
