"""Phase 3 tests: Server-Authoritative Mock Test Engine, Student CSRF default-on,
and Bulk Solution HTTP 410 Gone default-on."""

from __future__ import annotations

import secrets
import sys
import time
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
def p3_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase3.sqlite3"
    monkeypatch.setenv("LEET_DB", str(db_file))
    monkeypatch.setenv("LEET_TESTING", "1")
    monkeypatch.delenv("LEET_DEPRECATE_BULK_SOLUTIONS", raising=False)
    monkeypatch.delenv("LEET_ENFORCE_STUDENT_CSRF", raising=False)
    with closing(server.connect()) as db, db:
        server.ensure_schema(db)
        import_into_db(db, ROOT)
        salt = secrets.token_bytes(16)
        pw_hash = server.password_hash("StudentPass!123", salt)
        uid1 = db.execute(
            "INSERT INTO users(email, salt, hash, name) VALUES(?,?,?,?)",
            ("p3stu1@example.com", salt, pw_hash, "Student One"),
        ).lastrowid
        uid2 = db.execute(
            "INSERT INTO users(email, salt, hash, name) VALUES(?,?,?,?)",
            ("p3stu2@example.com", salt, pw_hash, "Student Two"),
        ).lastrowid
    yield {"db_file": db_file, "uid1": uid1, "uid2": uid2}


def _csrf(client: TestClient) -> dict[str, str]:
    tok = client.cookies.get("leet_csrf", "")
    return {"X-CSRF-Token": tok} if tok else {}


def _login(client: TestClient, email: str = "p3stu1@example.com"):
    r = client.post("/api/login", json={"email": email, "password": "StudentPass!123"})
    assert r.status_code == 200, r.text
    return r


def test_defaults_enforce_student_csrf_and_bulk_410(p3_env):
    c = TestClient(server.app)
    _login(c)

    # Bulk solution endpoint MUST return 410 Gone by default
    assert c.get("/api/solutions/0").status_code == 410

    # Student CSRF MUST be enforced by default (missing/invalid rejected, valid accepted)
    assert c.post("/api/feedback", json={"message": "no csrf"}).status_code == 403
    assert c.post("/api/feedback", json={"message": "bad csrf"}, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert c.post("/api/feedback", json={"message": "valid csrf"}, headers=_csrf(c)).status_code == 201


def test_mock_start_answer_submit_idempotency_and_history(p3_env):
    c = TestClient(server.app)
    other = TestClient(server.app)
    _login(c, "p3stu1@example.com")
    _login(other, "p3stu2@example.com")

    # Start timed medium mock test
    r_start = c.post(
        "/api/mock/start",
        json={"topics": [0], "level": "medium", "count": 3},
        headers=_csrf(c),
    )
    assert r_start.status_code == 201, r_start.text
    data = r_start.json()
    sid = data["session_id"]
    assert data["duration_seconds"] > 0
    assert data["remaining_seconds"] > 0
    assert len(data["questions"]) == 3
    for q in data["questions"]:
        for forbidden in ("correct_answer", "solution", "solution_text", "book_solution", "book_page"):
            assert forbidden not in q

    # Cannot start a second concurrent active mock test
    r_dup = c.post(
        "/api/mock/start",
        json={"topics": [0], "level": "easy", "count": 1},
        headers=_csrf(c),
    )
    assert r_dup.status_code == 409

    # Multi-browser recovery via GET /api/mock/active returns same locked session
    c2 = TestClient(server.app)
    _login(c2, "p3stu1@example.com")
    active = c2.get("/api/mock/active").json()
    assert active["active"] is True
    assert active["session"]["session_id"] == sid

    # Active mock session blocks Learn reveal & AptiAI across browsers
    assert c2.post("/api/learn/0-0-1/reveal", headers=_csrf(c2)).status_code == 403
    assert c2.post(
        "/api/ai/explain",
        json={"question_id": "0-0-1", "mode": "explain", "source": "learn"},
        headers=_csrf(c2),
    ).status_code == 403

    # Ownership check: another student cannot answer, view result, or submit
    q0 = data["questions"][0]["id"]
    assert other.post(
        f"/api/mock/{sid}/answer",
        json={"question_id": q0, "answer": "A"},
        headers=_csrf(other),
    ).status_code == 403
    assert other.post(f"/api/mock/{sid}/submit", headers=_csrf(other)).status_code == 403

    # Reject question ID not in this session
    assert c.post(
        f"/api/mock/{sid}/answer",
        json={"question_id": "10-0-1", "answer": "A"},
        headers=_csrf(c),
    ).status_code == 422

    # Save valid answer and verify persisted in active recovery
    r_ans = c.post(
        f"/api/mock/{sid}/answer",
        json={"question_id": q0, "answer": "A"},
        headers=_csrf(c),
    )
    assert r_ans.status_code == 200
    assert c2.get("/api/mock/active").json()["session"]["answers"][q0] == "A"

    # Submit and verify server-authoritative receipt + idempotency
    r_sub1 = c.post(f"/api/mock/{sid}/submit", headers=_csrf(c))
    assert r_sub1.status_code == 200
    rec1 = r_sub1.json()
    assert rec1["status"] == "submitted"
    assert rec1["total"] == 3
    assert rec1["unanswered_count"] == 2
    assert len(rec1["topic_breakdown"]) >= 1
    assert len(rec1["difficulty_breakdown"]) >= 1
    assert len(rec1["review"]) == 3

    r_sub2 = c.post(f"/api/mock/{sid}/submit", headers=_csrf(c))
    assert r_sub2.status_code == 200
    assert r_sub2.json() == rec1

    # Mock lock released after submit -> Learn reveal works again
    assert c.post("/api/learn/0-0-1/reveal", headers=_csrf(c)).status_code == 200

    # History & result endpoints reflect completed test
    hist = c.get("/api/mock/history").json()["items"]
    assert len(hist) == 1
    assert hist[0]["session_id"] == sid
    assert c.get(f"/api/mock/{sid}/result").json()["session_id"] == sid
    assert other.get(f"/api/mock/{sid}/result").status_code == 403


def test_expired_mock_auto_finalizes_and_rejects_late_answers(p3_env):
    c = TestClient(server.app)
    _login(c)
    r_start = c.post(
        "/api/mock/start",
        json={"topics": [0], "level": "hard", "count": 2},
        headers=_csrf(c),
    )
    assert r_start.status_code == 201
    sid = r_start.json()["session_id"]
    q0 = r_start.json()["questions"][0]["id"]

    # Force expiry on server
    with closing(server.connect()) as db, db:
        db.execute("UPDATE mock_sessions SET expires_at=? WHERE id=?", (int(time.time()) - 5, sid))

    # Late answer MUST be rejected with 409 and auto-finalize the session
    r_late = c.post(
        f"/api/mock/{sid}/answer",
        json={"question_id": q0, "answer": "B"},
        headers=_csrf(c),
    )
    assert r_late.status_code == 409

    res = c.get(f"/api/mock/{sid}/result")
    assert res.status_code == 200
    assert res.json()["status"] == "expired"
    assert res.json()["unanswered_count"] == 2
