"""Priority 3 provider: Local Ollama (Qwen3) optimized for 8GB RAM laptops."""

from __future__ import annotations

import asyncio
import os
import shutil
import time
from pathlib import Path
from typing import Any

import httpx

from ai.configuration import AIConfig, redact_secret

# Bounded per-process semaphore to protect 8GB RAM machines from loading/running concurrent generations.
_ollama_sem_lock = asyncio.Lock()
_ollama_semaphores: dict[int, asyncio.Semaphore] = {}


async def _get_semaphore(max_concurrent: int) -> asyncio.Semaphore:
    limit = max(1, min(4, int(max_concurrent or 1)))
    async with _ollama_sem_lock:
        if limit not in _ollama_semaphores:
            _ollama_semaphores[limit] = asyncio.Semaphore(limit)
        return _ollama_semaphores[limit]


class OllamaProviderError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(redact_secret(message))
        self.code = code
        self.safe_message = redact_secret(message)


def detect_ollama_binary() -> str | None:
    """Detect whether the Ollama binary is installed locally on Windows/Linux/macOS."""
    in_path = shutil.which("ollama")
    if in_path:
        return in_path
    local_app = os.getenv("LOCALAPPDATA", "")
    candidates = [
        Path(local_app) / "Programs" / "Ollama" / "ollama.exe" if local_app else None,
        Path(os.getenv("ProgramFiles", "")) / "Ollama" / "ollama.exe" if os.getenv("ProgramFiles") else None,
        Path("/usr/local/bin/ollama"),
        Path("/opt/homebrew/bin/ollama"),
    ]
    for path in candidates:
        if path and path.is_file():
            return str(path)
    return None


async def probe_ollama(cfg: AIConfig) -> dict[str, Any]:
    """Check whether Ollama is installed, running, and has the configured model."""
    binary = detect_ollama_binary()
    result: dict[str, Any] = {
        "enabled": cfg.ollama_enabled,
        "installed": bool(binary),
        "binary_path_present": bool(binary),
        "running": False,
        "base_url": cfg.ollama_base_url,
        "configured_model": cfg.ollama_model,
        "model_available": False,
        "available_models": [],
        "status": "Disabled" if not cfg.ollama_enabled else "Unavailable",
    }
    if not cfg.ollama_enabled:
        return result

    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(f"{cfg.ollama_base_url}/api/tags")
        if resp.status_code != 200:
            result["status"] = "Unavailable"
            result["message"] = f"Ollama server returned HTTP {resp.status_code}."
            return result
        data = resp.json()
        models = [str(m.get("name", "")) for m in (data.get("models") or []) if m.get("name")]
        result["running"] = True
        result["available_models"] = models
        target = cfg.ollama_model.strip().lower()
        result["model_available"] = any(
            m.lower() == target or m.lower().startswith(f"{target}:") or target == f"{m.lower()}:latest"
            for m in models
        )
        result["status"] = "Available" if result["model_available"] else "Model Missing"
        if not result["model_available"]:
            result["message"] = f"Ollama is running, but model '{cfg.ollama_model}' is not downloaded yet."
        return result
    except Exception:
        result["status"] = "Not Installed" if not binary else "Not Running"
        result["message"] = (
            "Ollama is not installed on this machine."
            if not binary
            else "Ollama is installed but the local service is not running."
        )
        return result


async def generate_with_ollama(
    cfg: AIConfig,
    system_prompt: str,
    user_prompt: str,
    max_output_tokens: int = 700,
) -> dict[str, Any]:
    """Generate an explanation using local Ollama with concurrency limiting for 8GB RAM."""
    if not cfg.ollama_enabled:
        raise OllamaProviderError("DISABLED", "Ollama provider is disabled.")

    sem = await _get_semaphore(cfg.ollama_max_concurrent_requests)
    started = time.perf_counter()

    # Wait briefly if another generation is running; avoids unbounded queue pileups.
    try:
        await asyncio.wait_for(sem.acquire(), timeout=15.0)
    except asyncio.TimeoutError:
        raise OllamaProviderError("BUSY", "Local AI is currently busy with another explanation.")

    try:
        payload: dict[str, Any] = {
            "model": cfg.ollama_model,
            "stream": False,
            "think": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "options": {
                "temperature": 0.2,
                "num_ctx": int(cfg.ollama_context_length),
                "num_predict": int(max_output_tokens),
            },
        }
        timeout = httpx.Timeout(connect=5.0, read=float(cfg.ollama_timeout_seconds), write=10.0, pool=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{cfg.ollama_base_url}/api/chat", json=payload)

        if resp.status_code == 404:
            raise OllamaProviderError("MODEL_MISSING", f"Ollama model '{cfg.ollama_model}' is not available.")
        if resp.status_code != 200:
            raise OllamaProviderError("PROVIDER_OUTAGE", f"Ollama returned HTTP {resp.status_code}.")

        data = resp.json()
        text = str(((data.get("message") or {}).get("content")) or data.get("response") or "").strip()
        if not text:
            raise OllamaProviderError("EMPTY_RESPONSE", "Ollama returned an empty response.")

        latency_ms = int((time.perf_counter() - started) * 1000)
        return {
            "text": text,
            "provider": "ollama",
            "model_name": cfg.ollama_model,
            "latency_ms": latency_ms,
        }
    except OllamaProviderError:
        raise
    except httpx.TimeoutException:
        raise OllamaProviderError("TIMEOUT", "Local Ollama generation timed out.")
    except httpx.ConnectError:
        raise OllamaProviderError("UNAVAILABLE", "Local Ollama server is not reachable.")
    except Exception as exc:
        raise OllamaProviderError("PROVIDER_OUTAGE", f"Local Ollama failed: {redact_secret(str(exc))}")
    finally:
        sem.release()
