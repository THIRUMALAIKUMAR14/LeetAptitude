"""Two-level explanation cache (L1 bounded LRU memory + L2 permanent SQLite) with single-flight dedup."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
import threading
import time
from collections import OrderedDict
from typing import Any

from ai.configuration import PROMPT_VERSION
from ai.schemas import TRUSTED_VALIDATION_STATUSES


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:24]


def question_content_hash(qd: dict[str, Any]) -> str:
    payload = json.dumps(
        {
            "text": qd.get("text", ""),
            "options": qd.get("options", {}),
            "correct_answer": qd.get("correct_answer", ""),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return content_hash(payload)


def source_solution_hash(qd: dict[str, Any]) -> str:
    lines = qd.get("book_solution") or ([qd["solution"]] if qd.get("solution") else [])
    return content_hash("\n".join(str(x) for x in lines))


def build_cache_key(
    question_id: str,
    q_version: int,
    q_hash: str,
    mode: str,
    language: str,
    prompt_version: str = PROMPT_VERSION,
    answer_context: str = "",
) -> str:
    raw = f"{question_id}|v{q_version}|{q_hash}|{mode}|{language}|{prompt_version}|{answer_context}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class BoundedLRUCache:
    """Thread-safe bounded in-memory L1 cache for frequently accessed verified explanations."""

    def __init__(self, max_size: int = 512):
        self._max_size = max(16, int(max_size))
        self._store: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            val = self._store.get(key)
            if val is None:
                self.misses += 1
                return None
            self._store.move_to_end(key)
            self.hits += 1
            return dict(val)

    def set(self, key: str, value: dict[str, Any]) -> None:
        with self._lock:
            self._store[key] = dict(value)
            self._store.move_to_end(key)
            while len(self._store) > self._max_size:
                self._store.popitem(last=False)

    def invalidate_question(self, question_id: str) -> int:
        removed = 0
        with self._lock:
            keys = [k for k, v in self._store.items() if v.get("question_id") == question_id]
            for k in keys:
                self._store.pop(k, None)
                removed += 1
        return removed

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "size": len(self._store),
                "max_size": self._max_size,
                "hits": self.hits,
                "misses": self.misses,
            }


_l1_cache = BoundedLRUCache(512)


def get_l1_cache() -> BoundedLRUCache:
    return _l1_cache


# Single-flight lock registry so 100 simultaneous requests for the same uncached key
# trigger ONLY ONE provider generation call.
_inflight_guard = asyncio.Lock()
_inflight_locks: dict[str, asyncio.Lock] = {}


async def get_single_flight_lock(cache_key: str) -> asyncio.Lock:
    async with _inflight_guard:
        lock = _inflight_locks.get(cache_key)
        if lock is None:
            lock = asyncio.Lock()
            _inflight_locks[cache_key] = lock
        return lock


def _row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "cache_key": row[1],
        "question_id": row[2],
        "topic_id": row[3],
        "explanation_type": row[4],
        "language": row[5],
        "question_version": row[6],
        "question_content_hash": row[7],
        "source_solution_hash": row[8],
        "prompt_version": row[9],
        "explanation_content": row[10],
        "structured_response": row[11],
        "final_answer": row[12],
        "provider": row[13],
        "model_name": row[14],
        "validation_status": row[15],
        "mathematical_verification_status": row[16],
        "admin_review_status": row[17],
        "created_at": row[18],
        "updated_at": row[19],
        "verified_at": row[20],
        "usage_count": row[21],
        "last_accessed_at": row[22],
        "error_message": row[23],
        "is_outdated": bool(row[24]),
    }


_SELECT_COLS = """
    id, cache_key, question_id, topic_id, explanation_type, language,
    question_version, question_content_hash, source_solution_hash, prompt_version,
    explanation_content, structured_response, final_answer, provider, model_name,
    validation_status, mathematical_verification_status, admin_review_status,
    created_at, updated_at, verified_at, usage_count, last_accessed_at,
    error_message, is_outdated
"""


def get_cached_explanation(
    db: sqlite3.Connection,
    cache_key: str,
    *,
    allow_l1: bool = True,
    trusted_only: bool = True,
) -> tuple[dict[str, Any] | None, str]:
    """Check L1 memory cache, then L2 permanent SQLite ai_explanations."""
    if allow_l1:
        hit = _l1_cache.get(cache_key)
        if hit and (not trusted_only or hit.get("validation_status") in TRUSTED_VALIDATION_STATUSES):
            if not hit.get("is_outdated") and hit.get("admin_review_status") != "rejected":
                try:
                    db.execute(
                        "UPDATE ai_explanations SET usage_count = usage_count + 1, last_accessed_at = ? WHERE id = ?",
                        (int(time.time()), hit["id"]),
                    )
                except Exception:
                    pass
                return hit, "L1"

    row = db.execute(
        f"""SELECT {_SELECT_COLS}
            FROM ai_explanations
            WHERE cache_key = ? AND is_outdated = 0 AND admin_review_status != 'rejected'
            LIMIT 1""",
        (cache_key,),
    ).fetchone()
    if not row:
        return None, "miss"

    rec = _row_to_dict(row)
    if trusted_only and rec["validation_status"] not in TRUSTED_VALIDATION_STATUSES:
        return None, "miss"

    now = int(time.time())
    db.execute(
        "UPDATE ai_explanations SET usage_count = usage_count + 1, last_accessed_at = ? WHERE id = ?",
        (now, rec["id"]),
    )
    rec["usage_count"] = int(rec.get("usage_count") or 0) + 1
    rec["last_accessed_at"] = now

    if allow_l1 and rec["validation_status"] in TRUSTED_VALIDATION_STATUSES:
        _l1_cache.set(cache_key, rec)
    return rec, "L2"


def store_explanation(
    db: sqlite3.Connection,
    *,
    cache_key: str,
    qd: dict[str, Any],
    mode: str,
    language: str,
    prompt_version: str,
    explanation_content: str,
    structured_response: dict[str, Any] | None,
    final_answer: str | None,
    provider: str,
    model_name: str | None,
    validation_status: str,
    math_verification_status: str,
    admin_review_status: str = "pending",
    error_message: str = "",
    answer_context: str = "",
    is_private: bool = False,
) -> int:
    """Persist an AI explanation permanently in ai_explanations (idempotent upsert)."""
    now = int(time.time())
    q_hash = question_content_hash(qd)
    s_hash = source_solution_hash(qd)
    q_ver = int(qd.get("revision_no", 1))
    verified_at = now if validation_status in TRUSTED_VALIDATION_STATUSES else None
    struct_json = json.dumps(structured_response or {}, ensure_ascii=False)

    db.execute(
        """INSERT INTO ai_explanations(
               cache_key, question_id, topic_id, explanation_type, language,
               question_version, question_content_hash, source_solution_hash, prompt_version,
               answer_context, explanation_content, structured_response, final_answer,
               provider, model_name, validation_status, mathematical_verification_status,
               admin_review_status, created_at, updated_at, verified_at, usage_count,
               last_accessed_at, error_message, is_outdated, is_private
           ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, 0, ?)
           ON CONFLICT(cache_key) DO UPDATE SET
               explanation_content = excluded.explanation_content,
               structured_response = excluded.structured_response,
               final_answer = excluded.final_answer,
               provider = excluded.provider,
               model_name = excluded.model_name,
               validation_status = excluded.validation_status,
               mathematical_verification_status = excluded.mathematical_verification_status,
               admin_review_status = CASE
                   WHEN ai_explanations.admin_review_status = 'approved' THEN 'approved'
                   ELSE excluded.admin_review_status
               END,
               updated_at = excluded.updated_at,
               verified_at = COALESCE(excluded.verified_at, ai_explanations.verified_at),
               error_message = excluded.error_message,
               is_outdated = 0""",
        (
            cache_key,
            qd["id"],
            int(qd["topic_id"]),
            mode,
            language,
            q_ver,
            q_hash,
            s_hash,
            prompt_version,
            answer_context,
            explanation_content,
            struct_json,
            final_answer or "",
            provider,
            model_name or "",
            validation_status,
            math_verification_status,
            admin_review_status,
            now,
            now,
            verified_at,
            now,
            error_message[:500],
            1 if is_private else 0,
        ),
    )
    row = db.execute("SELECT id FROM ai_explanations WHERE cache_key = ?", (cache_key,)).fetchone()
    exp_id = int(row[0]) if row else 0

    if not is_private and validation_status in TRUSTED_VALIDATION_STATUSES:
        fetched = db.execute(f"SELECT {_SELECT_COLS} FROM ai_explanations WHERE id = ?", (exp_id,)).fetchone()
        if fetched:
            _l1_cache.set(cache_key, _row_to_dict(fetched))
    return exp_id


def invalidate_question_cache(db: sqlite3.Connection, question_id: str, reason: str = "Question updated") -> int:
    """Mark cached explanations for a modified question as outdated for review (NEVER delete approved)."""
    now = int(time.time())
    cur = db.execute(
        """UPDATE ai_explanations
           SET is_outdated = 1,
               admin_review_status = CASE
                   WHEN admin_review_status = 'approved' THEN 'needs_review'
                   ELSE 'needs_review'
               END,
               error_message = ?,
               updated_at = ?
           WHERE question_id = ? AND is_outdated = 0""",
        (f"Outdated: {reason}"[:500], now, question_id),
    )
    _l1_cache.invalidate_question(question_id)
    return cur.rowcount
