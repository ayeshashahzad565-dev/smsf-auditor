"""Compare local Ollama models on the synthetic Harbourview fund: speed and guardrail hits.

Run on the Mac with Ollama started (scripts/mac/start.sh) and the models pulled:

    .venv/bin/python scripts/benchmark_llm.py gemma4:e4b-it-qat gemma4:e2b

It builds the demo fund in a throwaway SQLite database (no real data, nothing written to
your audit database), then asks each model to explain every finding and to classify three
documents. Results print as a table and are saved to benchmarks/.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_tmp = tempfile.mkdtemp(prefix="smsf-bench-")
os.environ.update(DATABASE_URL=f"sqlite:///{_tmp}/bench.db", STORAGE_DIR=f"{_tmp}/uploads",
                  LLM_PROVIDER="offline", EXPLAIN_ON_RUN="false")

from fastapi.testclient import TestClient  # noqa: E402

from smsf_auditor import models  # noqa: E402
from smsf_auditor.ai.guardrails import REPLACEMENT  # noqa: E402
from smsf_auditor.ai.llm import LLMError, OllamaClient  # noqa: E402
from smsf_auditor.ai.tasks import classify_document, explain_finding  # noqa: E402
from smsf_auditor.api.main import app  # noqa: E402
from smsf_auditor.config import get_settings  # noqa: E402
from smsf_auditor.db import SessionLocal  # noqa: E402
from smsf_auditor.documents.classify import DOC_TYPES  # noqa: E402
from smsf_auditor.findings.templates import finding_payload as _payload  # noqa: E402


def demo_material():
    with TestClient(app) as client:
        audit_id = client.post("/demo/seed").json()["audit_id"]
    with SessionLocal() as db:
        audit = db.get(models.Audit, audit_id)
        findings = [(_payload(f), f.citations or []) for f in audit.findings if f.active]
        docs = [(d.doc_type, "\n".join(d.pages or [])) for d in audit.documents if d.doc_type][:3]
    return findings, docs


def bench(model: str, findings, docs, base_url: str) -> dict:
    llm = OllamaClient(base_url, model, timeout=300)
    t0 = time.perf_counter()
    try:
        llm.complete("Reply with OK.")
    except LLMError as exc:
        return {"model": model, "error": str(exc)}
    load = time.perf_counter() - t0

    times, removed, words = [], 0, []
    for payload, cites in findings:
        t = time.perf_counter()
        text, provider = explain_finding(llm, payload, cites)
        times.append(time.perf_counter() - t)
        if provider == "template":
            return {"model": model, "error": "fell back to the template (model error)"}
        removed += text.count(REPLACEMENT)
        words.append(len(text.split()))
    correct = sum(classify_document(llm, text, list(DOC_TYPES)) == expected for expected, text in docs)
    return {"model": model, "load_s": load, "median_s": statistics.median(times), "max_s": max(times),
            "total_s": sum(times), "findings": len(times), "avg_words": statistics.mean(words),
            "guardrail_removals": removed, "classified": f"{correct}/{len(docs)}"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("models", nargs="*", default=[get_settings().ollama_model])
    ap.add_argument("--base-url", default="http://localhost:11434")
    args = ap.parse_args()

    print("Building the synthetic demo fund...")
    findings, docs = demo_material()
    print(f"{len(findings)} findings, {len(docs)} documents to classify.\n")
    rows = []
    for model in args.models:
        print(f"Benchmarking {model}...")
        rows.append(bench(model, findings, docs, args.base_url))

    lines = ["| Model | First call incl. load (s) | Median per explanation (s) | Slowest (s) | "
             "All explanations (s) | Avg words | Guardrail removals | Classified |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['model']} | error: {r['error']} | | | | | | |")
        else:
            lines.append(f"| {r['model']} | {r['load_s']:.1f} | {r['median_s']:.1f} | {r['max_s']:.1f} | "
                         f"{r['total_s']:.0f} | {r['avg_words']:.0f} | {r['guardrail_removals']} | {r['classified']} |")
    report = "\n".join(lines)
    print("\n" + report)
    out = ROOT / "benchmarks" / f"llm-{dt.datetime.now():%Y%m%d-%H%M}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(f"# Local model benchmark, {dt.datetime.now():%d %b %Y %H:%M}\n\n"
                   f"Synthetic Harbourview fund: {len(findings)} findings, {len(docs)} documents.\n"
                   "Guardrail removals = sentences stripped for stating a conclusion (fewer is better).\n\n"
                   f"{report}\n")
    print(f"\nSaved to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
