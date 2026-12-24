"""Achievements, Cryptographic PDF Certificates, and Company-Wise Placement Preparation."""

from __future__ import annotations

import io
import json
import os
import random
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Any

import qrcode
from fastapi import APIRouter, HTTPException, Request, Response
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field

from question_bank import TOPIC_NAMES, get_correct_answer, get_question, list_eligible_questions, total_eligible_by_topic

INDIA_TZ = timezone(timedelta(hours=5, minutes=30))


def _compute_student_metrics(db: sqlite3.Connection, uid: int) -> dict[str, Any]:
    qa = db.execute(
        """SELECT COUNT(*), COALESCE(SUM(is_correct), 0),
                  COUNT(DISTINCT CASE WHEN is_correct=1 THEN question_id END),
                  AVG(CASE WHEN time_spent_ms > 0 THEN time_spent_ms END)
           FROM question_attempts WHERE uid=?""",
        (uid,),
    ).fetchone()
    learn_cnt = db.execute("SELECT COUNT(*) FROM learn_solves WHERE uid=?", (uid,)).fetchone()[0]
    attempted = qa[0] or 0
    correct = qa[1] or 0
    unique_correct = max(qa[2] or 0, learn_cnt)
    avg_time_ms = qa[3] or 0

    fire_days = [r[0] for r in db.execute("SELECT day FROM fire_days WHERE uid=?", (uid,)).fetchall()]
    from game import compute_streak
    from learning_features import _compute_longest_streak, ist_today_date
    cur_streak = compute_streak(set(fire_days), ist_today_date())
    longest_streak = max(cur_streak, _compute_longest_streak(fire_days))

    battle_wins = db.execute("SELECT COUNT(*) FROM battle_results WHERE winner_uid=?", (uid,)).fetchone()[0]
    mistakes_resolved = db.execute(
        "SELECT COUNT(*) FROM mistake_notebook WHERE uid=? AND resolved_independently=1",
        (uid,),
    ).fetchone()[0]

    # Percentage (topic_id=10)
    pct_row = db.execute(
        """SELECT COUNT(*), COALESCE(SUM(is_correct), 0),
                  COUNT(DISTINCT CASE WHEN is_correct=1 THEN question_id END)
           FROM question_attempts WHERE uid=? AND topic_id=10""",
        (uid,),
    ).fetchone()
    pct_att, pct_cor, pct_uniq = pct_row[0] or 0, pct_row[1] or 0, pct_row[2] or 0
    pct_acc = (pct_cor / pct_att) * 100 if pct_att else 0.0

    # Strong topics count (>=5 attempts and >=85% accuracy)
    strong_topics = 0
    for tid, att, cor in db.execute(
        "SELECT topic_id, attempted_count, correct_count FROM topic_progress WHERE uid=?",
        (uid,),
    ).fetchall():
        if att >= 5 and (cor / att) * 100 >= 85:
            strong_topics += 1

    # Perfect assessment (mock run >=5 Qs with 100%, or company assessment >=10 Qs with 100%)
    perfect_assess = 0
    for sig, sc in db.execute("SELECT signature, score FROM runs WHERE uid=?", (uid,)).fetchall():
        try:
            parsed = json.loads(sig)
            if len(parsed) >= 3 and parsed[2] >= 5 and sc == parsed[2]:
                perfect_assess = 1
                break
        except Exception:
            pass
    if not perfect_assess:
        ca_perf = db.execute(
            "SELECT 1 FROM company_assessments WHERE uid=? AND total>=5 AND score=total LIMIT 1",
            (uid,),
        ).fetchone()
        if ca_perf:
            perfect_assess = 1

    # Weekly Challenge 1st place
    weekly_first = 0
    cutoff = datetime.now(INDIA_TZ).date().isoformat()
    for w, player, _sc, rnk in db.execute(
        """SELECT week, uid, score, dense_rank() OVER (PARTITION BY week ORDER BY score DESC)
           FROM weekly_entries WHERE week<=? AND answers!='{}'""",
        (cutoff,),
    ).fetchall():
        if player == uid and rnk == 1:
            weekly_first = 1
            break

    return {
        "correct_total": max(correct, learn_cnt),
        "unique_correct": unique_correct,
        "streak_days": longest_streak,
        "battle_wins": battle_wins,
        "mistakes_resolved": mistakes_resolved,
        "perfect_assessment": perfect_assess,
        "weekly_first": weekly_first,
        "topic_percentage": pct_uniq if pct_acc >= 85 else 0,
        "speed_accuracy": attempted if (attempted >= 20 and (correct / attempted) * 100 >= 85 and 0 < avg_time_ms <= 25000) else 0,
        "strong_topics": strong_topics,
    }


def evaluate_achievements(db: sqlite3.Connection, uid: int) -> list[dict[str, Any]]:
    metrics = _compute_student_metrics(db, uid)
    all_ach = db.execute(
        "SELECT code, title, description, category, color, threshold, metric, sort_order FROM achievements WHERE active=1 ORDER BY sort_order ASC"
    ).fetchall()
    earned_rows = {
        r[0]: r[1]
        for r in db.execute("SELECT achievement_code, earned_at FROM user_achievements WHERE uid=?", (uid,)).fetchall()
    }
    now = int(time.time())
    newly_unlocked = []
    for code, title, desc, cat, color, thresh, metric, _order in all_ach:
        val = metrics.get(metric, 0)
        if code not in earned_rows and val >= thresh:
            db.execute(
                "INSERT OR IGNORE INTO user_achievements(uid, achievement_code, earned_at) VALUES(?, ?, ?)",
                (uid, code, now),
            )
            earned_rows[code] = now
            newly_unlocked.append({"code": code, "title": title, "description": desc})
            db.execute(
                """INSERT OR IGNORE INTO notifications(uid, kind, title, feedback_id, created_at, dedup_key, link)
                   VALUES(?, 'achievement', ?, 0, ?, ?, '#profile')""",
                (uid, f"Badge Unlocked: {title}", now, f"ach:{uid}:{code}"),
            )

    result = []
    for code, title, desc, cat, color, thresh, metric, _order in all_ach:
        val = min(metrics.get(metric, 0), thresh)
        result.append({
            "code": code,
            "title": title,
            "description": desc,
            "category": cat,
            "color": color,
            "threshold": thresh,
            "progress": val,
            "unlocked": code in earned_rows,
            "earned_at": earned_rows.get(code),
        })
    return result


def _render_certificate_pdf(
    cert_id: str,
    student_name: str,
    title: str,
    details: str,
    issued_at: int,
    verify_url: str,
) -> bytes:
    """Render a crisp Crystal-3D branded PDF certificate with verification QR code."""
    w, h = 1600, 1130
    img = Image.new("RGB", (w, h), (244, 248, 252))
    draw = ImageDraw.Draw(img)

    # Subtle border & crystal accent bars
    draw.rectangle([28, 28, w - 28, h - 28], outline=(25, 107, 101), width=6)
    draw.rectangle([44, 44, w - 44, h - 44], outline=(117, 152, 232), width=2)
    draw.rectangle([44, 44, w - 44, 150], fill=(25, 107, 101))

    try:
        font_lg = ImageFont.truetype("arialbd.ttf", 52)
        font_md = ImageFont.truetype("arialbd.ttf", 34)
        font_sm = ImageFont.truetype("arial.ttf", 24)
        font_xs = ImageFont.truetype("arial.ttf", 19)
    except Exception:
        font_lg = ImageFont.load_default()
        font_md = font_lg
        font_sm = font_lg
        font_xs = font_lg

    draw.text((90, 74), "LEETAPPTITUDE", fill=(255, 255, 255), font=font_md)
    draw.text((w - 520, 82), "PLATFORM ACHIEVEMENT CERTIFICATE", fill=(210, 245, 240), font=font_xs)

    draw.text((90, 210), "CERTIFICATE OF ACHIEVEMENT", fill=(25, 107, 101), font=font_md)
    draw.text((90, 280), "This certifies that", fill=(71, 85, 105), font=font_sm)
    draw.text((90, 335), student_name[:48], fill=(23, 32, 51), font=font_lg)
    draw.line([(90, 410), (1080, 410)], fill=(117, 152, 232), width=3)

    draw.text((90, 450), "has successfully achieved the LeetApptitude platform milestone:", fill=(71, 85, 105), font=font_sm)
    draw.text((90, 505), title[:60], fill=(25, 107, 101), font=font_md)
    if details:
        draw.text((90, 565), details[:95], fill=(51, 65, 85), font=font_sm)

    issued_dt = datetime.fromtimestamp(issued_at, INDIA_TZ).strftime("%d %B %Y")
    draw.text((90, 740), f"Issued on: {issued_dt} (IST)", fill=(23, 32, 51), font=font_sm)
    draw.text((90, 785), f"Certificate ID: {cert_id}", fill=(71, 85, 105), font=font_xs)
    draw.text(
        (90, 990),
        "LeetApptitude Platform Achievement — Verifiable digital credential (not an accredited university degree).",
        fill=(100, 116, 139),
        font=font_xs,
    )

    # QR code
    qr = qrcode.QRCode(box_size=6, border=2)
    qr.add_data(verify_url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#172033", back_color="#F4F8FC").convert("RGB").resize((240, 240))
    img.paste(qr_img, (w - 340, 720))
    draw.text((w - 340, 975), "Scan to verify", fill=(71, 85, 105), font=font_xs)

    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=150.0)
    return buf.getvalue()


class ClaimCertificateRequest(BaseModel):
    cert_type: str = Field(pattern="^(topic_mastery|roadmap_complete|weekly_winner|company_milestone)$")
    reference_key: str = Field(default="", max_length=64)


class CompanyAssessmentStart(BaseModel):
    question_count: int = Field(default=15)


class CompanyAssessmentSubmit(BaseModel):
    assessment_id: str = Field(max_length=64)
    answers: dict[str, str]
    time_spent_ms: int = Field(default=0, ge=0, le=7200000)


def install_gamification(app, connect, current_user) -> None:
    router = APIRouter()

    @router.get("/api/achievements")
    def list_achievements(request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            items = evaluate_achievements(db, uid)
        return {"items": items}

    @router.get("/api/certificates")
    def list_certificates(request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT id, cert_type, reference_key, title, details, issued_at, revoked_at, revoked_reason
                   FROM certificates WHERE uid=? ORDER BY issued_at DESC""",
                (uid,),
            ).fetchall()
        return {
            "items": [
                {
                    "id": r[0], "cert_type": r[1], "reference_key": r[2], "title": r[3],
                    "details": r[4], "issued_at": r[5], "revoked": r[6] is not None, "revoked_reason": r[7],
                }
                for r in rows
            ]
        }

    @router.post("/api/certificates/claim", status_code=201)
    def claim_certificate(body: ClaimCertificateRequest, request: Request):
        user = current_user(request)
        uid = user["id"]
        now = int(time.time())
        ref = body.reference_key.strip()

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT id FROM certificates WHERE uid=? AND cert_type=? AND reference_key=?",
                (uid, body.cert_type, ref),
            ).fetchone()
            if existing:
                raise HTTPException(409, "You have already claimed a certificate for this achievement.")

            if body.cert_type == "topic_mastery":
                if not ref.isdigit() or not (0 <= int(ref) < len(TOPIC_NAMES)):
                    raise HTTPException(422, "Invalid topic ID.")
                tid = int(ref)
                tp = db.execute(
                    "SELECT attempted_count, correct_count, unique_solved_count FROM topic_progress WHERE uid=? AND topic_id=?",
                    (uid, tid),
                ).fetchone()
                if not tp or tp[2] < 20 or (tp[1] / max(1, tp[0])) * 100 < 80:
                    raise HTTPException(403, "Solve at least 20 unique questions with >=80% accuracy in this topic to claim its certificate.")
                title = f"{TOPIC_NAMES[tid]} Mastery"
                details = f"Unique solved: {tp[2]} · Accuracy: {round((tp[1]/tp[0])*100, 1)}%"

            elif body.cert_type == "roadmap_complete":
                totals = total_eligible_by_topic()
                solved_rows = db.execute(
                    "SELECT topic_id, unique_solved_count FROM topic_progress WHERE uid=?",
                    (uid,),
                ).fetchall()
                started_ok = sum(1 for tid, cnt in solved_rows if cnt >= 10)
                if started_ok < 20:
                    raise HTTPException(403, "Solve at least 10 unique questions across at least 20 roadmap topics to claim this certificate.")
                title = "Aptitude Roadmap Mastery"
                details = f"Completed {started_ok} of {len(TOPIC_NAMES)} quantitative aptitude topics"

            elif body.cert_type == "weekly_winner":
                if not ref:
                    raise HTTPException(422, "Specify the Weekly Challenge week.")
                cutoff = datetime.now(INDIA_TZ).date().isoformat()
                won = False
                best_rank = None
                for w, player, sc, rnk in db.execute(
                    """SELECT week, uid, score, dense_rank() OVER (PARTITION BY week ORDER BY score DESC)
                       FROM weekly_entries WHERE week=? AND week<=? AND answers!='{}'""",
                    (ref, cutoff),
                ).fetchall():
                    if player == uid and rnk <= 3:
                        won = True
                        best_rank = rnk
                        break
                if not won:
                    raise HTTPException(403, "Only top-3 finishers in a closed Weekly Challenge can claim this certificate.")
                title = f"Weekly Challenge Rank #{best_rank} ({ref})"
                details = f"Top 3 finisher in Sunday Weekly Challenge · {ref}"

            else:  # company_milestone
                ca = db.execute(
                    """SELECT c.name, ca.score, ca.total, ca.accuracy
                       FROM company_assessments ca JOIN company_tracks c ON c.slug=ca.company_slug
                       WHERE ca.uid=? AND ca.company_slug=? AND ca.finished_at IS NOT NULL AND ca.accuracy>=75
                       ORDER BY ca.accuracy DESC LIMIT 1""",
                    (uid, ref),
                ).fetchone()
                if not ca:
                    raise HTTPException(403, "Complete a company-style assessment with >=75% accuracy to claim this certificate.")
                title = f"{ca[0]} Placement Prep Milestone"
                details = f"Score: {ca[1]}/{ca[2]} ({ca[3]}% accuracy)"

            cert_id = f"LA-{secrets.token_hex(6).upper()}"
            db.execute(
                """INSERT INTO certificates(id, uid, cert_type, reference_key, title, details, issued_at)
                   VALUES(?, ?, ?, ?, ?, ?, ?)""",
                (cert_id, uid, body.cert_type, ref, title, details, now),
            )
            db.execute(
                """INSERT OR IGNORE INTO notifications(uid, kind, title, feedback_id, created_at, dedup_key, link)
                   VALUES(?, 'certificate', ?, 0, ?, ?, '#profile')""",
                (uid, f"Certificate Ready: {title}", now, f"cert:{cert_id}"),
            )
        return {"id": cert_id, "title": title, "details": details, "issued_at": now}

    @router.get("/api/certificates/{cert_id}/pdf")
    def download_certificate_pdf(cert_id: str, request: Request):
        user = current_user(request)
        uid = user["id"]
        with closing(connect()) as db:
            row = db.execute(
                """SELECT c.id, c.uid, c.title, c.details, c.issued_at, c.revoked_at, u.name
                   FROM certificates c JOIN users u ON u.id=c.uid
                   WHERE c.id=?""",
                (cert_id,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Certificate not found.")
            if row[1] != uid and not user.get("admin"):
                raise HTTPException(403, "You do not have access to this certificate.")
            if row[5] is not None:
                raise HTTPException(410, "This certificate has been revoked.")

        base_url = os.getenv("LEET_PUBLIC_URL", "").strip().rstrip("/") or str(request.base_url).rstrip("/")
        verify_url = f"{base_url}/#verify-certificate/{cert_id}"
        pdf_bytes = _render_certificate_pdf(
            cert_id=row[0],
            student_name=(row[6] or "").strip() or "LeetApptitude Scholar",
            title=row[2],
            details=row[3],
            issued_at=row[4],
            verify_url=verify_url,
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="LeetApptitude-{cert_id}.pdf"'},
        )

    @router.get("/api/verify-certificate/{cert_id}")
    def verify_certificate_public(cert_id: str):
        with closing(connect()) as db:
            row = db.execute(
                """SELECT c.id, c.title, c.details, c.issued_at, c.revoked_at, c.revoked_reason,
                          u.name, COALESCE(up.public_profile, 1), COALESCE(up.anonymous_leaderboard, 0), COALESCE(up.anonymous_alias, '')
                   FROM certificates c
                   JOIN users u ON u.id=c.uid
                   LEFT JOIN user_profiles up ON up.uid=c.uid
                   WHERE c.id=?""",
                (cert_id,),
            ).fetchone()
        if not row:
            raise HTTPException(404, "Certificate not found.")
        cid, title, details, issued_at, revoked_at, rev_reason, uname, pub, anon, alias = row
        holder = (alias.strip() or "LeetApptitude Scholar") if (anon or not pub) else ((uname or "").strip() or "LeetApptitude Scholar")
        return {
            "certificate_id": cid,
            "valid": revoked_at is None,
            "revoked": revoked_at is not None,
            "revoked_reason": rev_reason if revoked_at is not None else "",
            "holder_name": holder,
            "title": title,
            "details": details,
            "issued_at": issued_at,
            "issuer_note": "LeetApptitude Platform Achievement (not an accredited university degree).",
        }

    # ---------- COMPANY-WISE PLACEMENT PREPARATION ----------
    @router.get("/api/companies")
    def list_companies(request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db:
            tracks = db.execute(
                """SELECT slug, name, tagline, overview, topics_json, difficulty_mix_json,
                          source_note, source_url, last_updated
                   FROM company_tracks WHERE active=1 ORDER BY name ASC"""
            ).fetchall()
            assessments = db.execute(
                """SELECT company_slug, COUNT(*), MAX(accuracy), MAX(finished_at)
                   FROM company_assessments WHERE uid=? AND finished_at IS NOT NULL
                   GROUP BY company_slug""",
                (uid,),
            ).fetchall()
        perf_map = {r[0]: {"attempts": r[1], "best_accuracy": r[2], "last_at": r[3]} for r in assessments}
        items = []
        for slug, name, tagline, overview, tjson, djson, snote, surl, lupd in tracks:
            tids = json.loads(tjson or "[]")
            items.append({
                "slug": slug,
                "name": name,
                "tagline": tagline,
                "overview": overview,
                "topics": [{"id": t, "name": TOPIC_NAMES[t]} for t in tids if 0 <= t < len(TOPIC_NAMES)],
                "difficulty_mix": json.loads(djson or "{}"),
                "source_note": snote,
                "source_url": surl,
                "last_updated": lupd,
                "progress": perf_map.get(slug, {"attempts": 0, "best_accuracy": None, "last_at": None}),
            })
        return {"items": items}

    @router.get("/api/companies/{slug}")
    def get_company_detail(slug: str, request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db:
            row = db.execute(
                """SELECT slug, name, tagline, overview, topics_json, difficulty_mix_json,
                          source_note, source_url, last_updated
                   FROM company_tracks WHERE slug=? AND active=1""",
                (slug,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Company track not found.")
            tids = json.loads(row[4] or "[]")
            tp_rows = db.execute(
                "SELECT topic_id, attempted_count, correct_count, unique_solved_count FROM topic_progress WHERE uid=?",
                (uid,),
            ).fetchall()
            tp_map = {r[0]: r for r in tp_rows}
            history = db.execute(
                """SELECT id, score, total, accuracy, time_spent_ms, finished_at
                   FROM company_assessments WHERE uid=? AND company_slug=? AND finished_at IS NOT NULL
                   ORDER BY finished_at DESC LIMIT 10""",
                (uid, slug),
            ).fetchall()

        roadmap = []
        for tid in tids:
            if 0 <= tid < len(TOPIC_NAMES):
                tp = tp_map.get(tid)
                acc = round((tp[2] / tp[1]) * 100, 1) if tp and tp[1] else None
                roadmap.append({
                    "topic_id": tid,
                    "name": TOPIC_NAMES[tid],
                    "attempted": tp[1] if tp else 0,
                    "unique_solved": tp[3] if tp else 0,
                    "accuracy": acc,
                })
        return {
            "slug": row[0],
            "name": row[1],
            "tagline": row[2],
            "overview": row[3],
            "assessment_label": "Company-style preparation assessment",
            "roadmap": roadmap,
            "difficulty_mix": json.loads(row[5] or "{}"),
            "source_note": row[6],
            "source_url": row[7],
            "last_updated": row[8],
            "history": [
                {"id": h[0], "score": h[1], "total": h[2], "accuracy": h[3], "time_spent_ms": h[4], "finished_at": h[5]}
                for h in history
            ],
        }

    @router.post("/api/companies/{slug}/assessment/start", status_code=201)
    def start_company_assessment(slug: str, body: CompanyAssessmentStart, request: Request):
        uid = current_user(request)["id"]
        count = max(5, min(body.question_count, 30))
        with closing(connect()) as db, db:
            row = db.execute("SELECT topics_json FROM company_tracks WHERE slug=? AND active=1", (slug,)).fetchone()
            if not row:
                raise HTTPException(404, "Company track not found.")
            tids = json.loads(row[0] or "[]")
            pool = list(dict.fromkeys(list_eligible_questions(tids, None, db=db)))
            rng = random.SystemRandom()
            chosen = rng.sample(pool, min(count, len(pool)))
            aid = secrets.token_urlsafe(12)
            now = int(time.time())
            db.execute(
                """INSERT INTO company_assessments(id, uid, company_slug, question_ids_json, total, started_at)
                   VALUES(?, ?, ?, ?, ?, ?)""",
                (aid, uid, slug, json.dumps(chosen), len(chosen), now),
            )
            questions = [get_question(qid, db=db, include_answer=False) for qid in chosen]
        return {
            "assessment_id": aid,
            "label": "Company-style preparation assessment",
            "total": len(chosen),
            "questions": [q for q in questions if q],
        }

    @router.post("/api/companies/{slug}/assessment/submit")
    def submit_company_assessment(slug: str, body: CompanyAssessmentSubmit, request: Request):
        uid = current_user(request)["id"]
        now = int(time.time())
        from learning_features import record_attempt
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT question_ids_json, finished_at FROM company_assessments WHERE id=? AND uid=? AND company_slug=?",
                (body.assessment_id, uid, slug),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Assessment session not found.")
            if row[1] is not None:
                raise HTTPException(409, "Assessment has already been submitted.")
            qids = json.loads(row[0] or "[]")
            score = 0
            review = []
            for qid in qids:
                ans = str(body.answers.get(qid, "")).upper()
                correct_key = get_correct_answer(qid, db=db)
                is_cor = bool(ans and ans == correct_key)
                if is_cor:
                    score += 1
                if ans in ("A", "B", "C", "D", "E"):
                    record_attempt(db, uid, qid, f"company:{slug}", ans, is_cor, body.time_spent_ms // max(1, len(qids)), ts=now)
                qd = get_question(qid, db=db, include_answer=True)
                if qd:
                    review.append({
                        "id": qid,
                        "topic_name": qd["topic_name"],
                        "text": qd["text"],
                        "options": qd["options"],
                        "selected_answer": ans,
                        "correct_answer": correct_key,
                        "is_correct": is_cor,
                        "solution": qd.get("book_solution") or [qd.get("solution", "")],
                    })
            total = len(qids)
            acc = round((score / total) * 100, 1) if total else 0.0
            db.execute(
                """UPDATE company_assessments
                   SET answers_json=?, score=?, accuracy=?, time_spent_ms=?, finished_at=?
                   WHERE id=?""",
                (json.dumps(body.answers), score, acc, body.time_spent_ms, now, body.assessment_id),
            )
            evaluate_achievements(db, uid)
        return {"score": score, "total": total, "accuracy": acc, "review": review}

    @router.get("/api/announcements")
    def list_announcements(request: Request):
        current_user(request, touch=False)
        with closing(connect()) as db:
            rows = db.execute(
                "SELECT id, title, body, priority, created_at FROM announcements WHERE active=1 ORDER BY created_at DESC LIMIT 10"
            ).fetchall()
        return [{"id": r[0], "title": r[1], "body": r[2], "priority": r[3], "created_at": r[4]} for r in rows]

    app.include_router(router)
