"""Encrypted backups (age): round trip, restore drill, refusals, retention, off-Mac copies,
key handling and activation. Uses the real ``age`` tool with throwaway keys."""
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from smsf_auditor import backup as bk
from smsf_auditor import migrate
from smsf_auditor.config import get_settings

pytestmark = pytest.mark.skipif(shutil.which("age") is None, reason="age is not installed (CI installs it)")
ROOT = Path(__file__).resolve().parent.parent

SEED = """
import os, sys
from fastapi.testclient import TestClient
from smsf_auditor.api.main import app
with TestClient(app) as c:
    r = c.post('/demo/seed').json()
    f = c.get(f"/audits/{r['audit_id']}/findings").json()[0]
    c.patch(f"/findings/{f['id']}", json={'status': 'confirmed', 'auditor_notes': 'Vouched'})
"""


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    """A fresh database and documents with the synthetic audit, built in a subprocess."""
    root = tmp_path_factory.mktemp("source")
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{root}/smsf_auditor.db", "STORAGE_DIR": f"{root}/uploads",
           "LLM_PROVIDER": "offline"}
    out = subprocess.run([sys.executable, "-c", SEED], cwd=ROOT, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-2000:]
    return root


def _keygen(path: Path) -> str:
    subprocess.run(["age-keygen", "-o", str(path)], check=True, capture_output=True)
    return bk.public_key_of(path)


@pytest.fixture
def setup(source, tmp_path):
    key = tmp_path / "key.txt"
    public = _keygen(key)
    src = bk.Paths(db=source / "smsf_auditor.db", storage=source / "uploads", backups=tmp_path / "backups",
                   config=tmp_path / "config")
    src.config.mkdir()
    src.recipients.write_text(public + "\n")
    target_dir = tmp_path / "target"
    (target_dir / "uploads").mkdir(parents=True)
    (target_dir / "smsf_auditor.db").write_bytes(b"current data")
    (target_dir / "uploads" / "current.pdf").write_bytes(b"current doc")
    target = bk.Paths(db=target_dir / "smsf_auditor.db", storage=target_dir / "uploads", backups=src.backups,
                      config=src.config)
    return src, target, key


def _tables(db: Path) -> dict:
    con = sqlite3.connect(db)
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {n: con.execute(f'SELECT * FROM "{n}" ORDER BY rowid').fetchall() for n in names}
    finally:
        con.close()


def _digest(path: Path) -> str:
    return bk.sha256_file(path)


def test_round_trip_restores_everything(setup):
    src, target, key = setup
    result = bk.create_backup(src)
    archive = Path(result["path"])
    raw = archive.read_bytes()
    assert raw.startswith(b"age-encryption.org/v1")
    assert b"Harbourview" not in raw and b"%PDF" not in raw  # nothing readable without the key
    assert oct(src.backups.stat().st_mode)[-3:] == "700"
    assert json.loads(archive.with_name(archive.name + ".sha256").read_text())["sha256"] == _digest(archive)
    assert not list(src.db.parent.glob(".backup-*"))  # no plaintext working copy left behind

    restored = bk.restore_backup(target, archive, key)
    assert restored["ok"] and restored["revision"] == migrate.head_revision()
    assert _tables(target.db) == _tables(src.db)  # every table, including the audit log
    src_docs = sorted(p.relative_to(src.storage) for p in src.storage.rglob("*") if p.is_file())
    tgt_docs = sorted(p.relative_to(target.storage) for p in target.storage.rglob("*") if p.is_file())
    assert src_docs == tgt_docs and len(src_docs) == 14
    for rel in src_docs:
        assert _digest(src.storage / rel) == _digest(target.storage / rel)
    aside = Path(restored["previous_data"])
    assert (aside / "smsf_auditor.db").read_bytes() == b"current data"  # previous data kept, not deleted
    assert (aside / "uploads" / "current.pdf").read_bytes() == b"current doc"


def test_restore_drill_changes_nothing(setup):
    src, target, key = setup
    archive = Path(bk.create_backup(src)["path"])
    before = _digest(target.db)
    result = bk.verify_backup(target, archive, key)
    assert result["ok"] and result["files"] == 15  # database + 14 documents
    assert _digest(target.db) == before
    assert json.loads(target.state.read_text())["last_drill_archive"] == archive.name


def test_wrong_key_is_refused_and_data_untouched(setup, tmp_path):
    src, target, _ = setup
    archive = Path(bk.create_backup(src)["path"])
    other = tmp_path / "other.txt"
    _keygen(other)
    before = _digest(target.db)
    with pytest.raises(bk.BackupError, match="Could not decrypt"):
        bk.restore_backup(target, archive, other)
    assert _digest(target.db) == before and not list(target.db.parent.glob("pre-restore-*"))


def test_tampered_archive_is_refused(setup):
    src, target, key = setup
    archive = Path(bk.create_backup(src)["path"])
    data = bytearray(archive.read_bytes())
    data[len(data) // 2] ^= 0xFF
    archive.write_bytes(bytes(data))
    with pytest.raises(bk.BackupError, match="does not match its .sha256"):
        bk.restore_backup(target, archive, key)
    archive.with_name(archive.name + ".sha256").unlink()  # without the record, age itself refuses
    with pytest.raises(bk.BackupError, match="Could not decrypt"):
        bk.restore_backup(target, archive, key)
    assert (target.db).read_bytes() == b"current data"


def _rebuild(archive: Path, key: Path, recipients: Path, change) -> None:
    """Decrypt, let ``change`` edit the unpacked folder, re-encrypt (an attacker with the key, or a bug)."""
    work = archive.parent / "rebuild"
    work.mkdir()
    plain = subprocess.run(["age", "-d", "-i", str(key), str(archive)], check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(plain), mode="r:gz") as tar:
        tar.extractall(work, filter="data")
    extra = change(work) or []
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for p in sorted(work.rglob("*")):
            if p.is_file():
                tar.add(p, arcname=p.relative_to(work).as_posix())
        for name, payload in extra:
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    enc = subprocess.run(["age", "-e", "-R", str(recipients)], input=buf.getvalue(), check=True, capture_output=True)
    archive.write_bytes(enc.stdout)
    archive.with_name(archive.name + ".sha256").unlink()
    shutil.rmtree(work)


def test_backup_newer_than_the_code_is_refused(setup):
    src, target, key = setup
    archive = Path(bk.create_backup(src)["path"])

    def newer(work):
        m = json.loads((work / "manifest.json").read_text())
        m["revision"] = "9999"
        (work / "manifest.json").write_text(json.dumps(m))

    _rebuild(archive, key, src.recipients, newer)
    with pytest.raises(bk.BackupError, match="newer than this code"):
        bk.restore_backup(target, archive, key)
    assert target.db.read_bytes() == b"current data"


def test_file_that_differs_from_the_manifest_is_refused(setup):
    src, target, key = setup
    archive = Path(bk.create_backup(src)["path"])

    def alter(work):
        doc = next((work / "uploads").rglob("*.pdf"))
        doc.write_bytes(doc.read_bytes() + b"x")

    _rebuild(archive, key, src.recipients, alter)
    with pytest.raises(bk.BackupError, match="does not match the SHA-256 in the manifest"):
        bk.restore_backup(target, archive, key)


def test_unsafe_archive_entry_is_refused(setup):
    src, target, key = setup
    archive = Path(bk.create_backup(src)["path"])
    _rebuild(archive, key, src.recipients, lambda work: [("../escape.txt", b"x")])
    with pytest.raises(bk.BackupError, match="unsafe entry"):
        bk.restore_backup(target, archive, key)
    assert not (target.db.parent.parent / "escape.txt").exists()


def test_older_backup_is_migrated_forward(tmp_path):
    from smsf_auditor import migrate
    from smsf_auditor.db import make_engine

    db = tmp_path / "old.db"
    eng = make_engine(f"sqlite:///{db}")
    migrate.upgrade(eng, "0001")
    eng.dispose()
    key = tmp_path / "key.txt"
    paths = bk.Paths(db=db, storage=tmp_path / "uploads", backups=tmp_path / "b", config=tmp_path / "c")
    paths.config.mkdir()
    paths.recipients.write_text(_keygen(key) + "\n")
    archive = Path(bk.create_backup(paths)["path"])
    result = bk.verify_backup(paths, archive, key)
    assert result["revision"] == "0001" and result["migrated_to_current"] is True


def test_no_key_no_backup(setup):
    src, _, _ = setup
    src.recipients.unlink()
    with pytest.raises(bk.BackupError, match="backup_setup.sh"):
        bk.create_backup(src)


def test_retention_keeps_recent_and_monthly(tmp_path):
    names = [f"smsf-backup-2026{m:02d}{d:02d}-120000.tar.age" for m in (9, 10, 11, 12) for d in (1, 10, 20)]
    for n in names:
        (tmp_path / n).write_bytes(b"x")
        (tmp_path / (n + ".sha256")).write_text("{}")
    removed = bk.prune(tmp_path, keep_daily=4, keep_monthly=3)
    kept = sorted(p.name for p in tmp_path.glob("*.age"))
    # The 4 newest, plus the newest of each of the 3 newest months.
    assert kept == sorted(["smsf-backup-20261220-120000.tar.age", "smsf-backup-20261210-120000.tar.age",
                           "smsf-backup-20261201-120000.tar.age", "smsf-backup-20261120-120000.tar.age",
                           "smsf-backup-20261020-120000.tar.age"])
    assert len(removed) == len(names) - 5
    assert len(list(tmp_path.glob("*.sha256"))) == 5


def test_copy_to_an_external_drive(setup, tmp_path, monkeypatch):
    src, _, _ = setup
    drive = tmp_path / "drive"
    drive.mkdir()
    monkeypatch.setattr(get_settings(), "backup_copy_dirs", f"{drive}:{tmp_path / 'not-plugged-in'}")
    result = bk.create_backup(src)
    assert result["copied_to"] == [str(drive)]
    assert _digest(drive / result["archive"]) == result["sha256"]
    assert json.loads(src.state.read_text())["last_offsite_copy"] == result["created_at"]


def test_private_key_never_goes_to_the_macs_own_disk(tmp_path):
    paths = bk.Paths(db=tmp_path / "x.db", storage=tmp_path, backups=tmp_path / "b", config=tmp_path / "c")
    with pytest.raises(bk.BackupError, match="never to this Mac's own disk"):
        bk.init_key(paths, tmp_path / "key.txt", [])
    (tmp_path / "usb").mkdir()
    public = bk.init_key(paths, tmp_path / "usb" / "key.txt", [], allow_internal=True)  # tests only
    assert oct((tmp_path / "usb" / "key.txt").stat().st_mode)[-3:] == "600"
    assert bk.read_recipients(paths.recipients) == [public]
    with pytest.raises(bk.BackupError, match="refusing to overwrite"):
        bk.init_key(paths, tmp_path / "usb" / "key.txt", [], allow_internal=True)


def test_automation_waits_for_activation(setup, monkeypatch, capsys):
    src, _, key = setup
    s = get_settings()
    monkeypatch.setattr(s, "backup_config_dir", src.config)
    monkeypatch.setattr(s, "backup_dir", src.backups)
    monkeypatch.setattr(s, "database_url", f"sqlite:///{src.db}")
    monkeypatch.setattr(s, "storage_dir", src.storage)

    assert bk.main(["create", "--reason", "on-stop"]) == 0
    assert "not active yet" in capsys.readouterr().out and not list(src.backups.glob("*.age"))
    assert any("not active yet" in w for w in bk.status(src)["warnings"])

    assert bk.main(["activate", "--identity", str(key)]) == 1  # paper copy not confirmed
    assert bk.main(["activate", "--identity", str(key), "--paper-copy-stored"]) == 0
    record = json.loads(src.activation.read_text())
    assert record["test_archive"].startswith("smsf-backup-")

    assert bk.main(["create", "--reason", "on-stop"]) == 0
    assert "Backup smsf-backup-" in capsys.readouterr().out
    assert bk.main(["create", "--reason", "startup", "--if-due"]) == 0
    assert "skipped" in capsys.readouterr().out


def test_command_line_status_and_safety_copy(tmp_path, monkeypatch, capsys):
    """Before activation: automated runs do nothing; a pre-migration run keeps a local copy."""
    db = tmp_path / "data" / "smsf_auditor.db"
    db.parent.mkdir()
    with sqlite3.connect(db) as con:
        con.execute("create table t (x)")
        con.execute("insert into t values (1)")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db}")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "data" / "documents"))
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("BACKUP_CONFIG_DIR", str(tmp_path / "config"))
    get_settings.cache_clear()
    try:
        assert bk.main(["create", "--reason", "on-stop"]) == 0
        assert not (tmp_path / "backups").exists() or not list((tmp_path / "backups").iterdir())
        assert bk.main(["create", "--reason", "before-migration"]) == 0
        copies = list((tmp_path / "data" / "safety-copies").glob("*.db"))
        assert len(copies) == 1
        with sqlite3.connect(copies[0]) as con:
            assert con.execute("select x from t").fetchall() == [(1,)]
        capsys.readouterr()
        assert bk.main(["status", "--warnings-only"]) == 0
        assert "No backup key yet" in capsys.readouterr().out
    finally:
        get_settings.cache_clear()
