"""Phase 2 backend-first regression & security tests:
- Question bank import idempotency & exact 5,532 parity (19 unmatched rows preserved with NULL keys)
- Admin override & revision preservation across re-imports
- Sanitized API payloads (no keys/solutions leaked)
- GET /api/solutions/{chapter} guard + LEET_DEPRECATE_BULK_SOLUTIONS=1 -> 410 Gone
- Single-question Learn reveal, auth, rate limiting (429)
- Mock Test lock lifecycle (create, multi-browser 403 on reveal & AptiAI, legitimate release, abandoned expiry)
- Isolated rollback test on a separate DB copy
"""

from __future__ import annotations

import json
import secrets
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import question_bank  # noqa: E402
import questions_api  # noqa: E402
import server  # noqa: E402
from scripts.import_question_bank import import_into_db  # noqa: E402
from scripts.verify_question_bank import verify_db  # noqa: E402


@pytest.fixture()
def p2_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase2.sqlite3"
    monkeypatch.setenv("LEET_DB", str(db_file))
    monkeypatch.setenv("LEET_TESTING", "1")
    monkeypatch.delenv("LEET_DEPRECATE_BULK_SOLUTIONS", raising=False)
    monkeypatch.delenv("LEET_BANK_SOURCE", raising=False)
    questions_api._reveal_rate.clear()

    with closing(server.connect()) as db, db:
        server.ensure_schema(db)
        import_into_db(db, ROOT)
        salt = secrets.token_bytes(16)
        pw_hash = server.password_hash("StudentPass!123", salt)
        uid1 = db.execute(
            "INSERT INTO users(email, salt, hash, name) VALUES(?,?,?,?)",
            ("p2stu1@example.com", salt, pw_hash, "Student One"),
        ).lastrowid
        uid2 = db.execute(
            "INSERT INTO users(email, salt, hash, name) VALUES(?,?,?,?)",
            ("p2stu2@example.com", salt, pw_hash, "Student Two"),
        ).lastrowid
    yield {
        "db_file": db_file,
        "tmp_path": tmp_path,
        "uid1": uid1,
        "uid2": uid2,
        "client": TestClient(server.app),
    }


def _login(client: TestClient, email: str = "p2stu1@example.com"):
    r = client.post("/api/login", json={"email": email, "password": "StudentPass!123"})
    assert r.status_code == 200, r.text
    csrf = client.cookies.get("leet_csrf", "")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return r


def test_import_idempotent_parity_and_19_unmatched(p2_env):
    with closing(server.connect()) as db:
        # Re-run importer to prove idempotency
        import_into_db(db, ROOT)
        report = verify_db(db, ROOT)
        assert report["ok"] is True, report["errors"]
        assert report["topics"] == 39
        assert report["total_questions"] == 5532
        assert report["eligible"] == 2203
        assert report["practice_ineligible"] == 3310
        assert report["source_conflict"] == 3
        assert report["empty_stubs"] == 16
        assert report["keys_matched"] == 5513

        # Verify all 19 unmatched records have eligible=0 and NULL correct_answer
        unmatched = db.execute(
            "SELECT id, eligible, correct_answer, source_conflict, has_text FROM questions WHERE is_custom=0 AND correct_answer IS NULL ORDER BY id"
        ).fetchall()
        assert len(unmatched) == 19
        for qid, elig, ans, conf, has_text in unmatched:
            assert elig == 0
            assert ans is None
            assert (conf == 1 and has_text == 1) or (conf == 0 and has_text == 0)


def test_admin_override_and_custom_question_preserved_across_reimport(p2_env):
    now = int(time.time())
    with closing(server.connect()) as db, db:
        db.execute(
            """INSERT INTO question_overrides(
                   question_id, topic_id, text, options_json, correct_answer, solution, formula,
                   difficulty, revision_no, is_custom, active, updated_at
               ) VALUES('0-0-1', 0, 'OVERRIDE TEXT', '{\"A\":\"1\",\"B\":\"2\"}', 'B', 'OVERRIDE SOL', '', 0.2, 7, 0, 1, ?)""",
            (now,),
        )
        db.execute(
            """INSERT INTO question_overrides(
                   question_id, topic_id, text, options_json, correct_answer, solution, formula,
                   difficulty, revision_no, is_custom, active, updated_at
               ) VALUES('0-custom-abc123', 0, 'CUSTOM Q', '{\"A\":\"X\",\"B\":\"Y\"}', 'A', 'CUSTOM SOL', '', 0.5, 1, 1, 1, ?)""",
            (now,),
        )
        db.execute(
            """INSERT INTO question_revisions(question_id, topic_id, revision_no, payload_json, edited_by, reason, created_at)
               VALUES('0-0-1', 0, 7, '{}', NULL, 'Admin edit', ?)""",
            (now,),
        )
        # Re-run importer — must NEVER overwrite overrides or revisions
        import_into_db(db, ROOT)
        qd = question_bank.get_question("0-0-1", db=db, include_answer=True)
        assert qd["text"] == "OVERRIDE TEXT"
        assert qd["correct_answer"] == "B"
        assert qd["revision_no"] == 7
        cq = question_bank.get_question("0-custom-abc123", db=db, include_answer=True)
        assert cq["text"] == "CUSTOM Q"
        assert db.execute("SELECT COUNT(*) FROM question_revisions WHERE question_id='0-0-1'").fetchone()[0] == 1


def test_sanitized_apis_never_leak_keys_or_solutions(p2_env):
    c = p2_env["client"]
    # Unauthenticated blocked
    assert c.get("/api/topics").status_code == 401
    assert c.get("/api/questions/0-0-1").status_code == 401
    assert c.post("/api/learn/0-0-1/reveal").status_code == 401

    _login(c)
    assert c.get("/api/topics").json()["items"].__len__() == 39
    tmeta = c.get("/api/topics/0/questions").json()
    assert tmeta["total"] > 0

    q = c.get("/api/questions/0-0-1").json()
    for forbidden in ("correct_answer", "solution", "solution_text", "book_solution", "book_page"):
        assert forbidden not in q

    fire = c.get("/api/fire/today").json()
    assert len(fire["questions"]) == 3
    for fq in fire["questions"]:
        for forbidden in ("correct_answer", "solution", "solution_text", "book_solution", "book_page"):
            assert forbidden not in fq


def test_mock_lock_lifecycle_multi_browser_aptiai_and_deprecation(p2_env, monkeypatch):
    monkeypatch.setenv("LEET_DEPRECATE_BULK_SOLUTIONS", "0")
    browser1 = TestClient(server.app)
    browser2 = TestClient(server.app)
    _login(browser1, "p2stu1@example.com")
    _login(browser2, "p2stu1@example.com")

    # Outside active mock test: single-question reveal works & bulk solutions still work when flag=0
    rev_ok = browser1.post("/api/learn/0-0-1/reveal")
    assert rev_ok.status_code == 200
    assert rev_ok.json()["id"] == "0-0-1"
    assert "correct_answer" in rev_ok.json()
    assert browser1.get("/api/solutions/0").status_code == 200

    # Start Mock Test in browser1 -> locks uid1 across ALL browsers
    mq = browser1.post("/api/mock/questions", json={"topics": [0], "level": "easy", "count": 2})
    assert mq.status_code == 201, mq.text
    lock_id = mq.json()["lock_id"]
    for q in mq.json()["questions"]:
        for forbidden in ("correct_answer", "solution", "solution_text", "book_solution", "book_page"):
            assert forbidden not in q

    # Multi-browser protection: browser2 for same uid cannot bypass lock!
    assert browser2.post("/api/learn/0-0-1/reveal").status_code == 403
    assert browser2.get("/api/solutions/0").status_code == 403
    assert browser2.post(
        "/api/ai/explain",
        json={"question_id": "0-0-1", "mode": "explain", "source": "learn"},
    ).status_code == 403

    # Another student (uid2) is unaffected
    other = TestClient(server.app)
    _login(other, "p2stu2@example.com")
    assert other.post("/api/learn/0-0-1/reveal").status_code == 200
    # Other student cannot release uid1's lock
    assert other.post(f"/api/mock/locks/{lock_id}/release").status_code == 403

    # Legitimate release by owner restores access
    rel = browser1.post(f"/api/mock/locks/{lock_id}/release")
    assert rel.status_code == 200
    assert browser2.post("/api/learn/0-0-1/reveal").status_code == 200

    # Abandoned lock auto-expiry preserves student data and unblocks reveal
    mq2 = browser1.post("/api/mock/questions", json={"topics": [0], "level": "easy", "count": 1})
    lock2 = mq2.json()["lock_id"]
    with closing(server.connect()) as db, db:
        db.execute("INSERT OR IGNORE INTO mastery(uid, q) VALUES(?, '0-0-1')", (p2_env["uid1"],))
        db.execute("UPDATE active_mock_locks SET expires_at=? WHERE lock_id=?", (int(time.time()) - 10, lock2))
    assert browser1.post("/api/learn/0-0-1/reveal").status_code == 200
    with closing(server.connect()) as db:
        st = db.execute("SELECT status FROM active_mock_locks WHERE lock_id=?", (lock2,)).fetchone()[0]
        assert st == "expired"
        assert db.execute("SELECT COUNT(*) FROM mastery WHERE uid=? AND q='0-0-1'", (p2_env["uid1"],)).fetchone()[0] == 1

    # Deprecation toggle ON: bulk solutions always return 410 Gone
    monkeypatch.setenv("LEET_DEPRECATE_BULK_SOLUTIONS", "1")
    assert browser1.get("/api/solutions/0").status_code == 410


def test_reveal_rate_limiting_blocks_bulk_enumeration(p2_env):
    c = p2_env["client"]
    _login(c)
    statuses = [c.post("/api/learn/0-0-1/reveal").status_code for _ in range(questions_api.REVEAL_MAX_PER_WINDOW + 2)]
    assert statuses.count(200) == questions_api.REVEAL_MAX_PER_WINDOW
    assert statuses[-1] == 429


def test_rollback_to_legacy_source_on_isolated_copy(p2_env, monkeypatch):
    iso_copy = p2_env["tmp_path"] / "rollback_copy.sqlite3"
    shutil.copy2(p2_env["db_file"], iso_copy)
    monkeypatch.setenv("LEET_DB", str(iso_copy))
    monkeypatch.setenv("LEET_BANK_SOURCE", "legacy")
    with closing(sqlite3.connect(iso_copy)) as db:
        assert question_bank._use_db_source(db) is False
        qd = question_bank.get_question("0-0-1", db=db, include_answer=True)
        assert qd is not None and qd["correct_answer"] is not None
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
