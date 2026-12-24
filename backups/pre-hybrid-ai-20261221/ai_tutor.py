"""AptiAI Tutor: configurable backend AI provider with verified local fallback and competition guard."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from collections import defaultdict
from contextlib import closing
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from question_bank import get_question, get_topic_info

AI_MODES = {
    "explain": "Explain this question clearly step-by-step.",
    "simple_english": "Explain in very simple, everyday English.",
    "tamil": "Explain the solution in clear Tamil script with mathematical steps.",
    "tanglish": "Explain in friendly Tanglish (Tamil written in English letters) with clear math steps.",
    "hint": "Give only a helpful 2-line hint without revealing the final calculation.",
    "shortcut": "Show a fast shortcut or mental math method if valid for this problem.",
    "formula": "Explain the exact mathematical formula(s) used and why they apply.",
    "mistake": "Explain why the student's selected wrong answer is incorrect and how to avoid that mistake.",
    "similar_example": "Create one similar practice example with different numbers and show its full solution.",
    "beginner": "Explain like I am a complete beginner learning this concept for the first time.",
    "alternative": "Show an alternative solving method (e.g. ratio/algebra/back-substitution).",
}

_ai_rate: dict[int, list[float]] = defaultdict(list)


def _check_ai_rate_limit(uid: int) -> None:
    now = time.time()
    recent = [t for t in _ai_rate[uid] if now - t < 60]
    _ai_rate[uid] = recent
    if len(recent) >= 15:
        raise HTTPException(429, "AptiAI rate limit reached (15 requests/minute). Please wait a moment.")
    _ai_rate[uid].append(now)


def _is_in_active_competition(db: sqlite3.Connection, uid: int) -> str | None:
    active_battle = db.execute(
        """SELECT br.id FROM battle_players bp
           JOIN battle_rooms br ON br.id=bp.room_id
           WHERE bp.uid=? AND br.status='active' LIMIT 1""",
        (uid,),
    ).fetchone()
    if active_battle:
        return "AptiAI is disabled during an active Live Battle."

    from weekly import now as weekly_now, window as weekly_window
    clk = weekly_now()
    start, end = weekly_window(clk)
    if start <= clk < end:
        week = start.date().isoformat()
        wrow = db.execute(
            "SELECT finished FROM weekly_entries WHERE week=? AND uid=?",
            (week, uid),
        ).fetchone()
        if wrow and not wrow[0]:
            return "AptiAI is disabled while your Weekly Challenge attempt is in progress."
    return None


def _provider_config() -> tuple[str, str, str]:
    provider = os.getenv("APTIAI_PROVIDER", "").strip().lower()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if provider == "openai" and openai_key:
        return "openai", openai_key, os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    if gemini_key:
        return "gemini", gemini_key, os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
    if openai_key:
        return "openai", openai_key, os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    return "none", "", ""


def _call_gemini(api_key: str, model: str, prompt: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.25, "maxOutputTokens": 1200},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError("Empty Gemini response")
    parts = candidates[0].get("content", {}).get("parts", [])
    return "\n".join(p.get("text", "") for p in parts).strip()


def _call_openai(api_key: str, model: str, prompt: str) -> str:
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    payload = {
        "model": model,
        "temperature": 0.25,
        "max_tokens": 1200,
        "messages": [
            {"role": "system", "content": "You are AptiAI, a precise quantitative aptitude tutor. Never reveal or alter official answers improperly; use LaTeX $...$ for math."},
            {"role": "user", "content": prompt},
        ],
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


class AptiAIRequest(BaseModel):
    question_id: str = Field(max_length=32)
    mode: str = Field(default="explain")
    selected_answer: str = Field(default="", max_length=2)


def install_ai_tutor(app, connect, current_user) -> None:
    router = APIRouter()

    @router.get("/api/ai/status")
    def ai_status(request: Request):
        current_user(request, touch=False)
        prov, _, model = _provider_config()
        return {
            "ai_available": prov != "none",
            "provider": prov if prov != "none" else "local_verified",
            "model": model if prov != "none" else None,
            "modes": list(AI_MODES.keys()),
        }

    @router.post("/api/ai/explain")
    def ai_explain(body: AptiAIRequest, request: Request):
        user = current_user(request)
        uid = user["id"]
        if body.mode not in AI_MODES:
            raise HTTPException(422, "Unsupported AptiAI explanation mode.")

        with closing(connect()) as db:
            blocked_msg = _is_in_active_competition(db, uid)
            if blocked_msg:
                raise HTTPException(403, blocked_msg)
            qd = get_question(body.question_id, db=db, include_answer=True)
            if not qd:
                raise HTTPException(404, "Question not found.")

        topic_info = get_topic_info(qd["topic_id"])
        verified_lines = qd.get("book_solution") or ([qd["solution"]] if qd.get("solution") else [])
        formulas = topic_info.get("formulas") or []

        prov, api_key, model = _provider_config()
        if prov == "none":
            return {
                "ai_generated": False,
                "ai_available": False,
                "provider": "local_verified",
                "mode": body.mode,
                "message": "External AI API key is not configured on this server. Showing verified solution and topic formulas.",
                "official_answer": f"{qd['correct_answer']} — {qd['options'].get(qd['correct_answer'], '')}",
                "verified_solution": verified_lines,
                "formulas": formulas,
                "hint": f"Focus on {qd['topic_name']}: {formulas[0]}" if formulas else f"Review {qd['topic_name']} core concepts.",
            }

        _check_ai_rate_limit(uid)
        sel = body.selected_answer.strip().upper()
        cache_input = f"{prov}:{model}:{body.question_id}:{qd.get('revision_no',1)}:{body.mode}:{sel}"
        cache_key = hashlib.sha256(cache_input.encode("utf-8")).hexdigest()

        with closing(connect()) as db:
            cached = db.execute(
                "SELECT response_text FROM ai_cache WHERE cache_key=?",
                (cache_key,),
            ).fetchone()
        if cached:
            return {
                "ai_generated": True,
                "ai_available": True,
                "provider": prov,
                "cached": True,
                "mode": body.mode,
                "explanation": cached[0],
                "official_answer": f"{qd['correct_answer']} — {qd['options'].get(qd['correct_answer'], '')}",
                "verified_solution": verified_lines,
                "formulas": formulas,
            }

        opts_str = "\n".join(f"{k}) {v}" for k, v in sorted(qd["options"].items()))
        sol_str = "\n".join(verified_lines)
        prompt = f"""Task: {AI_MODES[body.mode]}

Topic: {qd['topic_name']}
Question: {qd['text']}
Options:
{opts_str}
Official Correct Answer: {qd['correct_answer']}
Verified Reference Solution: {sol_str}
Topic Formulas: {'; '.join(formulas)}
{f'Student Selected Wrong Option: {sel}' if sel else ''}

Format your response using these clear headings (skip final answer if mode is 'hint'):
1. Understand the question
2. Given information
3. Required answer
4. Relevant formula
5. Step-by-step calculation
6. Final answer
7. Shortcut method
8. Common mistakes

Use KaTeX inline math ($...$) for equations. Do not contradict the official answer unless mathematically impossible, in which case state 'Flagged for admin review'."""

        try:
            text = _call_gemini(api_key, model, prompt) if prov == "gemini" else _call_openai(api_key, model, prompt)
        except Exception:
            return {
                "ai_generated": False,
                "ai_available": False,
                "provider": "local_verified",
                "mode": body.mode,
                "message": "AptiAI provider is temporarily unreachable. Showing verified solution and formulas.",
                "official_answer": f"{qd['correct_answer']} — {qd['options'].get(qd['correct_answer'], '')}",
                "verified_solution": verified_lines,
                "formulas": formulas,
            }

        now = int(time.time())
        with closing(connect()) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO ai_cache(cache_key, provider, response_text, created_at) VALUES(?, ?, ?, ?)",
                (cache_key, prov, text, now),
            )
        return {
            "ai_generated": True,
            "ai_available": True,
            "provider": prov,
            "cached": False,
            "mode": body.mode,
            "explanation": text,
            "official_answer": f"{qd['correct_answer']} — {qd['options'].get(qd['correct_answer'], '')}",
            "verified_solution": verified_lines,
            "formulas": formulas,
        }

    app.include_router(router)
