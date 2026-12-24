"""Admin explanation review, editing, revision history, approval, and rejection service."""

from __future__ import annotations

import sqlite3
import time
from typing import Any

from ai.schemas import VALIDATION_ADMIN_APPROVED, VALIDATION_REJECTED
from ai.services.explanation_cache import get_l1_cache


def _snapshot_revision(db: sqlite3.Connection, explanation_id: int, actor_uid: int | None, note: str) -> None:
    row = db.execute(
        "SELECT explanation_content, final_answer, validation_status, admin_review_status FROM ai_explanations WHERE id = ?",
        (explanation_id,),
    ).fetchone()
    if not row:
        return
    last_rev = db.execute(
        "SELECT COALESCE(MAX(revision_no), 0) FROM ai_explanation_revisions WHERE explanation_id = ?",
        (explanation_id,),
    ).fetchone()[0]
    db.execute(
        """INSERT INTO ai_explanation_revisions(
               explanation_id, revision_no, explanation_content, final_answer,
               validation_status, admin_review_status, edited_by, note, created_at
           ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (explanation_id, int(last_rev) + 1, row[0], row[1], row[2], row[3], actor_uid, note[:500], int(time.time())),
    )


def approve_explanation(db: sqlite3.Connection, explanation_id: int, actor_uid: int, note: str = "") -> dict[str, Any]:
    row = db.execute("SELECT cache_key, question_id FROM ai_explanations WHERE id = ?", (explanation_id,)).fetchone()
    if not row:
        raise ValueError("Explanation not found.")
    _snapshot_revision(db, explanation_id, actor_uid, f"Before approve: {note}".strip())
    now = int(time.time())
    db.execute(
        """UPDATE ai_explanations
           SET validation_status = ?,
               admin_review_status = 'approved',
               verified_at = ?,
               updated_at = ?,
               is_outdated = 0
           WHERE id = ?""",
        (VALIDATION_ADMIN_APPROVED, now, now, explanation_id),
    )
    db.execute(
        "UPDATE ai_reports SET status = 'resolved' WHERE explanation_id = ? AND status = 'open'",
        (explanation_id,),
    )
    get_l1_cache().invalidate_question(row[1])
    return {"ok": True, "id": explanation_id, "admin_review_status": "approved", "validation_status": VALIDATION_ADMIN_APPROVED}


def reject_explanation(db: sqlite3.Connection, explanation_id: int, actor_uid: int, note: str = "") -> dict[str, Any]:
    row = db.execute("SELECT cache_key, question_id FROM ai_explanations WHERE id = ?", (explanation_id,)).fetchone()
    if not row:
        raise ValueError("Explanation not found.")
    _snapshot_revision(db, explanation_id, actor_uid, f"Before reject: {note}".strip())
    now = int(time.time())
    db.execute(
        """UPDATE ai_explanations
           SET validation_status = ?,
               admin_review_status = 'rejected',
               error_message = ?,
               updated_at = ?
           WHERE id = ?""",
        (VALIDATION_REJECTED, (note or "Rejected by administrator")[:500], now, explanation_id),
    )
    db.execute(
        "UPDATE ai_reports SET status = 'resolved' WHERE explanation_id = ? AND status = 'open'",
        (explanation_id,),
    )
    get_l1_cache().invalidate_question(row[1])
    return {"ok": True, "id": explanation_id, "admin_review_status": "rejected", "validation_status": VALIDATION_REJECTED}


def edit_explanation(
    db: sqlite3.Connection,
    explanation_id: int,
    actor_uid: int,
    *,
    explanation_content: str,
    final_answer: str = "",
    note: str = "Edited by administrator",
    approve: bool = False,
) -> dict[str, Any]:
    row = db.execute("SELECT question_id FROM ai_explanations WHERE id = ?", (explanation_id,)).fetchone()
    if not row:
        raise ValueError("Explanation not found.")
    _snapshot_revision(db, explanation_id, actor_uid, note)
    now = int(time.time())
    if approve:
        db.execute(
            """UPDATE ai_explanations
               SET explanation_content = ?,
                   final_answer = COALESCE(NULLIF(?, ''), final_answer),
                   validation_status = ?,
                   admin_review_status = 'approved',
                   verified_at = ?,
                   is_outdated = 0,
                   updated_at = ?
               WHERE id = ?""",
            (explanation_content.strip(), final_answer.strip(), VALIDATION_ADMIN_APPROVED, now, now, explanation_id),
        )
    else:
        db.execute(
            """UPDATE ai_explanations
               SET explanation_content = ?,
                   final_answer = COALESCE(NULLIF(?, ''), final_answer),
                   updated_at = ?
               WHERE id = ?""",
            (explanation_content.strip(), final_answer.strip(), now, explanation_id),
        )
    get_l1_cache().invalidate_question(row[0])
    return {"ok": True, "id": explanation_id, "approved": approve}


def restore_revision(db: sqlite3.Connection, explanation_id: int, revision_no: int, actor_uid: int) -> dict[str, Any]:
    rev = db.execute(
        """SELECT explanation_content, final_answer, validation_status, admin_review_status
           FROM ai_explanation_revisions
           WHERE explanation_id = ? AND revision_no = ?""",
        (explanation_id, revision_no),
    ).fetchone()
    if not rev:
        raise ValueError("Revision not found.")
    row = db.execute("SELECT question_id FROM ai_explanations WHERE id = ?", (explanation_id,)).fetchone()
    if not row:
        raise ValueError("Explanation not found.")
    _snapshot_revision(db, explanation_id, actor_uid, f"Before restoring rev {revision_no}")
    db.execute(
        """UPDATE ai_explanations
           SET explanation_content = ?, final_answer = ?, validation_status = ?,
               admin_review_status = ?, updated_at = ?
           WHERE id = ?""",
        (rev[0], rev[1], rev[2], rev[3], int(time.time()), explanation_id),
    )
    get_l1_cache().invalidate_question(row[0])
    return {"ok": True, "id": explanation_id, "restored_revision": revision_no}
