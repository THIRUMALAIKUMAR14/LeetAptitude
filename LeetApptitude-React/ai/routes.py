"""Student-facing Hybrid AI Tutor endpoints (/api/ai/*)."""

from __future__ import annotations

import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from typing import Callable

from fastapi import APIRouter, HTTPException, Request

from ai.configuration import load_ai_config
from ai.providers.gemini_provider import get_gemini_breaker
from ai.providers.ollama_provider import probe_ollama
from ai.schemas import (
    AI_MODES,
    AptiAIExplainRequest,
    AptiAIFeedbackRequest,
    AptiAIReportRequest,
    SUPPORTED_LANGUAGES,
)
from ai.services.hybrid_router import route_explanation_request
from ai.services.usage_tracker import (
    get_gemini_daily_usage,
    get_student_generation_usage,
    record_ai_feedback,
    record_ai_report,
)
from question_bank import get_question

_burst_rate: dict[int, list[float]] = defaultdict(list)
_BLOCKED_SOURCES = {"mock", "mock_test", "weekly", "weekly_active", "battle", "company_active", "assessment_active"}


def _check_burst_rate_limit(uid: int, max_per_min: int = 30) -> None:
    """Protect server availability on all AI endpoints (including cached hits)."""
    now = time.time()
    recent = [t for t in _burst_rate[uid] if now - t < 60]
    _burst_rate[uid] = recent
    if len(recent) >= max_per_min:
        raise HTTPException(429, "Please wait a moment before requesting another explanation.")
    _burst_rate[uid].append(now)


def check_active_assessment_block(db: sqlite3.Connection, uid: int, source: str = "learn") -> str | None:
    """Enforce server-side AI restrictions BEFORE accessing cache or providers."""
    if (source or "").strip().lower() in _BLOCKED_SOURCES:
        return "AI assistance is disabled during an active test or competitive assessment."

    try:
        active_battle = db.execute(
            """SELECT br.id FROM battle_players bp
               JOIN battle_rooms br ON br.id = bp.room_id
               WHERE bp.uid = ? AND br.status = 'active' LIMIT 1""",
            (uid,),
        ).fetchone()
        if active_battle:
            return "AptiAI is disabled during an active Live Battle."
    except sqlite3.OperationalError:
        pass

    try:
        from weekly import now as weekly_now, window as weekly_window
        clk = weekly_now()
        start, end = weekly_window(clk)
        if start <= clk < end:
            week = start.date().isoformat()
            wrow = db.execute(
                "SELECT finished FROM weekly_entries WHERE week = ? AND uid = ?",
                (week, uid),
            ).fetchone()
            if wrow and not wrow[0]:
                return "AptiAI is disabled while your Weekly Challenge attempt is in progress."
    except Exception:
        pass

    try:
        active_ca = db.execute(
            "SELECT id FROM company_assessments WHERE uid = ? AND finished_at IS NULL LIMIT 1",
            (uid,),
        ).fetchone()
        if active_ca:
            return "AptiAI is disabled during an active company-style assessment."
    except sqlite3.OperationalError:
        pass

    try:
        from mock_engine import expire_overdue_mock_sessions
        from questions_api import expire_stale_mock_locks

        expire_overdue_mock_sessions(db, uid=uid)
        expire_stale_mock_locks(db, uid=uid)
        active_mock = db.execute(
            "SELECT lock_id FROM active_mock_locks WHERE uid = ? AND status = 'active' AND expires_at > ? LIMIT 1",
            (uid, int(time.time())),
        ).fetchone()
        if active_mock:
            return "Solution reveals and AI assistance are disabled during an active Mock Test."
    except sqlite3.OperationalError:
        pass

    return None


def install_student_ai_routes(
    app,
    connect: Callable[[], sqlite3.Connection],
    current_user: Callable,
) -> None:
    router = APIRouter(prefix="/api/ai")

    @router.get("/status")
    async def ai_status(request: Request):
        user = current_user(request, touch=False)
        with closing(connect()) as db:
            cfg = load_ai_config(db)
            blocked = check_active_assessment_block(db, user["id"])
            g_used = get_gemini_daily_usage(db)
            g_rem = max(0, cfg.gemini_daily_request_budget - g_used)
        ollama = await probe_ollama(cfg) if cfg.ollama_enabled else {"status": "Disabled", "model_available": False}
        gemini_ready = (
            cfg.gemini_enabled
            and cfg.gemini_configured
            and g_rem > 0
            and not get_gemini_breaker().is_open()
        )
        ollama_ready = bool(cfg.ollama_enabled and ollama.get("model_available"))
        return {
            "ai_enabled": cfg.ai_enabled,
            "ai_available": bool(cfg.ai_enabled and (gemini_ready or ollama_ready)),
            "provider_mode": cfg.provider_mode,
            "gemini_available": gemini_ready,
            "ollama_available": ollama_ready,
            "fallback_available": True,
            "blocked": bool(blocked),
            "blocked_reason": blocked,
            "modes": list(AI_MODES.keys()),
            "languages": list(SUPPORTED_LANGUAGES.keys()),
        }

    @router.get("/usage")
    def ai_usage(request: Request):
        user = current_user(request, touch=False)
        with closing(connect()) as db:
            cfg = load_ai_config(db)
            u = get_student_generation_usage(db, user["id"])
        return {
            **u,
            "hourly_limit": cfg.user_hourly_limit,
            "daily_limit": cfg.user_daily_limit,
            "hourly_remaining": max(0, cfg.user_hourly_limit - u["hourly_used"]),
            "daily_remaining": max(0, cfg.user_daily_limit - u["daily_used"]),
        }

    @router.post("/explain")
    async def ai_explain(body: AptiAIExplainRequest, request: Request):
        user = current_user(request)
        uid = user["id"]
        if body.mode not in AI_MODES:
            raise HTTPException(422, "Unsupported AptiAI explanation mode.")
        if body.language and body.language.strip().lower() not in SUPPORTED_LANGUAGES:
            raise HTTPException(422, "Unsupported language selection.")

        _check_burst_rate_limit(uid, 30)

        with closing(connect()) as db:
            blocked_msg = check_active_assessment_block(db, uid, body.source)
            if blocked_msg:
                raise HTTPException(403, blocked_msg)
            qd = get_question(body.question_id, db=db, include_answer=True)
            if not qd:
                raise HTTPException(404, "Question not found.")

        return await route_explanation_request(
            connect,
            uid=uid,
            qd=qd,
            mode=body.mode,
            language=body.language,
            selected_answer=body.selected_answer,
            force_refresh=bool(body.force_refresh),
        )

    @router.post("/feedback")
    def ai_feedback(body: AptiAIFeedbackRequest, request: Request):
        user = current_user(request)
        if body.mode not in AI_MODES:
            raise HTTPException(422, "Unsupported AptiAI explanation mode.")
        with closing(connect()) as db, db:
            fid = record_ai_feedback(
                db,
                uid=user["id"],
                explanation_id=body.explanation_id,
                question_id=body.question_id,
                mode=body.mode,
                language=(body.language or "english").lower(),
                helpful=body.helpful,
                comment=body.comment,
            )
        return {"ok": True, "id": fid}

    @router.post("/report")
    def ai_report(body: AptiAIReportRequest, request: Request):
        user = current_user(request)
        if body.mode not in AI_MODES:
            raise HTTPException(422, "Unsupported AptiAI explanation mode.")
        with closing(connect()) as db, db:
            rid = record_ai_report(
                db,
                uid=user["id"],
                explanation_id=body.explanation_id,
                question_id=body.question_id,
                mode=body.mode,
                language=(body.language or "english").lower(),
                reason=body.reason,
            )
        return {"ok": True, "id": rid, "message": "Explanation reported for administrator review."}

    app.include_router(router)
