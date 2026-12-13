"""Copy an existing PostgreSQL database of this app into a new SQLite file (decision D1).

Use it only if the Mac's PostgreSQL database holds audit records. It never changes the
source: it reads in a read-only transaction. It refuses to write over an existing SQLite
file, keeps every row id, and verifies the copy before declaring success.

    pip install psycopg2-binary          # only for this one-off copy
    python scripts/migrate_postgres_to_sqlite.py \\
        --source postgresql+psycopg2://$USER@localhost:5432/smsf_auditor \\
        --target data/smsf_auditor.db

Steps: create the SQLite file at the baseline schema (migration 0001, the schema the old
``create_all`` built in PostgreSQL), copy the ten tables in foreign-key order, compare row
counts and a SHA-256 of every table's content, upgrade to the current schema, compare the
audit log again, then run the integrity and foreign-key checks. A JSON report is written
next to the target. Uploaded documents stay where they are (``data/uploads``): their
paths are copied unchanged.
"""
from __future__ import annotations

import argparse
import datetime as dt
import decimal
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TABLES = ["funds", "members", "audits", "documents", "member_balances", "transactions", "assets",
          "check_results", "findings", "audit_log"]


def _norm(v):
    # SQLite returns whole-dollar amounts as int, PostgreSQL as Decimal: compare as numbers.
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float, decimal.Decimal)):
        return f"{float(v):.2f}"
    if isinstance(v, dt.datetime):
        if v.tzinfo:
            v = v.astimezone(dt.timezone.utc).replace(tzinfo=None)
        return v.isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, (dict, list)):
        return json.dumps(v, sort_keys=True, default=str)
    return v


def table_digest(conn, table) -> tuple[int, str]:
    from sqlalchemy import select

    rows = conn.execute(select(table).order_by(table.c.id)).mappings().all()
    h = hashlib.sha256()
    for r in rows:
        h.update(json.dumps({k: _norm(r[k]) for k in sorted(r.keys())}, sort_keys=True).encode())
    return len(rows), h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help="PostgreSQL URL of the existing database")
    ap.add_argument("--target", required=True, help="path of the new SQLite file (must not exist)")
    args = ap.parse_args()

    target = Path(args.target).resolve()
    if target.exists() and target.stat().st_size > 0:
        print(f"Refusing: {target} already exists. Move it aside first; nothing was changed.", file=sys.stderr)
        return 2

    import os

    os.environ["DATABASE_URL"] = f"sqlite:///{target}"
    from sqlalchemy import MetaData, create_engine, text

    from smsf_auditor import migrate
    from smsf_auditor.db import Base, make_engine
    from smsf_auditor.integrity import database_problems

    source = create_engine(args.source)
    dest = make_engine(f"sqlite:///{target}")
    report: dict = {"source": args.source.split("@")[-1], "target": str(target),
                    "started": dt.datetime.now(dt.timezone.utc).isoformat(), "tables": {}}

    with source.connect() as src:
        src.execute(text("SET TRANSACTION READ ONLY"))
        reflected = MetaData()
        reflected.reflect(bind=src)
        missing = [t for t in TABLES if t not in reflected.tables]
        if missing:
            print(f"Refusing: the source has no table(s) {', '.join(missing)}; is this the app's database?",
                  file=sys.stderr)
            return 2
        extra = sorted(set(reflected.tables) - set(TABLES) - {"alembic_version"})
        if extra:
            report["ignored_tables"] = extra

        migrate.upgrade(dest, migrate.BASELINE)
        models_meta = Base.metadata
        with dest.begin() as dst:
            for name in TABLES:
                src_t, dst_t = reflected.tables[name], models_meta.tables[name]
                cols = [c.name for c in dst_t.columns]
                if set(cols) != {c.name for c in src_t.columns}:
                    raise SystemExit(f"Column mismatch in {name}: source {sorted(c.name for c in src_t.columns)}, "
                                     f"expected {sorted(cols)}. Nothing usable was written; delete {target}.")
                rows = [dict(r) for r in src.execute(src_t.select().order_by(src_t.c.id)).mappings()]
                if rows:
                    dst.execute(dst_t.insert(), rows)

        with dest.connect() as dst:
            for name in TABLES:
                s_count, s_hash = table_digest(src, reflected.tables[name])
                d_count, d_hash = table_digest(dst, models_meta.tables[name])
                report["tables"][name] = {"rows": s_count, "sha256": s_hash, "copied_rows": d_count,
                                          "match": (s_count, s_hash) == (d_count, d_hash)}
        audit_log_before = report["tables"]["audit_log"]["sha256"]

    migrate.upgrade(dest)
    with dest.connect() as dst:
        _, after = table_digest(dst, Base.metadata.tables["audit_log"])
    report["audit_log_unchanged_by_upgrade"] = after == audit_log_before
    report["revision"] = migrate.current_revision(dest)
    report["integrity_problems"] = database_problems(dest)
    report["ok"] = (all(t["match"] for t in report["tables"].values()) and report["audit_log_unchanged_by_upgrade"]
                    and not report["integrity_problems"])
    out = target.with_suffix(".migration-report.json")
    out.write_text(json.dumps(report, indent=1))
    for name, t in report["tables"].items():
        print(f"  {name:16} {t['rows']:>7} rows  {'match' if t['match'] else 'MISMATCH'}")
    print(("OK: every table copied and verified. " if report["ok"] else "FAILED: see ") + str(out))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
