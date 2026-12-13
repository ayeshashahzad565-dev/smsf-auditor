"""Golden snapshot of the synthetic Harbourview audit: the regression oracle.

Builds the demo fund in a throwaway SQLite database (offline, no AI), runs every test and
records what an auditor would see: each test outcome, every finding with its fingerprint,
severity, evidence references and citations, the ACR screening, the dashboard summary, the
working papers and the text of each PDF report. Volatile values (ids that depend on the
database, timestamps, storage paths) are removed.

    python -m tests.golden_snapshot            # print the snapshot as JSON
    python -m tests.golden_snapshot --update   # rewrite tests/golden/synthetic_audit.json

``tests/test_golden.py`` runs this in a subprocess and compares it with the stored file.
Update the stored file only in a commit whose purpose is to change the audit results,
and say so in the implementation log.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

GOLDEN = Path(__file__).resolve().parent / "golden" / "synthetic_audit.json"

VOLATILE_KEYS = {"id", "created_at", "uploaded_at", "reviewed_at", "last_run_at", "signed_off_at", "storage_path",
                 "audit_id", "fund_id", "document_id", "finding_id", "member_id", "valuation_document_id",
                 "source_document_id"}
TIMESTAMP = re.compile(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2} UTC")


def _clean(value):
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in sorted(value.items()) if k not in VOLATILE_KEYS}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, str):
        return TIMESTAMP.sub("<timestamp>", value)
    if isinstance(value, float):
        return round(value, 2)
    return value


def _pdf_text(data: bytes) -> list[str]:
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        lines = []
        for page in doc:
            lines += [TIMESTAMP.sub("<timestamp>", ln.rstrip()) for ln in page.get_text().splitlines() if ln.strip()]
    return lines


def build() -> dict:
    tmp = tempfile.mkdtemp(prefix="smsf-golden-")
    os.environ.update(DATABASE_URL=f"sqlite:///{tmp}/golden.db", STORAGE_DIR=f"{tmp}/uploads",
                      LLM_PROVIDER="offline", EXPLAIN_ON_RUN="true")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from fastapi.testclient import TestClient

    from smsf_auditor.api.main import app

    with TestClient(app) as c:
        seeded = c.post("/demo/seed").json()
        aid = seeded["audit_id"]
        get = lambda path: c.get(f"/audits/{aid}/{path}").json()  # noqa: E731
        checks = sorted(get("checks"), key=lambda x: (x["module"], x["rule_id"], x["summary"]))
        findings = sorted(get("findings?include_inactive=true"), key=lambda f: f["fingerprint"])
        for f in findings:
            f["citations"] = [x["reference"] for x in f.get("citations") or []]
        documents = sorted(({k: d[k] for k in ("filename", "doc_type", "classification_method", "page_count",
                                                "extraction_method", "parse_method", "sha256")}
                            for d in get("documents")), key=lambda d: d["filename"])
        reports = {kind: _pdf_text(c.get(f"/audits/{aid}/reports/{kind}.pdf").content)
                   for kind in ("audit-report", "acr", "management-letter", "working-papers")}
        snapshot = {
            "run": {k: seeded[k] for k in ("checks", "outcomes", "new_findings", "active_findings", "acr_screening")},
            "documents": documents,
            "checks": checks,
            "findings": findings,
            "summary": get("summary"),
            "transactions": [{k: t[k] for k in ("txn_date", "description", "amount", "balance", "category",
                                                 "counterparty", "page")} for t in get("transactions")],
            "assets": sorted(get("assets"), key=lambda a: a["name"]),
            "members": get("members"),
            "working_papers": get("working-papers"),
            "log_actions": [e["action"] for e in get("log")],
            "reports": reports,
        }
    return _clean(snapshot)


if __name__ == "__main__":
    snap = build()
    text = json.dumps(snap, indent=1, sort_keys=True, default=str) + "\n"
    if "--update" in sys.argv:
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(text)
        print(f"Wrote {GOLDEN}")
    else:
        sys.stdout.write(text)
