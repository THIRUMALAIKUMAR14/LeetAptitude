"""WAL-safe Fernet-encrypted SQLite backup utility (with optional S3/R2 upload).

Never modifies the source database. Encrypts the backup copy before writing
the `.enc` artifact so plaintext student data is never uploaded off-host.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet


def create_encrypted_backup(source_db: Path, out_file: Path, fernet_key: str | bytes) -> dict:
    """Create a WAL-consistent SQLite backup copy and encrypt it with Fernet."""
    if not source_db.exists():
        raise FileNotFoundError(f"Source DB not found: {source_db}")
    cipher = Fernet(fernet_key.encode() if isinstance(fernet_key, str) else fernet_key)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        src = sqlite3.connect(f"file:{source_db.as_posix()}?mode=ro", uri=True)
        dst = sqlite3.connect(str(tmp_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        raw = tmp_path.read_bytes()
        plain_sha = hashlib.sha256(raw).hexdigest()
        encrypted = cipher.encrypt(raw)
        out_file.write_bytes(encrypted)
        enc_sha = hashlib.sha256(encrypted).hexdigest()
        return {
            "source_bytes": len(raw),
            "encrypted_bytes": len(encrypted),
            "plain_sha256": plain_sha,
            "encrypted_sha256": enc_sha,
            "output": str(out_file),
        }
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def restore_encrypted_backup(enc_file: Path, target_db: Path, fernet_key: str | bytes) -> dict:
    """Decrypt an encrypted backup into target_db and run integrity/FK checks."""
    cipher = Fernet(fernet_key.encode() if isinstance(fernet_key, str) else fernet_key)
    decrypted = cipher.decrypt(enc_file.read_bytes())
    target_db.parent.mkdir(parents=True, exist_ok=True)
    target_db.write_bytes(decrypted)
    con = sqlite3.connect(f"file:{target_db.as_posix()}?mode=ro", uri=True)
    try:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        fk_errors = len(con.execute("PRAGMA foreign_key_check").fetchall())
    finally:
        con.close()
    return {
        "integrity_check": integrity,
        "foreign_key_violations": fk_errors,
        "restored_bytes": len(decrypted),
        "plain_sha256": hashlib.sha256(decrypted).hexdigest(),
    }


def upload_to_s3_if_configured(enc_file: Path) -> bool:
    """Upload encrypted artifact to S3/R2 only when credentials and boto3 exist."""
    bucket = os.getenv("BACKUP_S3_BUCKET", "").strip()
    if not bucket:
        return False
    try:
        import boto3  # type: ignore[import-not-found]
    except ImportError:
        return False
    endpoint = os.getenv("BACKUP_S3_ENDPOINT_URL", "").strip() or None
    client = boto3.client("s3", endpoint_url=endpoint)
    client.upload_file(str(enc_file), bucket, f"leetapptitude/{enc_file.name}")
    return True
