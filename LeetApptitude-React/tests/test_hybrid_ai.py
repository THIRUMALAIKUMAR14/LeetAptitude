"""Comprehensive isolated automated tests for the LeetApptitude Hybrid AI Tutor."""

from __future__ import annotations

import asyncio
import secrets
import sys
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, patch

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
from ai.providers.gemini_provider import GeminiProviderError, get_gemini_breaker
from ai.providers.ollama_provider import OllamaProviderError
from ai.schemas import (
    VALIDATION_ADMIN_APPROVED,
    VALIDATION_CONFLICTING_ANSWER,
    VALIDATION_DETERMINISTICALLY_VERIFIED,
    VALIDATION_NEEDS_REVIEW,
    VALIDATION_REJECTED,
)
from ai.services.explanation_cache import get_l1_cache
from ai.services.math_verifier import safe_eval_numeric, verify_explanation
from question_bank import get_question

ADMIN_PW = "TestAdmin#HybridAI2026!"
S1_EMAIL = "ai.s1@example.com"
S2_EMAIL = "ai.s2@example.com"
STUDENT_PW = "StudentPass#2026!"
SAMPLE_QID = "0-0-1"


@pytest.fixture()
def ai_env(tmp_path, monkeypatch):
    db_file = tmp_path / "hybrid_ai_test.sqlite3"
    master_key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("LEET_DB", str(db_file))
    monkeypatch.setenv("LEET_MFA_MASTER_KEY", master_key)
    monkeypatch.setenv("LEET_TESTING", "1")
    monkeypatch.setenv("LEET_RP_ID", "testserver")
    monkeypatch.setenv("LEET_RP_ORIGIN", "http://testserver")
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key-for-mocked-tests-only")
    monkeypatch.setenv("OLLAMA_ENABLED", "true")
    monkeypatch.setenv("GEMINI_DAILY_REQUEST_BUDGET", "50")
    monkeypatch.setenv("AI_USER_HOURLY_LIMIT", "10")
    monkeypatch.setenv("AI_USER_DAILY_LIMIT", "30")

    get_l1_cache().clear()
    get_gemini_breaker().reset()

    with closing(server.connect()) as db, db:
        server.ensure_schema(db)
        setup_admin.provision(ADMIN_PW)
        for email, name in [(S1_EMAIL, "AI Student One"), (S2_EMAIL, "AI Student Two")]:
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


def _csrf(client: TestClient) -> dict[str, str]:
    tok = client.cookies.get("leet_csrf", "")
    return {"X-CSRF-Token": tok} if tok else {}


def _good_mock_text(qd: dict) -> str:
    ans = qd["correct_answer"]
    val = qd["options"].get(ans, "")
    return (
        "1. Understand the Question\nSolve the given aptitude problem.\n"
        "2. Given Information\n600 - 500 = 100\n"
        f"6. Final Answer: {ans}) {val}\n"
        "8. Common Mistakes\nCheck the formula carefully."
    )


def test_math_verifier_safe_ast_and_conflicts():
    assert float(safe_eval_numeric("(100 / 500) * 100")) == 20.0
    assert safe_eval_numeric("__import__('os').system('echo hi')") is None
    assert safe_eval_numeric("2 ** 1000") is None

    qd = {
        "options": {"A": "10%", "B": "15%", "C": "20%", "D": "25%"},
        "correct_answer": "C",
    }
    ok = verify_explanation(
        "Profit = 600 - 500 = 100\nProfit % = (100 / 500) * 100 = 20\nFinal Answer: C) 20%",
        qd,
        "explain",
    )
    assert ok["validation_status"] == VALIDATION_DETERMINISTICALLY_VERIFIED

    conflict = verify_explanation("Final Answer: A) 10%", qd, "explain")
    assert conflict["validation_status"] == VALIDATION_CONFLICTING_ANSWER
    assert conflict["flagged_for_review"] is True

    step_err = verify_explanation("Profit = 600 - 500 = 999\nFinal Answer: C) 20%", qd, "explain")
    assert step_err["validation_status"] == VALIDATION_NEEDS_REVIEW

    hint_leak = verify_explanation("The final answer is C", qd, "hint")
    assert hint_leak["validation_status"] == VALIDATION_NEEDS_REVIEW
    hint_ok = verify_explanation("Find the difference between SP and CP, then divide by CP.", qd, "hint")
    assert hint_ok["validation_status"] == VALIDATION_DETERMINISTICALLY_VERIFIED


def test_gemini_success_then_permanent_cache_hit(ai_env):
    c1, c2, _admin, _db = ai_env
    _login_student(c1, S1_EMAIL)
    _login_student(c2, S2_EMAIL)
    with closing(server.connect()) as db:
        qd = get_question(SAMPLE_QID, db=db, include_answer=True)
    mock_text = _good_mock_text(qd)

    with patch(
        "ai.services.hybrid_router.generate_with_gemini",
        new=AsyncMock(return_value={"text": mock_text, "provider": "gemini", "model_name": "gemini-2.5-flash", "latency_ms": 120}),
    ) as m_gem:
        r1 = c1.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "explain", "language": "english"})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["ai_generated"] is True
        assert d1["provider"] == "gemini"
        assert d1["cached"] is False
        assert d1["validation_status"] == VALIDATION_DETERMINISTICALLY_VERIFIED
        assert m_gem.call_count == 1

        # Student 2 requests same explanation -> L1 cache hit, NO new Gemini call
        r2 = c2.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "explain", "language": "english"})
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["cached"] is True
        assert d2["cache_level"] == "L1"
        assert m_gem.call_count == 1

        # Clear L1 to simulate server restart -> L2 SQLite persistence hit!
        get_l1_cache().clear()
        r3 = c2.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "explain", "language": "english"})
        assert r3.status_code == 200
        assert r3.json()["cached"] is True
        assert r3.json()["cache_level"] == "L2"
        assert m_gem.call_count == 1


def test_gemini_failover_to_ollama_and_original_fallback(ai_env):
    c1, _c2, _admin, _db = ai_env
    _login_student(c1, S1_EMAIL)
    with closing(server.connect()) as db:
        qd = get_question(SAMPLE_QID, db=db, include_answer=True)
    mock_text = _good_mock_text(qd)

    # Gemini timeout -> Ollama succeeds
    with patch("ai.services.hybrid_router.generate_with_gemini", new=AsyncMock(side_effect=GeminiProviderError("TIMEOUT", "timeout"))), \
         patch("ai.services.hybrid_router.generate_with_ollama", new=AsyncMock(return_value={"text": mock_text, "provider": "ollama", "model_name": "qwen3:1.7b", "latency_ms": 800})):
        r = c1.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "simple_english", "language": "english"})
        assert r.status_code == 200
        assert r.json()["provider"] == "ollama"
        assert r.json()["ai_generated"] is True

    # Both fail -> Original verified solution fallback (never blank)
    with patch("ai.services.hybrid_router.generate_with_gemini", new=AsyncMock(side_effect=GeminiProviderError("PROVIDER_OUTAGE", "down"))), \
         patch("ai.services.hybrid_router.generate_with_ollama", new=AsyncMock(side_effect=OllamaProviderError("UNAVAILABLE", "not running"))):
        r = c1.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "shortcut", "language": "english"})
        assert r.status_code == 200
        d = r.json()
        assert d["ai_generated"] is False
        assert d["provider"] == "original_solution"
        assert d["explanation"]


def test_conflicting_ai_answer_flagged_not_published(ai_env):
    c1, _c2, _admin, _db = ai_env
    _login_student(c1, S1_EMAIL)
    with closing(server.connect()) as db:
        qd = get_question(SAMPLE_QID, db=db, include_answer=True)
    wrong_opt = "A" if qd["correct_answer"] != "A" else "B"

    with patch("ai.services.hybrid_router.generate_with_gemini", new=AsyncMock(return_value={"text": f"Final Answer: {wrong_opt}", "provider": "gemini", "model_name": "gemini-2.5-flash", "latency_ms": 90})):
        r = c1.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "beginner", "language": "english"})
        assert r.status_code == 200
        d = r.json()
        assert d["ai_generated"] is False
        assert d["validation_status"] == VALIDATION_CONFLICTING_ANSWER


def test_invalid_question_and_mistake_privacy(ai_env):
    c1, c2, _admin, _db = ai_env
    _login_student(c1, S1_EMAIL)
    _login_student(c2, S2_EMAIL)

    assert c1.post("/api/ai/explain", json={"question_id": "999-999-999", "mode": "explain"}).status_code == 404

    with closing(server.connect()) as db:
        qd = get_question(SAMPLE_QID, db=db, include_answer=True)
    with patch("ai.services.hybrid_router.generate_with_gemini", new=AsyncMock(return_value={"text": _good_mock_text(qd), "provider": "gemini", "model_name": "gemini-2.5-flash", "latency_ms": 90})) as m_gem:
        r1 = c1.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "mistake", "selected_answer": "A"})
        r2 = c2.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "mistake", "selected_answer": "A"})
        assert r1.status_code == 200 and r2.status_code == 200
        # Private mistake mode MUST NOT share across different students
        assert m_gem.call_count == 2


def test_tamil_tanglish_and_active_assessment_blocking(ai_env):
    c1, _c2, _admin, _db = ai_env
    u1 = _login_student(c1, S1_EMAIL)

    with closing(server.connect()) as db:
        qd = get_question(SAMPLE_QID, db=db, include_answer=True)
    with patch("ai.services.hybrid_router.generate_with_gemini", new=AsyncMock(return_value={"text": _good_mock_text(qd), "provider": "gemini", "model_name": "gemini-2.5-flash", "latency_ms": 80})):
        rt = c1.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "tamil"})
        assert rt.status_code == 200 and rt.json()["language"] == "tamil"
        rtg = c1.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "tanglish"})
        assert rtg.status_code == 200 and rtg.json()["language"] == "tanglish"

    # Mock/assessment source blocked before cache
    rb = c1.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "tamil", "source": "mock_test"})
    assert rb.status_code == 403

    # Active Live Battle blocks even cached questions
    with closing(server.connect()) as db, db:
        db.execute(
            "INSERT INTO battle_rooms(id, room_code, host_uid, status, created_at, expires_at) VALUES('r1','CODE01',?,'active',?,?)",
            (u1["id"], int(time.time()), int(time.time()) + 3600),
        )
        db.execute(
            "INSERT INTO battle_players(room_id, uid, role, joined_at, last_seen_at) VALUES('r1',?,'host',?,?)",
            (u1["id"], int(time.time()), int(time.time())),
        )
    assert c1.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "tamil"}).status_code == 403


def test_quota_budget_admin_security_review_and_queue(ai_env):
    c1, _c2, admin_c, _db = ai_env
    _login_student(c1, S1_EMAIL)

    # Unauthorized admin access rejected
    assert c1.get("/api/admin/ai/overview").status_code in (401, 403)
    assert admin_c.get("/api/admin/ai/overview").status_code in (401, 403)

    _login_admin(admin_c)
    ov = admin_c.get("/api/admin/ai/overview")
    assert ov.status_code == 200
    assert ov.json()["total_questions"] > 0

    # Ensure API keys are NEVER returned
    prov_resp = admin_c.get("/api/admin/ai/providers")
    assert prov_resp.status_code == 200
    assert "fake-test-key" not in prov_resp.text

    # Generate one explanation and approve/edit/restore/reject via admin API
    with closing(server.connect()) as db:
        qd = get_question(SAMPLE_QID, db=db, include_answer=True)
    with patch("ai.services.hybrid_router.generate_with_gemini", new=AsyncMock(return_value={"text": _good_mock_text(qd), "provider": "gemini", "model_name": "gemini-2.5-flash", "latency_ms": 95})):
        r = c1.post("/api/ai/explain", json={"question_id": SAMPLE_QID, "mode": "explain", "language": "english"})
        exp_id = r.json()["explanation_id"]

    hdr = _csrf(admin_c)
    assert admin_c.post(f"/api/admin/ai/reviews/{exp_id}/approve", json={"note": "Looks great"}, headers=hdr).status_code == 200
    assert admin_c.put(
        f"/api/admin/ai/explanations/{exp_id}",
        json={"explanation_content": "Updated clear explanation text for students.", "final_answer": qd["correct_answer"], "note": "Clarified step 2", "approve": True},
        headers=hdr,
    ).status_code == 200
    revs = admin_c.get(f"/api/admin/ai/explanations/{exp_id}/revisions").json()["items"]
    assert len(revs) >= 2
    assert admin_c.post(f"/api/admin/ai/explanations/{exp_id}/restore/{revs[0]['revision_no']}", headers=hdr).status_code == 200

    # Updating the question invalidates cached explanations (marks outdated, does not delete)
    up_q = admin_c.put(
        f"/api/admin/questions/{SAMPLE_QID}",
        json={
            "topic_id": qd["topic_id"],
            "text": qd["text"] + " ",
            "options": qd["options"],
            "correct_answer": qd["correct_answer"],
            "solution": qd.get("solution", ""),
            "formula": qd.get("formula", ""),
            "difficulty": qd.get("difficulty_score", 0.5),
            "reason": "Typo fix",
        },
        headers=hdr,
    )
    assert up_q.status_code == 200
    with closing(server.connect()) as db:
        row = db.execute("SELECT is_outdated, admin_review_status FROM ai_explanations WHERE id=?", (exp_id,)).fetchone()
        assert row[0] == 1
        assert row[1] == "needs_review"

    # Reject explanation
    assert admin_c.post(f"/api/admin/ai/reviews/{exp_id}/reject", json={"note": "Outdated"}, headers=hdr).status_code == 200
    with closing(server.connect()) as db:
        assert db.execute("SELECT validation_status FROM ai_explanations WHERE id=?", (exp_id,)).fetchone()[0] == VALIDATION_REJECTED

    # Background generation queue pause / resume / cancel
    gs = admin_c.post(
        "/api/admin/ai/generation/start",
        json={"question_ids": ["0-0-2", "0-0-3"], "modes": ["explain"], "languages": ["english"], "provider": "ollama"},
        headers=hdr,
    )
    assert gs.status_code == 200
    assert admin_c.post("/api/admin/ai/generation/pause", headers=hdr).status_code == 200
    assert admin_c.post("/api/admin/ai/generation/resume", headers=hdr).status_code == 200
    assert admin_c.post("/api/admin/ai/generation/cancel", headers=hdr).status_code == 200

    # Student quota enforcement (set hourly limit to 1)
    assert admin_c.put("/api/admin/ai/settings", json={"user_hourly_limit": 1, "gemini_daily_request_budget": 1}, headers=hdr).status_code == 200
    usage = c1.get("/api/ai/usage").json()
    assert usage["hourly_remaining"] == 0
    assert c1.post("/api/ai/explain", json={"question_id": "0-0-2", "mode": "formula"}).json()["provider"] == "original_solution"
