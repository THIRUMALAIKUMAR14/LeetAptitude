"""Core student learning features: Profile, Heatmap, Analytics, Recommendations, Bookmarks, Mistake Notebook, Question Reports."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from question_bank import (
    TOPIC_NAMES,
    TOPIC_PREREQUISITES,
    difficulty_tier,
    get_correct_answer,
    get_question,
    get_topic_info,
    total_eligible_by_topic,
)

INDIA_TZ = timezone(timedelta(hours=5, minutes=30))
REVISION_INTERVALS_DAYS = [1, 3, 7, 14, 30]
DEFAULT_COLLECTIONS = [
    "Important Questions",
    "Difficult Questions",
    "Placement Preparation",
    "Revision",
    "Favourite Shortcuts",
]


def ist_today_date() -> datetime.date:
    return datetime.now(INDIA_TZ).date()


def ist_date_str(ts: int | float | None = None) -> str:
    dt = datetime.fromtimestamp(ts, INDIA_TZ) if ts is not None else datetime.now(INDIA_TZ)
    return dt.date().isoformat()


def ensure_default_collections(db: sqlite3.Connection, uid: int) -> None:
    now = int(time.time())
    existing = db.execute(
        "SELECT COUNT(*) FROM bookmark_collections WHERE uid=?",
        (uid,),
    ).fetchone()[0]
    if existing == 0:
        for name in DEFAULT_COLLECTIONS:
            db.execute(
                """INSERT OR IGNORE INTO bookmark_collections(uid, name, is_default, created_at, updated_at)
                   VALUES(?, ?, 1, ?, ?)""",
                (uid, name, now, now),
            )


def record_attempt(
    db: sqlite3.Connection,
    uid: int,
    question_id: str,
    source: str,
    selected_answer: str,
    is_correct: bool,
    time_spent_ms: int = 0,
    ts: int | None = None,
) -> None:
    """Record a question attempt into question_attempts, daily_activity, topic_progress, and mistake_notebook."""
    now = int(ts if ts is not None else time.time())
    day_str = ist_date_str(now)
    q = get_question(question_id, db=db, include_answer=False)
    topic_id = q["topic_id"] if q else int(question_id.split("-")[0])
    diff = q["difficulty"] if q else "medium"
    t_ms = max(0, min(int(time_spent_ms or 0), 600_000))

    db.execute(
        """INSERT INTO question_attempts(uid, question_id, topic_id, difficulty, source, selected_answer, is_correct, time_spent_ms, attempt_date, created_at)
           VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (uid, question_id, topic_id, diff, source, selected_answer, 1 if is_correct else 0, t_ms, day_str, now),
    )

    row = db.execute(
        "SELECT attempted_count, correct_count, learning_time_ms, topics_json FROM daily_activity WHERE uid=? AND activity_date=?",
        (uid, day_str),
    ).fetchone()
    if row:
        att, cor, lms, tjson = row
        tmap = json.loads(tjson or "{}")
        tmap[str(topic_id)] = tmap.get(str(topic_id), 0) + 1
        db.execute(
            """UPDATE daily_activity
               SET attempted_count=?, correct_count=?, learning_time_ms=?, topics_json=?, updated_at=?
               WHERE uid=? AND activity_date=?""",
            (att + 1, cor + (1 if is_correct else 0), lms + t_ms, json.dumps(tmap), now, uid, day_str),
        )
    else:
        tmap = {str(topic_id): 1}
        db.execute(
            """INSERT INTO daily_activity(uid, activity_date, attempted_count, correct_count, learning_time_ms, topics_json, updated_at)
               VALUES(?, ?, 1, ?, ?, ?, ?)""",
            (uid, day_str, 1 if is_correct else 0, t_ms, json.dumps(tmap), now),
        )

    # Update topic_progress
    unique_solved = db.execute(
        "SELECT COUNT(DISTINCT question_id) FROM question_attempts WHERE uid=? AND topic_id=? AND is_correct=1",
        (uid, topic_id),
    ).fetchone()[0]
    tp = db.execute(
        "SELECT attempted_count, correct_count, total_time_ms FROM topic_progress WHERE uid=? AND topic_id=?",
        (uid, topic_id),
    ).fetchone()
    if tp:
        db.execute(
            """UPDATE topic_progress
               SET attempted_count=?, correct_count=?, unique_solved_count=?, total_time_ms=?, last_practiced_at=?
               WHERE uid=? AND topic_id=?""",
            (tp[0] + 1, tp[1] + (1 if is_correct else 0), unique_solved, tp[2] + t_ms, now, uid, topic_id),
        )
    else:
        db.execute(
            """INSERT INTO topic_progress(uid, topic_id, attempted_count, correct_count, unique_solved_count, total_time_ms, last_practiced_at)
               VALUES(?, ?, 1, ?, ?, ?, ?)""",
            (uid, topic_id, 1 if is_correct else 0, unique_solved, t_ms, now),
        )

    # Mistake Notebook auto-capture when incorrect
    if not is_correct and selected_answer:
        next_rev = now + REVISION_INTERVALS_DAYS[0] * 86400
        existing_m = db.execute(
            "SELECT id, incorrect_count FROM mistake_notebook WHERE uid=? AND question_id=?",
            (uid, question_id),
        ).fetchone()
        if existing_m:
            db.execute(
                """UPDATE mistake_notebook
                   SET last_selected_answer=?, incorrect_count=?, reviewed=0, resolved_independently=0,
                       revision_stage=0, next_revision_at=?, last_attempted_at=?
                   WHERE id=?""",
                (selected_answer, existing_m[1] + 1, next_rev, now, existing_m[0]),
            )
        else:
            db.execute(
                """INSERT INTO mistake_notebook(
                       uid, question_id, topic_id, difficulty, source, last_selected_answer,
                       incorrect_count, reviewed, resolved_independently, personal_note,
                       revision_stage, next_revision_at, last_attempted_at, created_at
                   ) VALUES(?, ?, ?, ?, ?, ?, 1, 0, 0, '', 0, ?, ?, ?)""",
                (uid, question_id, topic_id, diff, source, selected_answer, next_rev, now, now),
            )
        db.execute(
            """INSERT INTO revision_schedule(uid, question_id, interval_days, due_at, outcome, created_at)
               VALUES(?, ?, ?, ?, 'pending', ?)""",
            (uid, question_id, REVISION_INTERVALS_DAYS[0], next_rev, now),
        )


def _compute_longest_streak(dates: list[str]) -> int:
    if not dates:
        return 0
    parsed = sorted({datetime.strptime(d, "%Y-%m-%d").date() for d in dates})
    best = 1
    cur = 1
    for i in range(1, len(parsed)):
        if (parsed[i] - parsed[i - 1]).days == 1:
            cur += 1
            if cur > best:
                best = cur
        else:
            cur = 1
    return best


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    username: str | None = Field(default=None, max_length=40)
    college_name: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=100)
    graduation_year: int | None = Field(default=None, ge=1990, le=2040)
    bio: str | None = Field(default=None, max_length=400)
    public_profile: bool | None = None
    anonymous_leaderboard: bool | None = None
    anonymous_alias: str | None = Field(default=None, max_length=40)
    featured_badges: list[str] | None = Field(default=None, max_length=5)


class PreferencesUpdate(BaseModel):
    theme: str | None = Field(default=None, pattern="^(light|dark|system)$")
    reduced_motion: bool | None = None
    preferred_difficulty: str | None = Field(default=None, pattern="^(adaptive|easy|medium|hard)$")


class NotifPrefsUpdate(BaseModel):
    weekly_reminders: bool | None = None
    battle_updates: bool | None = None
    achievements_enabled: bool | None = None
    feedback_replies: bool | None = None
    revision_reminders: bool | None = None
    announcements_enabled: bool | None = None
    email_notifications: bool | None = None


class BookmarkCreate(BaseModel):
    question_id: str = Field(max_length=32)
    collection_id: int | None = None
    note: str = Field(default="", max_length=1000)


class BookmarkUpdate(BaseModel):
    collection_id: int | None = None
    note: str | None = Field(default=None, max_length=1000)


class CollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class MistakeNoteUpdate(BaseModel):
    personal_note: str | None = Field(default=None, max_length=2000)
    reviewed: bool | None = None


class MistakeRetry(BaseModel):
    answer: str = Field(min_length=1, max_length=1)
    time_spent_ms: int = Field(default=0, ge=0, le=600000)


class QuestionReportCreate(BaseModel):
    category: str = Field(min_length=2, max_length=64)
    description: str = Field(default="", max_length=2000)


def install_learning_features(app, connect, current_user) -> None:
    router = APIRouter()

    @router.get("/api/preferences")
    def get_preferences(request: Request):
        uid = current_user(request, touch=False)["id"]
        with closing(connect()) as db:
            row = db.execute(
                "SELECT theme, reduced_motion, preferred_difficulty FROM user_preferences WHERE uid=?",
                (uid,),
            ).fetchone()
        if not row:
            return {"theme": "light", "reduced_motion": False, "preferred_difficulty": "adaptive"}
        return {
            "theme": row[0],
            "reduced_motion": bool(row[1]),
            "preferred_difficulty": row[2],
        }

    @router.put("/api/preferences")
    def update_preferences(body: PreferencesUpdate, request: Request):
        uid = current_user(request)["id"]
        now = int(time.time())
        with closing(connect()) as db, db:
            cur = db.execute(
                "SELECT theme, reduced_motion, preferred_difficulty FROM user_preferences WHERE uid=?",
                (uid,),
            ).fetchone()
            theme = body.theme if body.theme is not None else (cur[0] if cur else "light")
            rm = (1 if body.reduced_motion else 0) if body.reduced_motion is not None else (cur[1] if cur else 0)
            pd = body.preferred_difficulty if body.preferred_difficulty is not None else (cur[2] if cur else "adaptive")
            db.execute(
                """INSERT INTO user_preferences(uid, theme, reduced_motion, preferred_difficulty, updated_at)
                   VALUES(?, ?, ?, ?, ?)
                   ON CONFLICT(uid) DO UPDATE SET theme=excluded.theme, reduced_motion=excluded.reduced_motion,
                   preferred_difficulty=excluded.preferred_difficulty, updated_at=excluded.updated_at""",
                (uid, theme, rm, pd, now),
            )
        return {"theme": theme, "reduced_motion": bool(rm), "preferred_difficulty": pd}

    @router.get("/api/notifications/preferences")
    def get_notif_prefs(request: Request):
        uid = current_user(request, touch=False)["id"]
        with closing(connect()) as db:
            row = db.execute(
                """SELECT weekly_reminders, battle_updates, achievements_enabled, feedback_replies,
                          revision_reminders, announcements_enabled, email_notifications
                   FROM notification_preferences WHERE uid=?""",
                (uid,),
            ).fetchone()
        if not row:
            return {
                "weekly_reminders": True,
                "battle_updates": True,
                "achievements_enabled": True,
                "feedback_replies": True,
                "revision_reminders": True,
                "announcements_enabled": True,
                "email_notifications": False,
            }
        return {
            "weekly_reminders": bool(row[0]),
            "battle_updates": bool(row[1]),
            "achievements_enabled": bool(row[2]),
            "feedback_replies": bool(row[3]),
            "revision_reminders": bool(row[4]),
            "announcements_enabled": bool(row[5]),
            "email_notifications": bool(row[6]),
        }

    @router.put("/api/notifications/preferences")
    def update_notif_prefs(body: NotifPrefsUpdate, request: Request):
        uid = current_user(request)["id"]
        now = int(time.time())
        with closing(connect()) as db, db:
            cur = db.execute(
                """SELECT weekly_reminders, battle_updates, achievements_enabled, feedback_replies,
                          revision_reminders, announcements_enabled, email_notifications
                   FROM notification_preferences WHERE uid=?""",
                (uid,),
            ).fetchone()
            vals = list(cur) if cur else [1, 1, 1, 1, 1, 1, 0]
            keys = [
                "weekly_reminders", "battle_updates", "achievements_enabled",
                "feedback_replies", "revision_reminders", "announcements_enabled", "email_notifications",
            ]
            for idx, k in enumerate(keys):
                v = getattr(body, k)
                if v is not None:
                    vals[idx] = 1 if v else 0
            db.execute(
                """INSERT INTO notification_preferences(
                       uid, weekly_reminders, battle_updates, achievements_enabled, feedback_replies,
                       revision_reminders, announcements_enabled, email_notifications, updated_at
                   ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(uid) DO UPDATE SET
                       weekly_reminders=excluded.weekly_reminders,
                       battle_updates=excluded.battle_updates,
                       achievements_enabled=excluded.achievements_enabled,
                       feedback_replies=excluded.feedback_replies,
                       revision_reminders=excluded.revision_reminders,
                       announcements_enabled=excluded.announcements_enabled,
                       email_notifications=excluded.email_notifications,
                       updated_at=excluded.updated_at""",
                (uid, *vals, now),
            )
        return {k: bool(vals[i]) for i, k in enumerate(keys)}

    @router.get("/api/profile")
    def get_profile(request: Request):
        user = current_user(request)
        uid = user["id"]
        with closing(connect()) as db:
            prof = db.execute(
                """SELECT username, college_name, department, graduation_year, bio,
                          public_profile, anonymous_leaderboard, anonymous_alias, featured_badges
                   FROM user_profiles WHERE uid=?""",
                (uid,),
            ).fetchone()
            fire_days = [r[0] for r in db.execute("SELECT day FROM fire_days WHERE uid=?", (uid,)).fetchall()]
            totals = db.execute(
                """SELECT COUNT(*), SUM(is_correct), COUNT(DISTINCT CASE WHEN is_correct=1 THEN question_id END)
                   FROM question_attempts WHERE uid=?""",
                (uid,),
            ).fetchone()
            battle_stats = db.execute(
                """SELECT COUNT(*),
                          SUM(CASE WHEN br.winner_uid=? THEN 1 ELSE 0 END),
                          SUM(CASE WHEN br.is_draw=1 THEN 1 ELSE 0 END)
                   FROM battle_players bp
                   JOIN battle_results br ON br.room_id=bp.room_id
                   WHERE bp.uid=?""",
                (uid, uid),
            ).fetchone()
            badges = db.execute(
                """SELECT a.code, a.title, a.description, a.category, a.color, ua.earned_at
                   FROM user_achievements ua
                   JOIN achievements a ON a.code=ua.achievement_code
                   WHERE ua.uid=? ORDER BY ua.earned_at DESC""",
                (uid,),
            ).fetchall()
            certs = db.execute(
                """SELECT id, cert_type, title, details, issued_at, revoked_at
                   FROM certificates WHERE uid=? ORDER BY issued_at DESC""",
                (uid,),
            ).fetchall()
            learn_count = db.execute("SELECT COUNT(*) FROM learn_solves WHERE uid=?", (uid,)).fetchone()[0]

        attempted = totals[0] or 0
        correct = totals[1] or 0
        unique_solved = max(totals[2] or 0, learn_count)
        accuracy = round((correct / attempted) * 100, 1) if attempted else 0.0

        from game import compute_streak
        today_d = ist_today_date()
        current_streak = compute_streak(set(fire_days), today_d)
        longest_streak = _compute_longest_streak(fire_days)

        return {
            "user": {
                "id": uid,
                "name": user["name"],
                "picture": user["picture"],
                "email": user["email"],
                "admin": user["admin"],
            },
            "profile": {
                "username": prof[0] if prof and prof[0] else "",
                "college_name": prof[1] if prof else "",
                "department": prof[2] if prof else "",
                "graduation_year": prof[3] if prof else None,
                "bio": prof[4] if prof else "",
                "public_profile": bool(prof[5]) if prof else True,
                "anonymous_leaderboard": bool(prof[6]) if prof else False,
                "anonymous_alias": prof[7] if prof else "",
                "featured_badges": json.loads(prof[8]) if prof and prof[8] else [],
            },
            "stats": {
                "current_streak": current_streak,
                "longest_streak": longest_streak,
                "total_attempted": attempted,
                "unique_solved": unique_solved,
                "overall_accuracy": accuracy,
                "battles_played": battle_stats[0] or 0,
                "battle_wins": battle_stats[1] or 0,
                "battle_draws": battle_stats[2] or 0,
            },
            "achievements": [
                {"code": r[0], "title": r[1], "description": r[2], "category": r[3], "color": r[4], "earned_at": r[5]}
                for r in badges
            ],
            "certificates": [
                {"id": r[0], "cert_type": r[1], "title": r[2], "details": r[3], "issued_at": r[4], "revoked": r[5] is not None}
                for r in certs
            ],
        }

    @router.put("/api/profile")
    def update_profile(body: ProfileUpdate, request: Request):
        user = current_user(request)
        uid = user["id"]
        now = int(time.time())
        with closing(connect()) as db, db:
            if body.name is not None:
                clean_name = " ".join(body.name.strip().split())[:100]
                if clean_name:
                    db.execute("UPDATE users SET name=? WHERE id=?", (clean_name, uid))

            cur = db.execute(
                """SELECT username, college_name, department, graduation_year, bio,
                          public_profile, anonymous_leaderboard, anonymous_alias, featured_badges
                   FROM user_profiles WHERE uid=?""",
                (uid,),
            ).fetchone()

            username = body.username.strip() if body.username is not None else (cur[0] if cur else None)
            if username == "":
                username = None
            if username:
                if not username.replace("_", "").replace("-", "").isalnum() or len(username) < 3:
                    raise HTTPException(422, "Username must be at least 3 characters (letters, numbers, - or _).")
                dup = db.execute("SELECT uid FROM user_profiles WHERE LOWER(username)=LOWER(?) AND uid!=?", (username, uid)).fetchone()
                if dup:
                    raise HTTPException(409, "This username is already taken.")

            college = body.college_name.strip() if body.college_name is not None else (cur[1] if cur else "")
            dept = body.department.strip() if body.department is not None else (cur[2] if cur else "")
            grad = body.graduation_year if body.graduation_year is not None else (cur[3] if cur else None)
            bio = body.bio.strip() if body.bio is not None else (cur[4] if cur else "")
            pub = (1 if body.public_profile else 0) if body.public_profile is not None else (cur[5] if cur else 1)
            anon = (1 if body.anonymous_leaderboard else 0) if body.anonymous_leaderboard is not None else (cur[6] if cur else 0)
            alias = body.anonymous_alias.strip() if body.anonymous_alias is not None else (cur[7] if cur else "")
            featured = json.dumps(body.featured_badges[:3]) if body.featured_badges is not None else (cur[8] if cur else "[]")

            db.execute(
                """INSERT INTO user_profiles(
                       uid, username, college_name, department, graduation_year, bio,
                       public_profile, anonymous_leaderboard, anonymous_alias, featured_badges, updated_at
                   ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(uid) DO UPDATE SET
                       username=excluded.username, college_name=excluded.college_name,
                       department=excluded.department, graduation_year=excluded.graduation_year,
                       bio=excluded.bio, public_profile=excluded.public_profile,
                       anonymous_leaderboard=excluded.anonymous_leaderboard,
                       anonymous_alias=excluded.anonymous_alias,
                       featured_badges=excluded.featured_badges, updated_at=excluded.updated_at""",
                (uid, username, college, dept, grad, bio, pub, anon, alias, featured, now),
            )
        return {"saved": True}

    @router.get("/api/heatmap")
    def get_heatmap(request: Request, year: int | None = None):
        uid = current_user(request)["id"]
        today_d = ist_today_date()
        if year is not None:
            start_d = datetime(year, 1, 1, tzinfo=INDIA_TZ).date()
            end_d = min(datetime(year, 12, 31, tzinfo=INDIA_TZ).date(), today_d)
        else:
            end_d = today_d
            start_d = end_d - timedelta(days=364)

        with closing(connect()) as db:
            rows = db.execute(
                """SELECT activity_date, attempted_count, correct_count, learning_time_ms, topics_json
                   FROM daily_activity WHERE uid=? AND activity_date>=? AND activity_date<=?""",
                (uid, start_d.isoformat(), end_d.isoformat()),
            ).fetchall()
            fire_days = [r[0] for r in db.execute("SELECT day FROM fire_days WHERE uid=?", (uid,)).fetchall()]
            years_raw = db.execute(
                "SELECT DISTINCT substr(activity_date, 1, 4) FROM daily_activity WHERE uid=? ORDER BY 1 DESC",
                (uid,),
            ).fetchall()

        by_date = {r[0]: r for r in rows}
        days_list = []
        cursor = start_d
        total_active_days = 0
        total_questions = 0
        total_correct = 0
        most_productive = None
        topic_totals: dict[int, int] = {}
        monthly: dict[str, dict[str, int]] = {}

        while cursor <= end_d:
            ds = cursor.isoformat()
            rec = by_date.get(ds)
            att = rec[1] if rec else 0
            cor = rec[2] if rec else 0
            lms = rec[3] if rec else 0
            tmap = json.loads(rec[4] or "{}") if rec else {}
            topic_names = [TOPIC_NAMES[int(tid)] for tid in tmap if tid.isdigit() and int(tid) < len(TOPIC_NAMES)]
            for tid_s, cnt in tmap.items():
                if tid_s.isdigit():
                    tid = int(tid_s)
                    topic_totals[tid] = topic_totals.get(tid, 0) + cnt
            if att > 0:
                total_active_days += 1
                total_questions += att
                total_correct += cor
                if most_productive is None or att > most_productive["attempted"]:
                    most_productive = {"date": ds, "attempted": att, "correct": cor}
            ym = ds[:7]
            if ym not in monthly:
                monthly[ym] = {"month": ym, "attempted": 0, "correct": 0, "active_days": 0}
            monthly[ym]["attempted"] += att
            monthly[ym]["correct"] += cor
            if att > 0:
                monthly[ym]["active_days"] += 1

            level = 0
            if att >= 11:
                level = 4
            elif att >= 6:
                level = 3
            elif att >= 3:
                level = 2
            elif att >= 1:
                level = 1

            days_list.append({
                "date": ds,
                "attempted": att,
                "correct": cor,
                "accuracy": round((cor / att) * 100, 1) if att else 0.0,
                "learning_time_sec": round(lms / 1000),
                "topics": topic_names,
                "level": level,
            })
            cursor += timedelta(days=1)

        from game import compute_streak
        current_streak = compute_streak(set(fire_days), today_d)
        longest_streak = _compute_longest_streak(fire_days)
        most_studied_topic = None
        if topic_totals:
            top_tid = max(topic_totals, key=lambda k: topic_totals[k])
            most_studied_topic = {"topic_id": top_tid, "name": TOPIC_NAMES[top_tid], "count": topic_totals[top_tid]}

        avail_years = sorted({int(r[0]) for r in years_raw if r[0].isdigit()} | {today_d.year}, reverse=True)
        return {
            "start_date": start_d.isoformat(),
            "end_date": end_d.isoformat(),
            "available_years": avail_years,
            "days": days_list,
            "summary": {
                "total_active_days": total_active_days,
                "current_streak": current_streak,
                "longest_streak": longest_streak,
                "total_questions_attempted": total_questions,
                "total_questions_solved": total_correct,
                "most_productive_day": most_productive,
                "most_studied_topic": most_studied_topic,
                "monthly": list(monthly.values()),
            },
        }

    @router.get("/api/analytics")
    def get_analytics(
        request: Request,
        range: str = "30d",
        from_date: str | None = None,
        to_date: str | None = None,
    ):
        uid = current_user(request)["id"]
        today_d = ist_today_date()
        if range == "7d":
            start_d = today_d - timedelta(days=6)
            end_d = today_d
        elif range == "30d":
            start_d = today_d - timedelta(days=29)
            end_d = today_d
        elif range == "90d":
            start_d = today_d - timedelta(days=89)
            end_d = today_d
        elif range == "custom" and from_date and to_date:
            try:
                start_d = datetime.strptime(from_date, "%Y-%m-%d").date()
                end_d = datetime.strptime(to_date, "%Y-%m-%d").date()
            except ValueError:
                raise HTTPException(422, "Invalid custom date format. Use YYYY-MM-DD.")
        else:
            start_d = datetime(2020, 1, 1, tzinfo=INDIA_TZ).date()
            end_d = today_d

        with closing(connect()) as db:
            attempts = db.execute(
                """SELECT question_id, topic_id, difficulty, is_correct, time_spent_ms, attempt_date, created_at
                   FROM question_attempts
                   WHERE uid=? AND attempt_date>=? AND attempt_date<=?
                   ORDER BY created_at ASC""",
                (uid, start_d.isoformat(), end_d.isoformat()),
            ).fetchall()
            fire_days = [r[0] for r in db.execute("SELECT day FROM fire_days WHERE uid=?", (uid,)).fetchall()]
            battle_row = db.execute(
                """SELECT COUNT(*), SUM(CASE WHEN br.winner_uid=? THEN 1 ELSE 0 END)
                   FROM battle_players bp JOIN battle_results br ON br.room_id=bp.room_id
                   WHERE bp.uid=?""",
                (uid, uid),
            ).fetchone()
            weekly_rows = db.execute(
                "SELECT week, score, answers FROM weekly_entries WHERE uid=? ORDER BY week DESC LIMIT 8",
                (uid,),
            ).fetchall()
            learn_solved = db.execute("SELECT q FROM learn_solves WHERE uid=?", (uid,)).fetchall()

        total_att = len(attempts)
        correct_att = sum(r[3] for r in attempts)
        incorrect_att = total_att - correct_att
        unique_solved = len({r[0] for r in attempts if r[3] == 1} | {r[0] for r in learn_solved})
        timed = [r[4] for r in attempts if r[4] and r[4] > 0]
        avg_time_sec = round((sum(timed) / len(timed)) / 1000, 1) if timed else 0.0
        accuracy = round((correct_att / total_att) * 100, 1) if total_att else 0.0

        # Daily trend & speed trend
        daily_map: dict[str, dict[str, Any]] = {}
        topic_map: dict[int, dict[str, Any]] = {}
        diff_map: dict[str, dict[str, int]] = {
            "easy": {"attempted": 0, "correct": 0},
            "medium": {"attempted": 0, "correct": 0},
            "hard": {"attempted": 0, "correct": 0},
        }

        for qid, tid, diff, is_cor, tms, adate, _ts in attempts:
            dm = daily_map.setdefault(adate, {"date": adate, "attempted": 0, "correct": 0, "time_ms": 0, "timed_n": 0})
            dm["attempted"] += 1
            dm["correct"] += is_cor
            if tms > 0:
                dm["time_ms"] += tms
                dm["timed_n"] += 1

            tm = topic_map.setdefault(tid, {"topic_id": tid, "name": TOPIC_NAMES[tid] if tid < len(TOPIC_NAMES) else f"Topic {tid}", "attempted": 0, "correct": 0, "unique_correct": set()})
            tm["attempted"] += 1
            tm["correct"] += is_cor
            if is_cor:
                tm["unique_correct"].add(qid)

            dkey = diff if diff in diff_map else "medium"
            diff_map[dkey]["attempted"] += 1
            diff_map[dkey]["correct"] += is_cor

        daily_trend = []
        for ds, d in sorted(daily_map.items()):
            daily_trend.append({
                "date": ds,
                "attempted": d["attempted"],
                "correct": d["correct"],
                "accuracy": round((d["correct"] / d["attempted"]) * 100, 1) if d["attempted"] else 0.0,
                "avg_time_sec": round((d["time_ms"] / d["timed_n"]) / 1000, 1) if d["timed_n"] else 0.0,
            })

        totals_per_topic = total_eligible_by_topic()
        topic_analysis = []
        strong_topics, moderate_topics, weak_topics = [], [], []
        for tid, tm in sorted(topic_map.items(), key=lambda x: x[1]["attempted"], reverse=True):
            acc = round((tm["correct"] / tm["attempted"]) * 100, 1) if tm["attempted"] else 0.0
            eligible_n = totals_per_topic[tid] if tid < len(totals_per_topic) else 1
            comp_pct = round((len(tm["unique_correct"]) / eligible_n) * 100, 1) if eligible_n else 0.0
            if tm["attempted"] < 5:
                status = "Insufficient data"
            elif acc >= 85:
                status = "Strong"
                strong_topics.append(tm["name"])
            elif acc >= 60:
                status = "Moderate"
                moderate_topics.append(tm["name"])
            else:
                status = "Needs improvement"
                weak_topics.append(tm["name"])
            topic_analysis.append({
                "topic_id": tid,
                "name": tm["name"],
                "attempted": tm["attempted"],
                "correct": tm["correct"],
                "unique_solved": len(tm["unique_correct"]),
                "accuracy": acc,
                "completion_pct": comp_pct,
                "classification": status,
            })

        # Weekly improvement (last 7 days vs prior 7 days)
        last7_start = (today_d - timedelta(days=6)).isoformat()
        prev7_start = (today_d - timedelta(days=13)).isoformat()
        prev7_end = (today_d - timedelta(days=7)).isoformat()
        l7 = [r for r in attempts if r[5] >= last7_start]
        p7 = [r for r in attempts if prev7_start <= r[5] <= prev7_end]
        l7_acc = round((sum(r[3] for r in l7) / len(l7)) * 100, 1) if l7 else None
        p7_acc = round((sum(r[3] for r in p7) / len(p7)) * 100, 1) if p7 else None
        weekly_improvement = round(l7_acc - p7_acc, 1) if (l7_acc is not None and p7_acc is not None) else None

        insights = []
        if weekly_improvement is not None and abs(weekly_improvement) >= 1:
            verb = "improved" if weekly_improvement > 0 else "changed"
            insights.append(f"Your overall accuracy {verb} from {p7_acc}% last week to {l7_acc}% this week.")
        if weak_topics:
            insights.append(f"Focus on {weak_topics[0]} next to raise your accuracy above 60%.")
        elif strong_topics:
            insights.append(f"Strong mastery in {', '.join(strong_topics[:2])}. Try Hard-difficulty sets or Live Battles.")
        if not insights:
            insights.append("Solve at least 5 questions per topic to unlock personalized accuracy insights.")

        from game import compute_streak
        current_streak = compute_streak(set(fire_days), today_d)
        longest_streak = _compute_longest_streak(fire_days)
        battles_played = battle_row[0] or 0
        battle_wins = battle_row[1] or 0

        weekly_perf = []
        for w, sc, ans_raw in reversed(weekly_rows):
            ans = json.loads(ans_raw or "{}")
            n_ans = len(ans)
            weekly_perf.append({"week": w, "score": sc, "answered": n_ans, "accuracy": round((sc / 25) * 100, 1)})

        total_eligible_all = sum(totals_per_topic)
        topic_completion_pct = round((unique_solved / total_eligible_all) * 100, 1) if total_eligible_all else 0.0

        return {
            "summary": {
                "overall_accuracy": accuracy,
                "total_attempted": total_att,
                "unique_solved": unique_solved,
                "correct_answers": correct_att,
                "incorrect_answers": incorrect_att,
                "avg_solving_time_sec": avg_time_sec,
                "topic_completion_pct": topic_completion_pct,
                "weekly_improvement": weekly_improvement,
                "battle_win_pct": round((battle_wins / battles_played) * 100, 1) if battles_played else 0.0,
                "battles_played": battles_played,
                "weekly_challenges_count": len(weekly_perf),
                "current_streak": current_streak,
                "longest_streak": longest_streak,
            },
            "charts": {
                "daily_trend": daily_trend,
                "topic_analysis": topic_analysis,
                "difficulty_performance": [
                    {
                        "difficulty": k.title(),
                        "attempted": v["attempted"],
                        "correct": v["correct"],
                        "accuracy": round((v["correct"] / v["attempted"]) * 100, 1) if v["attempted"] else 0.0,
                    }
                    for k, v in diff_map.items()
                ],
                "weekly_comparison": weekly_perf,
            },
            "classification": {
                "strong": strong_topics,
                "moderate": moderate_topics,
                "weak": weak_topics,
            },
            "insights": insights,
        }

    @router.get("/api/recommendations")
    def get_recommendations(request: Request):
        uid = current_user(request)["id"]
        now = int(time.time())
        with closing(connect()) as db:
            tp_rows = db.execute(
                "SELECT topic_id, attempted_count, correct_count, unique_solved_count, total_time_ms FROM topic_progress WHERE uid=?",
                (uid,),
            ).fetchall()
            due_mistakes = db.execute(
                """SELECT question_id, topic_id, difficulty, next_revision_at
                   FROM mistake_notebook WHERE uid=? AND reviewed=0 AND next_revision_at<=?
                   ORDER BY next_revision_at ASC LIMIT 5""",
                (uid, now),
            ).fetchall()

        tp_map = {r[0]: r for r in tp_rows}
        weak_list = []
        for tid, r in tp_map.items():
            att, cor, uniq, tms = r[1], r[2], r[3], r[4]
            if att >= 3:
                acc = (cor / att) * 100
                if acc < 70:
                    weak_list.append((acc, tid, att))
        weak_list.sort()

        recommended_topic_id = 0
        reason = "Start with Number System to build a strong quantitative foundation."
        target_difficulty = "Beginner"

        if weak_list:
            acc, weak_tid, _ = weak_list[0]
            prereqs = TOPIC_PREREQUISITES.get(weak_tid, [])
            prereq_weak = None
            for p_tid in prereqs:
                pr = tp_map.get(p_tid)
                if not pr or pr[1] < 5 or (pr[2] / pr[1]) * 100 < 75:
                    prereq_weak = p_tid
                    break
            if prereq_weak is not None:
                recommended_topic_id = prereq_weak
                reason = f"Strengthen {TOPIC_NAMES[prereq_weak]} fundamentals first — it directly supports {TOPIC_NAMES[weak_tid]} (currently {round(acc, 1)}% accuracy)."
                target_difficulty = "Beginner"
            else:
                recommended_topic_id = weak_tid
                reason = f"Your {TOPIC_NAMES[weak_tid]} accuracy is {round(acc, 1)}%. Practice targeted questions to push past 75%."
                target_difficulty = "Beginner" if acc < 50 else "Intermediate"
        elif tp_map:
            # Find next unstarted or lowest-completion topic
            totals = total_eligible_by_topic()
            for tid in range(len(TOPIC_NAMES)):
                if tid not in tp_map:
                    recommended_topic_id = tid
                    reason = f"You are doing well in practiced topics. Explore {TOPIC_NAMES[tid]} next."
                    target_difficulty = "Intermediate"
                    break
            else:
                avg_acc = sum(r[2] for r in tp_rows) / max(1, sum(r[1] for r in tp_rows)) * 100
                target_difficulty = "Advanced" if avg_acc >= 85 else "Intermediate"
                recommended_topic_id = min(tp_map, key=lambda k: tp_map[k][3] / max(1, totals[k]))
                reason = f"Continue {TOPIC_NAMES[recommended_topic_id]} at {target_difficulty} difficulty to raise topic mastery."

        topic_info = get_topic_info(recommended_topic_id)
        return {
            "recommended_topic": topic_info,
            "reason": reason,
            "suitable_difficulty": target_difficulty,
            "due_revisions": [
                {
                    "question_id": r[0],
                    "topic_id": r[1],
                    "topic_name": TOPIC_NAMES[r[1]] if r[1] < len(TOPIC_NAMES) else "",
                    "difficulty": r[2],
                    "due_at": r[3],
                }
                for r in due_mistakes
            ],
            "weak_topics": [
                {"topic_id": tid, "name": TOPIC_NAMES[tid], "accuracy": round(acc, 1)}
                for acc, tid, _ in weak_list[:4]
            ],
        }

    # ---------- BOOKMARKS & COLLECTIONS ----------
    @router.get("/api/bookmark-collections")
    def list_collections(request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db, db:
            ensure_default_collections(db, uid)
            rows = db.execute(
                """SELECT bc.id, bc.name, bc.is_default, COUNT(b.id)
                   FROM bookmark_collections bc
                   LEFT JOIN bookmarks b ON b.collection_id=bc.id AND b.uid=bc.uid
                   WHERE bc.uid=?
                   GROUP BY bc.id ORDER BY bc.is_default DESC, bc.name ASC""",
                (uid,),
            ).fetchall()
        return [{"id": r[0], "name": r[1], "is_default": bool(r[2]), "count": r[3]} for r in rows]

    @router.post("/api/bookmark-collections", status_code=201)
    def create_collection(body: CollectionCreate, request: Request):
        uid = current_user(request)["id"]
        name = " ".join(body.name.strip().split())
        if not name:
            raise HTTPException(422, "Collection name is required.")
        now = int(time.time())
        with closing(connect()) as db, db:
            ensure_default_collections(db, uid)
            try:
                cid = db.execute(
                    "INSERT INTO bookmark_collections(uid, name, is_default, created_at, updated_at) VALUES(?, ?, 0, ?, ?)",
                    (uid, name, now, now),
                ).lastrowid
            except sqlite3.IntegrityError:
                raise HTTPException(409, "A collection with this name already exists.")
        return {"id": cid, "name": name, "is_default": False, "count": 0}

    @router.put("/api/bookmark-collections/{col_id}")
    def rename_collection(col_id: int, body: CollectionCreate, request: Request):
        uid = current_user(request)["id"]
        name = " ".join(body.name.strip().split())
        if not name:
            raise HTTPException(422, "Collection name is required.")
        now = int(time.time())
        with closing(connect()) as db, db:
            cur = db.execute(
                "UPDATE bookmark_collections SET name=?, updated_at=? WHERE id=? AND uid=?",
                (name, now, col_id, uid),
            )
            if cur.rowcount == 0:
                raise HTTPException(404, "Collection not found.")
        return {"id": col_id, "name": name}

    @router.delete("/api/bookmark-collections/{col_id}")
    def delete_collection(col_id: int, request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db, db:
            row = db.execute("SELECT is_default FROM bookmark_collections WHERE id=? AND uid=?", (col_id, uid)).fetchone()
            if not row:
                raise HTTPException(404, "Collection not found.")
            db.execute("UPDATE bookmarks SET collection_id=NULL WHERE collection_id=? AND uid=?", (col_id, uid))
            db.execute("DELETE FROM bookmark_collections WHERE id=? AND uid=?", (col_id, uid))
        return {"deleted": True}

    @router.get("/api/bookmarks")
    def list_bookmarks(
        request: Request,
        collection_id: int | None = None,
        topic_id: int | None = None,
        difficulty: str | None = None,
        q: str | None = None,
    ):
        uid = current_user(request)["id"]
        with closing(connect()) as db, db:
            ensure_default_collections(db, uid)
            rows = db.execute(
                """SELECT b.id, b.question_id, b.topic_id, b.collection_id, b.note, b.created_at,
                          COALESCE(bc.name, 'Uncategorized')
                   FROM bookmarks b
                   LEFT JOIN bookmark_collections bc ON bc.id=b.collection_id
                   WHERE b.uid=?
                   ORDER BY b.updated_at DESC""",
                (uid,),
            ).fetchall()

        search_q = (q or "").strip().lower()
        items = []
        for bid, qid, tid, cid, note, created_at, cname in rows:
            if collection_id is not None and cid != collection_id:
                continue
            if topic_id is not None and tid != topic_id:
                continue
            qd = get_question(qid, include_answer=True)
            if not qd:
                continue
            if difficulty and qd["difficulty"] != difficulty:
                continue
            if search_q and search_q not in qd["text"].lower() and search_q not in (note or "").lower():
                continue
            items.append({
                "id": bid,
                "question_id": qid,
                "topic_id": tid,
                "topic_name": qd["topic_name"],
                "difficulty": qd["difficulty"],
                "collection_id": cid,
                "collection_name": cname,
                "note": note,
                "created_at": created_at,
                "question": qd,
            })
        return {"items": items}

    @router.post("/api/bookmarks", status_code=201)
    def save_bookmark(body: BookmarkCreate, request: Request):
        uid = current_user(request)["id"]
        qd = get_question(body.question_id, include_answer=False)
        if not qd:
            raise HTTPException(404, "Question not found.")
        now = int(time.time())
        with closing(connect()) as db, db:
            ensure_default_collections(db, uid)
            cid = body.collection_id
            if cid is not None:
                own = db.execute("SELECT 1 FROM bookmark_collections WHERE id=? AND uid=?", (cid, uid)).fetchone()
                if not own:
                    raise HTTPException(404, "Collection not found.")
            else:
                first = db.execute("SELECT id FROM bookmark_collections WHERE uid=? ORDER BY is_default DESC, id ASC LIMIT 1", (uid,)).fetchone()
                cid = first[0] if first else None
            db.execute(
                """INSERT INTO bookmarks(uid, question_id, topic_id, collection_id, note, created_at, updated_at)
                   VALUES(?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(uid, question_id) DO UPDATE SET
                       collection_id=COALESCE(excluded.collection_id, bookmarks.collection_id),
                       note=CASE WHEN excluded.note!='' THEN excluded.note ELSE bookmarks.note END,
                       updated_at=excluded.updated_at""",
                (uid, body.question_id, qd["topic_id"], cid, body.note.strip(), now, now),
            )
        return {"saved": True, "question_id": body.question_id, "collection_id": cid}

    @router.put("/api/bookmarks/{question_id}")
    def update_bookmark(question_id: str, body: BookmarkUpdate, request: Request):
        uid = current_user(request)["id"]
        now = int(time.time())
        with closing(connect()) as db, db:
            row = db.execute("SELECT collection_id, note FROM bookmarks WHERE uid=? AND question_id=?", (uid, question_id)).fetchone()
            if not row:
                raise HTTPException(404, "Bookmark not found.")
            cid = body.collection_id if body.collection_id is not None else row[0]
            if cid is not None:
                if not db.execute("SELECT 1 FROM bookmark_collections WHERE id=? AND uid=?", (cid, uid)).fetchone():
                    raise HTTPException(404, "Collection not found.")
            note = body.note.strip() if body.note is not None else row[1]
            db.execute(
                "UPDATE bookmarks SET collection_id=?, note=?, updated_at=? WHERE uid=? AND question_id=?",
                (cid, note, now, uid, question_id),
            )
        return {"saved": True}

    @router.delete("/api/bookmarks/{question_id}")
    def delete_bookmark(question_id: str, request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db, db:
            cur = db.execute("DELETE FROM bookmarks WHERE uid=? AND question_id=?", (uid, question_id))
            if cur.rowcount == 0:
                raise HTTPException(404, "Bookmark not found.")
        return {"deleted": True}

    # ---------- MISTAKE NOTEBOOK & SPACED REVISION ----------
    @router.get("/api/mistakes")
    def list_mistakes(
        request: Request,
        topic_id: int | None = None,
        difficulty: str | None = None,
        unresolved_only: bool = False,
        due_only: bool = False,
        q: str | None = None,
    ):
        uid = current_user(request)["id"]
        now = int(time.time())
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT id, question_id, topic_id, difficulty, source, last_selected_answer,
                          incorrect_count, reviewed, resolved_independently, personal_note,
                          revision_stage, next_revision_at, last_attempted_at
                   FROM mistake_notebook WHERE uid=? ORDER BY last_attempted_at DESC""",
                (uid,),
            ).fetchall()

        search_q = (q or "").strip().lower()
        items = []
        for r in rows:
            mid, qid, tid, diff, src, sel_ans, inc_cnt, rev, res_ind, pnote, stage, next_rev, last_att = r
            if topic_id is not None and tid != topic_id:
                continue
            if difficulty and diff != difficulty:
                continue
            if unresolved_only and rev:
                continue
            if due_only and (rev or next_rev > now):
                continue
            qd = get_question(qid, include_answer=True)
            if not qd:
                continue
            if search_q and search_q not in qd["text"].lower() and search_q not in (pnote or "").lower():
                continue
            items.append({
                "id": mid,
                "question_id": qid,
                "topic_id": tid,
                "topic_name": qd["topic_name"],
                "difficulty": diff,
                "source": src,
                "selected_answer": sel_ans,
                "incorrect_count": inc_cnt,
                "reviewed": bool(rev),
                "resolved_independently": bool(res_ind),
                "personal_note": pnote,
                "revision_stage": stage,
                "next_revision_at": next_rev,
                "due_now": (not rev) and (next_rev <= now),
                "last_attempted_at": last_att,
                "question": qd,
            })
        return {"items": items, "intervals_days": REVISION_INTERVALS_DAYS}

    @router.put("/api/mistakes/{question_id}")
    def update_mistake(question_id: str, body: MistakeNoteUpdate, request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db, db:
            row = db.execute("SELECT id, personal_note, reviewed FROM mistake_notebook WHERE uid=? AND question_id=?", (uid, question_id)).fetchone()
            if not row:
                raise HTTPException(404, "Mistake record not found.")
            pnote = body.personal_note.strip() if body.personal_note is not None else row[1]
            rev = (1 if body.reviewed else 0) if body.reviewed is not None else row[2]
            db.execute("UPDATE mistake_notebook SET personal_note=?, reviewed=? WHERE id=?", (pnote, rev, row[0]))
        return {"saved": True}

    @router.post("/api/mistakes/{question_id}/retry")
    def retry_mistake(question_id: str, body: MistakeRetry, request: Request):
        uid = current_user(request)["id"]
        ans = body.answer.upper()
        if ans not in ("A", "B", "C", "D", "E"):
            raise HTTPException(422, "Invalid answer option.")
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id, revision_stage FROM mistake_notebook WHERE uid=? AND question_id=?",
                (uid, question_id),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Mistake record not found.")
            correct_key = get_correct_answer(question_id, db=db)
            if not correct_key:
                raise HTTPException(404, "Question not found.")
            is_correct = ans == correct_key
            now = int(time.time())
            record_attempt(db, uid, question_id, "mistake_retry", ans, is_correct, body.time_spent_ms, ts=now)
            if is_correct:
                next_stage = min(row[1] + 1, len(REVISION_INTERVALS_DAYS) - 1)
                next_due = now + REVISION_INTERVALS_DAYS[next_stage] * 86400
                mark_reviewed = 1 if next_stage >= 1 else 0
                db.execute(
                    """UPDATE mistake_notebook
                       SET resolved_independently=1, reviewed=?, revision_stage=?, next_revision_at=?, last_attempted_at=?
                       WHERE id=?""",
                    (mark_reviewed, next_stage, next_due, now, row[0]),
                )
                db.execute(
                    "UPDATE revision_schedule SET completed_at=?, outcome='passed' WHERE uid=? AND question_id=? AND outcome='pending'",
                    (now, uid, question_id),
                )
                db.execute("INSERT OR IGNORE INTO mastery(uid, q) VALUES(?, ?)", (uid, question_id))
        return {"correct": is_correct, "correct_answer": correct_key}

    # ---------- QUESTION ERROR REPORTING ----------
    @router.post("/api/questions/{question_id}/report", status_code=201)
    def report_question(question_id: str, body: QuestionReportCreate, request: Request):
        uid = current_user(request)["id"]
        qd = get_question(question_id, include_answer=False)
        if not qd:
            raise HTTPException(404, "Question not found.")
        allowed = {
            "Incorrect question", "Missing information", "Incorrect options",
            "Incorrect answer", "Incorrect explanation", "Formatting problem",
        }
        cat = body.category.strip()
        if cat not in allowed:
            raise HTTPException(422, "Select a valid report category.")
        now = int(time.time())
        with closing(connect()) as db, db:
            rid = db.execute(
                """INSERT INTO question_reports(uid, question_id, topic_id, question_revision, category, description, status, created_at)
                   VALUES(?, ?, ?, ?, ?, ?, 'open', ?)""",
                (uid, question_id, qd["topic_id"], qd.get("revision_no", 1), cat, body.description.strip(), now),
            ).lastrowid
            for (admin_uid,) in db.execute("SELECT uid FROM administrators"):
                db.execute(
                    """INSERT OR IGNORE INTO notifications(uid, kind, title, feedback_id, created_at, dedup_key, link)
                       VALUES(?, 'question_report', ?, ?, ?, ?, '#admin')""",
                    (admin_uid, f"Question error reported ({question_id}): {cat}", 0, now, f"qrep:{rid}:{admin_uid}"),
                )
        return {"reported": True, "id": rid}

    @router.get("/api/questions/reports/mine")
    def my_question_reports(request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT id, question_id, topic_id, category, description, status, admin_note, created_at, resolved_at
                   FROM question_reports WHERE uid=? ORDER BY id DESC LIMIT 50""",
                (uid,),
            ).fetchall()
        return [
            {
                "id": r[0], "question_id": r[1], "topic_id": r[2], "category": r[3],
                "description": r[4], "status": r[5], "admin_note": r[6], "created_at": r[7], "resolved_at": r[8],
            }
            for r in rows
        ]

    app.include_router(router)
