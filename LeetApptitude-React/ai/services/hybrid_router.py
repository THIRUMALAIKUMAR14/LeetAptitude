"""Hybrid AI Router: orchestrates Priority 1 (Cache) -> 2 (Gemini) -> 3 (Ollama) -> 4 (Original Solution)."""

from __future__ import annotations

import asyncio
import sqlite3
import time
from contextlib import closing
from typing import Any, Callable

from ai.configuration import AIConfig, load_ai_config
from ai.providers.gemini_provider import GeminiProviderError, generate_with_gemini, get_gemini_breaker
from ai.providers.ollama_provider import OllamaProviderError, generate_with_ollama
from ai.providers.original_solution_provider import build_original_solution_response
from ai.schemas import (
    MODE_DEFAULT_LANGUAGE,
    STUDENT_SPECIFIC_MODES,
    SUPPORTED_LANGUAGES,
    TRUSTED_VALIDATION_STATUSES,
    VALIDATION_CONFLICTING_ANSWER,
)
from ai.services.explanation_cache import (
    build_cache_key,
    get_cached_explanation,
    get_single_flight_lock,
    question_content_hash,
    store_explanation,
)
from ai.services.math_verifier import verify_explanation
from ai.services.prompt_builder import build_prompts
from ai.services.usage_tracker import (
    check_student_quota,
    log_ai_error,
    log_ai_request,
    record_provider_daily_usage,
    reserve_gemini_budget,
)
from question_bank import get_topic_info


def _resolve_language(mode: str, requested_language: str) -> str:
    req = (requested_language or "").strip().lower()
    if req in SUPPORTED_LANGUAGES:
        return req
    if mode in MODE_DEFAULT_LANGUAGE:
        return MODE_DEFAULT_LANGUAGE[mode]
    return "english"


def _provider_order(cfg: AIConfig) -> list[str]:
    if not cfg.ai_enabled or cfg.provider_mode == "local_only":
        return []
    if cfg.provider_mode == "gemini":
        return ["gemini"] if (cfg.gemini_enabled and cfg.gemini_configured) else []
    if cfg.provider_mode == "ollama":
        return ["ollama"] if cfg.ollama_enabled else []
    # Hybrid priority: Gemini -> Ollama
    order: list[str] = []
    if cfg.gemini_enabled and cfg.gemini_configured:
        order.append("gemini")
    if cfg.ollama_enabled:
        order.append("ollama")
    return order


def _format_cached_response(
    cached: dict[str, Any],
    qd: dict[str, Any],
    topic_info: dict[str, Any],
    mode: str,
    language: str,
    cache_level: str,
) -> dict[str, Any]:
    verified_lines = qd.get("book_solution") or ([qd["solution"]] if qd.get("solution") else [])
    formulas = topic_info.get("formulas") or []
    is_hint = mode == "hint"
    official_key = str(qd.get("correct_answer") or "").strip().upper()
    official_text = qd.get("options", {}).get(official_key, "") if official_key else ""
    return {
        "explanation_id": cached["id"],
        "ai_generated": True,
        "ai_available": True,
        "provider": cached["provider"],
        "model_name": cached.get("model_name") or None,
        "cached": True,
        "cache_level": cache_level,
        "mode": mode,
        "language": language,
        "validation_status": cached["validation_status"],
        "math_verification_status": cached["mathematical_verification_status"],
        "admin_review_status": cached["admin_review_status"],
        "explanation": cached["explanation_content"],
        "official_answer": None if is_hint else (f"{official_key} — {official_text}" if official_key else None),
        "verified_solution": [] if is_hint else verified_lines,
        "formulas": formulas,
    }


async def route_explanation_request(
    connect: Callable[[], sqlite3.Connection],
    *,
    uid: int,
    qd: dict[str, Any],
    mode: str,
    language: str = "",
    selected_answer: str = "",
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Execute the full Priority 1 -> 2 -> 3 -> 4 Hybrid AI workflow safely and without PII."""
    started = time.perf_counter()
    eff_lang = _resolve_language(mode, language)
    sel = (selected_answer or "").strip().upper()
    is_private = mode in STUDENT_SPECIFIC_MODES
    # Private/mistake explanations are scoped per student + selected option
    answer_context = f"u{uid}:{sel}" if is_private else (sel if mode == "mistake" else "")
    topic_info = get_topic_info(qd["topic_id"])

    with closing(connect()) as db:
        cfg = load_ai_config(db)

    q_hash = question_content_hash(qd)
    q_ver = int(qd.get("revision_no", 1))
    cache_key = build_cache_key(
        qd["id"], q_ver, q_hash, mode, eff_lang, cfg.prompt_version, answer_context
    )

    # ---------- PRIORITY 1: Verified Permanent Explanation Database (+ L1 LRU) ----------
    if cfg.cache_enabled and not force_refresh:
        with closing(connect()) as db, db:
            cached, cache_level = get_cached_explanation(
                db, cache_key, allow_l1=not is_private, trusted_only=True
            )
            if cached:
                latency_ms = int((time.perf_counter() - started) * 1000)
                log_ai_request(
                    db,
                    uid=uid,
                    question_id=qd["id"],
                    topic_id=qd["topic_id"],
                    mode=mode,
                    language=eff_lang,
                    provider=cached["provider"],
                    model_name=cached.get("model_name"),
                    cache_hit=True,
                    cache_level=cache_level,
                    is_new_generation=False,
                    latency_ms=latency_ms,
                    validation_status=cached["validation_status"],
                    success=True,
                )
                return _format_cached_response(cached, qd, topic_info, mode, eff_lang, cache_level)

    # Single-flight lock prevents duplicate provider costs when many students ask simultaneously.
    sf_lock = await get_single_flight_lock(cache_key)
    try:
        await asyncio.wait_for(sf_lock.acquire(), timeout=20.0)
    except asyncio.TimeoutError:
        return build_original_solution_response(
            qd,
            topic_info,
            mode,
            eff_lang,
            friendly_message="Your explanation is being prepared. Showing the verified worked solution meanwhile.",
            ai_unavailable_reason="GENERATION_IN_PROGRESS",
        )

    try:
        # Re-check cache after acquiring single-flight lock (another request may have just filled it!).
        if cfg.cache_enabled and not force_refresh:
            with closing(connect()) as db, db:
                cached, cache_level = get_cached_explanation(
                    db, cache_key, allow_l1=not is_private, trusted_only=True
                )
                if cached:
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    log_ai_request(
                        db,
                        uid=uid,
                        question_id=qd["id"],
                        topic_id=qd["topic_id"],
                        mode=mode,
                        language=eff_lang,
                        provider=cached["provider"],
                        model_name=cached.get("model_name"),
                        cache_hit=True,
                        cache_level=f"{cache_level}_dedup",
                        is_new_generation=False,
                        latency_ms=latency_ms,
                        validation_status=cached["validation_status"],
                        success=True,
                    )
                    return _format_cached_response(cached, qd, topic_info, mode, eff_lang, f"{cache_level}_dedup")

        # Check fair-use student quota (cached hits above do NOT consume quota!)
        with closing(connect()) as db:
            allowed, quota_msg = check_student_quota(db, uid, cfg)
        if not allowed:
            resp = build_original_solution_response(
                qd,
                topic_info,
                mode,
                eff_lang,
                friendly_message=quota_msg,
                ai_unavailable_reason="USER_QUOTA_REACHED",
            )
            with closing(connect()) as db, db:
                log_ai_request(
                    db,
                    uid=uid,
                    question_id=qd["id"],
                    topic_id=qd["topic_id"],
                    mode=mode,
                    language=eff_lang,
                    provider="original_solution",
                    model_name=None,
                    cache_hit=False,
                    cache_level="none",
                    is_new_generation=False,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    validation_status=resp["validation_status"],
                    success=True,
                    error_code="USER_QUOTA_REACHED",
                )
            return resp

        providers = _provider_order(cfg)
        errors: list[str] = []

        # ---------- PRIORITY 2 & 3: Gemini -> Ollama ----------
        for prov in providers:
            if prov == "gemini":
                if get_gemini_breaker().is_open():
                    errors.append("gemini:CIRCUIT_OPEN")
                    continue
                with closing(connect()) as db, db:
                    has_budget = reserve_gemini_budget(db, cfg)
                if not has_budget:
                    errors.append("gemini:BUDGET_EXHAUSTED")
                    with closing(connect()) as db, db:
                        log_ai_error(
                            db,
                            provider="gemini",
                            error_code="BUDGET_EXHAUSTED",
                            message="Configured daily Gemini request budget reached; falling back.",
                            question_id=qd["id"],
                            mode=mode,
                            language=eff_lang,
                        )
                    continue

                sys_p, usr_p = build_prompts(
                    qd, topic_info, mode, eff_lang, sel, compact=False, max_prompt_chars=cfg.max_prompt_chars
                )
                try:
                    gen = await generate_with_gemini(cfg, sys_p, usr_p)
                except GeminiProviderError as gpe:
                    errors.append(f"gemini:{gpe.code}")
                    with closing(connect()) as db, db:
                        log_ai_error(
                            db,
                            provider="gemini",
                            error_code=gpe.code,
                            message=gpe.safe_message,
                            question_id=qd["id"],
                            mode=mode,
                            language=eff_lang,
                        )
                    continue
            else:
                sys_p, usr_p = build_prompts(
                    qd, topic_info, mode, eff_lang, sel, compact=True, max_prompt_chars=min(cfg.max_prompt_chars, 4000)
                )
                try:
                    gen = await generate_with_ollama(cfg, sys_p, usr_p)
                    with closing(connect()) as db, db:
                        record_provider_daily_usage(db, "ollama")
                except OllamaProviderError as ope:
                    errors.append(f"ollama:{ope.code}")
                    with closing(connect()) as db, db:
                        log_ai_error(
                            db,
                            provider="ollama",
                            error_code=ope.code,
                            message=ope.safe_message,
                            question_id=qd["id"],
                            mode=mode,
                            language=eff_lang,
                        )
                    continue

            # Provider succeeded — validate mathematically!
            ai_text = gen["text"][: cfg.max_response_chars]
            ver = (
                verify_explanation(ai_text, qd, mode)
                if cfg.math_verification
                else {
                    "validation_status": "NEEDS_REVIEW",
                    "math_verification_status": "VERIFICATION_DISABLED",
                    "extracted_answer": None,
                    "flagged_for_review": True,
                }
            )
            v_status = ver["validation_status"]
            review_status = "needs_review" if ver.get("flagged_for_review") else "pending"
            exp_id: int | None = None

            if cfg.permanent_storage:
                with closing(connect()) as db, db:
                    exp_id = store_explanation(
                        db,
                        cache_key=cache_key,
                        qd=qd,
                        mode=mode,
                        language=eff_lang,
                        prompt_version=cfg.prompt_version,
                        explanation_content=ai_text,
                        structured_response=ver,
                        final_answer=ver.get("extracted_answer"),
                        provider=gen["provider"],
                        model_name=gen["model_name"],
                        validation_status=v_status,
                        math_verification_status=ver["math_verification_status"],
                        admin_review_status=review_status,
                        answer_context=answer_context,
                        is_private=is_private,
                    )

            latency_ms = int((time.perf_counter() - started) * 1000)
            with closing(connect()) as db, db:
                log_ai_request(
                    db,
                    uid=uid,
                    question_id=qd["id"],
                    topic_id=qd["topic_id"],
                    mode=mode,
                    language=eff_lang,
                    provider=gen["provider"],
                    model_name=gen["model_name"],
                    cache_hit=False,
                    cache_level="none",
                    is_new_generation=True,
                    latency_ms=latency_ms,
                    validation_status=v_status,
                    success=True,
                )

            # Safety guarantee: if AI conflicts with the official verified answer, DO NOT publish it directly.
            if v_status == VALIDATION_CONFLICTING_ANSWER:
                fallback = build_original_solution_response(
                    qd,
                    topic_info,
                    mode,
                    eff_lang,
                    friendly_message="Here is the verified worked solution. The generated explanation was flagged for administrator review.",
                    ai_unavailable_reason="CONFLICTING_ANSWER_FLAGGED",
                )
                fallback["explanation_id"] = exp_id
                fallback["validation_status"] = VALIDATION_CONFLICTING_ANSWER
                fallback["math_verification_status"] = ver["math_verification_status"]
                return fallback

            verified_lines = qd.get("book_solution") or ([qd["solution"]] if qd.get("solution") else [])
            official_key = str(qd.get("correct_answer") or "").strip().upper()
            official_text = qd.get("options", {}).get(official_key, "") if official_key else ""
            return {
                "explanation_id": exp_id,
                "ai_generated": True,
                "ai_available": True,
                "provider": gen["provider"],
                "model_name": gen["model_name"],
                "cached": False,
                "cache_level": "none",
                "mode": mode,
                "language": eff_lang,
                "validation_status": v_status,
                "math_verification_status": ver["math_verification_status"],
                "admin_review_status": review_status,
                "explanation": ai_text,
                "official_answer": None if mode == "hint" else (f"{official_key} — {official_text}" if official_key else None),
                "verified_solution": [] if mode == "hint" else verified_lines,
                "formulas": topic_info.get("formulas") or [],
            }

        # ---------- PRIORITY 4: Original Verified Worked Solution ----------
        reason = ",".join(errors) if errors else "NO_PROVIDER_CONFIGURED"
        friendly = (
            "Here is the available verified worked solution."
            if (qd.get("book_solution") or qd.get("solution"))
            else "AI assistance is temporarily unavailable. You can review the formulas and continue with this question."
        )
        resp = build_original_solution_response(
            qd,
            topic_info,
            mode,
            eff_lang,
            friendly_message=friendly,
            ai_unavailable_reason=reason,
        )
        with closing(connect()) as db, db:
            log_ai_request(
                db,
                uid=uid,
                question_id=qd["id"],
                topic_id=qd["topic_id"],
                mode=mode,
                language=eff_lang,
                provider="original_solution",
                model_name=None,
                cache_hit=False,
                cache_level="none",
                is_new_generation=False,
                latency_ms=int((time.perf_counter() - started) * 1000),
                validation_status=resp["validation_status"],
                success=True,
                error_code=reason[:64],
            )
        return resp
    finally:
        sf_lock.release()
