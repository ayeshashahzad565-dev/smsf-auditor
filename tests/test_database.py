"""SQLite hardening: connection settings, migrations, the append-only audit trail, foreign
keys, adoption of a pre-migration database, start-up refusals and evidence references."""
import datetime as dt

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError, IntegrityError

from smsf_auditor import migrate, models
from smsf_auditor.db import SessionLocal, UnsupportedDatabase, engine, make_engine
from smsf_auditor.storage import resolve


@pytest.fixture
def fresh(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path}/t.db")
    yield eng
    eng.dispose()


def test_connection_settings():
    with engine.connect() as conn:
        pragma = lambda name: conn.execute(text(f"PRAGMA {name}")).scalar()  # noqa: E731
        assert pragma("foreign_keys") == 1
        assert pragma("journal_mode") == "wal"
        assert pragma("synchronous") == 2  # FULL
        assert pragma("busy_timeout") == 5000


def test_only_sqlite_is_accepted():
    with pytest.raises(UnsupportedDatabase, match="SQLite is the only database"):
        make_engine("postgresql+psycopg2://user@localhost:5432/smsf_auditor")


def test_migrations_match_the_models(fresh):
    migrate.upgrade(fresh)
    assert migrate.state(fresh) == "current"
    assert migrate.schema_differences(fresh) == []


def test_migrations_downgrade_and_upgrade_again(fresh):
    migrate.upgrade(fresh)
    migrate._run(fresh, migrate.command.downgrade, "base")
    assert migrate.state(fresh) == "behind"
    migrate.upgrade(fresh)
    assert migrate.schema_differences(fresh) == []


def test_ensure_ready_creates_an_empty_database(fresh):
    assert migrate.ensure_ready(fresh) == "empty"
    assert migrate.state(fresh) == "current"


def test_ensure_ready_refuses_old_new_and_premigration_databases(fresh):
    migrate.upgrade(fresh, "0001")
    with pytest.raises(migrate.DatabaseNotReady, match="needs"):
        migrate.ensure_ready(fresh)
    migrate.upgrade(fresh)
    with fresh.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = '9999'"))
    with pytest.raises(migrate.DatabaseNotReady, match="newer than this code"):
        migrate.ensure_ready(fresh)
    with fresh.begin() as conn:
        conn.execute(text("DROP TABLE alembic_version"))
    with pytest.raises(migrate.DatabaseNotReady, match="before migrations"):
        migrate.ensure_ready(fresh)


def _legacy(eng):
    """A database as the old create_all left it: the baseline schema, no alembic_version."""
    migrate.upgrade(eng, "0001")
    with eng.begin() as conn:
        conn.execute(text("DROP TABLE alembic_version"))
        conn.execute(text("INSERT INTO funds (id, name, trustee_type, trustees, related_parties, "
                          "data_classification, created_at) VALUES (1, 'F', 'individual', '[]', '[]', "
                          "'synthetic', '2026-01-01')"))
        conn.execute(text("INSERT INTO audit_log (id, audit_id, actor, action, detail, created_at) "
                          "VALUES (1, NULL, 'a', 'fund.created', '{}', '2026-01-01')"))


def test_adopt_a_premigration_database_keeps_its_rows(fresh):
    _legacy(fresh)
    assert migrate.state(fresh) == "legacy"
    migrate.adopt(fresh)
    assert migrate.state(fresh) == "current" and migrate.schema_differences(fresh) == []
    with fresh.connect() as conn:
        assert conn.execute(text("SELECT name FROM funds")).scalar() == "F"
        assert conn.execute(text("SELECT action FROM audit_log")).scalar() == "fund.created"


def test_adopt_refuses_a_schema_that_differs(fresh):
    _legacy(fresh)
    with fresh.begin() as conn:
        conn.execute(text("ALTER TABLE funds ADD COLUMN surprise TEXT"))
    with pytest.raises(migrate.DatabaseNotReady, match="funds"):
        migrate.adopt(fresh)
    assert migrate.state(fresh) == "legacy"


def test_audit_trail_is_append_only(client, demo):
    with SessionLocal() as db:
        entry = models.AuditLogEntry(audit_id=demo["audit_id"], actor="t", action="test.entry", detail={})
        db.add(entry)
        db.commit()
        entry_id = entry.id
    with engine.connect() as conn:
        with pytest.raises(DatabaseError, match="append-only"):
            conn.execute(text("UPDATE audit_log SET action = 'x' WHERE id = :i"), {"i": entry_id})
        conn.rollback()
        with pytest.raises(DatabaseError, match="append-only"):
            conn.execute(text("DELETE FROM audit_log WHERE id = :i"), {"i": entry_id})
        conn.rollback()


def test_an_audit_with_history_cannot_be_deleted(client, demo):
    with engine.connect() as conn:
        with pytest.raises(IntegrityError):
            conn.execute(text("DELETE FROM audits WHERE id = :i"), {"i": demo["audit_id"]})
        conn.rollback()


def test_foreign_keys_are_enforced():
    with SessionLocal() as db:
        db.add(models.Transaction(audit_id=999_999, txn_date=dt.date(2026, 1, 1), description="x", amount=1.0))
        with pytest.raises(IntegrityError):
            db.commit()


def test_every_document_can_be_deleted_and_history_stays(client):
    seeded = client.post("/demo/seed").json()
    aid = seeded["audit_id"]
    docs = client.get(f"/audits/{aid}/documents").json()
    for d in docs:
        assert client.delete(f"/documents/{d['id']}").status_code == 204, d["filename"]
    assert client.get(f"/audits/{aid}/documents").json() == []
    assert client.post(f"/audits/{aid}/run").status_code == 200
    actions = [e["action"] for e in client.get(f"/audits/{aid}/log").json()]
    assert actions.count("document.uploaded") == len(docs) and actions.count("document.deleted") == len(docs)


def test_evidence_references_are_checked(client):
    seeded = client.post("/demo/seed").json()
    aid = seeded["audit_id"]
    assert client.get(f"/audits/{aid}/integrity").json() == {"ok": True, "problems": []}

    docs = {d["filename"]: d for d in client.get(f"/audits/{aid}/documents").json()}
    # A stored file that changes after upload is caught by its SHA-256.
    with SessionLocal() as db:
        path = resolve(db.get(models.Document, docs["invoice_strata.pdf"]["id"]).storage_path)
    path.write_bytes(path.read_bytes() + b"\n%tampered")
    # A cited document deleted after the last run leaves dangling references.
    assert client.delete(f"/documents/{docs['bank_statement_FY2026.pdf']['id']}").status_code == 204

    report = client.get(f"/audits/{aid}/integrity").json()
    problems = " | ".join(f"{p['where']}: {p['problem']}" for p in report["problems"])
    assert not report["ok"]
    assert "bank_statement_FY2026.pdf), which no longer exists" in problems
    assert "invoice_strata.pdf: the stored file no longer matches" in problems

    body = {"auditor_name": "Test Auditor", "auditor_san": "100000001", "part_a_opinion": "qualified",
            "part_b_opinion": "qualified", "opinion_basis": "Basis recorded by the auditor.", "declaration": True}
    r = client.post(f"/audits/{aid}/sign-off", json=body)
    assert r.status_code == 422 and "evidence reference" in " ".join(r.json()["detail"]["problems"])


def test_status_command(capsys):
    assert migrate.main(["status"]) == 0
    assert "database: current" in capsys.readouterr().out


def test_document_paths_are_relative_and_old_absolute_paths_still_resolve(client, demo):
    with SessionLocal() as db:
        doc = db.get(models.Audit, demo["audit_id"]).documents[0]
        assert not doc.storage_path.startswith("/")  # recorded relative to STORAGE_DIR
        stored = resolve(doc.storage_path)
        assert stored.is_file()
        # A record from before this change holds an absolute path from another machine.
        old = f"/Users/someone/smsf-auditor/data/uploads/{doc.storage_path}"
        assert resolve(old) == stored
