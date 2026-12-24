"""Protected Admin AI Management API endpoints (/api/admin/ai/*)."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from typing import Callable

from fastapi import APIRouter, HTTPException, Request

from admin_security import client_ip
from ai.configuration import ist_today, load_ai_config, save_ai_setting
from ai.providers.gemini_provider import get_gemini_breaker, test_gemini_connection
from ai.providers.ollama_provider import probe_ollama
from ai.schemas import (
    AdminAISettingsUpdate,
    AdminExplanationEditRequest,
    AdminGenerationStartRequest,
    AdminProviderTestRequest,
    AdminReviewActionRequest,
    TRUSTED_VALIDATION_STATUSES,
)
from ai.services.explanation_cache import get_l1_cache
from ai.services.generation_queue import (
    cancel_generation,
    enqueue_jobs,
    ensure_worker_started,
    get_queue_status,
    pause_generation,
    resume_generation,
    retry_failed_jobs,
)
from ai.services.review_service import (
    approve_explanation,
    edit_explanation,
    reject_explanation,
    restore_revision,
)
from ai.services.usage_tracker import get_gemini_daily_usage
from question_bank import TOPIC_NAMES, total_eligible_by_topic


def _audit(db: sqlite3.Connection, actor_uid: int, action: str, target_id: str, details: str, ip: str) -> None:
    try:
        db.execute(
            """INSERT INTO security_audit_logs(actor_uid, action, target_type, target_id, details, ip_address, created_at)
               VALUES(?, ?, 'ai_management', ?, ?, ?, ?)""",
            (actor_uid, action, target_id, details[:500], ip, int(time.time())),
        )
    except sqlite3.OperationalError:
        pass


def install_admin_ai_routes(
    app,
    connect: Callable[[], sqlite3.Connection],
    get_admin_user: Callable,
) -> None:
    router = APIRouter(prefix="/api/admin/ai")

    @router.get("/overview")
    async def admin_ai_overview(request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            cfg = load_ai_config(db)
            total_req = db.execute("SELECT COUNT(*) FROM ai_usage_logs").fetchone()[0]
            gemini_req = db.execute("SELECT COUNT(*) FROM ai_usage_logs WHERE provider = 'gemini' AND is_new_generation = 1").fetchone()[0]
            ollama_req = db.execute("SELECT COUNT(*) FROM ai_usage_logs WHERE provider = 'ollama' AND is_new_generation = 1").fetchone()[0]
            cached_resp = db.execute("SELECT COUNT(*) FROM ai_usage_logs WHERE cache_hit = 1").fetchone()[0]
            avg_lat = db.execute("SELECT COALESCE(AVG(latency_ms), 0) FROM ai_usage_logs").fetchone()[0]

            verified_exp = db.execute(
                f"""SELECT COUNT(*) FROM ai_explanations
                    WHERE is_private = 0 AND is_outdated = 0 AND validation_status IN ({','.join('?' * len(TRUSTED_VALIDATION_STATUSES))})""",
                tuple(TRUSTED_VALIDATION_STATUSES),
            ).fetchone()[0]
            awaiting_review = db.execute(
                """SELECT COUNT(*) FROM ai_explanations
                   WHERE admin_review_status IN ('needs_review', 'pending') AND is_private = 0 AND validation_status NOT IN ('REJECTED')"""
            ).fetchone()[0]
            pending_jobs = db.execute(
                "SELECT COUNT(*) FROM ai_generation_jobs WHERE status IN ('Pending', 'Processing', 'Paused')"
            ).fetchone()[0]
            failed_jobs = db.execute(
                "SELECT COUNT(*) FROM ai_generation_jobs WHERE status = 'Failed'"
            ).fetchone()[0]
            g_used_today = get_gemini_daily_usage(db, ist_today())
            open_reports = db.execute("SELECT COUNT(*) FROM ai_reports WHERE status = 'open'").fetchone()[0]
            recent_errors = db.execute(
                "SELECT id, provider, error_code, message, question_id, explanation_type, language, created_at FROM ai_error_logs ORDER BY id DESC LIMIT 30"
            ).fetchall()

        ollama = await probe_ollama(cfg)
        eligible_total = sum(total_eligible_by_topic())
        hit_pct = round((cached_resp / total_req) * 100, 1) if total_req > 0 else 0.0
        return {
            "total_requests": int(total_req),
            "gemini_requests": int(gemini_req),
            "ollama_requests": int(ollama_req),
            "cached_responses": int(cached_resp),
            "cache_hit_percentage": hit_pct,
            "api_calls_avoided": int(cached_resp),
            "total_questions": int(eligible_total),
            "verified_explanations": int(verified_exp),
            "pending_explanations": int(pending_jobs),
            "failed_generations": int(failed_jobs),
            "awaiting_review": int(awaiting_review),
            "open_reports": int(open_reports),
            "avg_response_time_ms": int(round(avg_lat)),
            "gemini_daily_budget": cfg.gemini_daily_request_budget,
            "gemini_used_today": int(g_used_today),
            "gemini_daily_remaining": max(0, cfg.gemini_daily_request_budget - int(g_used_today)),
            "ollama_status": ollama.get("status", "Unavailable"),
            "l1_cache": get_l1_cache().stats(),
            "recent_errors": [
                {
                    "id": r[0],
                    "provider": r[1],
                    "error_code": r[2],
                    "message": r[3],
                    "question_id": r[4],
                    "explanation_type": r[5],
                    "language": r[6],
                    "created_at": r[7],
                }
                for r in recent_errors
            ],
        }

    @router.get("/providers")
    async def admin_ai_providers(request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            cfg = load_ai_config(db)
            g_used = get_gemini_daily_usage(db, ist_today())
        ollama = await probe_ollama(cfg)
        breaker = get_gemini_breaker().snapshot()
        g_rem = max(0, cfg.gemini_daily_request_budget - g_used)
        if not cfg.gemini_configured:
            g_status = "Not Configured"
        elif not cfg.gemini_enabled:
            g_status = "Disabled"
        elif g_rem <= 0:
            g_status = "Budget Exhausted"
        elif breaker["open"]:
            g_status = "Rate Limited" if "RATE" in breaker["last_error_code"] or "QUOTA" in breaker["last_error_code"] else "Unavailable"
        else:
            g_status = "Configured"
        return {
            "settings": cfg.public_dict(),
            "gemini": {
                "status": g_status,
                "configured": cfg.gemini_configured,
                "enabled": cfg.gemini_enabled,
                "model": cfg.gemini_model or "auto",
                "daily_budget": cfg.gemini_daily_request_budget,
                "used_today": g_used,
                "remaining_today": g_rem,
                "circuit_breaker": breaker,
            },
            "ollama": ollama,
        }

    @router.post("/providers/test")
    async def admin_test_provider(body: AdminProviderTestRequest, request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            cfg = load_ai_config(db)
        if body.provider == "gemini":
            return await test_gemini_connection(cfg)
        res = await probe_ollama(cfg)
        return {"ok": bool(res.get("model_available")), **res}

    @router.put("/settings")
    def admin_update_settings(body: AdminAISettingsUpdate, request: Request):
        admin = get_admin_user(request)
        updates = body.model_dump(exclude_none=True)
        if not updates:
            return {"ok": True, "updated": []}
        with closing(connect()) as db, db:
            for k, v in updates.items():
                save_ai_setting(db, k, v, admin["id"])
            _audit(db, admin["id"], "ai_settings_update", "settings", f"Updated keys: {', '.join(sorted(updates.keys()))}", client_ip(request))
            cfg = load_ai_config(db)
        return {"ok": True, "updated": list(updates.keys()), "settings": cfg.public_dict()}

    @router.get("/explanations")
    def admin_list_explanations(
        request: Request,
        topic_id: int | None = None,
        language: str = "",
        provider: str = "",
        validation_status: str = "",
        review_status: str = "",
        limit: int = 50,
    ):
        get_admin_user(request)
        clauses = ["is_private = 0"]
        params: list = []
        if topic_id is not None:
            clauses.append("topic_id = ?")
            params.append(topic_id)
        if language:
            clauses.append("language = ?")
            params.append(language.lower())
        if provider:
            clauses.append("provider = ?")
            params.append(provider.lower())
        if validation_status:
            clauses.append("validation_status = ?")
            params.append(validation_status)
        if review_status:
            clauses.append("admin_review_status = ?")
            params.append(review_status)

        where_sql = " AND ".join(clauses)
        lim = max(1, min(int(limit), 200))
        with closing(connect()) as db:
            rows = db.execute(
                f"""SELECT id, question_id, topic_id, explanation_type, language, provider, model_name,
                           validation_status, mathematical_verification_status, admin_review_status,
                           final_answer, usage_count, is_outdated, created_at, updated_at, explanation_content
                    FROM ai_explanations
                    WHERE {where_sql}
                    ORDER BY updated_at DESC
                    LIMIT ?""",
                (*params, lim),
            ).fetchall()
        return {
            "items": [
                {
                    "id": r[0],
                    "question_id": r[1],
                    "topic_id": r[2],
                    "topic_name": TOPIC_NAMES[r[2]] if 0 <= r[2] < len(TOPIC_NAMES) else f"Topic {r[2]}",
                    "explanation_type": r[3],
                    "language": r[4],
                    "provider": r[5],
                    "model_name": r[6],
                    "validation_status": r[7],
                    "math_verification_status": r[8],
                    "admin_review_status": r[9],
                    "final_answer": r[10],
                    "usage_count": r[11],
                    "is_outdated": bool(r[12]),
                    "created_at": r[13],
                    "updated_at": r[14],
                    "explanation_content": r[15],
                }
                for r in rows
            ]
        }

    @router.get("/reviews")
    def admin_review_queue(request: Request, limit: int = 50):
        get_admin_user(request)
        from question_bank import get_question
        lim = max(1, min(int(limit), 200))
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT id, question_id, topic_id, explanation_type, language, provider, model_name,
                          validation_status, mathematical_verification_status, admin_review_status,
                          explanation_content, final_answer, is_outdated, created_at, error_message
                   FROM ai_explanations
                   WHERE is_private = 0 AND (admin_review_status IN ('needs_review', 'pending') OR is_outdated = 1)
                   ORDER BY CASE WHEN admin_review_status = 'needs_review' THEN 0 ELSE 1 END, updated_at DESC
                   LIMIT ?""",
                (lim,),
            ).fetchall()
            items = []
            for r in rows:
                qd = get_question(r[1], db=db, include_answer=True) or {}
                items.append({
                    "id": r[0],
                    "question_id": r[1],
                    "topic_id": r[2],
                    "topic_name": TOPIC_NAMES[r[2]] if 0 <= r[2] < len(TOPIC_NAMES) else f"Topic {r[2]}",
                    "explanation_type": r[3],
                    "language": r[4],
                    "provider": r[5],
                    "model_name": r[6],
                    "validation_status": r[7],
                    "math_verification_status": r[8],
                    "admin_review_status": r[9],
                    "explanation_content": r[10],
                    "final_answer": r[11],
                    "is_outdated": bool(r[12]),
                    "created_at": r[13],
                    "error_message": r[14],
                    "question_text": qd.get("text", ""),
                    "options": qd.get("options", {}),
                    "official_answer": qd.get("correct_answer", ""),
                    "worked_solution": qd.get("book_solution") or ([qd["solution"]] if qd.get("solution") else []),
                })
        return {"items": items}

    @router.post("/reviews/{explanation_id}/approve")
    def admin_approve(explanation_id: int, body: AdminReviewActionRequest, request: Request):
        admin = get_admin_user(request)
        try:
            with closing(connect()) as db, db:
                res = approve_explanation(db, explanation_id, admin["id"], body.note)
                _audit(db, admin["id"], "ai_explanation_approve", str(explanation_id), body.note, client_ip(request))
            return res
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @router.post("/reviews/{explanation_id}/reject")
    def admin_reject(explanation_id: int, body: AdminReviewActionRequest, request: Request):
        admin = get_admin_user(request)
        try:
            with closing(connect()) as db, db:
                res = reject_explanation(db, explanation_id, admin["id"], body.note)
                _audit(db, admin["id"], "ai_explanation_reject", str(explanation_id), body.note, client_ip(request))
            return res
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @router.put("/explanations/{explanation_id}")
    def admin_edit_explanation(explanation_id: int, body: AdminExplanationEditRequest, request: Request):
        admin = get_admin_user(request)
        try:
            with closing(connect()) as db, db:
                res = edit_explanation(
                    db,
                    explanation_id,
                    admin["id"],
                    explanation_content=body.explanation_content,
                    final_answer=body.final_answer,
                    note=body.note,
                    approve=body.approve,
                )
                _audit(db, admin["id"], "ai_explanation_edit", str(explanation_id), body.note, client_ip(request))
            return res
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @router.get("/explanations/{explanation_id}/revisions")
    def admin_explanation_revisions(explanation_id: int, request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT revision_no, explanation_content, final_answer, validation_status, admin_review_status, edited_by, note, created_at
                   FROM ai_explanation_revisions WHERE explanation_id = ? ORDER BY revision_no DESC""",
                (explanation_id,),
            ).fetchall()
        return {
            "items": [
                {
                    "revision_no": r[0],
                    "explanation_content": r[1],
                    "final_answer": r[2],
                    "validation_status": r[3],
                    "admin_review_status": r[4],
                    "edited_by": r[5],
                    "note": r[6],
                    "created_at": r[7],
                }
                for r in rows
            ]
        }

    @router.post("/explanations/{explanation_id}/restore/{revision_no}")
    def admin_restore_revision(explanation_id: int, revision_no: int, request: Request):
        admin = get_admin_user(request)
        try:
            with closing(connect()) as db, db:
                res = restore_revision(db, explanation_id, revision_no, admin["id"])
                _audit(db, admin["id"], "ai_explanation_restore", str(explanation_id), f"Rev {revision_no}", client_ip(request))
            return res
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @router.post("/generation/start")
    async def admin_gen_start(body: AdminGenerationStartRequest, request: Request):
        admin = get_admin_user(request)
        with closing(connect()) as db, db:
            res = enqueue_jobs(
                db,
                question_ids=body.question_ids,
                topic_id=body.topic_id,
                modes=body.modes,
                languages=body.languages,
                provider=body.provider,
                missing_only=body.missing_only,
                regenerate_rejected=body.regenerate_rejected,
                priority=body.priority,
                limit=body.limit,
            )
            _audit(db, admin["id"], "ai_generation_start", body.provider, f"Enqueued {res['enqueued']} jobs", client_ip(request))
        if res["enqueued"] > 0:
            ensure_worker_started(connect)
        return res

    @router.post("/generation/pause")
    def admin_gen_pause(request: Request):
        admin = get_admin_user(request)
        with closing(connect()) as db, db:
            res = pause_generation(db)
            _audit(db, admin["id"], "ai_generation_pause", "queue", f"Paused {res['jobs_paused']}", client_ip(request))
        return res

    @router.post("/generation/resume")
    async def admin_gen_resume(request: Request):
        admin = get_admin_user(request)
        with closing(connect()) as db, db:
            res = resume_generation(db)
            _audit(db, admin["id"], "ai_generation_resume", "queue", f"Resumed {res['jobs_resumed']}", client_ip(request))
        ensure_worker_started(connect)
        return res

    @router.post("/generation/cancel")
    def admin_gen_cancel(request: Request):
        admin = get_admin_user(request)
        with closing(connect()) as db, db:
            res = cancel_generation(db)
            _audit(db, admin["id"], "ai_generation_cancel", "queue", f"Cancelled {res['jobs_cancelled']}", client_ip(request))
        return res

    @router.post("/generation/retry-failed")
    async def admin_gen_retry_failed(request: Request):
        admin = get_admin_user(request)
        with closing(connect()) as db, db:
            res = retry_failed_jobs(db)
            _audit(db, admin["id"], "ai_generation_retry", "queue", f"Requeued {res['jobs_requeued']}", client_ip(request))
        if res["jobs_requeued"] > 0:
            ensure_worker_started(connect)
        return res

    @router.get("/generation/status")
    def admin_gen_status(request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            return get_queue_status(db)

    @router.get("/analytics")
    def admin_ai_analytics(request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            daily = db.execute(
                """SELECT usage_date, COUNT(*), SUM(CASE WHEN cache_hit = 1 THEN 1 ELSE 0 END),
                          ROUND(AVG(latency_ms), 0)
                   FROM ai_usage_logs
                   GROUP BY usage_date ORDER BY usage_date DESC LIMIT 30"""
            ).fetchall()
            by_provider = db.execute(
                """SELECT provider, COUNT(*) FROM ai_usage_logs
                   GROUP BY provider ORDER BY COUNT(*) DESC"""
            ).fetchall()
            by_topic = db.execute(
                """SELECT topic_id, COUNT(*) FROM ai_usage_logs
                   GROUP BY topic_id ORDER BY COUNT(*) DESC LIMIT 10"""
            ).fetchall()
            most_reported = db.execute(
                """SELECT question_id, COUNT(*) FROM ai_reports
                   GROUP BY question_id ORDER BY COUNT(*) DESC LIMIT 10"""
            ).fetchall()
        return {
            "daily_requests": [
                {"date": r[0], "requests": int(r[1]), "cached": int(r[2] or 0), "avg_ms": int(r[3] or 0)}
                for r in reversed(daily)
            ],
            "provider_distribution": [
                {"provider": r[0], "count": int(r[1])} for r in by_provider
            ],
            "top_topics": [
                {
                    "topic_id": int(r[0]),
                    "topic_name": TOPIC_NAMES[int(r[0])] if 0 <= int(r[0]) < len(TOPIC_NAMES) else f"Topic {r[0]}",
                    "requests": int(r[1]),
                }
                for r in by_topic
            ],
            "frequently_reported": [
                {"question_id": r[0], "reports": int(r[1])} for r in most_reported
            ],
        }

    app.include_router(router)
