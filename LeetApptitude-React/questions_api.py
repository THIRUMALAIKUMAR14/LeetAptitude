"""Secure backend-only question delivery, single-question Learn reveal, and Mock Test lock APIs (Phase 2 Step 2.4)."""

from __future__ import annotations

import json
import random
import secrets
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from typing import Callable

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from question_bank import (
    TOPIC_NAMES,
    get_question,
    list_eligible_questions,
    list_topic_questions_meta,
    list_topics_summary,
)

# Per-user sliding-window rate limit for single-question Learn reveal (prevents bulk extraction / ID enumeration).
_reveal_rate: dict[int, list[float]] = defaultdict(list)
REVEAL_WINDOW_SEC = 60
REVEAL_MAX_PER_WINDOW = 20

MOCK_LOCK_TTL_BY_LEVEL = {
    "easy": 2 * 3600,     # 2 hours max safety expiry for untimed study mocks
    "medium": 3 * 3600,
    "hard": 2 * 3600,
}


def _check_reveal_rate_limit(uid: int) -> None:
    now = time.time()
    recent = [ts for ts in _reveal_rate[uid] if now - ts < REVEAL_WINDOW_SEC]
    _reveal_rate[uid] = recent
    if len(recent) >= REVEAL_MAX_PER_WINDOW:
        raise HTTPException(429, "Too many solution reveals. Please wait a moment before revealing another question.")
    _reveal_rate[uid].append(now)


def expire_stale_mock_locks(db: sqlite3.Connection, uid: int | None = None) -> int:
    now = int(time.time())
    if uid is not None:
        cur = db.execute(
            "UPDATE active_mock_locks SET status='expired', released_at=? WHERE uid=? AND status='active' AND expires_at<=?",
            (now, uid, now),
        )
    else:
        cur = db.execute(
            "UPDATE active_mock_locks SET status='expired', released_at=? WHERE status='active' AND expires_at<=?",
            (now, now),
        )
    return cur.rowcount


def release_user_mock_locks(db: sqlite3.Connection, uid: int, lock_id: str | None = None) -> int:
    now = int(time.time())
    if lock_id:
        cur = db.execute(
            "UPDATE active_mock_locks SET status='released', released_at=? WHERE uid=? AND lock_id=? AND status='active'",
            (now, uid, lock_id),
        )
    else:
        cur = db.execute(
            "UPDATE active_mock_locks SET status='released', released_at=? WHERE uid=? AND status='active'",
            (now, uid),
        )
    return cur.rowcount


def _strip_answer_fields(qd: dict) -> dict:
    """Defense-in-depth sanitizer: guarantee active question payloads never contain keys or solutions."""
    clean = dict(qd)
    for forbidden in ("correct_answer", "solution", "solution_text", "book_solution", "book_page"):
        clean.pop(forbidden, None)
    return clean


class MockQuestionsRequest(BaseModel):
    topics: list[int] = Field(min_length=1, max_length=39)
    level: str = Field(default="easy", pattern="^(easy|medium|hard)$")
    count: int = Field(ge=1, le=200)


def install_questions_api(
    app,
    connect: Callable[[], sqlite3.Connection],
    current_user: Callable,
) -> None:
    router = APIRouter()

    @router.get("/api/topics")
    def api_list_topics(request: Request):
        current_user(request, touch=False)
        with closing(connect()) as db:
            items = list_topics_summary(db)
        return {"items": items}

    @router.get("/api/topics/{topic_id}/questions")
    def api_topic_questions(topic_id: int, request: Request, limit: int = 200, offset: int = 0):
        current_user(request, touch=False)
        if not (0 <= topic_id < len(TOPIC_NAMES)):
            raise HTTPException(404, "Topic not found.")
        with closing(connect()) as db:
            return list_topic_questions_meta(db, topic_id, limit=limit, offset=offset)

    @router.get("/api/questions/{question_id}")
    def api_get_question(question_id: str, request: Request):
        current_user(request, touch=False)
        with closing(connect()) as db:
            qd = get_question(question_id, db=db, include_answer=False)
        if not qd:
            raise HTTPException(404, "Question not found.")
        return _strip_answer_fields(qd)

    @router.post("/api/learn/{question_id}/reveal")
    def api_reveal_question(question_id: str, request: Request):
        user = current_user(request)
        uid = user["id"]
        _check_reveal_rate_limit(uid)

        from ai.routes import check_active_assessment_block

        with closing(connect()) as db, db:
            blocked = check_active_assessment_block(db, uid, source="learn")
            if blocked:
                raise HTTPException(403, blocked)
            qd = get_question(question_id, db=db, include_answer=True)
        if not qd:
            raise HTTPException(404, "Question not found.")

        return {
            "id": qd["id"],
            "correct_answer": qd.get("correct_answer"),
            "solution": qd.get("solution", ""),
            "book_solution": qd.get("book_solution", []),
            "book_page": qd.get("book_page"),
            "source_conflict": bool(qd.get("source_conflict")),
        }

    @router.get("/api/fire/today")
    def api_fire_today(request: Request):
        from game import compute_streak, daily_fire_items, today

        uid = current_user(request, touch=False)["id"]
        day = today()
        date_s = day.isoformat()
        item_ids = daily_fire_items(day)
        with closing(connect()) as db:
            fire_solved = [r[0] for r in db.execute("SELECT q FROM fire_solves WHERE uid=? AND day=?", (uid, date_s))]
            fire_days = {r[0] for r in db.execute("SELECT day FROM fire_days WHERE uid=?", (uid,))}
            questions = []
            for qid in item_ids:
                qd = get_question(qid, db=db, include_answer=False)
                if qd:
                    questions.append(_strip_answer_fields(qd))
        return {
            "date": date_s,
            "fire_items": item_ids,
            "questions": questions,
            "fire_solved": fire_solved,
            "fire_streak": compute_streak(fire_days, day),
        }

    @router.get("/api/mock/availability")
    def api_mock_availability(request: Request, topics: str = "", level: str = "easy"):
        current_user(request, touch=False)
        if level not in ("easy", "medium", "hard"):
            raise HTTPException(422, "Invalid difficulty level.")
        parsed_topics = sorted({int(x) for x in topics.split(",") if x.strip().isdigit() and 0 <= int(x) < len(TOPIC_NAMES)})
        if not parsed_topics:
            return {"topics": [], "level": level, "available": 0}
        with closing(connect()) as db:
            pool = list_eligible_questions(parsed_topics, level, db=db)
        return {"topics": parsed_topics, "level": level, "available": len(pool)}

    @router.post("/api/mock/questions", status_code=201)
    def api_mock_questions(body: MockQuestionsRequest, request: Request):
        uid = current_user(request)["id"]
        topics = sorted({t for t in body.topics if 0 <= t < len(TOPIC_NAMES)})
        if not topics:
            raise HTTPException(422, "Select at least one valid topic.")

        now = int(time.time())
        ttl = MOCK_LOCK_TTL_BY_LEVEL.get(body.level, 2 * 3600)
        with closing(connect()) as db, db:
            expire_stale_mock_locks(db, uid=uid)
            pool = list(dict.fromkeys(list_eligible_questions(topics, body.level, db=db)))
            if len(pool) < body.count:
                raise HTTPException(422, "Requested question count exceeds available questions for this selection.")
            chosen = random.SystemRandom().sample(pool, body.count)
            questions = []
            for qid in chosen:
                qd = get_question(qid, db=db, include_answer=False)
                if qd:
                    questions.append(_strip_answer_fields(qd))

            lock_id = f"ml-{secrets.token_urlsafe(16)}"
            expires_at = now + ttl
            db.execute(
                """INSERT INTO active_mock_locks(lock_id, uid, topics_json, level, question_ids_json, status, created_at, expires_at)
                   VALUES(?, ?, ?, ?, ?, 'active', ?, ?)""",
                (lock_id, uid, json.dumps(topics), body.level, json.dumps(chosen), now, expires_at),
            )
        return {
            "lock_id": lock_id,
            "level": body.level,
            "topics": topics,
            "expires_at": expires_at,
            "total": len(questions),
            "questions": questions,
        }

    @router.post("/api/mock/locks/{lock_id}/release")
    def api_release_mock_lock(lock_id: str, request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db, db:
            expire_stale_mock_locks(db, uid=uid)
            row = db.execute(
                "SELECT uid, status FROM active_mock_locks WHERE lock_id=?",
                (lock_id,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Mock test lock not found.")
            if row[0] != uid:
                raise HTTPException(403, "You do not own this mock test lock.")
            released = release_user_mock_locks(db, uid=uid, lock_id=lock_id)
        return {"ok": True, "released": bool(released)}

    app.include_router(router)
