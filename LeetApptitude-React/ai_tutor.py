"""AptiAI Tutor compatibility shim delegating to the modular Hybrid AI Tutor package."""

from __future__ import annotations

import sqlite3
from typing import Callable

from ai.routes import check_active_assessment_block, install_student_ai_routes
from ai.schemas import AI_MODES, AptiAIExplainRequest as AptiAIRequest

__all__ = ["AI_MODES", "AptiAIRequest", "_is_in_active_competition", "install_ai_tutor"]


def _is_in_active_competition(db: sqlite3.Connection, uid: int) -> str | None:
    return check_active_assessment_block(db, uid, source="learn")


def install_ai_tutor(app, connect: Callable[[], sqlite3.Connection], current_user: Callable) -> None:
    install_student_ai_routes(app, connect, current_user)
