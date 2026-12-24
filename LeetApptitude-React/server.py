import hashlib
import logging
import os
import re
import secrets
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import firebase_admin
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from firebase_admin import auth as firebase_auth, credentials as firebase_credentials
from google.auth.exceptions import DefaultCredentialsError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from pydantic import BaseModel, Field

from admin_security import (
    ADMIN_ABSOLUTE_TTL,
    ADMIN_IDLE_TTL,
    CHALLENGE_TTL,
    CSRF_COOKIE,
    check_admin_rate_limit,
    clear_admin_failures,
    client_ip as sec_client_ip,
    ensure_security_schema,
    hash_token as sec_hash_token,
    install_admin_security,
    log_security_event,
    record_admin_failure,
    verify_admin_csrf,
)
from migrations import run_migrations

ROOT = Path(__file__).resolve().parent
DB = os.environ.get("LEET_DB", str(ROOT / "accounts.sqlite3"))
ADMIN = "thirumalaikumarc.9489@gmail.com"
COOKIE = "leet_session"
TTL = 7 * 86400
LINK_TTL = 600
RATE_WINDOW = 300
RATE_MAX_ATTEMPTS = 5
app = FastAPI()

load_dotenv(ROOT / ".env", override=False)
FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "leetaptitude").strip() or "leetaptitude"


def init_firebase():
    if firebase_admin._apps:
        return firebase_admin.get_app()
    cred_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if cred_path and Path(cred_path).is_file():
        cred = firebase_credentials.Certificate(cred_path)
        return firebase_admin.initialize_app(cred, {"projectId": FIREBASE_PROJECT_ID})
    return firebase_admin.initialize_app(options={"projectId": FIREBASE_PROJECT_ID})


init_firebase()

_failed_logins: dict[tuple[str, str], list[float]] = defaultdict(list)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _check_rate_limit(ip: str, email: str) -> None:
    key = (ip, email)
    now = time.time()
    recent = [ts for ts in _failed_logins[key] if now - ts < RATE_WINDOW]
    _failed_logins[key] = recent
    if len(recent) >= RATE_MAX_ATTEMPTS:
        raise HTTPException(429, "Too many failed login attempts. Please try again in a few minutes.")


def _record_failed_login(ip: str, email: str) -> None:
    _failed_logins[(ip, email)].append(time.time())


def _clear_failed_logins(ip: str, email: str) -> None:
    _failed_logins.pop((ip, email), None)


def db_path() -> str:
    return os.environ.get("LEET_DB", DB)


def connect():
    return sqlite3.connect(db_path(), timeout=10)


def ensure_schema(db: sqlite3.Connection):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS administrators(uid INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY, uid INTEGER NOT NULL, message TEXT NOT NULL, delivered INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,salt BLOB NOT NULL,hash BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER NOT NULL,expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS feedback_replies(
            id INTEGER PRIMARY KEY,
            feedback_id INTEGER NOT NULL,
            uid INTEGER NOT NULL,
            message TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            client_id TEXT
        );
        CREATE TABLE IF NOT EXISTS notifications(
            id INTEGER PRIMARY KEY,
            uid INTEGER NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            feedback_id INTEGER NOT NULL,
            read_at INTEGER,
            created_at INTEGER NOT NULL,
            dedup_key TEXT UNIQUE
        );
        CREATE TABLE IF NOT EXISTS link_challenges(
            id TEXT PRIMARY KEY,
            uid INTEGER NOT NULL,
            google_sub TEXT NOT NULL DEFAULT '',
            firebase_uid TEXT NOT NULL DEFAULT '',
            provider TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL,
            name TEXT NOT NULL,
            picture TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            used INTEGER NOT NULL DEFAULT 0
        );
    """)
    user_cols = {r[1] for r in db.execute("PRAGMA table_info(users)")}
    if "name" not in user_cols:
        db.execute("ALTER TABLE users ADD COLUMN name TEXT NOT NULL DEFAULT ''")
    if "phone" not in user_cols:
        db.execute("ALTER TABLE users ADD COLUMN phone TEXT")
    if "phone_verified" not in user_cols:
        db.execute("ALTER TABLE users ADD COLUMN phone_verified INTEGER NOT NULL DEFAULT 0")
    if "google_sub" not in user_cols:
        db.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")
    if "firebase_uid" not in user_cols:
        db.execute("ALTER TABLE users ADD COLUMN firebase_uid TEXT")
    if "picture" not in user_cols:
        db.execute("ALTER TABLE users ADD COLUMN picture TEXT NOT NULL DEFAULT ''")
    if "auth_provider" not in user_cols:
        db.execute("ALTER TABLE users ADD COLUMN auth_provider TEXT NOT NULL DEFAULT ''")
    if "email_verified" not in user_cols:
        db.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_firebase_uid ON users(firebase_uid) WHERE firebase_uid IS NOT NULL")

    link_info = {r[1]: r for r in db.execute("PRAGMA table_info(link_challenges)")}
    if "firebase_uid" not in link_info:
        db.execute("ALTER TABLE link_challenges ADD COLUMN firebase_uid TEXT NOT NULL DEFAULT ''")
    if "provider" not in link_info:
        db.execute("ALTER TABLE link_challenges ADD COLUMN provider TEXT NOT NULL DEFAULT ''")
    if "google_sub" in link_info and link_info["google_sub"][3] == 1 and link_info["google_sub"][4] is None:
        db.executescript("""
            CREATE TABLE link_challenges_new(
                id TEXT PRIMARY KEY,
                uid INTEGER NOT NULL,
                google_sub TEXT NOT NULL DEFAULT '',
                firebase_uid TEXT NOT NULL DEFAULT '',
                provider TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL,
                name TEXT NOT NULL,
                picture TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                used INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO link_challenges_new(id, uid, google_sub, firebase_uid, provider, email, name, picture, expires_at, used)
            SELECT id, uid, COALESCE(google_sub, ''), COALESCE(firebase_uid, ''), COALESCE(provider, ''), email, name, picture, expires_at, used
            FROM link_challenges;
            DROP TABLE link_challenges;
            ALTER TABLE link_challenges_new RENAME TO link_challenges;
        """)

    fb_cols = {r[1] for r in db.execute("PRAGMA table_info(feedback)")}
    if "client_id" not in fb_cols:
        db.execute("ALTER TABLE feedback ADD COLUMN client_id TEXT")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_feedback_client ON feedback(uid, client_id) WHERE client_id IS NOT NULL")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_reply_client ON feedback_replies(feedback_id, client_id) WHERE client_id IS NOT NULL")
    ensure_security_schema(db)
    # Initialize game tables for every configured database.
    db.executescript("""
        CREATE TABLE IF NOT EXISTS mastery(uid INTEGER,q TEXT,PRIMARY KEY(uid,q));
        CREATE TABLE IF NOT EXISTS runs(uid INTEGER,id TEXT,signature TEXT,score INTEGER,day TEXT,receipt TEXT,PRIMARY KEY(uid,id));
        CREATE TABLE IF NOT EXISTS misses(uid INTEGER,q TEXT,PRIMARY KEY(uid,q));
        CREATE TABLE IF NOT EXISTS daily_answers(uid INTEGER,day TEXT,q TEXT,PRIMARY KEY(uid,day,q));
        CREATE TABLE IF NOT EXISTS fire_solves(uid INTEGER,day TEXT,q TEXT,PRIMARY KEY(uid,day,q));
        CREATE TABLE IF NOT EXISTS fire_days(uid INTEGER,day TEXT,PRIMARY KEY(uid,day));
        CREATE TABLE IF NOT EXISTS learn_solves(uid INTEGER,q TEXT,PRIMARY KEY(uid,q));
        """)
    # Initialize weekly tables for every configured database.
    db.executescript("""
        CREATE TABLE IF NOT EXISTS weekly_papers(week TEXT PRIMARY KEY,items TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS weekly_entries(week TEXT,uid INTEGER,answers TEXT,score INTEGER,finished INTEGER,PRIMARY KEY(week,uid));
        CREATE TABLE IF NOT EXISTS mail_jobs(id TEXT PRIMARY KEY,recipient TEXT,subject TEXT,body TEXT,expires REAL,retry REAL DEFAULT 0,sent INTEGER DEFAULT 0);
        """)
    run_migrations(db)


with closing(connect()) as _db, _db:
    ensure_schema(_db)


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=256)


class FirebaseAuthRequest(BaseModel):
    id_token: str = Field(min_length=10, max_length=16384)
    name: str | None = Field(default=None, max_length=100)


class FirebaseLinkRequest(BaseModel):
    link_token: str = Field(min_length=8, max_length=128)
    password: str = Field(min_length=1, max_length=256)


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue_session(db, response, uid, email, name="", picture=""):
    if db.execute("SELECT 1 FROM users WHERE id=? AND status='suspended'", (uid,)).fetchone():
        raise HTTPException(403, "Account suspended. Contact your administrator.")
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
    db.execute("INSERT INTO sessions(token, user_id, expires) VALUES(?,?,?)", (token_hash(token), uid, now + TTL))
    response.set_cookie(
        COOKIE,
        token,
        max_age=TTL,
        httponly=True,
        samesite="strict",
        secure=os.getenv("LEET_HTTPS") == "1",
    )
    return {
        "id": uid,
        "email": email,
        "name": name or "",
        "picture": picture or "",
        "admin": bool(db.execute("SELECT 1 FROM administrators WHERE uid=?", (uid,)).fetchone()),
    }


@app.post("/api/login")
def login(data: Credentials, request: Request, response: Response):
    email = data.email.strip().lower()
    ip = sec_client_ip(request)
    ua = request.headers.get("user-agent", "")

    if email == ADMIN:
        now = int(time.time())
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            check_admin_rate_limit(db, "password", ip, email)
            row = db.execute("SELECT id,salt,hash,name,picture FROM users WHERE email=?", (email,)).fetchone()
            uid = row[0] if row else None
            digest = password_hash(data.password, row[1] if row else bytes(16))
            if not row or not row[2] or not secrets.compare_digest(digest, row[2]):
                record_admin_failure(db, "password", ip, email, uid=uid, ua=ua)
                if uid is not None:
                    log_security_event(
                        db, uid=uid, event_type="login_failed_password", success=False,
                        auth_method="password", ip=ip, ua=ua, details="Incorrect administrator password."
                    )
                db.commit()
                raise HTTPException(401, "Email or password is incorrect.")

            clear_admin_failures(db, "password", ip, email)
            mfa = db.execute("SELECT totp_enabled FROM admin_mfa WHERE uid=?", (uid,)).fetchone()
            if not mfa or mfa[0] != 1:
                return {
                    "mfa_enrollment_required": True,
                    "email": email,
                    "message": "Administrator two-factor authentication enrollment is required.",
                }

            challenge_token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM admin_auth_challenges WHERE expires_at<=?", (now,))
            db.execute(
                """INSERT INTO admin_auth_challenges(id, uid, challenge_type, ip_address, user_agent, created_at, expires_at)
                   VALUES(?, ?, 'totp', ?, ?, ?, ?)""",
                (sec_hash_token(challenge_token), uid, ip, ua[:300], now, now + CHALLENGE_TTL),
            )
            has_passkey = bool(db.execute("SELECT 1 FROM admin_passkeys WHERE uid=? LIMIT 1", (uid,)).fetchone())
            return {
                "mfa_required": True,
                "challenge_token": challenge_token,
                "email": email,
                "has_passkey": has_passkey,
            }

    _check_rate_limit(ip, email)
    with closing(connect()) as db, db:
        row = db.execute("SELECT id,salt,hash,name,picture FROM users WHERE email=?", (email,)).fetchone()
        if row and not row[2]:
            _record_failed_login(ip, email)
            raise HTTPException(401, "Please sign in using your verified Firebase login or Google Sign-In.")
        if row and db.execute("SELECT 1 FROM administrators WHERE uid=?", (row[0],)).fetchone():
            raise HTTPException(403, "Administrator login must use the administrator email.")
        digest = password_hash(data.password, row[1] if row else bytes(16))
        if not row or not secrets.compare_digest(digest, row[2]):
            _record_failed_login(ip, email)
            raise HTTPException(401, "Email or password is incorrect.")
        _clear_failed_logins(ip, email)
        return issue_session(db, response, row[0], email, row[3], row[4])


@app.post("/api/auth/firebase")
def firebase_login(data: FirebaseAuthRequest, response: Response):
    try:
        try:
            decoded = firebase_auth.verify_id_token(data.id_token, check_revoked=False, clock_skew_seconds=10)
        except DefaultCredentialsError:
            decoded = google_id_token.verify_firebase_token(
                data.id_token,
                google_requests.Request(),
                audience=FIREBASE_PROJECT_ID,
                clock_skew_in_seconds=10,
            )
    except Exception as exc:
        logging.warning("Firebase ID token verification failed: %s: %s", type(exc).__name__, exc)
        raise HTTPException(401, "Invalid or expired authentication token. Please sign in again.")

    aud = decoded.get("aud")
    iss = decoded.get("iss")
    if aud != FIREBASE_PROJECT_ID or iss != f"https://securetoken.google.com/{FIREBASE_PROJECT_ID}":
        raise HTTPException(401, "Authentication token does not match this Firebase project.")

    fb_uid = (decoded.get("uid") or decoded.get("sub") or "").strip()
    email = (decoded.get("email") or "").strip().lower()
    email_verified = bool(decoded.get("email_verified"))
    token_name = " ".join((decoded.get("name") or "").strip().split())[:100]
    req_name = " ".join((data.name or "").strip().split())[:100]
    name = token_name or req_name
    picture = (decoded.get("picture") or "").strip()
    provider = ((decoded.get("firebase") or {}).get("sign_in_provider") or "firebase").strip()

    if not fb_uid or not email:
        raise HTTPException(401, "Firebase account details are incomplete.")
    if email == ADMIN:
        raise HTTPException(403, "Administrator accounts must sign in using the administrator password login.")
    if not email_verified:
        raise HTTPException(403, "Please verify your email address before signing in.")

    now = int(time.time())
    with closing(connect()) as db, db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")

        # 1. Returning Firebase user by stable Firebase UID
        by_fb = db.execute(
            "SELECT id, email, name, picture FROM users WHERE firebase_uid=?",
            (fb_uid,),
        ).fetchone()
        if by_fb:
            uid, existing_email, existing_name, existing_pic = by_fb
            if db.execute("SELECT 1 FROM administrators WHERE uid=?", (uid,)).fetchone():
                raise HTTPException(403, "Administrator accounts cannot be accessed via student authentication.")
            new_name = name or existing_name
            new_pic = picture or existing_pic
            db.execute(
                "UPDATE users SET name=?, picture=?, auth_provider=?, email_verified=1 WHERE id=?",
                (new_name, new_pic, provider, uid),
            )
            return issue_session(db, response, uid, existing_email, new_name, new_pic)

        # 2. Existing user with matching email (prevent duplicates, require proof of ownership)
        by_email = db.execute(
            "SELECT id, firebase_uid, hash FROM users WHERE email=?",
            (email,),
        ).fetchone()
        if by_email:
            uid, existing_fb_uid, existing_hash = by_email
            if db.execute("SELECT 1 FROM administrators WHERE uid=?", (uid,)).fetchone():
                raise HTTPException(403, "Administrator accounts cannot be linked or accessed via student authentication.")
            if existing_fb_uid and existing_fb_uid != fb_uid:
                raise HTTPException(409, "This email is already linked to another account.")
            if existing_hash:
                link_id = secrets.token_urlsafe(24)
                db.execute("DELETE FROM link_challenges WHERE expires_at<=?", (now,))
                db.execute(
                    """INSERT INTO link_challenges(id, uid, google_sub, firebase_uid, provider, email, name, picture, expires_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                    (link_id, uid, "", fb_uid, provider, email, name, picture, now + LINK_TTL),
                )
                return {"link_required": True, "link_token": link_id, "email": email}

            # Existing passwordless record without firebase_uid
            db.execute(
                "UPDATE users SET firebase_uid=?, auth_provider=?, email_verified=1, name=COALESCE(NULLIF(?, ''), name), picture=COALESCE(NULLIF(?, ''), picture) WHERE id=?",
                (fb_uid, provider, name, picture, uid),
            )
            row = db.execute("SELECT name, picture FROM users WHERE id=?", (uid,)).fetchone()
            return issue_session(db, response, uid, email, row[0], row[1])

        # 3. New verified student account
        uid = db.execute(
            """INSERT INTO users(email, salt, hash, name, firebase_uid, picture, auth_provider, email_verified)
               VALUES(?,?,?,?,?,?,?,1)""",
            (email, b"", b"", name, fb_uid, picture, provider),
        ).lastrowid
        return issue_session(db, response, uid, email, name, picture)


@app.post("/api/auth/firebase/link")
def firebase_link(data: FirebaseLinkRequest, request: Request, response: Response):
    now = int(time.time())
    ip = _client_ip(request)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        ch = db.execute(
            "SELECT uid, firebase_uid, provider, email, name, picture, expires_at, used FROM link_challenges WHERE id=?",
            (data.link_token,),
        ).fetchone()
        if not ch:
            raise HTTPException(404, "Account linking session not found. Please sign in again.")
        uid, fb_uid, provider, email, fb_name, fb_pic, expires_at, used = ch
        if used:
            raise HTTPException(409, "This linking session has already been used.")
        if now > expires_at:
            raise HTTPException(410, "Linking session expired. Please sign in again.")

        _check_rate_limit(ip, email)
        if db.execute("SELECT 1 FROM administrators WHERE uid=?", (uid,)).fetchone():
            raise HTTPException(403, "Administrator accounts cannot be linked via student authentication.")

        urow = db.execute("SELECT salt, hash, name, picture FROM users WHERE id=?", (uid,)).fetchone()
        if not urow or not urow[1]:
            raise HTTPException(400, "This account cannot be linked with a password.")
        digest = password_hash(data.password, urow[0])
        if not secrets.compare_digest(digest, urow[1]):
            _record_failed_login(ip, email)
            raise HTTPException(401, "Incorrect password for this account.")

        _clear_failed_logins(ip, email)
        new_name = urow[2] or fb_name
        new_pic = fb_pic or urow[3]
        db.execute("UPDATE link_challenges SET used=1 WHERE id=?", (data.link_token,))
        db.execute(
            "UPDATE users SET firebase_uid=?, auth_provider=?, email_verified=1, name=?, picture=? WHERE id=?",
            (fb_uid, provider, new_name, new_pic, uid),
        )
        return issue_session(db, response, uid, email, new_name, new_pic)


@app.get("/api/me")
def current_user(request: Request, touch: bool = True):
    tok = request.cookies.get(COOKIE, "")
    if not tok:
        raise HTTPException(401, "Please log in.")
    tok_h = token_hash(tok)
    now = int(time.time())
    with closing(connect()) as db, db:
        row = db.execute(
            """SELECT users.id, email, name, picture,
                      EXISTS(SELECT 1 FROM administrators WHERE uid=users.id),
                      sessions.expires, sessions.absolute_expires, sessions.strong_auth_at, sessions.csrf_token,
                      COALESCE(users.status, 'active')
               FROM sessions JOIN users ON users.id=user_id
               WHERE token=?""",
            (tok_h,),
        ).fetchone()
        if not row:
            raise HTTPException(401, "Please log in.")
        uid, email, name, picture, is_admin, expires, abs_expires, strong_auth_at, csrf_tok, user_status = row
        is_admin = bool(is_admin)
        if user_status == "suspended" and not is_admin:
            raise HTTPException(403, "Your account has been suspended by an administrator.")

        if now >= expires or (is_admin and abs_expires and now >= abs_expires):
            db.execute("DELETE FROM sessions WHERE token=?", (tok_h,))
            db.commit()
            raise HTTPException(
                401,
                "Administrator session expired. Please sign in again." if is_admin else "Please log in.",
            )

        if is_admin and touch:
            new_exp = now + ADMIN_IDLE_TTL
            if abs_expires:
                new_exp = min(new_exp, abs_expires)
            db.execute("UPDATE sessions SET last_activity=?, expires=? WHERE token=?", (now, new_exp, tok_h))
            expires = new_exp

    res = {
        "id": uid,
        "email": email,
        "name": name or "",
        "picture": picture or "",
        "admin": is_admin,
    }
    if is_admin:
        res["session_expires_at"] = expires
        res["session_absolute_expires_at"] = abs_expires or (now + ADMIN_ABSOLUTE_TTL)
        res["strong_auth_at"] = strong_auth_at or 0
    return res


def get_admin_user(request: Request, touch: bool = True):
    tok = request.cookies.get(COOKIE, "")
    if not tok:
        raise HTTPException(401, "Administrator authentication required.")
    tok_h = token_hash(tok)
    now = int(time.time())
    with closing(connect()) as db, db:
        row = db.execute(
            """SELECT users.id, email, name, picture,
                      EXISTS(SELECT 1 FROM administrators WHERE uid=users.id),
                      sessions.expires, sessions.absolute_expires, sessions.strong_auth_at, sessions.csrf_token
               FROM sessions JOIN users ON users.id=user_id
               WHERE token=?""",
            (tok_h,),
        ).fetchone()
        if not row:
            raise HTTPException(401, "Administrator authentication required.")
        uid, email, name, picture, is_admin, expires, abs_expires, strong_auth_at, csrf_tok = row
        if not is_admin:
            raise HTTPException(403, "Administrator access required.")
        if now >= expires or (abs_expires and now >= abs_expires):
            db.execute("DELETE FROM sessions WHERE token=?", (tok_h,))
            db.commit()
            raise HTTPException(401, "Administrator session expired due to inactivity. Please sign in again.")

        verify_admin_csrf(request, csrf_tok or "")

        if touch:
            new_exp = now + ADMIN_IDLE_TTL
            if abs_expires:
                new_exp = min(new_exp, abs_expires)
            db.execute("UPDATE sessions SET last_activity=?, expires=? WHERE token=?", (now, new_exp, tok_h))
            expires = new_exp

    return {
        "id": uid,
        "email": email,
        "name": name or "",
        "picture": picture or "",
        "admin": True,
        "session_token_hash": tok_h,
        "session_expires_at": expires,
        "session_absolute_expires_at": abs_expires or (now + ADMIN_ABSOLUTE_TTL),
        "strong_auth_at": strong_auth_at or 0,
    }


class FeedbackMessage(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    category: str = Field(default="General Suggestion", max_length=64)
    client_id: str | None = Field(default=None, max_length=128)


@app.post("/api/feedback", status_code=201)
def send_feedback(data: FeedbackMessage, request: Request):
    user = current_user(request)
    uid = user["id"]
    msg = data.message.strip()
    if not msg:
        raise HTTPException(422, "Enter a message.")
    allowed_cats = {"Bug Report", "Question Error", "Feature Request", "General Suggestion", "Account Issue"}
    cat = data.category.strip() if data.category.strip() in allowed_cats else "General Suggestion"
    client_id = (data.client_id or "").strip() or None
    now = int(time.time())
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if client_id:
            existing = db.execute(
                "SELECT id FROM feedback WHERE uid=? AND client_id=?",
                (uid, client_id),
            ).fetchone()
            if existing:
                return {"saved": True, "id": existing[0]}
        fid = db.execute(
            "INSERT INTO feedback(uid,message,delivered,client_id,category,status,updated_at) VALUES(?,?,?,?,?,?,?)",
            (uid, msg, now, client_id, cat, "open", now),
        ).lastrowid
        display_name = (user.get("name") or "").strip() or user["email"]
        title = f"New feedback from {display_name}"
        for (admin_uid,) in db.execute("SELECT uid FROM administrators"):
            db.execute(
                """INSERT OR IGNORE INTO notifications(uid, kind, title, feedback_id, created_at, dedup_key)
                   VALUES(?, 'feedback', ?, ?, ?, ?)""",
                (admin_uid, title, fid, now, f"fb:{fid}:{admin_uid}"),
            )
    return {"saved": True, "id": fid}


@app.get("/api/feedback/mine")
def my_feedback(request: Request):
    uid = current_user(request)["id"]
    with closing(connect()) as db:
        threads = db.execute(
            "SELECT id, message, delivered, COALESCE(category, 'General Suggestion'), COALESCE(status, 'open') FROM feedback WHERE uid=? ORDER BY id DESC",
            (uid,),
        ).fetchall()
        result = []
        for fid, msg, ts, cat, st in threads:
            replies = db.execute(
                "SELECT id, message, created_at FROM feedback_replies WHERE feedback_id=? ORDER BY id ASC",
                (fid,),
            ).fetchall()
            result.append({
                "id": fid,
                "message": msg,
                "time": ts,
                "category": cat,
                "status": st,
                "replies": [{"id": rid, "message": rmsg, "time": rts} for rid, rmsg, rts in replies],
            })
        return result


@app.get("/api/admin/feedback")
def inbox(request: Request):
    get_admin_user(request)
    with closing(connect()) as db:
        rows = db.execute(
            """SELECT users.name, email, message, delivered, feedback.id,
                      COALESCE(feedback.category, 'General Suggestion'), COALESCE(feedback.status, 'open')
               FROM feedback JOIN users ON users.id=feedback.uid ORDER BY feedback.id DESC"""
        ).fetchall()
        result = []
        for name, email, msg, ts, fid, cat, st in rows:
            replies = db.execute(
                "SELECT id, message, created_at FROM feedback_replies WHERE feedback_id=? ORDER BY id ASC",
                (fid,),
            ).fetchall()
            result.append({
                "id": fid,
                "name": name or "",
                "email": email,
                "message": msg,
                "time": ts,
                "category": cat,
                "status": st,
                "replies": [{"id": rid, "message": rmsg, "time": rts} for rid, rmsg, rts in replies],
            })
        return result


@app.post("/api/admin/feedback/{feedback_id}/reply", status_code=201)
def reply_feedback(feedback_id: int, data: FeedbackMessage, request: Request):
    admin = get_admin_user(request)
    msg = data.message.strip()
    if not msg:
        raise HTTPException(422, "Enter a reply message.")
    client_id = (data.client_id or "").strip() or None
    now = int(time.time())
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        owner = db.execute("SELECT uid FROM feedback WHERE id=?", (feedback_id,)).fetchone()
        if not owner:
            raise HTTPException(404, "Feedback thread not found.")
        student_uid = owner[0]
        if client_id:
            existing = db.execute(
                "SELECT id, message, created_at FROM feedback_replies WHERE feedback_id=? AND client_id=?",
                (feedback_id, client_id),
            ).fetchone()
            if existing:
                return {"saved": True, "reply": {"id": existing[0], "message": existing[1], "time": existing[2]}}
        rid = db.execute(
            "INSERT INTO feedback_replies(feedback_id, uid, message, created_at, client_id) VALUES(?,?,?,?,?)",
            (feedback_id, admin["id"], msg, now, client_id),
        ).lastrowid
        db.execute(
            """INSERT OR IGNORE INTO notifications(uid, kind, title, feedback_id, created_at, dedup_key)
               VALUES(?, 'reply', 'Admin replied to your feedback', ?, ?, ?)""",
            (student_uid, feedback_id, now, f"reply:{rid}"),
        )
    return {"saved": True, "reply": {"id": rid, "message": msg, "time": now}}


@app.get("/api/notifications")
def list_notifications(request: Request):
    # Do not extend admin inactivity timeout on background polling
    uid = current_user(request, touch=False)["id"]
    with closing(connect()) as db:
        unread = db.execute(
            "SELECT COUNT(*) FROM notifications WHERE uid=? AND read_at IS NULL",
            (uid,),
        ).fetchone()[0]
        rows = db.execute(
            """SELECT id, kind, title, feedback_id, read_at, created_at, meta
               FROM notifications WHERE uid=? ORDER BY id DESC LIMIT 30""",
            (uid,),
        ).fetchall()
        items = []
        for nid, kind, title, fid, read_at, ts, meta_raw in rows:
            meta = None
            if meta_raw:
                try:
                    import json as _json
                    meta = _json.loads(meta_raw)
                except Exception:
                    meta = None
            items.append({
                "id": nid,
                "kind": kind,
                "title": title,
                "feedback_id": fid,
                "read": read_at is not None,
                "time": ts,
                "meta": meta,
            })
        return {"unread": unread, "items": items}


@app.post("/api/notifications/{notif_id}/read")
def mark_notification_read(notif_id: int, request: Request):
    uid = current_user(request)["id"]
    now = int(time.time())
    with closing(connect()) as db, db:
        cur = db.execute(
            "UPDATE notifications SET read_at=COALESCE(read_at, ?) WHERE id=? AND uid=?",
            (now, notif_id, uid),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "Notification not found.")
        unread = db.execute(
            "SELECT COUNT(*) FROM notifications WHERE uid=? AND read_at IS NULL",
            (uid,),
        ).fetchone()[0]
    return {"ok": True, "unread": unread}


@app.post("/api/notifications/read-all")
def mark_all_notifications_read(request: Request):
    uid = current_user(request)["id"]
    now = int(time.time())
    with closing(connect()) as db, db:
        db.execute("UPDATE notifications SET read_at=COALESCE(read_at, ?) WHERE uid=? AND read_at IS NULL", (now, uid))
    return {"ok": True, "unread": 0}


@app.delete("/api/notifications/{notif_id}")
def delete_notification(notif_id: int, request: Request):
    uid = current_user(request)["id"]
    with closing(connect()) as db, db:
        cur = db.execute("DELETE FROM notifications WHERE id=? AND uid=?", (notif_id, uid))
        if cur.rowcount == 0:
            raise HTTPException(404, "Notification not found.")
        unread = db.execute("SELECT COUNT(*) FROM notifications WHERE uid=? AND read_at IS NULL", (uid,)).fetchone()[0]
    return {"ok": True, "unread": unread}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    with closing(connect()) as db, db:
        db.execute("DELETE FROM sessions WHERE token=?", (token_hash(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE)
    response.delete_cookie(CSRF_COOKIE)
    return {"ok": True}


@app.get("/api/solutions/{chapter}")
def solutions(chapter: int, request: Request):
    current_user(request)
    path = ROOT / "data" / f"{chapter}.json"
    if not path.is_file():
        raise HTTPException(404, "Topic unavailable.")
    return FileResponse(path)


@app.exception_handler(Exception)
async def unhandled_api_error(request: Request, exc: Exception):
    logging.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "An unexpected server error occurred."})


@app.middleware("http")
async def protect(request, call_next):
    if request.url.path.startswith("/assets/campus-"):
        try:
            current_user(request)
        except HTTPException:
            return Response(status_code=401)
    response = await call_next(request)
    if request.url.path.startswith(("/api/", "/assets/campus-")):
        response.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    return response


install_admin_security(app, connect, password_hash, get_admin_user)


from game import install
install(app, connect, current_user)

from weekly import install_weekly
install_weekly(app, connect, current_user)

from learning_features import install_learning_features
install_learning_features(app, connect, current_user)

from battle import install_battle
install_battle(app, connect, current_user, token_hash)

from gamification import install_gamification
install_gamification(app, connect, current_user)

from ai_tutor import install_ai_tutor
install_ai_tutor(app, connect, current_user)

from ai.admin_routes import install_admin_ai_routes
install_admin_ai_routes(app, connect, get_admin_user)

from admin_dashboard import install_admin_dashboard
install_admin_dashboard(app, connect, get_admin_user, db_path)


@app.get("/api/health")
def api_health():
    return {"status": "ok", "build": "crystal-repair-1"}


app.mount("/", StaticFiles(directory=ROOT / "dist", html=True), name="frontend")
