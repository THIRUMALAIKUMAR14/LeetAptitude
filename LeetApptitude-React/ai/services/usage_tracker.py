"""AI usage tracking, Asia/Kolkata quotas, global Gemini daily budget, logs, feedback, and reports."""

from __future__ import annotations

import sqlite3
import time
from typing import Any

from ai.configuration import AIConfig, ist_hour_bucket, ist_today, redact_secret


def get_student_generation_usage(db: sqlite3.Connection, uid: int) -> dict[str, int]:
    """Count NEW (non-cached, non-fallback) AI generations by a student in IST hour & day."""
    day = ist_today()
    hour = ist_hour_bucket()
    hour_count = db.execute(
        """SELECT COUNT(*) FROM ai_usage_logs
           WHERE uid = ? AND hour_bucket = ? AND is_new_generation = 1""",
        (uid, hour),
    ).fetchone()[0]
    day_count = db.execute(
        """SELECT COUNT(*) FROM ai_usage_logs
           WHERE uid = ? AND usage_date = ? AND is_new_generation = 1""",
        (uid, day),
    ).fetchone()[0]
    cached_count = db.execute(
        """SELECT COUNT(*) FROM ai_usage_logs
           WHERE uid = ? AND usage_date = ? AND cache_hit = 1""",
        (uid, day),
    ).fetchone()[0]
    return {
        "hourly_used": int(hour_count),
        "daily_used": int(day_count),
        "cached_today": int(cached_count),
        "usage_date_ist": day,
    }


def check_student_quota(db: sqlite3.Connection, uid: int, cfg: AIConfig) -> tuple[bool, str]:
    usage = get_student_generation_usage(db, uid)
    if usage["hourly_used"] >= cfg.user_hourly_limit:
        return False, f"Hourly new-AI limit reached ({cfg.user_hourly_limit}/hour). Cached explanations remain available."
    if usage["daily_used"] >= cfg.user_daily_limit:
        return False, f"Daily new-AI limit reached ({cfg.user_daily_limit}/day). Cached explanations remain available."
    return True, ""


def get_gemini_daily_usage(db: sqlite3.Connection, usage_date: str | None = None) -> int:
    day = usage_date or ist_today()
    row = db.execute(
        "SELECT request_count FROM ai_daily_provider_usage WHERE usage_date = ? AND provider = 'gemini'",
        (day,),
    ).fetchone()
    return int(row[0]) if row else 0


def reserve_gemini_budget(db: sqlite3.Connection, cfg: AIConfig) -> bool:
    """Atomically reserve one Gemini request slot within the configured IST daily budget."""
    if cfg.gemini_daily_request_budget <= 0:
        return False
    day = ist_today()
    now = int(time.time())
    db.execute(
        """INSERT OR IGNORE INTO ai_daily_provider_usage(usage_date, provider, request_count, updated_at)
           VALUES(?, 'gemini', 0, ?)""",
        (day, now),
    )
    cur = db.execute(
        """UPDATE ai_daily_provider_usage
           SET request_count = request_count + 1, updated_at = ?
           WHERE usage_date = ? AND provider = 'gemini' AND request_count < ?""",
        (now, day, int(cfg.gemini_daily_request_budget)),
    )
    return cur.rowcount == 1


def record_provider_daily_usage(db: sqlite3.Connection, provider: str) -> None:
    if provider == "gemini":
        return  # already reserved atomically
    day = ist_today()
    now = int(time.time())
    db.execute(
        """INSERT INTO ai_daily_provider_usage(usage_date, provider, request_count, updated_at)
           VALUES(?, ?, 1, ?)
           ON CONFLICT(usage_date, provider) DO UPDATE SET
               request_count = request_count + 1, updated_at = excluded.updated_at""",
        (day, provider, now),
    )


def log_ai_request(
    db: sqlite3.Connection,
    *,
    uid: int | None,
    question_id: str,
    topic_id: int,
    mode: str,
    language: str,
    provider: str,
    model_name: str | None,
    cache_hit: bool,
    cache_level: str,
    is_new_generation: bool,
    latency_ms: int,
    validation_status: str,
    success: bool = True,
    error_code: str = "",
) -> None:
    now = int(time.time())
    db.execute(
        """INSERT INTO ai_usage_logs(
               uid, question_id, topic_id, explanation_type, language,
               provider, model_name, cache_hit, cache_level, is_new_generation,
               latency_ms, validation_status, success, error_code,
               usage_date, hour_bucket, created_at
           ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            uid,
            question_id,
            int(topic_id),
            mode,
            language,
            provider,
            model_name or "",
            1 if cache_hit else 0,
            cache_level,
            1 if is_new_generation else 0,
            int(max(0, latency_ms)),
            validation_status,
            1 if success else 0,
            error_code[:64],
            ist_today(),
            ist_hour_bucket(now),
            now,
        ),
    )


def log_ai_error(
    db: sqlite3.Connection,
    *,
    provider: str,
    error_code: str,
    message: str,
    question_id: str = "",
    mode: str = "",
    language: str = "",
) -> None:
    db.execute(
        """INSERT INTO ai_error_logs(provider, error_code, message, question_id, explanation_type, language, created_at)
           VALUES(?, ?, ?, ?, ?, ?, ?)""",
        (
            provider[:40],
            error_code[:64],
            redact_secret(message),
            question_id[:64],
            mode[:32],
            language[:16],
            int(time.time()),
        ),
    )


def record_ai_feedback(
    db: sqlite3.Connection,
    *,
    uid: int,
    explanation_id: int | None,
    question_id: str,
    mode: str,
    language: str,
    helpful: bool,
    comment: str = "",
) -> int:
    now = int(time.time())
    cur = db.execute(
        """INSERT INTO ai_feedback(uid, explanation_id, question_id, explanation_type, language, helpful, comment, created_at)
           VALUES(?, ?, ?, ?, ?, ?, ?, ?)""",
        (uid, explanation_id, question_id, mode, language, 1 if helpful else 0, comment.strip()[:500], now),
    )
    return int(cur.lastrowid or 0)


def record_ai_report(
    db: sqlite3.Connection,
    *,
    uid: int,
    explanation_id: int | None,
    question_id: str,
    mode: str,
    language: str,
    reason: str,
) -> int:
    now = int(time.time())
    cur = db.execute(
        """INSERT INTO ai_reports(uid, explanation_id, question_id, explanation_type, language, reason, status, created_at)
           VALUES(?, ?, ?, ?, ?, ?, 'open', ?)""",
        (uid, explanation_id, question_id, mode, language, reason.strip()[:1000], now),
    )
    if explanation_id:
        db.execute(
            "UPDATE ai_explanations SET admin_review_status = 'needs_review', updated_at = ? WHERE id = ?",
            (now, explanation_id),
        )
    return int(cur.lastrowid or 0)
