"""Protected Administrator Dashboard APIs: Overview, Students, Questions, Reports, Backups, System Health."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import secrets
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from admin_security import RECENT_AUTH_WINDOW, client_ip, log_security_event
from question_bank import TOPIC_NAMES, get_question, list_eligible_questions, total_eligible_by_topic

INDIA_TZ = timezone(timedelta(hours=5, minutes=30))
BACKUP_DIR = Path(__file__).resolve().parent / "backups_store"


def _audit(db: sqlite3.Connection, actor_uid: int, action: str, target_type: str, target_id: str, details: str, ip: str) -> None:
    db.execute(
        """INSERT INTO security_audit_logs(actor_uid, action, target_type, target_id, details, ip_address, created_at)
           VALUES(?, ?, ?, ?, ?, ?, ?)""",
        (actor_uid, action, target_type, target_id, details, ip, int(time.time())),
    )


def _require_recent_auth(admin: dict[str, Any]) -> None:
    now = int(time.time())
    if now - int(admin.get("strong_auth_at") or 0) > RECENT_AUTH_WINDOW:
        raise HTTPException(
            403,
            "Recent strong authentication required for this action. Please re-verify in Security Center.",
        )


class FeedbackStatusUpdate(BaseModel):
    status: str = Field(pattern="^(open|resolved)$")


class QuestionUpsert(BaseModel):
    topic_id: int = Field(ge=0, le=38)
    text: str = Field(min_length=5, max_length=4000)
    options: dict[str, str]
    correct_answer: str = Field(pattern="^[A-E]$")
    solution: str = Field(default="", max_length=8000)
    formula: str = Field(default="", max_length=1000)
    difficulty: float = Field(default=0.5, ge=0.0, le=1.0)
    reason: str = Field(default="Admin update", max_length=200)


class ReportResolveRequest(BaseModel):
    status: str = Field(pattern="^(resolved|dismissed)$")
    admin_note: str = Field(default="", max_length=1000)


class TopicSettingUpdate(BaseModel):
    enabled: bool = True
    custom_formula_notes: str = Field(default="", max_length=2000)


class CertRevokeRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class CompanyTrackUpdate(BaseModel):
    tagline: str = Field(min_length=3, max_length=200)
    overview: str = Field(min_length=10, max_length=2000)
    topics: list[int] = Field(min_length=1, max_length=39)
    source_note: str = Field(default="", max_length=200)
    source_url: str = Field(default="", max_length=400)


class AnnouncementCreate(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    body: str = Field(min_length=5, max_length=2000)
    priority: str = Field(default="normal", pattern="^(normal|important)$")


class BackupRestoreTestRequest(BaseModel):
    filename: str = Field(min_length=5, max_length=120)
    confirm: bool = False


def install_admin_dashboard(app, connect, get_admin_user, db_path_fn) -> None:
    router = APIRouter(prefix="/api/admin")

    @router.get("/overview")
    def admin_overview(request: Request):
        get_admin_user(request)
        now_ist = datetime.now(INDIA_TZ).date()
        today_s = now_ist.isoformat()
        week_s = (now_ist - timedelta(days=6)).isoformat()
        month_s = (now_ist - timedelta(days=29)).isoformat()

        with closing(connect()) as db:
            total_students = db.execute(
                "SELECT COUNT(*) FROM users u WHERE NOT EXISTS (SELECT 1 FROM administrators a WHERE a.uid=u.id)"
            ).fetchone()[0]
            active_today = db.execute(
                "SELECT COUNT(DISTINCT uid) FROM daily_activity WHERE activity_date=?",
                (today_s,),
            ).fetchone()[0]
            active_week = db.execute(
                "SELECT COUNT(DISTINCT uid) FROM daily_activity WHERE activity_date>=?",
                (week_s,),
            ).fetchone()[0]
            active_month = db.execute(
                "SELECT COUNT(DISTINCT uid) FROM daily_activity WHERE activity_date>=?",
                (month_s,),
            ).fetchone()[0]
            qa_totals = db.execute(
                "SELECT COUNT(*), COALESCE(SUM(is_correct), 0) FROM question_attempts"
            ).fetchone()
            total_att = qa_totals[0] or 0
            total_cor = qa_totals[1] or 0
            avg_acc = round((total_cor / total_att) * 100, 1) if total_att else 0.0

            popular_topics = [
                {"topic_id": r[0], "name": TOPIC_NAMES[r[0]] if r[0] < len(TOPIC_NAMES) else f"Topic {r[0]}", "attempts": r[1]}
                for r in db.execute(
                    "SELECT topic_id, COUNT(*) c FROM question_attempts GROUP BY topic_id ORDER BY c DESC LIMIT 5"
                ).fetchall()
            ]
            difficult_topics = [
                {
                    "topic_id": r[0],
                    "name": TOPIC_NAMES[r[0]] if r[0] < len(TOPIC_NAMES) else f"Topic {r[0]}",
                    "accuracy": round((r[2] / r[1]) * 100, 1),
                    "attempts": r[1],
                }
                for r in db.execute(
                    "SELECT topic_id, COUNT(*) c, SUM(is_correct) s FROM question_attempts GROUP BY topic_id HAVING c >= 5 ORDER BY (1.0*s/c) ASC LIMIT 5"
                ).fetchall()
            ]
            active_battles = db.execute("SELECT COUNT(*) FROM battle_rooms WHERE status IN ('waiting', 'active')").fetchone()[0]
            weekly_part = db.execute("SELECT COUNT(*) FROM weekly_entries WHERE answers!='{}'").fetchone()[0]
            unread_fb = db.execute("SELECT COUNT(*) FROM feedback WHERE COALESCE(status, 'open')='open'").fetchone()[0]
            open_reports = db.execute("SELECT COUNT(*) FROM question_reports WHERE status='open'").fetchone()[0]
            sec_events = db.execute(
                "SELECT event_type, success, ip_address, details, created_at FROM admin_security_logs ORDER BY id DESC LIMIT 8"
            ).fetchall()

        return {
            "metrics": {
                "total_students": total_students,
                "active_today": active_today,
                "active_week": active_week,
                "active_month": active_month,
                "total_attempted": total_att,
                "total_solved": total_cor,
                "avg_accuracy": avg_acc,
                "active_battles": active_battles,
                "weekly_participations": weekly_part,
                "open_feedback": unread_fb,
                "open_reports": open_reports,
            },
            "popular_topics": popular_topics,
            "difficult_topics": difficult_topics,
            "recent_security_events": [
                {"event_type": r[0], "success": bool(r[1]), "ip": r[2], "details": r[3], "created_at": r[4]}
                for r in sec_events
            ],
        }

    # ---------- STUDENT MANAGEMENT ----------
    @router.get("/students")
    def list_students(request: Request, q: str = "", limit: int = 50):
        get_admin_user(request)
        search = f"%{q.strip().lower()}%"
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT u.id, u.name, u.email, COALESCE(u.status, 'active'), u.suspended_at,
                          COALESCE(up.college_name, ''),
                          (SELECT COUNT(*) FROM question_attempts qa WHERE qa.uid=u.id),
                          (SELECT COUNT(DISTINCT qa.question_id) FROM question_attempts qa WHERE qa.uid=u.id AND qa.is_correct=1)
                   FROM users u
                   LEFT JOIN user_profiles up ON up.uid=u.id
                   WHERE NOT EXISTS (SELECT 1 FROM administrators a WHERE a.uid=u.id)
                     AND (? = '%%' OR LOWER(u.name) LIKE ? OR LOWER(u.email) LIKE ?)
                   ORDER BY u.id DESC LIMIT ?""",
                (search, search, search, max(1, min(limit, 200))),
            ).fetchall()
        return {
            "items": [
                {
                    "id": r[0], "name": r[1] or "", "email": r[2], "status": r[3],
                    "suspended_at": r[4], "college_name": r[5],
                    "attempts": r[6], "unique_solved": r[7],
                }
                for r in rows
            ]
        }

    @router.post("/students/{uid}/suspend")
    def suspend_student(uid: int, request: Request):
        admin = get_admin_user(request)
        now = int(time.time())
        with closing(connect()) as db, db:
            if db.execute("SELECT 1 FROM administrators WHERE uid=?", (uid,)).fetchone():
                raise HTTPException(403, "Cannot suspend an administrator account.")
            cur = db.execute("UPDATE users SET status='suspended', suspended_at=? WHERE id=?", (now, uid))
            if cur.rowcount == 0:
                raise HTTPException(404, "Student not found.")
            db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
            _audit(db, admin["id"], "student_suspend", "user", str(uid), "Student suspended and sessions revoked", client_ip(request))
        return {"ok": True, "status": "suspended"}

    @router.post("/students/{uid}/reactivate")
    def reactivate_student(uid: int, request: Request):
        admin = get_admin_user(request)
        with closing(connect()) as db, db:
            cur = db.execute("UPDATE users SET status='active', suspended_at=NULL WHERE id=?", (uid,))
            if cur.rowcount == 0:
                raise HTTPException(404, "Student not found.")
            _audit(db, admin["id"], "student_reactivate", "user", str(uid), "Student reactivated", client_ip(request))
        return {"ok": True, "status": "active"}

    @router.post("/students/{uid}/revoke-sessions")
    def revoke_student_sessions(uid: int, request: Request):
        admin = get_admin_user(request)
        with closing(connect()) as db, db:
            if db.execute("SELECT 1 FROM administrators WHERE uid=?", (uid,)).fetchone():
                raise HTTPException(403, "Use Security Center to manage administrator sessions.")
            cur = db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
            _audit(db, admin["id"], "student_sessions_revoked", "user", str(uid), f"Revoked {cur.rowcount} session(s)", client_ip(request))
        return {"ok": True, "revoked": cur.rowcount}

    @router.get("/students/export")
    def export_students_csv(request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT u.id, u.name, COALESCE(u.status, 'active'), COALESCE(up.college_name, ''),
                          (SELECT COUNT(*) FROM question_attempts qa WHERE qa.uid=u.id),
                          (SELECT COUNT(DISTINCT qa.question_id) FROM question_attempts qa WHERE qa.uid=u.id AND qa.is_correct=1)
                   FROM users u LEFT JOIN user_profiles up ON up.uid=u.id
                   WHERE NOT EXISTS (SELECT 1 FROM administrators a WHERE a.uid=u.id)
                   ORDER BY u.id ASC"""
            ).fetchall()
        def _csv_safe(val: Any) -> Any:
            if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
                return "'" + val
            return val

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["student_id", "name", "status", "college", "total_attempts", "unique_solved"])
        for r in rows:
            writer.writerow([_csv_safe(v) for v in r])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="leetapptitude-students-report.csv"'},
        )

    # ---------- QUESTION & TOPIC MANAGEMENT ----------
    @router.get("/questions/search")
    def admin_search_questions(request: Request, topic_id: int | None = None, q: str = "", limit: int = 30):
        get_admin_user(request)
        qids = list_eligible_questions([topic_id] if topic_id is not None else None)
        search = q.strip().lower()
        results = []
        with closing(connect()) as db:
            for qid in qids:
                item = get_question(qid, db=db, include_answer=True)
                if not item:
                    continue
                if search and search not in item["text"].lower() and search not in qid.lower():
                    continue
                results.append(item)
                if len(results) >= max(1, min(limit, 100)):
                    break
        return {"items": results}

    @router.post("/questions", status_code=201)
    def admin_create_question(body: QuestionUpsert, request: Request):
        admin = get_admin_user(request)
        if body.correct_answer not in body.options:
            raise HTTPException(422, "Correct answer key must exist in options.")
        now = int(time.time())
        qid = f"{body.topic_id}-custom-{secrets.token_hex(4)}"
        with closing(connect()) as db, db:
            db.execute(
                """INSERT INTO question_overrides(
                       question_id, topic_id, text, options_json, correct_answer, solution, formula,
                       difficulty, revision_no, is_custom, active, updated_at
                   ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, 1, 1, 1, ?)""",
                (qid, body.topic_id, body.text.strip(), json.dumps(body.options), body.correct_answer, body.solution.strip(), body.formula.strip(), body.difficulty, now),
            )
            db.execute(
                """INSERT INTO question_revisions(question_id, topic_id, revision_no, payload_json, edited_by, reason, created_at)
                   VALUES(?, ?, 1, ?, ?, ?, ?)""",
                (qid, body.topic_id, body.model_dump_json(), admin["id"], body.reason, now),
            )
            _audit(db, admin["id"], "question_create", "question", qid, body.reason, client_ip(request))
        return {"id": qid, "saved": True}

    @router.put("/questions/{qid}")
    def admin_update_question(qid: str, body: QuestionUpsert, request: Request):
        admin = get_admin_user(request)
        if body.correct_answer not in body.options:
            raise HTTPException(422, "Correct answer key must exist in options.")
        now = int(time.time())
        with closing(connect()) as db, db:
            existing = get_question(qid, db=db, include_answer=True)
            if not existing:
                raise HTTPException(404, "Question not found.")
            next_rev = int(existing.get("revision_no", 1)) + 1
            db.execute(
                """INSERT INTO question_overrides(
                       question_id, topic_id, text, options_json, correct_answer, solution, formula,
                       difficulty, revision_no, is_custom, active, updated_at
                   ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?)
                   ON CONFLICT(question_id) DO UPDATE SET
                       topic_id=excluded.topic_id, text=excluded.text, options_json=excluded.options_json,
                       correct_answer=excluded.correct_answer, solution=excluded.solution,
                       formula=excluded.formula, difficulty=excluded.difficulty,
                       revision_no=excluded.revision_no, updated_at=excluded.updated_at""",
                (qid, body.topic_id, body.text.strip(), json.dumps(body.options), body.correct_answer, body.solution.strip(), body.formula.strip(), body.difficulty, next_rev, now),
            )
            db.execute(
                """INSERT INTO question_revisions(question_id, topic_id, revision_no, payload_json, edited_by, reason, created_at)
                   VALUES(?, ?, ?, ?, ?, ?, ?)""",
                (qid, body.topic_id, next_rev, body.model_dump_json(), admin["id"], body.reason, now),
            )
            _audit(db, admin["id"], "question_update", "question", qid, f"Rev {next_rev}: {body.reason}", client_ip(request))
            try:
                from ai.services.explanation_cache import invalidate_question_cache
                invalidate_question_cache(db, qid, f"Question rev {next_rev}: {body.reason}")
            except Exception:
                pass
        return {"id": qid, "revision_no": next_rev, "saved": True}

    @router.get("/questions/{qid}/revisions")
    def admin_question_revisions(qid: str, request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            rows = db.execute(
                "SELECT revision_no, payload_json, edited_by, reason, created_at FROM question_revisions WHERE question_id=? ORDER BY revision_no DESC",
                (qid,),
            ).fetchall()
        return [{"revision_no": r[0], "payload": json.loads(r[1]), "edited_by": r[2], "reason": r[3], "created_at": r[4]} for r in rows]

    @router.get("/topics")
    def admin_topics(request: Request):
        get_admin_user(request)
        totals = total_eligible_by_topic()
        with closing(connect()) as db:
            settings = {r[0]: (bool(r[1]), r[2]) for r in db.execute("SELECT topic_id, enabled, custom_formula_notes FROM topic_settings").fetchall()}
        return {
            "items": [
                {
                    "id": i,
                    "name": TOPIC_NAMES[i],
                    "question_count": totals[i],
                    "enabled": settings.get(i, (True, ""))[0],
                    "custom_formula_notes": settings.get(i, (True, ""))[1],
                }
                for i in range(len(TOPIC_NAMES))
            ]
        }

    @router.put("/topics/{tid}")
    def admin_update_topic(tid: int, body: TopicSettingUpdate, request: Request):
        admin = get_admin_user(request)
        if not (0 <= tid < len(TOPIC_NAMES)):
            raise HTTPException(404, "Topic not found.")
        now = int(time.time())
        with closing(connect()) as db, db:
            db.execute(
                """INSERT INTO topic_settings(topic_id, enabled, custom_formula_notes, updated_at)
                   VALUES(?, ?, ?, ?)
                   ON CONFLICT(topic_id) DO UPDATE SET enabled=excluded.enabled, custom_formula_notes=excluded.custom_formula_notes, updated_at=excluded.updated_at""",
                (tid, 1 if body.enabled else 0, body.custom_formula_notes.strip(), now),
            )
            _audit(db, admin["id"], "topic_update", "topic", str(tid), f"enabled={body.enabled}", client_ip(request))
        return {"ok": True}

    # ---------- QUESTION REPORTS & FEEDBACK STATUS ----------
    @router.get("/reports")
    def admin_list_reports(request: Request, status: str = "open"):
        get_admin_user(request)
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT qr.id, qr.uid, u.name, qr.question_id, qr.topic_id, qr.category, qr.description,
                          qr.status, qr.admin_note, qr.created_at, qr.resolved_at
                   FROM question_reports qr JOIN users u ON u.id=qr.uid
                   WHERE (? = 'all' OR qr.status = ?)
                   ORDER BY qr.id DESC LIMIT 100""",
                (status, status),
            ).fetchall()
        return {
            "items": [
                {
                    "id": r[0], "uid": r[1], "student_name": r[2] or "", "question_id": r[3],
                    "topic_id": r[4], "topic_name": TOPIC_NAMES[r[4]] if r[4] < len(TOPIC_NAMES) else "",
                    "category": r[5], "description": r[6], "status": r[7], "admin_note": r[8],
                    "created_at": r[9], "resolved_at": r[10],
                }
                for r in rows
            ]
        }

    @router.post("/reports/{rid}/resolve")
    def admin_resolve_report(rid: int, body: ReportResolveRequest, request: Request):
        admin = get_admin_user(request)
        now = int(time.time())
        with closing(connect()) as db, db:
            row = db.execute("SELECT uid, question_id FROM question_reports WHERE id=?", (rid,)).fetchone()
            if not row:
                raise HTTPException(404, "Report not found.")
            db.execute(
                "UPDATE question_reports SET status=?, admin_note=?, resolved_by=?, resolved_at=? WHERE id=?",
                (body.status, body.admin_note.strip(), admin["id"], now, rid),
            )
            db.execute(
                """INSERT OR IGNORE INTO notifications(uid, kind, title, feedback_id, created_at, dedup_key, link)
                   VALUES(?, 'report_resolved', ?, 0, ?, ?, '#learn')""",
                (row[0], f"Your report for question {row[1]} was marked {body.status}.", now, f"qrep_res:{rid}"),
            )
            _audit(db, admin["id"], "question_report_resolve", "question_report", str(rid), body.status, client_ip(request))
        return {"ok": True}

    @router.put("/feedback/{fid}/status")
    def admin_feedback_status(fid: int, body: FeedbackStatusUpdate, request: Request):
        admin = get_admin_user(request)
        now = int(time.time())
        with closing(connect()) as db, db:
            cur = db.execute("UPDATE feedback SET status=?, updated_at=? WHERE id=?", (body.status, now, fid))
            if cur.rowcount == 0:
                raise HTTPException(404, "Feedback thread not found.")
            _audit(db, admin["id"], "feedback_status", "feedback", str(fid), body.status, client_ip(request))
        return {"ok": True, "status": body.status}

    # ---------- WEEKLY, BATTLES, CERTIFICATES, COMPANIES, ANNOUNCEMENTS ----------
    @router.get("/weekly")
    def admin_weekly(request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT week, COUNT(*), COALESCE(MAX(score), 0), COALESCE(AVG(score), 0)
                   FROM weekly_entries WHERE answers!='{}' GROUP BY week ORDER BY week DESC LIMIT 12"""
            ).fetchall()
        return {"weeks": [{"week": r[0], "participants": r[1], "top_score": r[2], "avg_score": round(r[3], 1)} for r in rows]}

    @router.get("/battles")
    def admin_battles(request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT br.id, br.room_code, br.status, br.difficulty, br.question_count, br.created_at, br.finished_at,
                          (SELECT COUNT(*) FROM battle_players bp WHERE bp.room_id=br.id)
                   FROM battle_rooms br ORDER BY br.created_at DESC LIMIT 30"""
            ).fetchall()
        return {
            "items": [
                {"id": r[0], "room_code": r[1], "status": r[2], "difficulty": r[3], "question_count": r[4], "created_at": r[5], "finished_at": r[6], "player_count": r[7]}
                for r in rows
            ]
        }

    @router.get("/certificates")
    def admin_certificates(request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT c.id, c.title, c.cert_type, c.issued_at, c.revoked_at, c.revoked_reason, u.name
                   FROM certificates c JOIN users u ON u.id=c.uid ORDER BY c.issued_at DESC LIMIT 100"""
            ).fetchall()
        return {
            "items": [
                {"id": r[0], "title": r[1], "cert_type": r[2], "issued_at": r[3], "revoked": r[4] is not None, "revoked_reason": r[5], "student_name": r[6] or ""}
                for r in rows
            ]
        }

    @router.post("/certificates/{cert_id}/revoke")
    def admin_revoke_certificate(cert_id: str, body: CertRevokeRequest, request: Request):
        admin = get_admin_user(request)
        _require_recent_auth(admin)
        now = int(time.time())
        with closing(connect()) as db, db:
            cur = db.execute(
                "UPDATE certificates SET revoked_at=?, revoked_reason=? WHERE id=?",
                (now, body.reason.strip(), cert_id),
            )
            if cur.rowcount == 0:
                raise HTTPException(404, "Certificate not found.")
            _audit(db, admin["id"], "certificate_revoke", "certificate", cert_id, body.reason.strip(), client_ip(request))
        return {"ok": True}

    @router.put("/companies/{slug}")
    def admin_update_company(slug: str, body: CompanyTrackUpdate, request: Request):
        admin = get_admin_user(request)
        now = int(time.time())
        today_s = datetime.now(INDIA_TZ).date().isoformat()
        with closing(connect()) as db, db:
            cur = db.execute(
                """UPDATE company_tracks
                   SET tagline=?, overview=?, topics_json=?, source_note=?, source_url=?, last_updated=?, updated_at=?
                   WHERE slug=?""",
                (body.tagline.strip(), body.overview.strip(), json.dumps(sorted(set(body.topics))), body.source_note.strip(), body.source_url.strip(), today_s, now, slug),
            )
            if cur.rowcount == 0:
                raise HTTPException(404, "Company track not found.")
            _audit(db, admin["id"], "company_update", "company_track", slug, "Updated company prep track", client_ip(request))
        return {"ok": True}

    @router.get("/announcements")
    def admin_list_announcements(request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            rows = db.execute(
                "SELECT id, title, body, priority, active, created_at FROM announcements ORDER BY id DESC LIMIT 30"
            ).fetchall()
        return {"items": [{"id": r[0], "title": r[1], "body": r[2], "priority": r[3], "active": bool(r[4]), "created_at": r[5]} for r in rows]}

    @router.post("/announcements", status_code=201)
    def admin_create_announcement(body: AnnouncementCreate, request: Request):
        admin = get_admin_user(request)
        now = int(time.time())
        with closing(connect()) as db, db:
            aid = db.execute(
                "INSERT INTO announcements(title, body, priority, active, created_by, created_at) VALUES(?, ?, ?, 1, ?, ?)",
                (body.title.strip(), body.body.strip(), body.priority, admin["id"], now),
            ).lastrowid
            for (suid,) in db.execute("SELECT id FROM users WHERE COALESCE(status, 'active')='active'"):
                db.execute(
                    """INSERT OR IGNORE INTO notifications(uid, kind, title, feedback_id, created_at, dedup_key, link)
                       VALUES(?, 'announcement', ?, 0, ?, ?, '#home')""",
                    (suid, body.title.strip(), now, f"ann:{aid}:{suid}"),
                )
            _audit(db, admin["id"], "announcement_create", "announcement", str(aid), body.title.strip(), client_ip(request))
        return {"id": aid}

    @router.delete("/announcements/{aid}")
    def admin_delete_announcement(aid: int, request: Request):
        admin = get_admin_user(request)
        with closing(connect()) as db, db:
            db.execute("UPDATE announcements SET active=0 WHERE id=?", (aid,))
            _audit(db, admin["id"], "announcement_deactivate", "announcement", str(aid), "Deactivated", client_ip(request))
        return {"ok": True}

    # ---------- BACKUP & RECOVERY ----------
    @router.get("/backups")
    def list_backups(request: Request):
        get_admin_user(request)
        with closing(connect()) as db:
            rows = db.execute(
                "SELECT id, filename, size_bytes, sha256, integrity_ok, trigger_type, created_at FROM backup_history ORDER BY id DESC LIMIT 30"
            ).fetchall()
        return {
            "backup_dir": str(BACKUP_DIR),
            "items": [
                {"id": r[0], "filename": r[1], "size_bytes": r[2], "sha256": r[3], "integrity_ok": bool(r[4]), "trigger_type": r[5], "created_at": r[6]}
                for r in rows
            ],
        }

    @router.post("/backups/create", status_code=201)
    def create_backup(request: Request):
        admin = get_admin_user(request)
        _require_recent_auth(admin)
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        stamp = datetime.fromtimestamp(now, INDIA_TZ).strftime("%Y%m%d-%H%M%S")
        fname = f"accounts-backup-{stamp}-{secrets.token_hex(3)}.sqlite3"
        dest = BACKUP_DIR / fname

        with closing(connect()) as src_db, closing(sqlite3.connect(dest)) as dst_db:
            src_db.backup(dst_db)
            chk = dst_db.execute("PRAGMA integrity_check").fetchone()[0]
        integrity_ok = chk == "ok"
        data = dest.read_bytes()
        sha = hashlib.sha256(data).hexdigest()

        with closing(connect()) as db, db:
            bid = db.execute(
                """INSERT INTO backup_history(filename, size_bytes, sha256, integrity_ok, trigger_type, created_by, created_at)
                   VALUES(?, ?, ?, ?, 'manual', ?, ?)""",
                (fname, len(data), sha, 1 if integrity_ok else 0, admin["id"], now),
            ).lastrowid
            _audit(db, admin["id"], "backup_create", "backup", fname, f"integrity={chk}", client_ip(request))
        return {"id": bid, "filename": fname, "size_bytes": len(data), "sha256": sha, "integrity_ok": integrity_ok}

    @router.post("/backups/test-restore")
    def test_restore_backup(body: BackupRestoreTestRequest, request: Request):
        admin = get_admin_user(request)
        _require_recent_auth(admin)
        if not body.confirm:
            raise HTTPException(400, "Explicit confirmation (confirm=true) is required before running an isolated restore test.")
        safe_name = Path(body.filename).name
        src_file = BACKUP_DIR / safe_name
        if not src_file.is_file():
            raise HTTPException(404, "Backup file not found.")

        with tempfile.TemporaryDirectory() as tmpdir:
            iso_path = Path(tmpdir) / "restored_isolated.sqlite3"
            shutil.copy2(src_file, iso_path)
            with closing(sqlite3.connect(iso_path)) as iso_db:
                chk = iso_db.execute("PRAGMA integrity_check").fetchone()[0]
                user_cnt = iso_db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                table_cnt = iso_db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        with closing(connect()) as db, db:
            _audit(db, admin["id"], "backup_test_restore", "backup", safe_name, f"isolated_check={chk}, tables={table_cnt}", client_ip(request))
        return {"ok": chk == "ok", "integrity_check": chk, "tables": table_cnt, "users": user_cnt, "isolated": True}

    @router.get("/system-health")
    def system_health(request: Request):
        get_admin_user(request)
        db_file = Path(db_path_fn())
        db_size = db_file.stat().st_size if db_file.is_file() else 0
        with closing(connect()) as db:
            mig_ver = db.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0]
            integrity = db.execute("PRAGMA quick_check").fetchone()[0]
        return {
            "db_size_bytes": db_size,
            "migration_version": mig_ver,
            "db_integrity": integrity,
            "ai_configured": bool(os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("OPENAI_API_KEY", "").strip()),
            "smtp_configured": bool(os.getenv("SMTP_HOST", "").strip() and os.getenv("SMTP_FROM", "").strip()),
            "firebase_project": os.getenv("FIREBASE_PROJECT_ID", "leetaptitude"),
        }

    app.include_router(router)
