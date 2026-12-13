"""Encrypted backups and a verified restore (decision D4).

A backup is one file, ``smsf-backup-YYYYmmdd-HHMMSS.tar.age``: a gzip tar of

* ``smsf_auditor.db``: a consistent snapshot taken with SQLite's online backup API (safe
  while the app runs), which must pass ``integrity_check`` and ``foreign_key_check``;
* ``uploads/``: every uploaded document, including knowledge documents;
* ``manifest.json``: each file's SHA-256 and size, the migration revision, the app's git
  commit, the row count of every table and the time taken,

streamed straight into ``age`` and encrypted to the public key(s) in
``config/backup-recipients.txt``. Nothing unencrypted is written outside ``data/``, and the
private key is never needed to back up: it stays off this Mac (on paper and a USB stick)
and is needed only to restore. A small ``.sha256`` file beside each archive lets the
archive's own integrity be checked without the key.

Restore (``restore``) decrypts into a private temporary folder inside ``data/``, checks
every file against the manifest, runs the integrity checks, refuses a backup newer than the
code (an older one is migrated forward on the copy), and only then moves the current data
aside to ``data/pre-restore-<time>/`` and swaps the restored files in. Any failure before
the swap leaves the current data untouched. ``verify`` is the same up to the swap: the
quarterly restore drill.

Automated backups (on stop, at start-up when the last is over a day old, and the daily
launchd job) run only once backups are *activated*: a key exists, its private half has been
stored off the Mac, and a test backup has been restored with it (``activate``).

Command line: ``python -m smsf_auditor.backup create|restore|verify|status|init-key|activate``.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .config import ROOT_DIR, get_settings
from .db import make_engine, sqlite_path

FORMAT = 1
AUTOMATED = {"on-stop", "startup", "scheduled"}
ARCHIVE_GLOB = "smsf-backup-*.tar.age"


class BackupError(RuntimeError):
    pass


@dataclass
class Paths:
    db: Path
    storage: Path
    backups: Path
    config: Path

    @classmethod
    def from_settings(cls) -> Paths:
        s = get_settings()
        db = sqlite_path(s.database_url)
        if db is None:
            raise BackupError("Backups need a file database, not an in-memory one.")
        return cls(db=db.resolve(), storage=s.storage_dir.resolve(), backups=s.backup_dir.expanduser(),
                   config=s.backup_config_dir)

    @property
    def recipients(self) -> Path:
        return self.config / "backup-recipients.txt"

    @property
    def activation(self) -> Path:
        return self.config / "backup-activated.json"

    @property
    def state(self) -> Path:
        return self.config / "backup-state.json"


# --------------------------------------------------------------------------- helpers


def age_binary(name: str = "age") -> str:
    path = shutil.which(name)
    if not path:
        raise BackupError(f"'{name}' is not installed. On the Mac: brew install age")
    return path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _private_dir(parent: Path, prefix: str) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=parent))
    os.chmod(path, 0o700)
    return path


def _git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(ROOT_DIR), "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True, timeout=5)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def read_recipients(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return [ln.strip() for ln in path.read_text().splitlines() if ln.strip().startswith("age1")]


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def _update_state(paths: Paths, **values) -> None:
    paths.config.mkdir(parents=True, exist_ok=True)
    state = _load_json(paths.state)
    state.update(values)
    paths.state.write_text(json.dumps(state, indent=1, default=str))


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _db_facts(db_file: Path) -> dict:
    """Integrity, revision and row counts of a database file (raises on any integrity failure)."""
    from .integrity import database_problems
    from .migrate import current_revision

    eng = make_engine(f"sqlite:///{db_file}")
    try:
        problems = database_problems(eng)
        if problems:
            raise BackupError("The database failed its integrity check: " + "; ".join(problems))
        with eng.connect() as conn:
            from sqlalchemy import inspect, text

            tables = [t for t in inspect(conn).get_table_names() if t != "alembic_version"]
            counts = {t: conn.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar() for t in sorted(tables)}
        return {"revision": current_revision(eng), "row_counts": counts}
    finally:
        eng.dispose()


def snapshot_database(db_file: Path, dest: Path) -> None:
    """A consistent copy of a live SQLite database (online backup API; WAL-safe)."""
    src = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _files_under(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else []


# --------------------------------------------------------------------------- backup


def create_backup(paths: Paths, reason: str = "manual") -> dict:
    recipients = read_recipients(paths.recipients)
    if not recipients:
        raise BackupError(f"No backup key is set up ({paths.recipients} is missing). "
                          "Run scripts/mac/backup_setup.sh first.")
    if not paths.db.is_file():
        raise BackupError(f"There is no database at {paths.db} to back up.")
    age = age_binary()
    started = time.monotonic()
    stamp = _now().strftime("%Y%m%d-%H%M%S")
    paths.backups.mkdir(parents=True, exist_ok=True)
    os.chmod(paths.backups, 0o700)
    archive = paths.backups / f"smsf-backup-{stamp}.tar.age"
    partial = archive.with_suffix(".age.partial")
    work = _private_dir(paths.db.parent, ".backup-")
    try:
        snap = work / "smsf_auditor.db"
        snapshot_database(paths.db, snap)
        facts = _db_facts(snap)
        files = {"smsf_auditor.db": {"sha256": sha256_file(snap), "size": snap.stat().st_size}}
        uploads = _files_under(paths.storage)
        for f in uploads:
            files[f"uploads/{f.relative_to(paths.storage).as_posix()}"] = {"sha256": sha256_file(f),
                                                                           "size": f.stat().st_size}
        manifest = {"format": FORMAT, "created_at": _now().isoformat(), "reason": reason,
                    "commit": _git_commit(), "revision": facts["revision"], "row_counts": facts["row_counts"],
                    "recipients": recipients, "files": files}
        (work / "manifest.json").write_text(json.dumps(manifest, indent=1))

        with open(partial, "wb") as out:
            proc = subprocess.Popen([age, "--encrypt", "-R", str(paths.recipients)], stdin=subprocess.PIPE,
                                    stdout=out, stderr=subprocess.PIPE)
            try:
                with tarfile.open(fileobj=proc.stdin, mode="w|gz") as tar:
                    tar.add(work / "manifest.json", arcname="manifest.json")
                    tar.add(snap, arcname="smsf_auditor.db")
                    for f in uploads:
                        tar.add(f, arcname=f"uploads/{f.relative_to(paths.storage).as_posix()}")
            finally:
                proc.stdin.close()
                err = proc.stderr.read().decode(errors="replace")
                proc.wait()
        if proc.returncode != 0:
            raise BackupError(f"age could not encrypt the backup: {err.strip()}")
        partial.replace(archive)
        digest = sha256_file(archive)
        sidecar = {"archive": archive.name, "sha256": digest, "size": archive.stat().st_size,
                   "created_at": manifest["created_at"], "revision": facts["revision"], "reason": reason}
        archive.with_name(archive.name + ".sha256").write_text(json.dumps(sidecar, indent=1))
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)

    pruned = prune(paths.backups)
    copies = copy_offsite(paths, archive)
    result = {**sidecar, "path": str(archive), "files": len(files), "seconds": round(time.monotonic() - started, 2),
              "pruned": pruned, "copied_to": copies}
    _update_state(paths, last_backup=sidecar["created_at"], last_backup_archive=archive.name,
                  **({"last_offsite_copy": sidecar["created_at"]} if copies else {}))
    return result


def safety_copy(paths: Paths, keep: int = 3) -> Path:
    """Before a schema migration when no backup key exists yet: a consistent snapshot of the
    database inside ``data/safety-copies`` (same disk and protection as the live file; not a
    backup, since it is neither encrypted nor off this Mac)."""
    folder = paths.db.parent / "safety-copies"
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    dest = folder / f"smsf_auditor-{_now().strftime('%Y%m%d-%H%M%S')}.db"
    snapshot_database(paths.db, dest)
    _db_facts(dest)
    for old in sorted(folder.glob("smsf_auditor-*.db"), reverse=True)[keep:]:
        old.unlink()
    return dest


def _archives(folder: Path) -> list[Path]:
    return sorted(folder.glob(ARCHIVE_GLOB), key=lambda p: p.name, reverse=True) if folder.is_dir() else []


def prune(folder: Path, keep_daily: int | None = None, keep_monthly: int | None = None) -> list[str]:
    """Keep the newest ``keep_daily`` archives plus the newest of each of the last
    ``keep_monthly`` months; delete the rest (with their .sha256 files)."""
    s = get_settings()
    keep_daily = s.backup_keep_daily if keep_daily is None else keep_daily
    keep_monthly = s.backup_keep_monthly if keep_monthly is None else keep_monthly
    archives = _archives(folder)
    keep = set(archives[:keep_daily])
    months: dict[str, Path] = {}
    for a in archives:
        month = a.name[len("smsf-backup-"):][:6]
        months.setdefault(month, a)
    keep.update(list(months.values())[:keep_monthly])
    removed = []
    for a in archives:
        if a not in keep:
            a.unlink(missing_ok=True)
            a.with_name(a.name + ".sha256").unlink(missing_ok=True)
            removed.append(a.name)
    return removed


def copy_offsite(paths: Paths, archive: Path) -> list[str]:
    """Copy to each extra destination that is present (e.g. a plugged-in external drive)."""
    copied = []
    for dest in [Path(d).expanduser() for d in get_settings().backup_copy_dirs.split(":") if d.strip()]:
        if not dest.is_dir():
            continue
        target = dest / archive.name
        shutil.copy2(archive, target)
        shutil.copy2(archive.with_name(archive.name + ".sha256"), dest / (archive.name + ".sha256"))
        if sha256_file(target) != sha256_file(archive):
            target.unlink(missing_ok=True)
            raise BackupError(f"The copy to {dest} did not verify; it was removed.")
        prune(dest)
        copied.append(str(dest))
    return copied


# --------------------------------------------------------------------------- restore


def _safe_member(name: str) -> bool:
    p = PurePosixPath(name)
    return bool(name) and not p.is_absolute() and ".." not in p.parts


def decrypt_to(archive: Path, identity: Path, work: Path) -> dict:
    """Decrypt and unpack ``archive`` into ``work``; verify every file against the manifest."""
    if not archive.is_file():
        raise BackupError(f"No such backup: {archive}")
    if not identity.is_file():
        raise BackupError(f"No key file at {identity}. Restoring needs the private key kept off this Mac.")
    sidecar = _load_json(archive.with_name(archive.name + ".sha256"))
    if sidecar and sidecar.get("sha256") != sha256_file(archive):
        raise BackupError("The archive does not match its .sha256 record: it is damaged or was changed.")
    age = age_binary()
    proc = subprocess.Popen([age, "--decrypt", "-i", str(identity), str(archive)], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    try:
        with tarfile.open(fileobj=proc.stdout, mode="r|gz") as tar:
            for m in tar:
                if not _safe_member(m.name) or not (m.isfile() or m.isdir()):
                    raise BackupError(f"Refusing an unsafe entry in the archive: {m.name!r}")
                target = work / m.name
                if m.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tar.extractfile(m)
                with open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
    except BackupError:
        proc.kill()
        proc.wait()
        raise
    except (tarfile.TarError, EOFError, OSError) as exc:
        proc.kill()
        proc.wait()
        err = proc.stderr.read().decode(errors="replace").strip()
        raise BackupError(f"Could not decrypt the backup (wrong key, or a damaged archive): {err or exc}") from exc
    finally:
        if proc.stdout:
            proc.stdout.close()
    err = proc.stderr.read().decode(errors="replace").strip()
    if proc.wait() != 0:
        raise BackupError(f"Could not decrypt the backup (wrong key, or a damaged archive): {err}")

    manifest = _load_json(work / "manifest.json")
    if manifest.get("format") != FORMAT or "files" not in manifest:
        raise BackupError("The archive has no valid manifest.")
    present = {p.relative_to(work).as_posix() for p in work.rglob("*") if p.is_file()} - {"manifest.json"}
    listed = set(manifest["files"])
    if present != listed:
        raise BackupError(f"The archive's files differ from its manifest: missing {sorted(listed - present)[:5]}, "
                          f"unexpected {sorted(present - listed)[:5]}.")
    for name, meta in manifest["files"].items():
        if sha256_file(work / name) != meta["sha256"]:
            raise BackupError(f"{name} does not match the SHA-256 in the manifest.")
    return manifest


def _prepare(manifest: dict, db_file: Path) -> dict:
    """Integrity, revision and row-count checks on the restored copy; migrate it forward if older."""
    from .migrate import ScriptDirectory, _config, head_revision, schema_differences, upgrade

    known = {s.revision for s in ScriptDirectory.from_config(_config()).walk_revisions()}
    revision = manifest.get("revision")
    if revision not in known:
        raise BackupError(f"This backup's schema (revision {revision}) is newer than this code "
                          f"({head_revision()}). Update the code (git pull), then restore.")
    facts = _db_facts(db_file)
    if facts["row_counts"] != manifest["row_counts"]:
        raise BackupError("The restored database's row counts differ from the manifest.")
    migrated = False
    if revision != head_revision():
        eng = make_engine(f"sqlite:///{db_file}")
        try:
            upgrade(eng)
            if schema_differences(eng):
                raise BackupError("The migrated backup does not match the current schema.")
        finally:
            eng.dispose()
        migrated = True
        _db_facts(db_file)
    return {"revision": revision, "migrated_to_current": migrated, "row_counts": facts["row_counts"]}


def _check_documents(db_file: Path, storage: Path) -> list[str]:
    """Every document row's file exists under ``storage`` and matches its recorded SHA-256."""
    from .storage import resolve

    con = sqlite3.connect(db_file)
    try:
        rows = con.execute("SELECT filename, storage_path, sha256 FROM documents").fetchall()
    finally:
        con.close()
    problems = []
    for filename, stored, digest in rows:
        path = resolve(stored, storage)
        if not path.is_file():
            problems.append(f"{filename}: file missing")
        elif sha256_file(path) != digest:
            problems.append(f"{filename}: SHA-256 differs from the upload record")
    return problems


def newest_archive(paths: Paths) -> Path:
    found = _archives(paths.backups)
    if not found:
        raise BackupError(f"No backups found in {paths.backups}.")
    return found[0]


def verify_backup(paths: Paths, archive: Path, identity: Path) -> dict:
    """The restore drill: everything a restore does except replacing the current data."""
    started = time.monotonic()
    work = _private_dir(paths.db.parent, ".restore-")
    try:
        manifest = decrypt_to(archive, identity, work)
        prepared = _prepare(manifest, work / "smsf_auditor.db")
        problems = _check_documents(work / "smsf_auditor.db", work / "uploads")
        if problems:
            raise BackupError("Documents in the backup do not match the database: " + "; ".join(problems[:5]))
        result = {"archive": archive.name, "created_at": manifest["created_at"], "files": len(manifest["files"]),
                  **prepared, "seconds": round(time.monotonic() - started, 2), "ok": True}
    finally:
        shutil.rmtree(work, ignore_errors=True)
    _update_state(paths, last_drill=_now().isoformat(), last_drill_archive=archive.name)
    return result


def restore_backup(paths: Paths, archive: Path, identity: Path) -> dict:
    """Replace the current database and documents with a verified backup."""
    started = time.monotonic()
    work = _private_dir(paths.db.parent, ".restore-")
    try:
        manifest = decrypt_to(archive, identity, work)
        prepared = _prepare(manifest, work / "smsf_auditor.db")
        problems = _check_documents(work / "smsf_auditor.db", work / "uploads")
        if problems:
            raise BackupError("Documents in the backup do not match the database: " + "; ".join(problems[:5]))

        # Verified: move the current data aside, then swap the restored files in.
        aside = paths.db.parent / f"pre-restore-{_now().strftime('%Y%m%d-%H%M%S')}"
        aside.mkdir()
        os.chmod(aside, 0o700)
        for suffix in ("", "-wal", "-shm"):
            current = paths.db.with_name(paths.db.name + suffix)
            if current.exists():
                shutil.move(str(current), str(aside / current.name))
        if paths.storage.exists():
            shutil.move(str(paths.storage), str(aside / "uploads"))
        shutil.move(str(work / "smsf_auditor.db"), str(paths.db))
        (work / "uploads").mkdir(exist_ok=True)
        shutil.move(str(work / "uploads"), str(paths.storage))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    # Smoke check on the data now in place.
    facts = _db_facts(paths.db)
    if facts["row_counts"] != prepared["row_counts"]:
        raise BackupError(f"Row counts changed during the swap. The previous data is in {aside}.")
    problems = _check_documents(paths.db, paths.storage)
    if problems:
        raise BackupError(f"Restored documents failed their check ({problems[:3]}). The previous data is in {aside}.")
    return {"archive": archive.name, "created_at": manifest["created_at"], **prepared,
            "previous_data": str(aside), "seconds": round(time.monotonic() - started, 2), "ok": True}


# --------------------------------------------------------------------------- keys and activation


def public_key_of(identity: Path) -> str:
    out = subprocess.run([age_binary("age-keygen"), "-y", str(identity)], capture_output=True, text=True)
    if out.returncode != 0:
        raise BackupError(f"Not an age key file: {identity}")
    return out.stdout.strip()


def init_key(paths: Paths, identity_out: Path, extra_recipients: list[str], allow_internal: bool = False) -> str:
    """Create a key pair with the private half written straight to removable media.

    The Mac keeps only the public key (recipients file). ``extra_recipients`` (e.g. a
    recovery key held by the employer) can also decrypt every backup."""
    identity_out = identity_out.expanduser().resolve()
    if not allow_internal and not str(identity_out).startswith("/Volumes/"):
        raise BackupError("Write the private key to a USB stick or external drive (a path under /Volumes/), "
                          "never to this Mac's own disk.")
    if identity_out.exists():
        raise BackupError(f"{identity_out} already exists; refusing to overwrite a key.")
    out = subprocess.run([age_binary("age-keygen"), "-o", str(identity_out)], capture_output=True, text=True)
    if out.returncode != 0:
        raise BackupError(out.stderr.strip())
    os.chmod(identity_out, 0o600)
    public = public_key_of(identity_out)
    paths.config.mkdir(parents=True, exist_ok=True)
    lines = [f"# Backup encryption public key(s). Safe to keep on this Mac. Created {_now():%Y-%m-%d}.", public]
    lines += [r for r in extra_recipients if r.startswith("age1")]
    paths.recipients.write_text("\n".join(lines) + "\n")
    paths.activation.unlink(missing_ok=True)  # a new key needs a new test restore
    return public


def activate(paths: Paths, identity: Path, paper_copy_confirmed: bool) -> dict:
    """Turn on automated backups, once a test backup has been restored with the off-Mac key."""
    if not paper_copy_confirmed:
        raise BackupError("Confirm that a second copy of the private key (e.g. on paper) is stored safely.")
    public = public_key_of(identity)
    if public not in read_recipients(paths.recipients):
        raise BackupError("That key does not match the public key this Mac encrypts backups to.")
    backup = create_backup(paths, reason="activation-test")
    drill = verify_backup(paths, Path(backup["path"]), identity)
    record = {"activated_at": _now().isoformat(), "recipients": read_recipients(paths.recipients),
              "test_archive": backup["archive"], "test_restore_seconds": drill["seconds"]}
    paths.activation.write_text(json.dumps(record, indent=1))
    return record


def status(paths: Paths) -> dict:
    s = get_settings()
    state = _load_json(paths.state)
    now = _now()

    def age_days(key: str) -> float | None:
        value = state.get(key)
        return round((now - dt.datetime.fromisoformat(value)).total_seconds() / 86400, 1) if value else None

    out = {"key_configured": bool(read_recipients(paths.recipients)), "activated": paths.activation.is_file(),
           "backup_dir": str(paths.backups), "copy_dirs": [d for d in s.backup_copy_dirs.split(":") if d.strip()],
           "archives": len(_archives(paths.backups)), "last_backup": state.get("last_backup"),
           "last_offsite_copy": state.get("last_offsite_copy"), "last_drill": state.get("last_drill"),
           "warnings": []}
    w = out["warnings"]
    if not out["key_configured"]:
        w.append("No backup key yet: run scripts/mac/backup_setup.sh with a USB stick plugged in.")
    elif not out["activated"]:
        w.append("Encrypted backups are not active yet: finish scripts/mac/backup_setup.sh.")
    last = age_days("last_backup")
    if out["activated"] and (last is None or last * 24 > s.backup_max_age_hours):
        w.append("The last backup is more than a day old." if last is not None else "No backup has been made yet.")
    off = age_days("last_offsite_copy")
    if out["activated"] and (off is None or off > s.backup_offsite_warn_days):
        w.append(f"No copy off this Mac in the last {s.backup_offsite_warn_days} days: plug in the backup drive.")
    drill = age_days("last_drill")
    if out["activated"] and (drill is None or drill > s.backup_drill_warn_days):
        w.append("A restore drill is due (every 90 days): scripts/mac/restore.sh --drill --identity <key file>.")
    return out


def due(paths: Paths) -> bool:
    last = _load_json(paths.state).get("last_backup")
    if not last:
        return True
    return _now() - dt.datetime.fromisoformat(last) > dt.timedelta(hours=get_settings().backup_max_age_hours)


# --------------------------------------------------------------------------- command line


def _record_in_audit_log(action: str, **detail) -> None:
    try:
        from . import models
        from .db import SessionLocal

        with SessionLocal() as db:
            models.log(db, None, "system", action, **detail)
            db.commit()
    except Exception:  # noqa: BLE001  (a missing or locked database must not fail the backup)
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m smsf_auditor.backup", description="Encrypted backups (age).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create", help="make an encrypted backup now")
    c.add_argument("--reason", default="manual",
                   choices=["manual", "on-stop", "startup", "scheduled", "before-migration"])
    c.add_argument("--if-due", action="store_true", help="only when the last backup is over a day old")
    for name in ("restore", "verify"):
        r = sub.add_parser(name, help="replace the current data with a backup" if name == "restore"
                           else "restore drill: decrypt and check a backup without replacing anything")
        r.add_argument("archive", nargs="?", help="archive path (default: the newest)")
        r.add_argument("--identity", required=True, help="the private key file (kept off this Mac)")
        if name == "restore":
            r.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    st = sub.add_parser("status", help="key, activation, last backup, off-Mac copy and drill")
    st.add_argument("--warnings-only", action="store_true", help="print only what needs attention")
    k = sub.add_parser("init-key", help="create the key pair; the private key goes to removable media")
    k.add_argument("--identity-out", required=True)
    k.add_argument("--also-recipient", action="append", default=[], help="another public key (age1...)")
    a = sub.add_parser("activate", help="test backup and restore with the off-Mac key, then enable automation")
    a.add_argument("--identity", required=True)
    a.add_argument("--paper-copy-stored", action="store_true")
    args = ap.parse_args(argv)
    paths = Paths.from_settings()
    try:
        if args.cmd == "create":
            if args.reason in AUTOMATED and not paths.activation.is_file():
                print("Encrypted backups are not active yet (run scripts/mac/backup_setup.sh): skipped.")
                return 0
            if args.if_due and not due(paths):
                print("A backup from the last day exists: skipped.")
                return 0
            if args.reason == "before-migration" and not paths.activation.is_file():
                # No tested key yet: an archive nobody has shown they can open is no protection.
                if not paths.db.is_file():
                    return 0
                dest = safety_copy(paths)
                print(f"Encrypted backups are not active yet: kept a local safety copy of the database at {dest}.")
                return 0
            result = create_backup(paths, reason=args.reason)
            _record_in_audit_log("backup.created", archive=result["archive"], sha256=result["sha256"],
                                 reason=args.reason, copied_to=result["copied_to"])
            print(f"Backup {result['archive']} ({result['files']} files, {result['size']:,} bytes, "
                  f"{result['seconds']} s)" + (f"; copied to {', '.join(result['copied_to'])}" if result["copied_to"]
                                               else "; no off-Mac copy (backup drive not connected)"))
        elif args.cmd in ("restore", "verify"):
            archive = Path(args.archive) if args.archive else newest_archive(paths)
            identity = Path(args.identity).expanduser()
            if args.cmd == "verify":
                result = verify_backup(paths, archive, identity)
                _record_in_audit_log("backup.drill", archive=archive.name, ok=True, seconds=result["seconds"])
                print(f"Restore drill passed: {archive.name} decrypted, {result['files']} files verified, "
                      f"database intact (revision {result['revision']}), {result['seconds']} s.")
            else:
                if not args.yes:
                    answer = input(f"Replace the current database and documents with {archive.name}? "
                                   "Type 'restore' to continue: ")
                    if answer.strip() != "restore":
                        print("Cancelled; nothing changed.")
                        return 1
                result = restore_backup(paths, archive, identity)
                _record_in_audit_log("backup.restored", archive=archive.name, previous_data=result["previous_data"])
                print(f"Restored {archive.name}. The previous data is in {result['previous_data']}.")
        elif args.cmd == "status":
            result = status(paths)
            if args.warnings_only:
                for line in result["warnings"]:
                    print(f"  Backups: {line}")
            else:
                print(json.dumps(result, indent=1))
        elif args.cmd == "init-key":
            public = init_key(paths, Path(args.identity_out), args.also_recipient)
            print(f"Private key written to {args.identity_out}\nPublic key (kept on this Mac): {public}")
        elif args.cmd == "activate":
            record = activate(paths, Path(args.identity).expanduser(), args.paper_copy_stored)
            print(f"Encrypted backups are active. Test backup {record['test_archive']} restored and verified.")
    except BackupError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
