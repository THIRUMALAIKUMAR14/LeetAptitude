"""Phase 1 regression tests: security headers, selective GZip, SQLite WAL/FK/indexes,
proxy trust, CSV injection escaping, weekly podium privacy, staged student CSRF, and prod docs toggle."""

from __future__ import annotations

import hashlib
import importlib
import os
import secrets
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import server  # noqa: E402
from admin_security import client_ip  # noqa: E402
from starlette.requests import Request  # noqa: E402


@pytest.fixture()
def phase1_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase1.sqlite3"
    monkeypatch.setenv("LEET_DB", str(db_file))
    monkeypatch.setenv("LEET_TESTING", "1")
    monkeypatch.delenv("LEET_ENFORCE_STUDENT_CSRF", raising=False)
    monkeypatch.delenv("TRUSTED_PROXIES", raising=False)
    with closing(server.connect()) as db, db:
        server.ensure_schema(db)
        salt = secrets.token_bytes(16)
        pw_hash = server.password_hash("StudentPass!123", salt)
        stu_uid = db.execute(
            "INSERT INTO users(email, salt, hash, name) VALUES(?,?,?,?)",
            ("p1student@example.com", salt, pw_hash, "=SUM(1,2)"),
        ).lastrowid
        adm_uid = db.execute(
            "INSERT INTO users(email, salt, hash, name) VALUES(?,?,?,?)",
            ("p1admin@example.com", salt, pw_hash, "Admin"),
        ).lastrowid
        db.execute("INSERT INTO administrators(uid) VALUES(?)", (adm_uid,))
        server.ensure_schema(db)
    yield {"db_file": db_file, "student_uid": stu_uid, "admin_uid": adm_uid, "client": TestClient(server.app)}


def _student_login(client: TestClient, email: str = "p1student@example.com", pw: str = "StudentPass!123"):
    r = client.post("/api/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    csrf = client.cookies.get("leet_csrf", "")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return r


def test_sqlite_wal_fk_indexes_and_role_backfill(phase1_env):
    with closing(server.connect()) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert len(db.execute("PRAGMA foreign_key_check").fetchall()) == 0
        roles = dict(db.execute("SELECT id, role FROM users").fetchall())
        assert roles[phase1_env["student_uid"]] == "student"
        assert roles[phase1_env["admin_uid"]] == "admin"
        idxs = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        for expected in (
            "idx_sessions_user_id",
            "idx_sessions_expires",
            "idx_notifications_uid_read",
            "idx_feedback_uid",
            "idx_feedback_replies_fid",
            "idx_battle_players_uid",
            "idx_battle_results_winner",
            "idx_weekly_entries_uid",
            "idx_qa_uid_topic_cor_q",
            "idx_user_ach_uid_earned",
            "idx_fire_days_uid_day",
        ):
            assert expected in idxs, f"Missing index {expected}"


def test_security_headers_and_csp_report_only(phase1_env):
    c = phase1_env["client"]
    r = c.get("/api/health")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "camera=()" in r.headers.get("permissions-policy", "")
    csp = r.headers.get("content-security-policy-report-only", "")
    assert "https://identitytoolkit.googleapis.com" in csp
    assert "https://fonts.googleapis.com" in csp
    assert "https://leetaptitude.firebaseapp.com" in csp
    assert "frame-ancestors 'none'" in csp


def test_selective_gzip_compresses_solutions_but_not_auth(phase1_env, monkeypatch):
    monkeypatch.setenv("LEET_DEPRECATE_BULK_SOLUTIONS", "0")
    c = phase1_env["client"]
    _student_login(c)
    r_me = c.get("/api/me", headers={"Accept-Encoding": "gzip"})
    assert r_me.status_code == 200
    assert r_me.headers.get("content-encoding") != "gzip"

    r_sol = c.get("/api/solutions/0", headers={"Accept-Encoding": "gzip"})
    assert r_sol.status_code == 200
    assert r_sol.headers.get("content-encoding") == "gzip"


def test_trusted_proxies_blocks_spoofed_xff(monkeypatch):
    def _req(peer: str, xff: str) -> Request:
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [(b"x-forwarded-for", xff.encode())],
            "client": (peer, 12345),
        }
        return Request(scope)

    monkeypatch.delenv("TRUSTED_PROXIES", raising=False)
    assert client_ip(_req("203.0.113.5", "1.2.3.4")) == "203.0.113.5"

    monkeypatch.setenv("TRUSTED_PROXIES", "10.0.0.0/8")
    assert client_ip(_req("203.0.113.5", "1.2.3.4")) == "203.0.113.5"
    assert client_ip(_req("10.1.2.3", "198.51.100.7, 10.1.2.3")) == "198.51.100.7"


def test_csv_export_escapes_formula_injection(phase1_env):
    c = phase1_env["client"]
    adm_uid = phase1_env["admin_uid"]
    tok = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    now = 9999999999
    with closing(server.connect()) as db, db:
        db.execute(
            "INSERT INTO sessions(token, user_id, expires, absolute_expires, csrf_token) VALUES(?,?,?,?,?)",
            (server.token_hash(tok), adm_uid, now, now, csrf),
        )
    c.cookies.set(server.COOKIE, tok)
    c.cookies.set("leet_csrf", csrf)
    r = c.get("/api/admin/students/export")
    assert r.status_code == 200
    assert "'=SUM(1,2)" in r.text


def test_weekly_podium_respects_anonymous_alias(phase1_env):
    c = phase1_env["client"]
    stu_uid = phase1_env["student_uid"]
    with closing(server.connect()) as db, db:
        db.execute(
            "INSERT INTO user_profiles(uid, anonymous_leaderboard, anonymous_alias, public_profile) VALUES(?, 1, 'CrystalNinja', 1)",
            (stu_uid,),
        )
        # Seed a closed weekly challenge entry for a past Sunday
        past_week = "2020-01-05"
        db.execute(
            "INSERT INTO weekly_entries(week, uid, answers, score, finished) VALUES(?, ?, '{\"0-0-1\":\"A\"}', 20, 1)",
            (past_week, stu_uid),
        )
    _student_login(c)
    r = c.get("/api/weekly")
    assert r.status_code == 200
    data = r.json()
    assert data["history"][0]["week"] == "2020-01-05"
    assert f"Student {stu_uid}" not in str(data["board"])


def test_student_csrf_staged_rollout(phase1_env, monkeypatch):
    c = phase1_env["client"]
    _student_login(c)
    assert c.cookies.get("leet_csrf")

    # With flag explicitly OFF: legacy prebuilt requests keep working without header
    monkeypatch.setenv("LEET_ENFORCE_STUDENT_CSRF", "0")
    c_no_hdr = TestClient(server.app)
    c_no_hdr.cookies.update(c.cookies)
    r_ok = c_no_hdr.post("/api/feedback", json={"message": "Hello without CSRF"})
    assert r_ok.status_code == 201

    # Flag ON (now the default): missing CSRF token is rejected; valid CSRF token succeeds
    monkeypatch.setenv("LEET_ENFORCE_STUDENT_CSRF", "1")
    r_blocked = c_no_hdr.post("/api/feedback", json={"message": "Should block"})
    assert r_blocked.status_code == 403

    csrf = c.cookies.get("leet_csrf")
    r_allowed = c.post(
        "/api/feedback",
        json={"message": "With valid CSRF"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_allowed.status_code == 201


def test_prod_disables_openapi_docs(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    reloaded = importlib.reload(server)
    try:
        assert reloaded.app.docs_url is None
        assert reloaded.app.redoc_url is None
        assert reloaded.app.openapi_url is None
    finally:
        monkeypatch.setenv("APP_ENV", "local")
        importlib.reload(server)
