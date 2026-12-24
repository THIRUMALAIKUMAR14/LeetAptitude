"""Configuration and environment loading for the Hybrid AI Tutor."""

from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

INDIA_TZ = timezone(timedelta(hours=5, minutes=30))
PROMPT_VERSION = "v2.0"

ALLOWED_PROVIDER_MODES = {"hybrid", "gemini", "ollama", "local_only"}
ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def ist_now() -> datetime:
    return datetime.now(INDIA_TZ)


def ist_today() -> str:
    return ist_now().date().isoformat()


def ist_hour_bucket(ts: float | None = None) -> str:
    dt = datetime.fromtimestamp(ts if ts is not None else time.time(), tz=INDIA_TZ)
    return dt.strftime("%Y-%m-%dT%H")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, lo: int = 0, hi: int = 100000) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        val = int(raw.strip())
    except ValueError:
        return default
    return max(lo, min(hi, val))


def _sanitize_ollama_url(raw: str) -> str:
    """Restrict Ollama endpoint to trusted server config (http/https localhost by default)."""
    url = (raw or "http://127.0.0.1:11434").strip().rstrip("/")
    if not (url.startswith("http://") or url.startswith("https://")):
        return "http://127.0.0.1:11434"
    return url


@dataclass
class AIConfig:
    ai_enabled: bool = True
    provider_mode: str = "hybrid"  # hybrid | gemini | ollama | local_only
    gemini_enabled: bool = True
    gemini_api_key: str = ""
    gemini_model: str = ""
    gemini_timeout_seconds: int = 35
    gemini_max_retries: int = 2
    gemini_daily_request_budget: int = 50
    gemini_auto_billing_allowed: bool = False

    ollama_enabled: bool = True
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:1.7b"
    ollama_timeout_seconds: int = 90
    ollama_max_concurrent_requests: int = 1
    ollama_context_length: int = 2048

    cache_enabled: bool = True
    permanent_storage: bool = True
    math_verification: bool = True
    background_generation: bool = False
    background_provider: str = "ollama"
    batch_size: int = 5
    user_hourly_limit: int = 10
    user_daily_limit: int = 30
    admin_review_enabled: bool = True
    l1_cache_size: int = 512
    max_prompt_chars: int = 8000
    max_response_chars: int = 12000
    prompt_version: str = PROMPT_VERSION
    overrides_loaded: bool = field(default=False, repr=False)

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)

    def public_dict(self) -> dict[str, Any]:
        """Safe dictionary for admin UI — NEVER includes secret API keys."""
        return {
            "ai_enabled": self.ai_enabled,
            "provider_mode": self.provider_mode,
            "gemini_enabled": self.gemini_enabled,
            "gemini_configured": self.gemini_configured,
            "gemini_model": self.gemini_model or "auto",
            "gemini_timeout_seconds": self.gemini_timeout_seconds,
            "gemini_max_retries": self.gemini_max_retries,
            "gemini_daily_request_budget": self.gemini_daily_request_budget,
            "gemini_auto_billing_allowed": False,
            "ollama_enabled": self.ollama_enabled,
            "ollama_base_url": self.ollama_base_url,
            "ollama_model": self.ollama_model,
            "ollama_timeout_seconds": self.ollama_timeout_seconds,
            "ollama_max_concurrent_requests": self.ollama_max_concurrent_requests,
            "ollama_context_length": self.ollama_context_length,
            "cache_enabled": self.cache_enabled,
            "permanent_storage": self.permanent_storage,
            "math_verification": self.math_verification,
            "background_generation": self.background_generation,
            "background_provider": self.background_provider,
            "batch_size": self.batch_size,
            "user_hourly_limit": self.user_hourly_limit,
            "user_daily_limit": self.user_daily_limit,
            "admin_review_enabled": self.admin_review_enabled,
            "prompt_version": self.prompt_version,
        }


def load_ai_config(db: sqlite3.Connection | None = None) -> AIConfig:
    """Build AIConfig from environment variables plus safe non-secret DB admin overrides."""
    mode = os.getenv("AI_PROVIDER_MODE", "hybrid").strip().lower()
    if mode not in ALLOWED_PROVIDER_MODES:
        mode = "hybrid"

    bg_provider = os.getenv("AI_BACKGROUND_PROVIDER", "ollama").strip().lower()
    if bg_provider not in {"ollama", "gemini"}:
        bg_provider = "ollama"

    cfg = AIConfig(
        ai_enabled=_env_bool("AI_ENABLED", True),
        provider_mode=mode,
        gemini_enabled=_env_bool("GEMINI_ENABLED", True),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "").strip(),
        gemini_timeout_seconds=_env_int("GEMINI_TIMEOUT_SECONDS", 35, 5, 120),
        gemini_max_retries=_env_int("GEMINI_MAX_RETRIES", 2, 0, 5),
        gemini_daily_request_budget=_env_int("GEMINI_DAILY_REQUEST_BUDGET", 50, 0, 10000),
        gemini_auto_billing_allowed=False,  # Hard safety lock: never enable billing automatically
        ollama_enabled=_env_bool("OLLAMA_ENABLED", True),
        ollama_base_url=_sanitize_ollama_url(os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")),
        ollama_model=(os.getenv("OLLAMA_MODEL", "qwen3:1.7b").strip() or "qwen3:1.7b"),
        ollama_timeout_seconds=_env_int("OLLAMA_TIMEOUT_SECONDS", 90, 10, 300),
        ollama_max_concurrent_requests=_env_int("OLLAMA_MAX_CONCURRENT_REQUESTS", 1, 1, 4),
        ollama_context_length=_env_int("OLLAMA_CONTEXT_LENGTH", 2048, 512, 8192),
        cache_enabled=_env_bool("AI_CACHE_ENABLED", True),
        permanent_storage=_env_bool("AI_PERMANENT_STORAGE", True),
        math_verification=_env_bool("AI_MATH_VERIFICATION", True),
        background_generation=_env_bool("AI_BACKGROUND_GENERATION", False),
        background_provider=bg_provider,
        batch_size=_env_int("AI_BATCH_SIZE", 5, 1, 50),
        user_hourly_limit=_env_int("AI_USER_HOURLY_LIMIT", 10, 1, 500),
        user_daily_limit=_env_int("AI_USER_DAILY_LIMIT", 30, 1, 2000),
        admin_review_enabled=_env_bool("AI_ADMIN_REVIEW_ENABLED", True),
        l1_cache_size=_env_int("AI_L1_CACHE_SIZE", 512, 32, 4096),
        max_prompt_chars=_env_int("AI_MAX_PROMPT_CHARS", 8000, 1000, 24000),
        max_response_chars=_env_int("AI_MAX_RESPONSE_CHARS", 12000, 1000, 32000),
    )

    if db is not None:
        try:
            rows = db.execute("SELECT key, value FROM ai_settings").fetchall()
            overrides = {k: v for k, v in rows}
            _apply_db_overrides(cfg, overrides)
            cfg.overrides_loaded = True
        except sqlite3.OperationalError:
            pass
    return cfg


def _to_bool(val: str, fallback: bool) -> bool:
    if val is None:
        return fallback
    return str(val).strip().lower() in {"1", "true", "yes", "on"}


def _to_int(val: str, fallback: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(str(val).strip())))
    except (TypeError, ValueError):
        return fallback


def _apply_db_overrides(cfg: AIConfig, ov: dict[str, str]) -> None:
    if "ai_enabled" in ov:
        cfg.ai_enabled = _to_bool(ov["ai_enabled"], cfg.ai_enabled)
    if "provider_mode" in ov and ov["provider_mode"] in ALLOWED_PROVIDER_MODES:
        cfg.provider_mode = ov["provider_mode"]
    if "gemini_enabled" in ov:
        cfg.gemini_enabled = _to_bool(ov["gemini_enabled"], cfg.gemini_enabled)
    if "gemini_model" in ov:
        cfg.gemini_model = str(ov["gemini_model"]).strip()[:80]
    if "gemini_daily_request_budget" in ov:
        cfg.gemini_daily_request_budget = _to_int(ov["gemini_daily_request_budget"], cfg.gemini_daily_request_budget, 0, 10000)
    if "ollama_enabled" in ov:
        cfg.ollama_enabled = _to_bool(ov["ollama_enabled"], cfg.ollama_enabled)
    if "ollama_model" in ov and str(ov["ollama_model"]).strip():
        cfg.ollama_model = str(ov["ollama_model"]).strip()[:80]
    if "ollama_max_concurrent_requests" in ov:
        cfg.ollama_max_concurrent_requests = _to_int(ov["ollama_max_concurrent_requests"], cfg.ollama_max_concurrent_requests, 1, 4)
    if "background_provider" in ov and ov["background_provider"] in {"ollama", "gemini"}:
        cfg.background_provider = ov["background_provider"]
    if "batch_size" in ov:
        cfg.batch_size = _to_int(ov["batch_size"], cfg.batch_size, 1, 50)
    if "user_hourly_limit" in ov:
        cfg.user_hourly_limit = _to_int(ov["user_hourly_limit"], cfg.user_hourly_limit, 1, 500)
    if "user_daily_limit" in ov:
        cfg.user_daily_limit = _to_int(ov["user_daily_limit"], cfg.user_daily_limit, 1, 2000)
    if "cache_enabled" in ov:
        cfg.cache_enabled = _to_bool(ov["cache_enabled"], cfg.cache_enabled)
    if "math_verification" in ov:
        cfg.math_verification = _to_bool(ov["math_verification"], cfg.math_verification)
    # Secrets (gemini_api_key) and auto-billing are NEVER overridden from DB.


def save_ai_setting(db: sqlite3.Connection, key: str, value: Any, actor_uid: int | None = None) -> None:
    allowed = {
        "ai_enabled",
        "provider_mode",
        "gemini_enabled",
        "gemini_model",
        "gemini_daily_request_budget",
        "ollama_enabled",
        "ollama_model",
        "ollama_max_concurrent_requests",
        "background_provider",
        "batch_size",
        "user_hourly_limit",
        "user_daily_limit",
        "cache_enabled",
        "math_verification",
    }
    if key not in allowed:
        raise ValueError(f"Unsupported AI setting: {key}")
    str_val = "true" if isinstance(value, bool) and value else "false" if isinstance(value, bool) else str(value).strip()
    db.execute(
        """INSERT INTO ai_settings(key, value, updated_by, updated_at)
           VALUES(?, ?, ?, ?)
           ON CONFLICT(key) DO UPDATE SET
               value=excluded.value, updated_by=excluded.updated_by, updated_at=excluded.updated_at""",
        (key, str_val, actor_uid, int(time.time())),
    )


def redact_secret(text: str) -> str:
    """Redact potential API keys or bearer tokens from logs and error strings."""
    if not text:
        return ""
    import re
    out = re.sub(r"AIza[0-9A-Za-z\-_]{20,}", "[REDACTED_KEY]", str(text))
    out = re.sub(r"(?i)(key|api_key|apikey|token|authorization)=([^\s&\"']+)", r"\1=[REDACTED]", out)
    out = re.sub(r"(?i)bearer\s+[A-Za-z0-9\-_.~+/=]+", "Bearer [REDACTED]", out)
    return out[:600]
