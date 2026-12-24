"""Priority 4 provider: verified original worked solution, formulas, and hint fallback."""

from __future__ import annotations

from typing import Any


def build_original_solution_response(
    qd: dict[str, Any],
    topic_info: dict[str, Any],
    mode: str,
    language: str,
    *,
    friendly_message: str = "Here is the available verified worked solution.",
    ai_unavailable_reason: str | None = None,
) -> dict[str, Any]:
    verified_lines: list[str] = qd.get("book_solution") or ([qd["solution"]] if qd.get("solution") else [])
    formulas: list[str] = topic_info.get("formulas") or ([qd["formula"]] if qd.get("formula") else [])
    correct_key = str(qd.get("correct_answer") or "").strip().upper()
    correct_text = qd.get("options", {}).get(correct_key, "") if correct_key else ""
    is_hint = mode == "hint"

    hint_text = (
        f"Focus on the core concept of {qd['topic_name']}: {formulas[0]}"
        if formulas
        else f"Identify the given values and apply the standard {qd['topic_name']} relationship."
    )

    parts: list[str] = []
    if is_hint:
        parts.append(f"Hint: {hint_text}")
    else:
        if formulas:
            parts.append("Relevant Formula:\n" + "\n".join(f"- {f}" for f in formulas[:3]))
        if verified_lines:
            parts.append("Verified Worked Solution:\n" + "\n".join(str(line) for line in verified_lines))
        else:
            parts.append(
                f"No detailed worked solution is stored for this question yet. "
                f"Review the {qd['topic_name']} formulas above and check the options carefully."
            )

    return {
        "ai_generated": False,
        "ai_available": False,
        "provider": "original_solution",
        "model_name": None,
        "cached": False,
        "cache_level": "none",
        "mode": mode,
        "language": language,
        "validation_status": "DETERMINISTICALLY_VERIFIED" if verified_lines else "NEEDS_REVIEW",
        "math_verification_status": "ORIGINAL_SOURCE",
        "admin_review_status": "approved" if verified_lines else "unreviewed",
        "message": friendly_message,
        "explanation": "\n\n".join(parts),
        "official_answer": None if is_hint else (f"{correct_key} — {correct_text}" if correct_key else None),
        "verified_solution": [] if is_hint else verified_lines,
        "formulas": formulas,
        "hint": hint_text,
        "fallback_reason": ai_unavailable_reason,
    }
