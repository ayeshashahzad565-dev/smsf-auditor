"""Reproducible performance benchmark on the synthetic Harbourview fund (D7).

    .venv/bin/python scripts/benchmark.py              # or: scripts/mac/benchmark.sh
    .venv/bin/python scripts/benchmark.py --repeat 10 --ollama gemma4:e4b-it-qat

Everything runs in a throwaway folder (a new SQLite database, uploads and backups) with the
synthetic fund only: no real data, nothing written to the app's own data folder, and no
network except the local Ollama model if ``--ollama`` is given.

Measures, each repeated ``--repeat`` times (median and worst reported):
  database creation through the migrations; loading the demo (14 documents parsed and the
  tests run); a re-run of the tests; the audit summary; each PDF report; each Excel export;
  the integrity check; an encrypted backup and its restore drill (if ``age`` is installed);
  and, with ``--ollama``, explaining every finding with the local model.
Also records the machine (chip, cores, memory, OS, Python) and the process's peak memory.
Results print as a table and are saved to ``benchmarks/<host>-<time>.json``.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
WORK = Path(tempfile.mkdtemp(prefix="smsf-bench-"))
os.environ.update(DATABASE_URL=f"sqlite:///{WORK}/bench.db", STORAGE_DIR=str(WORK / "uploads"),
                  LLM_PROVIDER="offline", EXPLAIN_ON_RUN="false", BACKUP_DIR=str(WORK / "backups"),
                  BACKUP_CONFIG_DIR=str(WORK / "config"), BACKUP_COPY_DIRS="")

from fastapi.testclient import TestClient  # noqa: E402

from smsf_auditor import backup, models  # noqa: E402
from smsf_auditor.api.main import app  # noqa: E402
from smsf_auditor.db import SessionLocal, engine  # noqa: E402
from smsf_auditor.integrity import all_evidence_problems, database_problems  # noqa: E402

PDFS = ["audit-report", "acr", "management-letter", "working-papers"]
XLSX = ["working-papers", "findings-register", "financial-schedules"]


def machine() -> dict:
    info = {"host": platform.node().split(".")[0], "os": platform.platform(), "arch": platform.machine(),
            "cores": os.cpu_count(), "python": platform.python_version(), "chip": platform.processor() or None,
            "memory_gb": None}
    try:
        if sys.platform == "darwin":
            info["chip"] = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True,
                                          text=True).stdout.strip() or info["chip"]
            mem = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout)
            info["memory_gb"] = round(mem / 2**30, 1)
        elif Path("/proc/meminfo").exists():
            kb = int(Path("/proc/meminfo").read_text().split("\n")[0].split()[1])
            info["memory_gb"] = round(kb / 2**20, 1)
    except (OSError, ValueError):
        pass
    info["is_apple_silicon_mac"] = sys.platform == "darwin" and platform.machine() == "arm64"
    return info


def timed(fn) -> float:
    t0 = time.perf_counter()
    fn()
    return time.perf_counter() - t0


def peak_memory_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / 2**20 if sys.platform == "darwin" else peak / 2**10, 1)  # bytes on macOS, KB on Linux


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--ollama", metavar="MODEL", help="also time explanations with this local Ollama model")
    ap.add_argument("--out", type=Path, default=ROOT / "benchmarks")
    args = ap.parse_args(argv)
    times: dict[str, list[float]] = {}

    def add(name, seconds):
        times.setdefault(name, []).append(seconds)

    with TestClient(app) as c:  # start-up creates the database through the migrations
        pass
    for _ in range(args.repeat):
        fresh = WORK / "fresh.db"
        fresh.unlink(missing_ok=True)
        add("database created (migrations)", timed(lambda: subprocess.run(
            [sys.executable, "-c", "from smsf_auditor.db import make_engine; from smsf_auditor.migrate import "
             f"upgrade; upgrade(make_engine('sqlite:///{fresh}'))"], cwd=ROOT, check=True)))

    with TestClient(app) as c:
        audit_id = None
        for _ in range(args.repeat):
            t0 = time.perf_counter()
            r = c.post("/demo/seed").json()
            add("demo loaded (14 documents parsed, 42 tests)", time.perf_counter() - t0)
            audit_id = r["audit_id"]
        for _ in range(args.repeat):
            add("tests re-run", timed(lambda: c.post(f"/audits/{audit_id}/run", params={"explain": False})))
            add("audit summary", timed(lambda: c.get(f"/audits/{audit_id}/summary")))
            for k in PDFS:
                add(f"PDF: {k}", timed(lambda k=k: c.get(f"/audits/{audit_id}/reports/{k}.pdf")))
            for k in XLSX:
                add(f"Excel: {k}", timed(lambda k=k: c.get(f"/audits/{audit_id}/exports/{k}.xlsx")))

            def integrity():
                database_problems(engine)
                with SessionLocal() as db:
                    all_evidence_problems(db)
            add("integrity check (database and every evidence file)", timed(integrity))

        if shutil.which("age"):
            paths = backup.Paths.from_settings()
            key = WORK / "bench-key.txt"
            backup.init_key(paths, key, [], allow_internal=True)  # throwaway key in the temporary folder
            for _ in range(args.repeat):
                result = {}
                add("encrypted backup", timed(lambda: result.update(backup.create_backup(paths, "manual"))))
                archive = paths.backups / result["archive"]
                add("restore drill (decrypt and verify)", timed(lambda: backup.verify_backup(paths, archive, key)))

        explained = None
        if args.ollama:
            from smsf_auditor.ai import assist
            from smsf_auditor.ai.llm import OllamaClient
            from smsf_auditor.config import get_settings

            s = get_settings()
            llm = OllamaClient(s.ollama_base_url, args.ollama, timeout=600, keep_alive="5m")
            with SessionLocal() as db:
                findings = [f for f in db.get(models.Audit, audit_id).findings if f.active]
                add(f"Ollama {args.ollama}: load and first reply", timed(lambda: llm.complete("Reply with OK.")))
                add(f"Ollama {args.ollama}: explain {len(findings)} findings",
                    timed(lambda: assist._explain(llm, findings)))
                explained = sum(f.ai_provider != "template" for f in findings)

    db_file = WORK / "bench.db"
    result = {"when": dt.datetime.now().isoformat(timespec="seconds"), "machine": machine(), "repeat": args.repeat,
              "timings_seconds": {k: {"median": round(statistics.median(v), 4), "worst": round(max(v), 4), "runs": len(v)}
                                  for k, v in times.items()},
              "peak_memory_mb": peak_memory_mb(),
              "database_mb_after_runs": round(db_file.stat().st_size / 2**20, 2) if db_file.exists() else None,
              "ollama_model": args.ollama, "ollama_explained": explained}
    width = max(map(len, times))
    print(f"\n{result['machine']['chip'] or result['machine']['arch']}, {result['machine']['cores']} cores, "
          f"{result['machine']['memory_gb']} GB, {result['machine']['os']}")
    print(f"{'step'.ljust(width)}  median s  worst s")
    for k, v in result["timings_seconds"].items():
        print(f"{k.ljust(width)}  {v['median']:8.3f}  {v['worst']:7.3f}")
    print(f"peak memory {result['peak_memory_mb']} MB")
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / f"{result['machine']['host'] or 'machine'}-{dt.datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(result, indent=1))
    print(f"saved {out}")
    shutil.rmtree(WORK, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
