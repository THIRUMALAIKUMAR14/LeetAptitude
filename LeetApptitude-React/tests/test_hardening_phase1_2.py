"""Tests for Production Hardening Batch 1 (Phase 1 & Phase 2 + Phase 8 feedback pagination)."""

from __future__ import annotations

import secrets
import sys
from contextlib import closing
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import admin_security  # noqa: E402
import server  # noqa: E402


@pytest.fixture()
def h_env(tmp_path, monkeypatch):
    db_file = tmp_path / "hardening.sqlite3"
    monkeypatch.setenv("LEET_DB", str(db_file))
    monkeypatch.setenv("LEET_TESTING", "1")
    with closing(server.connect()) as db, db:
        server.ensure_schema(db)
        salt = secrets.token_bytes(16)
        pw_hash = server.password_hash("HardPass!123", salt)
        uid = db.execute(
            "INSERT INTO users(email, salt, hash, name) VALUES(?,?,?,?)",
            ("hstu@example.com", salt, pw_hash, "Hardening Student"),
        ).lastrowid
    yield {"db_file": db_file, "uid": uid, "client": TestClient(server.app)}


def test_healthz_readyz_and_request_id(h_env):
    c = h_env["client"]
    r_h = c.get("/healthz")
    assert r_h.status_code == 200
    assert r_h.json() == {"status": "ok"}
    assert r_h.headers.get("x-request-id")

    r_r = c.get("/readyz", headers={"X-Request-ID": "trace-abc123"})
    assert r_r.status_code == 200
    assert r_r.json()["status"] == "ready"
    assert r_r.json()["migration_version"] >= 4
    assert r_r.headers.get("x-request-id") == "trace-abc123"
    # Never leak DB paths or secrets
    assert "sqlite" not in r_r.text.lower()
    assert "accounts" not in r_r.text.lower()


def test_mfa_master_key_fail_fast_in_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("LEET_MFA_MASTER_KEY", raising=False)
    with pytest.raises(RuntimeError, match="LEET_MFA_MASTER_KEY is required"):
        admin_security._master_key_bytes()

    monkeypatch.setenv("LEET_MFA_MASTER_KEY", "not-a-valid-fernet-key")
    with pytest.raises(RuntimeError, match="Invalid LEET_MFA_MASTER_KEY format"):
        admin_security._master_key_bytes()

    valid_key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("LEET_MFA_MASTER_KEY", valid_key)
    assert admin_security._master_key_bytes() == valid_key.encode("utf-8")


def test_feedback_pagination_backward_compatible(h_env):
    c = h_env["client"]
    r_login = c.post("/api/login", json={"email": "hstu@example.com", "password": "HardPass!123"})
    assert r_login.status_code == 200
    c.headers["X-CSRF-Token"] = c.cookies.get("leet_csrf", "")

    for i in range(3):
        r = c.post("/api/feedback", json={"message": f"Feedback message {i}"})
        assert r.status_code == 201

    all_fb = c.get("/api/feedback/mine").json()
    assert len(all_fb) == 3

    page1 = c.get("/api/feedback/mine?limit=2&offset=0").json()
    page2 = c.get("/api/feedback/mine?limit=2&offset=2").json()
    assert len(page1) == 2
    assert len(page2) == 1
