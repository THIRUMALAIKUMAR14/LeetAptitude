"""Phase 3: Server-Authoritative Mock Test Engine.

The server owns:
- Topic & difficulty validation and eligible question selection
- Session ID, start time, duration, and expiration (never client-controlled)
- Answer persistence with ownership & expiry checks
- Final scoring, topic/difficulty analytics, personal-best receipt, and history
- Synchronized active_mock_locks so Learn reveal and AptiAI are blocked across all browsers
"""

from __future__ import annotations

import json
import random
import sqlite3
import time
import uuid
from contextlib import closing
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from game import today as ist_today
from question_bank import TOPIC_NAMES, get_correct_answer, get_question, list_eligible_questions

VALID_LEVELS = ("easy", "medium", "hard")
EASY_SAFETY_EXPIRY_SECONDS = 2 * 3600  # 2h max safety TTL for untimed easy sessions


def _question_duration_seconds(qd: dict[str, Any], level: str) -> int:
    tid = int(qd.get("topic_id", 0))
    text_len = len(qd.get("text") or "")
    topic_mult = 1.45 if tid >= 35 else (1.25 if tid in (3, 4, 8, 9, 23, 24, 29, 30) else 1.0)
    size_mult = min(1.35, 1.0 + text_len / 1500.0)
    base = 115 if level == "medium" else 65
    return max(30, round(base * topic_mult * size_mult))


def _sanitize_question(qd: dict[str, Any]) -> dict[str, Any]:
    clean = dict(qd)
    for forbidden in ("correct_answer", "solution", "solution_text", "book_solution", "book_page"):
        clean.pop(forbidden, None)
    return clean


def _finalize_mock_session(db: sqlite3.Connection, session_row: tuple, *, expired: bool = False) -> dict[str, Any]:
    """Idempotently evaluate and finalize a server-authoritative mock session."""
    (
        sid, uid, topics_json, level, qids_json, answers_json, answer_times_json,
        status, started_at, expires_at, signature, duration_seconds, receipt_json,
    ) = session_row

    if status in ("submitted", "expired") and receipt_json:
        return json.loads(receipt_json)

    from learning_features import record_attempt
    from questions_api import release_user_mock_locks

    now = int(time.time())
    qids: list[str] = json.loads(qids_json or "[]")
    answers: dict[str, str] = json.loads(answers_json or "{}")
    answer_times: dict[str, int] = json.loads(answer_times_json or "{}")
    date_s = ist_today().isoformat()

    # Check historical personal best BEFORE inserting this run
    best_row = db.execute("SELECT MAX(score) FROM runs WHERE uid=? AND signature=?", (uid, signature)).fetchone()
    previous_best = best_row[0] if best_row else None

    score = 0
    correct_count = 0
    wrong_count = 0
    unanswered_count = 0
    by_topic: dict[int, dict[str, Any]] = {}
    by_difficulty: dict[str, dict[str, int]] = {}
    review: list[dict[str, Any]] = []

    effective_end = min(now, expires_at) if (expired and expires_at) else now
    time_consumed = max(0, effective_end - int(started_at))

    for qid in qids:
        selected = str(answers.get(qid, "") or "").upper()
        correct_key = get_correct_answer(qid, db=db)
        qd = get_question(qid, db=db, include_answer=False)
        tid = int(qd["topic_id"]) if qd else int(qid.split("-")[0])
        diff = str(qd.get("difficulty", "medium")) if qd else "medium"
        tname = TOPIC_NAMES[tid] if 0 <= tid < len(TOPIC_NAMES) else f"Topic {tid}"

        is_cor = bool(selected and correct_key and selected == correct_key)
        if not selected:
            unanswered_count += 1
        elif is_cor:
            score += 1
            correct_count += 1
            db.execute("INSERT OR IGNORE INTO mastery(uid, q) VALUES(?, ?)", (uid, qid))
        else:
            wrong_count += 1

        if selected in ("A", "B", "C", "D", "E"):
            elapsed_ms = 0
            if qid in answer_times:
                elapsed_ms = max(0, (int(answer_times[qid]) - int(started_at)) * 1000)
            record_attempt(db, uid, qid, "mock", selected, is_cor, elapsed_ms, ts=now)

        tslot = by_topic.setdefault(tid, {"topic_id": tid, "topic_name": tname, "total": 0, "correct": 0, "wrong": 0, "unanswered": 0})
        tslot["total"] += 1
        if not selected:
            tslot["unanswered"] += 1
        elif is_cor:
            tslot["correct"] += 1
        else:
            tslot["wrong"] += 1

        dslot = by_difficulty.setdefault(diff, {"total": 0, "correct": 0, "wrong": 0, "unanswered": 0})
        dslot["total"] += 1
        if not selected:
            dslot["unanswered"] += 1
        elif is_cor:
            dslot["correct"] += 1
        else:
            dslot["wrong"] += 1

        review.append({
            "id": qid,
            "topic_id": tid,
            "topic_name": tname,
            "difficulty": diff,
            "selected_answer": selected,
            "correct_answer": correct_key,
            "correct": is_cor,
        })

    total = len(qids)
    accuracy = round((score / total) * 100.0, 1) if total else 0.0
    final_status = "expired" if expired else "submitted"

    topic_breakdown = sorted(by_topic.values(), key=lambda x: (-x["wrong"] - x["unanswered"], x["topic_id"]))
    receipt = {
        "session_id": sid,
        "status": final_status,
        "level": level,
        "topics": json.loads(topics_json or "[]"),
        "score": score,
        "previous": previous_best,
        "correct_count": correct_count,
        "wrong_count": wrong_count,
        "unanswered_count": unanswered_count,
        "total": total,
        "accuracy": accuracy,
        "time_consumed_seconds": time_consumed,
        "duration_seconds": duration_seconds,
        "submitted_at": now,
        "topic_breakdown": topic_breakdown,
        "difficulty_breakdown": by_difficulty,
        "review": review,
    }

    db.execute(
        """UPDATE mock_sessions
           SET status=?, score=?, correct_count=?, wrong_count=?, unanswered_count=?,
               accuracy=?, submitted_at=?, time_consumed_seconds=?, receipt_json=?
           WHERE id=?""",
        (
            final_status, score, correct_count, wrong_count, unanswered_count,
            accuracy, now, time_consumed, json.dumps(receipt), sid,
        ),
    )
    # Record into legacy runs table for full backward compatibility with streak/profile/achievements
    db.execute(
        "INSERT OR IGNORE INTO runs(uid, id, signature, score, day, receipt) VALUES(?, ?, ?, ?, ?, ?)",
        (uid, sid, signature, score, date_s, json.dumps({"previous": previous_best, "score": score})),
    )
    release_user_mock_locks(db, uid=uid, lock_id=sid)
    return receipt


def expire_overdue_mock_sessions(db: sqlite3.Connection, uid: int | None = None) -> int:
    now = int(time.time())
    cols = (
        "id, uid, topics_json, level, question_ids_json, answers_json, answer_times_json, "
        "status, started_at, expires_at, signature, duration_seconds, receipt_json"
    )
    if uid is not None:
        rows = db.execute(
            f"SELECT {cols} FROM mock_sessions WHERE uid=? AND status='active' AND expires_at IS NOT NULL AND expires_at<=?",
            (uid, now),
        ).fetchall()
    else:
        rows = db.execute(
            f"SELECT {cols} FROM mock_sessions WHERE status='active' AND expires_at IS NOT NULL AND expires_at<=?",
            (now,),
        ).fetchall()
    for row in rows:
        _finalize_mock_session(db, row, expired=True)
    return len(rows)


def _load_session_questions(db: sqlite3.Connection, qids: list[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for qid in qids:
        qd = get_question(qid, db=db, include_answer=False)
        if qd:
            items.append(_sanitize_question(qd))
    return items


class StartMockRequest(BaseModel):
    topics: list[int] = Field(min_length=1, max_length=39)
    level: str = Field(default="easy", pattern="^(easy|medium|hard)$")
    count: int = Field(ge=1, le=200)


class SaveMockAnswerRequest(BaseModel):
    question_id: str = Field(min_length=1, max_length=64)
    answer: str = Field(pattern="^[A-E]$")


def install_mock_engine(
    app,
    connect: Callable[[], sqlite3.Connection],
    current_user: Callable,
) -> None:
    router = APIRouter(prefix="/api/mock")

    @router.post("/start", status_code=201)
    def start_mock(body: StartMockRequest, request: Request):
        uid = current_user(request)["id"]
        topics = sorted({t for t in body.topics if 0 <= t < len(TOPIC_NAMES)})
        if not topics:
            raise HTTPException(422, "Select at least one valid aptitude topic.")
        if body.level not in VALID_LEVELS:
            raise HTTPException(422, "Invalid difficulty level.")

        now = int(time.time())
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            expire_overdue_mock_sessions(db, uid=uid)
            # Prevent starting a second concurrent mock test for the same student
            existing = db.execute(
                "SELECT id FROM mock_sessions WHERE uid=? AND status='active' LIMIT 1",
                (uid,),
            ).fetchone()
            if existing:
                raise HTTPException(
                    409,
                    "You already have an active Mock Test. Please complete and submit it before starting another.",
                )

            pool = list(dict.fromkeys(list_eligible_questions(topics, body.level, db=db)))
            if len(pool) < body.count:
                raise HTTPException(422, "Requested question count exceeds available eligible questions for this selection.")

            chosen = random.SystemRandom().sample(pool, body.count)
            questions = _load_session_questions(db, chosen)
            if not questions:
                raise HTTPException(422, "No questions available for this selection.")

            if body.level == "easy":
                duration_sec = None
                expires_at = now + EASY_SAFETY_EXPIRY_SECONDS
            else:
                duration_sec = sum(_question_duration_seconds(q, body.level) for q in questions)
                expires_at = now + duration_sec

            sid = str(uuid.uuid4())
            signature = json.dumps([topics, body.level, len(chosen)])
            db.execute(
                """INSERT INTO mock_sessions(
                       id, uid, topics_json, level, question_ids_json, answers_json, answer_times_json,
                       status, total, signature, duration_seconds, started_at, expires_at
                   ) VALUES(?, ?, ?, ?, ?, '{}', '{}', 'active', ?, ?, ?, ?, ?)""",
                (sid, uid, json.dumps(topics), body.level, json.dumps(chosen), len(chosen), signature, duration_sec, now, expires_at),
            )
            db.execute(
                """INSERT OR REPLACE INTO active_mock_locks(
                       lock_id, uid, topics_json, level, question_ids_json, status, created_at, expires_at
                   ) VALUES(?, ?, ?, ?, ?, 'active', ?, ?)""",
                (sid, uid, json.dumps(topics), body.level, json.dumps(chosen), now, expires_at),
            )

        return {
            "session_id": sid,
            "lock_id": sid,
            "status": "active",
            "level": body.level,
            "topics": topics,
            "total": len(questions),
            "duration_seconds": duration_sec,
            "started_at": now,
            "expires_at": expires_at if body.level != "easy" else None,
            "server_now": now,
            "remaining_seconds": duration_sec,
            "answers": {},
            "questions": questions,
        }

    @router.get("/active")
    def get_active_mock(request: Request):
        uid = current_user(request, touch=False)["id"]
        now = int(time.time())
        with closing(connect()) as db, db:
            expire_overdue_mock_sessions(db, uid=uid)
            row = db.execute(
                """SELECT id, topics_json, level, question_ids_json, answers_json,
                          duration_seconds, started_at, expires_at, total
                   FROM mock_sessions
                   WHERE uid=? AND status='active'
                   ORDER BY started_at DESC LIMIT 1""",
                (uid,),
            ).fetchone()
            if not row:
                return {"active": False, "session": None}
            sid, topics_json, level, qids_json, answers_json, dur_sec, started_at, expires_at, total = row
            qids = json.loads(qids_json or "[]")
            questions = _load_session_questions(db, qids)
            rem = max(0, int(expires_at) - now) if (level != "easy" and expires_at) else None
        return {
            "active": True,
            "session": {
                "session_id": sid,
                "lock_id": sid,
                "status": "active",
                "level": level,
                "topics": json.loads(topics_json or "[]"),
                "total": total,
                "duration_seconds": dur_sec,
                "started_at": started_at,
                "expires_at": expires_at if level != "easy" else None,
                "server_now": now,
                "remaining_seconds": rem,
                "answers": json.loads(answers_json or "{}"),
                "questions": questions,
            },
        }

    @router.post("/{session_id}/answer")
    def save_mock_answer(session_id: str, body: SaveMockAnswerRequest, request: Request):
        uid = current_user(request)["id"]
        now = int(time.time())
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT id, uid, topics_json, level, question_ids_json, answers_json, answer_times_json,
                          status, started_at, expires_at, signature, duration_seconds, receipt_json
                   FROM mock_sessions WHERE id=?""",
                (session_id,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Mock test session not found.")
            if row[1] != uid:
                raise HTTPException(403, "You do not own this mock test session.")
            if row[7] != "active":
                raise HTTPException(409, "This mock test has already ended.")
            if row[9] is not None and now >= row[9]:
                _finalize_mock_session(db, row, expired=True)
                raise HTTPException(409, "Time is up. This mock test has expired and been auto-submitted.")

            qids = json.loads(row[4] or "[]")
            if body.question_id not in qids:
                raise HTTPException(422, "Question does not belong to this mock test session.")

            answers = json.loads(row[5] or "{}")
            answer_times = json.loads(row[6] or "{}")
            answers[body.question_id] = body.answer
            answer_times[body.question_id] = now
            db.execute(
                "UPDATE mock_sessions SET answers_json=?, answer_times_json=? WHERE id=?",
                (json.dumps(answers), json.dumps(answer_times), session_id),
            )
            rem = max(0, int(row[9]) - now) if (row[3] != "easy" and row[9]) else None
        return {"saved": True, "answered_count": len(answers), "remaining_seconds": rem, "server_now": now}

    @router.post("/{session_id}/submit")
    def submit_mock(session_id: str, request: Request):
        uid = current_user(request)["id"]
        now = int(time.time())
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT id, uid, topics_json, level, question_ids_json, answers_json, answer_times_json,
                          status, started_at, expires_at, signature, duration_seconds, receipt_json
                   FROM mock_sessions WHERE id=?""",
                (session_id,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Mock test session not found.")
            if row[1] != uid:
                raise HTTPException(403, "You do not own this mock test session.")
            if row[7] in ("submitted", "expired") and row[12]:
                return json.loads(row[12])
            is_expired = bool(row[9] is not None and now >= row[9])
            return _finalize_mock_session(db, row, expired=is_expired)

    @router.get("/history")
    def mock_history(request: Request, limit: int = 25):
        uid = current_user(request, touch=False)["id"]
        limit = max(1, min(limit, 100))
        with closing(connect()) as db, db:
            expire_overdue_mock_sessions(db, uid=uid)
            rows = db.execute(
                """SELECT id, level, topics_json, status, score, correct_count, wrong_count,
                          unanswered_count, total, accuracy, time_consumed_seconds, started_at, submitted_at
                   FROM mock_sessions
                   WHERE uid=? AND status IN ('submitted', 'expired')
                   ORDER BY submitted_at DESC, started_at DESC
                   LIMIT ?""",
                (uid, limit),
            ).fetchall()
        return {
            "items": [
                {
                    "session_id": r[0],
                    "level": r[1],
                    "topics": json.loads(r[2] or "[]"),
                    "status": r[3],
                    "score": r[4],
                    "correct_count": r[5],
                    "wrong_count": r[6],
                    "unanswered_count": r[7],
                    "total": r[8],
                    "accuracy": r[9],
                    "time_consumed_seconds": r[10],
                    "started_at": r[11],
                    "submitted_at": r[12],
                }
                for r in rows
            ]
        }

    @router.get("/{session_id}/result")
    def get_mock_result(session_id: str, request: Request):
        uid = current_user(request, touch=False)["id"]
        with closing(connect()) as db, db:
            expire_overdue_mock_sessions(db, uid=uid)
            row = db.execute(
                "SELECT uid, status, receipt_json FROM mock_sessions WHERE id=?",
                (session_id,),
            ).fetchone()
        if not row:
            raise HTTPException(404, "Mock test session not found.")
        if row[0] != uid:
            raise HTTPException(403, "You do not own this mock test session.")
        if row[1] == "active" or not row[2]:
            raise HTTPException(409, "Mock test has not been submitted yet.")
        return json.loads(row[2])

    app.include_router(router)
