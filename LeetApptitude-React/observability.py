"""Lightweight structured JSON logging & request correlation helper (zero external deps).

Never logs passwords, session cookies, CSRF tokens, MFA secrets, or API keys.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import uuid
from datetime import datetime, timezone

_LOGGER = logging.getLogger("leetapptitude.http")


def configure_json_logging() -> None:
    if _LOGGER.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    _LOGGER.addHandler(handler)
    _LOGGER.setLevel(logging.INFO if os.getenv("LOG_LEVEL", "INFO").upper() != "DEBUG" else logging.DEBUG)
    _LOGGER.propagate = False


def new_request_id(incoming: str | None = None) -> str:
    if incoming and len(incoming) <= 64 and incoming.replace("-", "").isalnum():
        return incoming
    return uuid.uuid4().hex[:16]


def log_http_request(*, request_id: str, method: str, path: str, status_code: int, duration_ms: float) -> None:
    if os.getenv("LEET_TESTING") == "1":
        return
    configure_json_logging()
    payload = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "level": "INFO" if status_code < 500 else "ERROR",
        "event": "http_request",
        "request_id": request_id,
        "method": method,
        "path": path,
        "status": status_code,
        "duration_ms": round(duration_ms, 2),
    }
    _LOGGER.info(json.dumps(payload, separators=(",", ":")))


def sanitize_error_name(exc: Exception) -> str:
    return type(exc).__name__


def init_sentry_if_configured() -> bool:
    """Initialize Sentry error monitoring only when SENTRY_DSN is set and SDK is installed.

    Always safe to call: returns False cleanly when disabled or unavailable.
    Never enables PII collection.
    """
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk  # type: ignore[import-not-found]
    except ImportError:
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=os.getenv("APP_ENV", "development"),
        send_default_pii=False,
        traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.05")),
    )
    return True
