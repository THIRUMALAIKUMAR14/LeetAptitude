"""Final QA: Concurrency stress tests & authorized local security penetration tests."""

from __future__ import annotations

import concurrent.futures
import secrets
import sys
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import server  # noqa: E402
from scripts.import_question_bank import import_into_db  # noqa: E402


@pytest.fixture()
def qa_env(tmp_path, monkeypatch):
    db_file = tmp_path / "qa.sqlite3"
    monkeypatch.setenv("LEET_DB", str(db_file))
    monkeypatch.setenv("LEET_TESTING", "1")
    monkeypatch.delenv("LEET_DEPRECATE_BULK_SOLUTIONS", raising=False)
    monkeypatch.delenv("LEET_ENFORCE_STUDENT_CSRF", raising=False)
    server._failed_logins.clear()
    with closing(server.connect()) as db, db:
        server.ensure_schema(db)
        import_into_db(db, ROOT)
        salt = secrets.token_bytes(16)
        pw_hash = server.password_hash("QaPass!1234", salt)
        uids = []
        for i in range(6):
            uids.append(
                db.execute(
                    "INSERT INTO users(email, salt, hash, name) VALUES(?,?,?,?)",
                    (f"qa{i}@example.com", salt, pw_hash, f"QA Student {i}"),
                ).lastrowid
            )
    yield {"db_file": db_file, "uids": uids}


def _login(email: str, pw: str = "QaPass!1234") -> TestClient:
    c = TestClient(server.app)
    r = c.post("/api/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    csrf = c.cookies.get("leet_csrf", "")
    if csrf:
        c.headers["X-CSRF-Token"] = csrf
    return c


def test_concurrent_students_start_and_simultaneous_submit(qa_env):
    clients = [_login(f"qa{i}@example.com") for i in range(6)]

    def _start_one(c: TestClient):
        r = c.post("/api/mock/start", json={"topics": [0], "level": "medium", "count": 3})
        return r.status_code, r.json()

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(_start_one, clients))

    for status, body in results:
        assert status == 201, body
        assert len(body["questions"]) == 3
    sids = [body["session_id"] for _, body in results]
    assert len(set(sids)) == 6

    # Simultaneous duplicate submissions for student 0 must produce identical receipt & single runs row
    c0, sid0 = clients[0], sids[0]
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        sub_res = list(ex.map(lambda _: c0.post(f"/api/mock/{sid0}/submit"), range(5)))

    assert all(r.status_code == 200 for r in sub_res)
    receipts = [r.json() for r in sub_res]
    assert all(r == receipts[0] for r in receipts)
    with closing(server.connect()) as db:
        cnt = db.execute("SELECT COUNT(*) FROM runs WHERE uid=? AND id=?", (qa_env["uids"][0], sid0)).fetchone()[0]
        assert cnt == 1


def test_security_pen_checks_sqli_traversal_session_fixation_admin_iso(qa_env):
    c = TestClient(server.app)

    # Session fixation: pre-seeded arbitrary cookie must NOT be reused on login
    c.cookies.set(server.COOKIE, "attacker-fixed-token-123456", domain="testserver.local")
    r_login = c.post("/api/login", json={"email": "qa0@example.com", "password": "QaPass!1234"})
    assert r_login.status_code == 200
    assert c.cookies.get(server.COOKIE, domain="testserver.local") != "attacker-fixed-token-123456"
    set_cookies = [v for k, v in r_login.headers.multi_items() if k.lower() == "set-cookie"]
    sess_cookie_hdr = next(v for v in set_cookies if v.startswith("leet_session="))
    assert "httponly" in sess_cookie_hdr.lower()
    assert "samesite=strict" in sess_cookie_hdr.lower()
    c.headers["X-CSRF-Token"] = c.cookies.get("leet_csrf", "")

    # SQL injection attempts must fail safely (no 500, no unauthorized data)
    assert c.get("/api/questions/' OR '1'='1").status_code == 404
    assert c.get("/api/leaderboard?q=' OR 1=1--").status_code == 200
    assert c.post("/api/login", json={"email": "' OR '1'='1", "password": "x"}).status_code == 401

    # Path traversal blocked
    assert c.get("/api/solutions/../../etc/passwd").status_code in (404, 410, 422)

    # Student cannot access any admin endpoints
    for ep in ("/api/admin/overview", "/api/admin/students", "/api/admin/backups", "/api/admin/ai/overview"):
        assert c.get(ep).status_code == 403, ep

    # Student login brute-force triggers 429 rate limit
    brute = TestClient(server.app)
    statuses = [brute.post("/api/login", json={"email": "qa5@example.com", "password": "wrong"}).status_code for _ in range(6)]
    assert statuses[-1] == 429
