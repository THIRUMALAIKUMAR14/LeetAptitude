"""Persistent background explanation generation queue (safe for 8GB RAM, concurrency=1)."""

from __future__ import annotations

import asyncio
import sqlite3
import time
from contextlib import closing
from typing import Any, Callable

from ai.configuration import load_ai_config
from ai.providers.gemini_provider import generate_with_gemini
from ai.providers.ollama_provider import generate_with_ollama
from ai.schemas import (
    MODE_DEFAULT_LANGUAGE,
    TRUSTED_VALIDATION_STATUSES,
    VALIDATION_ADMIN_APPROVED,
    VALIDATION_REJECTED,
)
from ai.services.explanation_cache import (
    build_cache_key,
    question_content_hash,
    store_explanation,
)
from ai.services.math_verifier import verify_explanation
from ai.services.prompt_builder import build_prompts
from ai.services.usage_tracker import (
    log_ai_error,
    record_provider_daily_usage,
    reserve_gemini_budget,
)
from question_bank import get_question, get_topic_info, list_eligible_questions

# In-memory pause flag backed by DB job status for crash-resilience.
_worker_task: asyncio.Task[None] | None = None
_worker_paused: bool = False
_worker_stop: bool = False


def enqueue_jobs(
    db: sqlite3.Connection,
    *,
    question_ids: list[str] | None = None,
    topic_id: int | None = None,
    modes: list[str] | None = None,
    languages: list[str] | None = None,
    provider: str = "ollama",
    missing_only: bool = True,
    regenerate_rejected: bool = False,
    priority: int = 5,
    limit: int = 25,
) -> dict[str, Any]:
    """Queue persistent generation jobs WITHOUT starting automatically on app startup."""
    cfg = load_ai_config(db)
    target_modes = [m for m in (modes or ["explain"]) if m != "mistake"]
    if not target_modes:
        target_modes = ["explain"]
    target_langs = [l.lower() for l in (languages or ["english"]) if l.lower() in {"english", "tamil", "tanglish"}]
    if not target_langs:
        target_langs = ["english"]

    if question_ids:
        qids = list(dict.fromkeys(question_ids))[:limit]
    elif topic_id is not None:
        qids = list_eligible_questions([topic_id], db=db)[:limit]
    else:
        qids = list_eligible_questions(None, db=db)[:limit]

    now = int(time.time())
    enqueued = 0
    skipped = 0

    for qid in qids:
        qd = get_question(qid, db=db, include_answer=True)
        if not qd:
            skipped += 1
            continue
        q_hash = question_content_hash(qd)
        q_ver = int(qd.get("revision_no", 1))

        for mode in target_modes:
            for lang in target_langs:
                eff_lang = MODE_DEFAULT_LANGUAGE.get(mode, lang)
                ck = build_cache_key(qid, q_ver, q_hash, mode, eff_lang, cfg.prompt_version)

                if missing_only:
                    existing = db.execute(
                        "SELECT validation_status, admin_review_status, is_outdated FROM ai_explanations WHERE cache_key = ?",
                        (ck,),
                    ).fetchone()
                    if existing:
                        v_stat, r_stat, outdated = existing
                        if outdated == 0 and (
                            v_stat in TRUSTED_VALIDATION_STATUSES
                            or r_stat == "approved"
                            or (not regenerate_rejected and (v_stat == VALIDATION_REJECTED or r_stat == "rejected"))
                        ):
                            skipped += 1
                            continue

                dup = db.execute(
                    """SELECT 1 FROM ai_generation_jobs
                       WHERE question_id = ? AND explanation_type = ? AND language = ?
                         AND status IN ('Pending', 'Processing', 'Paused') LIMIT 1""",
                    (qid, mode, eff_lang),
                ).fetchone()
                if dup:
                    skipped += 1
                    continue

                db.execute(
                    """INSERT INTO ai_generation_jobs(
                           question_id, explanation_type, language, provider, status,
                           priority, attempts, created_at, error_message
                       ) VALUES(?, ?, ?, ?, 'Pending', ?, 0, ?, '')""",
                    (qid, mode, eff_lang, provider, int(priority), now),
                )
                enqueued += 1

    return {"enqueued": enqueued, "skipped": skipped, "provider": provider}


def get_queue_status(db: sqlite3.Connection) -> dict[str, Any]:
    rows = db.execute(
        "SELECT status, COUNT(*) FROM ai_generation_jobs GROUP BY status"
    ).fetchall()
    counts = {r[0]: int(r[1]) for r in rows}
    recent = db.execute(
        """SELECT id, question_id, explanation_type, language, provider, status, priority, attempts, created_at, started_at, completed_at, error_message
           FROM ai_generation_jobs
           ORDER BY id DESC LIMIT 30"""
    ).fetchall()
    return {
        "worker_running": bool(_worker_task and not _worker_task.done()),
        "paused": _worker_paused,
        "counts": counts,
        "recent": [
            {
                "id": r[0],
                "question_id": r[1],
                "explanation_type": r[2],
                "language": r[3],
                "provider": r[4],
                "status": r[5],
                "priority": r[6],
                "attempts": r[7],
                "created_at": r[8],
                "started_at": r[9],
                "completed_at": r[10],
                "error_message": r[11],
            }
            for r in recent
        ],
    }


def pause_generation(db: sqlite3.Connection) -> dict[str, Any]:
    global _worker_paused
    _worker_paused = True
    cur = db.execute("UPDATE ai_generation_jobs SET status = 'Paused' WHERE status = 'Pending'")
    return {"ok": True, "paused": True, "jobs_paused": cur.rowcount}


def resume_generation(db: sqlite3.Connection) -> dict[str, Any]:
    global _worker_paused
    _worker_paused = False
    cur = db.execute("UPDATE ai_generation_jobs SET status = 'Pending' WHERE status = 'Paused'")
    return {"ok": True, "paused": False, "jobs_resumed": cur.rowcount}


def cancel_generation(db: sqlite3.Connection) -> dict[str, Any]:
    global _worker_stop, _worker_paused
    _worker_stop = True
    _worker_paused = False
    cur = db.execute(
        "UPDATE ai_generation_jobs SET status = 'Cancelled', completed_at = ? WHERE status IN ('Pending', 'Paused')",
        (int(time.time()),),
    )
    return {"ok": True, "jobs_cancelled": cur.rowcount}


def retry_failed_jobs(db: sqlite3.Connection) -> dict[str, Any]:
    cur = db.execute(
        "UPDATE ai_generation_jobs SET status = 'Pending', error_message = '' WHERE status = 'Failed'"
    )
    return {"ok": True, "jobs_requeued": cur.rowcount}


async def process_one_job(connect: Callable[[], sqlite3.Connection]) -> bool:
    """Process a single pending job safely. Returns True if a job was processed."""
    with closing(connect()) as db, db:
        job = db.execute(
            """SELECT id, question_id, explanation_type, language, provider, attempts
               FROM ai_generation_jobs
               WHERE status = 'Pending'
               ORDER BY priority ASC, id ASC
               LIMIT 1"""
        ).fetchone()
        if not job:
            return False
        job_id, qid, mode, lang, provider, attempts = job
        now = int(time.time())
        db.execute(
            "UPDATE ai_generation_jobs SET status = 'Processing', attempts = attempts + 1, started_at = ? WHERE id = ?",
            (now, job_id),
        )
        cfg = load_ai_config(db)
        qd = get_question(qid, db=db, include_answer=True)

    if not qd:
        with closing(connect()) as db, db:
            db.execute(
                "UPDATE ai_generation_jobs SET status = 'Failed', completed_at = ?, error_message = ? WHERE id = ?",
                (int(time.time()), "Question not found.", job_id),
            )
        return True

    topic_info = get_topic_info(qd["topic_id"])
    compact = provider == "ollama"
    sys_prompt, usr_prompt = build_prompts(
        qd, topic_info, mode, lang, compact=compact, max_prompt_chars=cfg.max_prompt_chars
    )

    try:
        if provider == "gemini":
            with closing(connect()) as db, db:
                if not reserve_gemini_budget(db, cfg):
                    raise RuntimeError("Gemini daily budget reached.")
            gen = await generate_with_gemini(cfg, sys_prompt, usr_prompt)
        else:
            gen = await generate_with_ollama(cfg, sys_prompt, usr_prompt)
            with closing(connect()) as db, db:
                record_provider_daily_usage(db, "ollama")

        text = gen["text"][: cfg.max_response_chars]
        ver = verify_explanation(text, qd, mode) if cfg.math_verification else {
            "validation_status": "NEEDS_REVIEW",
            "math_verification_status": "VERIFICATION_DISABLED",
            "extracted_answer": None,
            "flagged_for_review": True,
        }
        v_stat = ver["validation_status"]
        review_stat = "needs_review" if ver.get("flagged_for_review") else "pending"
        ck = build_cache_key(qid, int(qd.get("revision_no", 1)), question_content_hash(qd), mode, lang, cfg.prompt_version)

        with closing(connect()) as db, db:
            store_explanation(
                db,
                cache_key=ck,
                qd=qd,
                mode=mode,
                language=lang,
                prompt_version=cfg.prompt_version,
                explanation_content=text,
                structured_response=ver,
                final_answer=ver.get("extracted_answer"),
                provider=gen["provider"],
                model_name=gen["model_name"],
                validation_status=v_stat,
                math_verification_status=ver["math_verification_status"],
                admin_review_status=review_stat,
            )
            final_job_status = "Needs Review" if ver.get("flagged_for_review") else "Completed"
            db.execute(
                "UPDATE ai_generation_jobs SET status = ?, completed_at = ?, error_message = '' WHERE id = ?",
                (final_job_status, int(time.time()), job_id),
            )
        return True
    except Exception as exc:
        err_msg = str(exc)[:400]
        with closing(connect()) as db, db:
            log_ai_error(db, provider=provider, error_code="JOB_FAILED", message=err_msg, question_id=qid, mode=mode, language=lang)
            db.execute(
                "UPDATE ai_generation_jobs SET status = 'Failed', completed_at = ?, error_message = ? WHERE id = ?",
                (int(time.time()), err_msg, job_id),
            )
        return True


def ensure_worker_started(connect: Callable[[], sqlite3.Connection]) -> None:
    """Start the single-concurrency background worker task ONLY when explicitly triggered by admin."""
    global _worker_task, _worker_paused, _worker_stop
    _worker_paused = False
    _worker_stop = False
    if _worker_task and not _worker_task.done():
        return

    async def _loop() -> None:
        while not _worker_stop:
            if _worker_paused:
                await asyncio.sleep(1.0)
                continue
            processed = await process_one_job(connect)
            if not processed:
                break
            await asyncio.sleep(0.5)

    try:
        loop = asyncio.get_running_loop()
        _worker_task = loop.create_task(_loop())
    except RuntimeError:
        pass
