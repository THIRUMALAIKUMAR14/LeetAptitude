import secrets
import sys
import time
from contextlib import closing
from pathlib import Path

import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import admin_security
import server
import setup_admin

ADMIN_PW = "TestAdmin#Secure2026!"
S1_EMAIL = "s1.ultimate@example.com"
S2_EMAIL = "s2.ultimate@example.com"
STUDENT_PW = "StudentPass#2026!"


@pytest.fixture()
def iso_env(tmp_path, monkeypatch):
    db_file = tmp_path / "ultimate_test.sqlite3"
    master_key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("LEET_DB", str(db_file))
    monkeypatch.setenv("LEET_MFA_MASTER_KEY", master_key)
    monkeypatch.setenv("LEET_TESTING", "1")
    monkeypatch.setenv("LEET_RP_ID", "testserver")
    monkeypatch.setenv("LEET_RP_ORIGIN", "http://testserver")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with closing(server.connect()) as db, db:
        server.ensure_schema(db)
        setup_admin.provision(ADMIN_PW)
        for email, name in [(S1_EMAIL, "Student One"), (S2_EMAIL, "Student Two")]:
            salt = secrets.token_bytes(16)
            db.execute(
                "INSERT INTO users(email, salt, hash, name, email_verified) VALUES(?,?,?,?,1)",
                (email, salt, server.password_hash(STUDENT_PW, salt), name),
            )

    c1 = TestClient(server.app, base_url="http://testserver")
    c2 = TestClient(server.app, base_url="http://testserver")
    admin_c = TestClient(server.app, base_url="http://testserver")
    return c1, c2, admin_c, db_file


def _login_student(client: TestClient, email: str):
    r = client.post("/api/login", json={"email": email, "password": STUDENT_PW})
    assert r.status_code == 200, r.text
    csrf = client.cookies.get("leet_csrf", "")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return r.json()


def _login_admin(admin_c: TestClient):
    with closing(server.connect()) as db, db:
        uid = db.execute("SELECT id FROM users WHERE email=?", (server.ADMIN,)).fetchone()[0]
        tok_out = admin_security.create_enrollment_token(db, uid)
    start = admin_c.post(
        "/api/admin/mfa/enroll/start",
        json={"email": server.ADMIN, "password": ADMIN_PW, "enrollment_token": tok_out},
    )
    assert start.status_code == 200, start.text
    data = start.json()
    code = pyotp.TOTP(data["manual_key"], digits=6, interval=30).now()
    ver = admin_c.post(
        "/api/admin/mfa/enroll/verify",
        json={"enroll_challenge": data["enroll_challenge"], "code": code},
    )
    assert ver.status_code == 200, ver.text


def _csrf_headers(client: TestClient) -> dict[str, str]:
    csrf = client.cookies.get("leet_csrf", "")
    return {"X-CSRF-Token": csrf} if csrf else {}


def test_learning_mistakes_bookmarks_heatmap_analytics_and_recs(iso_env):
    c1, c2, _admin, _db = iso_env
    _login_student(c1, S1_EMAIL)
    _login_student(c2, S2_EMAIL)

    # Wrong answer in Learn -> captured in Mistake Notebook
    r_wrong = c1.post("/api/learn/solve", json={"id": "0-0-1", "answer": "A", "time_spent_ms": 5000})
    assert r_wrong.status_code == 200
    assert r_wrong.json()["correct"] is False

    mistakes = c1.get("/api/mistakes").json()["items"]
    assert any(m["question_id"] == "0-0-1" for m in mistakes)

    # Retry mistake with correct answer 'C'
    r_retry = c1.post("/api/mistakes/0-0-1/retry", json={"answer": "C", "time_spent_ms": 3000})
    assert r_retry.status_code == 200
    assert r_retry.json()["correct"] is True

    # Bookmarks & user isolation
    col = c1.post("/api/bookmark-collections", json={"name": "Finals Prep"})
    assert col.status_code == 201
    bm = c1.post("/api/bookmarks", json={"question_id": "0-0-1", "collection_id": col.json()["id"], "note": "Review place value"})
    assert bm.status_code == 201
    assert len(c1.get("/api/bookmarks").json()["items"]) == 1
    assert len(c2.get("/api/bookmarks").json()["items"]) == 0
    assert c2.delete("/api/bookmarks/0-0-1").status_code == 404

    # Profile, Heatmap, Analytics, Recommendations, Theme
    assert c1.put("/api/profile", json={"username": "scholar_one", "college_name": "MIT", "graduation_year": 2027}).status_code == 200
    prof = c1.get("/api/profile").json()
    assert prof["profile"]["username"] == "scholar_one"

    hm = c1.get("/api/heatmap").json()
    assert len(hm["days"]) >= 364
    assert hm["summary"]["total_active_days"] >= 1

    ana = c1.get("/api/analytics?range=30d").json()
    assert ana["summary"]["total_attempted"] == 2
    assert ana["summary"]["unique_solved"] >= 1

    recs = c1.get("/api/recommendations").json()
    assert "recommended_topic" in recs

    pref = c1.put("/api/preferences", json={"theme": "dark", "reduced_motion": True}).json()
    assert pref["theme"] == "dark"


def test_live_battle_websocket_and_leaderboard(iso_env):
    c1, c2, _admin, _db = iso_env
    u1 = _login_student(c1, S1_EMAIL)
    u2 = _login_student(c2, S2_EMAIL)

    # Quick match does not match student with themselves
    qm1 = c1.post("/api/battle/quick-match", json={"difficulty": "easy", "topics": [0], "question_count": 5, "time_per_question": 30})
    assert qm1.status_code == 200
    assert qm1.json()["matched"] is False
    qm1_again = c1.post("/api/battle/quick-match", json={"difficulty": "easy", "topics": [0], "question_count": 5, "time_per_question": 30})
    assert qm1_again.json()["matched"] is False

    # Create private 5-question room and join with Student 2
    room_res = c1.post("/api/battle/rooms", json={"topics": [0], "question_count": 5, "difficulty": "easy", "time_per_question": 30, "visibility": "private"})
    assert room_res.status_code == 201
    room = room_res.json()
    join_res = c2.post("/api/battle/rooms/join", json={"room_code": room["room_code"]})
    assert join_res.status_code == 200

    with c1, c1.websocket_connect(f"/ws/battle/{room['id']}") as ws1, c1.websocket_connect(f"/ws/battle/{room['id']}", headers={"cookie":"leet_session="+c2.cookies["leet_session"]}) as ws2:
        ws1.receive_json()
        ws2.receive_json()
        ws1.send_json({"type": "ready", "ready": True})
        ws1.receive_json()
        ws2.receive_json()
        ws2.send_json({"type": "ready", "ready": True})

        # Receive active state
        state_msg = ws1.receive_json()
        while state_msg.get("type") != "state" or state_msg["state"]["status"] != "active":
            state_msg = ws1.receive_json()

        # Verify correct_answer is NOT exposed during active battle
        cq = state_msg["state"]["current_question"]
        assert "correct_answer" not in cq

        # AptiAI must be blocked during active battle
        ai_blocked = c1.post("/api/ai/explain", json={"question_id": cq["id"], "mode": "explain"})
        assert ai_blocked.status_code == 403

        # Play through all 5 questions
        for idx in range(5):
            ws1.send_json({"type": "submit_answer", "q_index": idx, "answer": "A"})
            ws2.send_json({"type": "submit_answer", "q_index": idx, "answer": "B"})
            # Drain until next question or battle_finished
            while True:
                m = ws1.receive_json()
                if m.get("type") == "battle_finished":
                    assert len(m["result"]["players"]) == 2
                    assert len(m["result"]["solutions"]) == 5
                    break
                if m.get("type") == "state" and m["state"]["current_index"] > idx:
                    break

    # Leaderboard excludes admin & returns valid entries
    lb = c1.get("/api/leaderboard?mode=all_time").json()
    assert lb["total"] >= 1
    assert lb["my_entry"]["uid"] == u1["id"]


def test_ai_fallback_company_prep_certificates_and_admin_ops(iso_env):
    c1, _c2, admin_c, _db = iso_env
    u1 = _login_student(c1, S1_EMAIL)
    _login_admin(admin_c)

    # Student cannot access admin endpoints
    assert c1.get("/api/admin/overview").status_code == 403

    # AptiAI fallback when no key configured
    ai_st = c1.get("/api/ai/status").json()
    assert ai_st["ai_available"] is False
    ai_exp = c1.post("/api/ai/explain", json={"question_id": "0-0-1", "mode": "explain"}).json()
    assert ai_exp["ai_generated"] is False
    assert "official_answer" in ai_exp

    # Company Prep assessment + Certificate claim + PDF + Public Verify + Admin Revoke
    comp = c1.get("/api/companies").json()["items"]
    assert len(comp) >= 12
    start = c1.post("/api/companies/tcs/assessment/start", json={"question_count": 5}).json()
    assert len(start["questions"]) == 5

    # Answer all 5 correctly using question_bank on server side for test
    import question_bank as qb
    ans_map = {q["id"]: qb.get_correct_answer(q["id"]) for q in start["questions"]}
    sub = c1.post("/api/companies/tcs/assessment/submit", json={"assessment_id": start["assessment_id"], "answers": ans_map, "time_spent_ms": 15000}).json()
    assert sub["accuracy"] == 100.0

    claim = c1.post("/api/certificates/claim", json={"cert_type": "company_milestone", "reference_key": "tcs"})
    assert claim.status_code == 201
    cert_id = claim.json()["id"]

    pdf_res = c1.get(f"/api/certificates/{cert_id}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.content[:4] == b"%PDF"

    pub_ver = c1.get(f"/api/verify-certificate/{cert_id}").json()
    assert pub_ver["valid"] is True

    # Question Error Report -> Admin Resolve
    rep = c1.post("/api/questions/0-0-1/report", json={"category": "Formatting problem", "description": "Minor spacing"}).json()
    assert rep["reported"] is True

    hdrs = _csrf_headers(admin_c)
    assert admin_c.get("/api/admin/overview").status_code == 200
    assert admin_c.post(f"/api/admin/reports/{rep['id']}/resolve", json={"status": "resolved", "admin_note": "Fixed"}, headers=hdrs).status_code == 200

    # Admin Backup & Isolated Restore Test
    bak = admin_c.post("/api/admin/backups/create", json={}, headers=hdrs)
    assert bak.status_code == 201
    fname = bak.json()["filename"]
    assert bak.json()["integrity_ok"] is True

    rst = admin_c.post("/api/admin/backups/test-restore", json={"filename": fname, "confirm": True}, headers=hdrs)
    assert rst.status_code == 200
    assert rst.json()["ok"] is True

    # Admin Certificate Revocation
    rev = admin_c.post(f"/api/admin/certificates/{cert_id}/revoke", json={"reason": "Test revocation"}, headers=hdrs)
    assert rev.status_code == 200
    assert c1.get(f"/api/verify-certificate/{cert_id}").json()["valid"] is False

    # Admin Student Suspend & Reactivate
    assert admin_c.post(f"/api/admin/students/{u1['id']}/suspend", json={}, headers=hdrs).status_code == 200
    assert c1.get("/api/me").status_code == 401  # revoked session
    assert c1.post("/api/login", json={"email": S1_EMAIL, "password": STUDENT_PW}).status_code == 403
    assert admin_c.post(f"/api/admin/students/{u1['id']}/reactivate", json={}, headers=hdrs).status_code == 200
