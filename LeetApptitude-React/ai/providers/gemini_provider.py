"""Priority 2 provider: Official Google Gen AI SDK (Gemini) with retry, backoff, and circuit breaker."""

from __future__ import annotations

import asyncio
import re
import threading
import time
from dataclasses import dataclass
from typing import Any

from ai.configuration import AIConfig, redact_secret

# Preferred free-tier text-generation model candidates (checked against live model listing when available).
PREFERRED_GEMINI_MODELS = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-1.5-flash",
)


class GeminiProviderError(Exception):
    def __init__(self, code: str, message: str, retry_after: float | None = None):
        super().__init__(redact_secret(message))
        self.code = code
        self.safe_message = redact_secret(message)
        self.retry_after = retry_after


@dataclass
class _CircuitState:
    consecutive_failures: int = 0
    open_until: float = 0.0
    last_error_code: str = ""
    last_error_at: float = 0.0
    resolved_model: str = ""
    resolved_model_at: float = 0.0


class GeminiCircuitBreaker:
    """Thread-safe circuit breaker to stop hammering Gemini during outages or rate limits."""

    def __init__(self, failure_threshold: int = 3, recovery_seconds: float = 60.0):
        self._lock = threading.Lock()
        self._threshold = failure_threshold
        self._recovery = recovery_seconds
        self._state = _CircuitState()

    def check(self) -> None:
        with self._lock:
            if self._state.open_until > time.time():
                wait = int(self._state.open_until - time.time()) + 1
                raise GeminiProviderError(
                    "CIRCUIT_OPEN",
                    f"Gemini circuit breaker is open after repeated failures. Retry in ~{wait}s.",
                    retry_after=float(wait),
                )

    def record_success(self) -> None:
        with self._lock:
            self._state.consecutive_failures = 0
            self._state.open_until = 0.0

    def record_failure(self, code: str, cooldown: float | None = None) -> None:
        with self._lock:
            self._state.consecutive_failures += 1
            self._state.last_error_code = code
            self._state.last_error_at = time.time()
            if code in {"INVALID_CREDENTIALS", "QUOTA_EXHAUSTED"}:
                self._state.open_until = time.time() + (cooldown or 300.0)
            elif self._state.consecutive_failures >= self._threshold:
                self._state.open_until = time.time() + (cooldown or self._recovery)

    def is_open(self) -> bool:
        with self._lock:
            return self._state.open_until > time.time()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            now = time.time()
            return {
                "open": self._state.open_until > now,
                "open_for_seconds": max(0, int(self._state.open_until - now)),
                "consecutive_failures": self._state.consecutive_failures,
                "last_error_code": self._state.last_error_code,
            }

    def get_cached_model(self) -> str:
        with self._lock:
            if self._state.resolved_model and (time.time() - self._state.resolved_model_at) < 3600:
                return self._state.resolved_model
            return ""

    def set_cached_model(self, model: str) -> None:
        with self._lock:
            self._state.resolved_model = model
            self._state.resolved_model_at = time.time()

    def reset(self) -> None:
        with self._lock:
            self._state = _CircuitState()


_breaker = GeminiCircuitBreaker()


def get_gemini_breaker() -> GeminiCircuitBreaker:
    return _breaker


def _extract_retry_after(exc: Exception) -> float | None:
    msg = str(exc)
    m = re.search(r"retry[-_\s]*(?:after|in)[:\s]+(\d+(?:\.\d+)?)\s*s?", msg, re.I)
    if m:
        try:
            return min(120.0, max(1.0, float(m.group(1))))
        except ValueError:
            pass
    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", None)
    if headers:
        raw = headers.get("retry-after") or headers.get("Retry-After")
        if raw:
            try:
                return min(120.0, max(1.0, float(raw)))
            except ValueError:
                pass
    return None


def _classify_exception(exc: Exception) -> GeminiProviderError:
    msg = str(exc)
    lower = msg.lower()
    retry_after = _extract_retry_after(exc)
    if "429" in msg or "rate limit" in lower or "resource_exhausted" in lower:
        code = "QUOTA_EXHAUSTED" if "quota" in lower or "per day" in lower else "RATE_LIMITED"
        return GeminiProviderError(code, "Gemini rate limit or quota reached.", retry_after=retry_after)
    if "401" in msg or "403" in msg or "api_key_invalid" in lower or "invalid api key" in lower or "permission_denied" in lower:
        return GeminiProviderError("INVALID_CREDENTIALS", "Gemini API credentials were rejected.")
    if "timeout" in lower or "timed out" in lower or "deadline" in lower:
        return GeminiProviderError("TIMEOUT", "Gemini request timed out.")
    return GeminiProviderError("PROVIDER_OUTAGE", f"Gemini request failed: {redact_secret(msg)}")


def _sdk_list_and_pick_model(api_key: str, requested_model: str) -> str:
    if requested_model and requested_model.lower() != "auto":
        return requested_model.removeprefix("models/")
    cached = _breaker.get_cached_model()
    if cached:
        return cached
    try:
        from google import genai
        client = genai.Client(api_key=api_key)
        available: list[str] = []
        for m in client.models.list():
            name = str(getattr(m, "name", "") or "").removeprefix("models/")
            actions = [str(a).lower() for a in (getattr(m, "supported_actions", None) or [])]
            if name and (not actions or "generatecontent" in actions):
                available.append(name)
        for pref in PREFERRED_GEMINI_MODELS:
            if pref in available:
                _breaker.set_cached_model(pref)
                return pref
        for name in available:
            if "flash" in name and "gemini" in name and "embedding" not in name and "tts" not in name:
                _breaker.set_cached_model(name)
                return name
    except Exception:
        pass
    fallback = PREFERRED_GEMINI_MODELS[0]
    return fallback


def _sdk_generate_sync(
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    timeout_seconds: int,
    max_output_tokens: int = 1200,
) -> tuple[str, str]:
    from google import genai
    from google.genai import types

    resolved_model = _sdk_list_and_pick_model(api_key, model)
    http_opts = types.HttpOptions(timeout=int(timeout_seconds * 1000))
    client = genai.Client(api_key=api_key, http_options=http_opts)
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=0.2,
        max_output_tokens=max_output_tokens,
    )
    response = client.models.generate_content(
        model=resolved_model,
        contents=user_prompt,
        config=config,
    )
    text = (getattr(response, "text", None) or "").strip()
    if not text:
        raise GeminiProviderError("EMPTY_RESPONSE", "Gemini returned an empty response.")
    return text, resolved_model


async def generate_with_gemini(
    cfg: AIConfig,
    system_prompt: str,
    user_prompt: str,
    max_output_tokens: int = 1200,
) -> dict[str, Any]:
    """Generate an explanation using official google-genai SDK with retry, backoff, and circuit breaker."""
    if not cfg.gemini_enabled:
        raise GeminiProviderError("DISABLED", "Gemini provider is disabled.")
    if not cfg.gemini_api_key:
        raise GeminiProviderError("NOT_CONFIGURED", "GEMINI_API_KEY is not configured.")

    _breaker.check()

    last_err: GeminiProviderError | None = None
    attempts = max(0, int(cfg.gemini_max_retries)) + 1
    started = time.perf_counter()

    for attempt in range(attempts):
        try:
            text, used_model = await asyncio.wait_for(
                asyncio.to_thread(
                    _sdk_generate_sync,
                    cfg.gemini_api_key,
                    cfg.gemini_model,
                    system_prompt,
                    user_prompt,
                    cfg.gemini_timeout_seconds,
                    max_output_tokens,
                ),
                timeout=cfg.gemini_timeout_seconds + 5,
            )
            _breaker.record_success()
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {
                "text": text,
                "provider": "gemini",
                "model_name": used_model,
                "latency_ms": latency_ms,
            }
        except GeminiProviderError as gpe:
            last_err = gpe
        except asyncio.TimeoutError:
            last_err = GeminiProviderError("TIMEOUT", "Gemini request timed out.")
        except Exception as exc:
            last_err = _classify_exception(exc)

        if last_err.code in {"INVALID_CREDENTIALS", "QUOTA_EXHAUSTED"}:
            _breaker.record_failure(last_err.code, cooldown=last_err.retry_after or 300.0)
            raise last_err

        if attempt < attempts - 1:
            delay = last_err.retry_after if last_err.retry_after else min(10.0, (2 ** attempt) * 0.8)
            await asyncio.sleep(delay)

    assert last_err is not None
    _breaker.record_failure(last_err.code, cooldown=last_err.retry_after)
    raise last_err


async def test_gemini_connection(cfg: AIConfig) -> dict[str, Any]:
    """Lightweight connectivity test that does not waste quota."""
    if not cfg.gemini_api_key:
        return {"ok": False, "status": "Not Configured", "message": "GEMINI_API_KEY is not set in backend .env."}
    if not cfg.gemini_enabled:
        return {"ok": False, "status": "Disabled", "message": "Gemini provider is disabled in settings."}

    def _probe() -> dict[str, Any]:
        from google import genai
        client = genai.Client(api_key=cfg.gemini_api_key)
        models: list[str] = []
        for m in client.models.list():
            name = str(getattr(m, "name", "") or "").removeprefix("models/")
            if name and "gemini" in name:
                models.append(name)
            if len(models) >= 20:
                break
        picked = _sdk_list_and_pick_model(cfg.gemini_api_key, cfg.gemini_model)
        return {"ok": True, "status": "Available", "model": picked, "sample_models": models[:8]}

    try:
        return await asyncio.wait_for(asyncio.to_thread(_probe), timeout=15)
    except Exception as exc:
        err = _classify_exception(exc)
        return {"ok": False, "status": err.code, "message": err.safe_message}
