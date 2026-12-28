"""Tests for remaining hardening utilities: encrypted backup, Sentry hook, CSP toggle, ADMIN_EMAIL & k6 guard."""

from __future__ import annotations

import importlib
import importlib.util
import sqlite3
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import observability

ROOT = Path(__file__).resolve().parent.parent


def _load_backup_module():
    spec = importlib.util.spec_from_file_location(
        "encrypted_backup", ROOT / "scripts" / "encrypted_backup.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_encrypted_backup_and_restore_roundtrip(tmp_path: Path):
    mod = _load_backup_module()
    src_db = tmp_path / "sample.sqlite3"
    con = sqlite3.connect(str(src_db))
    con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT NOT NULL)")
    con.execute("INSERT INTO items (label) VALUES ('alpha'), ('beta')")
    con.commit()
    con.close()

    key = Fernet.generate_key().decode()
    enc_file = tmp_path / "backup.sqlite3.enc"
    info = mod.create_encrypted_backup(src_db, enc_file, key)
    assert enc_file.exists()
    assert b"alpha" not in enc_file.read_bytes(), "Encrypted backup must not contain plaintext"
    assert info["encrypted_bytes"] > 0

    restored_db = tmp_path / "restored.sqlite3"
    res = mod.restore_encrypted_backup(enc_file, restored_db, key)
    assert res["integrity_check"] == "ok"
    assert res["foreign_key_violations"] == 0
    assert res["plain_sha256"] == info["plain_sha256"]

    rcon = sqlite3.connect(str(restored_db))
    rows = rcon.execute("SELECT label FROM items ORDER BY id").fetchall()
    rcon.close()
    assert rows == [("alpha",), ("beta",)]


def test_encrypted_backup_missing_source_raises(tmp_path: Path):
    mod = _load_backup_module()
    key = Fernet.generate_key().decode()
    with pytest.raises(FileNotFoundError):
        mod.create_encrypted_backup(tmp_path / "missing.sqlite3", tmp_path / "out.enc", key)


def test_sentry_hook_is_safe_noop_without_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert observability.init_sentry_if_configured() is False


def test_csp_toggle_defaults_to_report_only_and_can_enforce(monkeypatch):
    import server

    client = TestClient(server.app)
    monkeypatch.delenv("LEET_ENFORCE_CSP", raising=False)
    r1 = client.get("/healthz")
    assert r1.status_code == 200
    assert "content-security-policy-report-only" in r1.headers
    assert "content-security-policy" not in r1.headers

    monkeypatch.setenv("LEET_ENFORCE_CSP", "1")
    r2 = client.get("/healthz")
    assert r2.status_code == 200
    assert "content-security-policy" in r2.headers
    assert "content-security-policy-report-only" not in r2.headers


@pytest.mark.parametrize("mod_name", ["server", "admin_security", "weekly"])
def test_admin_email_fails_fast_in_production_when_missing(monkeypatch, mod_name: str):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    mod = importlib.import_module(mod_name)
    try:
        with pytest.raises(RuntimeError, match="ADMIN_EMAIL"):
            importlib.reload(mod)
    finally:
        monkeypatch.setenv("APP_ENV", "local")
        importlib.reload(mod)


def test_k6_loadtest_has_production_safety_guard():
    k6_script = (ROOT.parent / "loadtest" / "k6_smoke.js").read_text(encoding="utf-8")
    assert "ALLOW_PROD_LOADTEST" in k6_script
    assert "Refusing to load-test non-staging URL" in k6_script
