import base64
import hashlib
import hmac
import io
import ipaddress
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pyotp
import qrcode
import webauthn
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
if not ADMIN_EMAIL:
    if os.getenv("APP_ENV", "local").strip().lower() == "production":
        raise RuntimeError("ADMIN_EMAIL must be configured when APP_ENV=production.")
    ADMIN_EMAIL = "thirumalaikumarc.9489@gmail.com"
ISSUER_NAME = "LeetApptitude"
INDIA_TZ = timezone(timedelta(hours=5, minutes=30))

ADMIN_IDLE_TTL = 15 * 60          # 15 minutes inactivity timeout
ADMIN_ABSOLUTE_TTL = 12 * 3600    # 12 hours absolute session lifetime
CHALLENGE_TTL = 5 * 60            # 5 minutes for MFA/WebAuthn challenges
ENROLL_TOKEN_TTL = 30 * 60        # 30 minutes for local enrollment token
RECENT_AUTH_WINDOW = 10 * 60      # 10 minutes for sensitive actions
RATE_MAX_ATTEMPTS = 5
RATE_COOLDOWN_SECONDS = 15 * 60   # 15-minute cooldown after 5 failures
MAX_OTP_ATTEMPTS_PER_CHALLENGE = 5
RECOVERY_CODE_COUNT = 10

CSRF_COOKIE = "leet_csrf"
COOKIE_NAME = "leet_session"

logger = logging.getLogger("leetapptitude.security")


def _master_key_bytes() -> bytes:
    is_prod = os.getenv("APP_ENV", "local").strip().lower() == "production"
    raw = os.getenv("LEET_MFA_MASTER_KEY", "").strip()
    if raw:
        key_bytes = raw.encode("utf-8")
        try:
            Fernet(key_bytes)
        except Exception as exc:
            raise RuntimeError(
                "Invalid LEET_MFA_MASTER_KEY format. Generate a valid Fernet key with: "
                "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            ) from exc
        return key_bytes
    if is_prod:
        raise RuntimeError(
            "LEET_MFA_MASTER_KEY is required when APP_ENV=production. "
            "Refusing to auto-generate an ephemeral key in production."
        )
    key_file = Path(__file__).resolve().parent / ".mfa_master.key"
    if key_file.is_file():
        return key_file.read_text(encoding="utf-8").strip().encode("utf-8")
    generated = Fernet.generate_key()
    key_file.write_text(generated.decode("utf-8") + "\n", encoding="utf-8")
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return generated


def _fernet() -> Fernet:
    return Fernet(_master_key_bytes())


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise HTTPException(500, "Administrator MFA key configuration error.") from exc


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_recovery_code(code: str) -> str:
    normalized = "".join(ch for ch in code.upper() if ch.isalnum())
    return hmac.new(_master_key_bytes(), normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def format_ist(ts: int | float) -> str:
    dt = datetime.fromtimestamp(float(ts), tz=INDIA_TZ)
    return dt.strftime("%d %b %Y, %I:%M:%S %p IST")


def _is_trusted_proxy(peer_ip: str) -> bool:
    raw = os.getenv("TRUSTED_PROXIES", "").strip()
    if not raw or not peer_ip:
        return False
    try:
        peer = ipaddress.ip_address(peer_ip)
    except ValueError:
        return False
    for entry in raw.split(","):
        token = entry.strip()
        if not token:
            continue
        try:
            if "/" in token:
                if peer in ipaddress.ip_network(token, strict=False):
                    return True
            elif peer == ipaddress.ip_address(token):
                return True
        except ValueError:
            continue
    return False


def client_ip(request: Request) -> str:
    peer = (request.client.host if request.client else "unknown")[:64]
    if _is_trusted_proxy(peer):
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded[:64]
    return peer


def parse_user_agent(ua: str) -> tuple[str, str, str]:
    ua_l = (ua or "").lower()
    if not ua_l:
        return "Unknown", "Unknown", "Unknown"

    if "edg/" in ua_l or "edge/" in ua_l:
        browser = "Microsoft Edge"
    elif "opr/" in ua_l or "opera" in ua_l:
        browser = "Opera"
    elif "chrome/" in ua_l and "chromium" not in ua_l:
        browser = "Google Chrome"
    elif "firefox/" in ua_l:
        browser = "Mozilla Firefox"
    elif "safari/" in ua_l and "chrome/" not in ua_l:
        browser = "Apple Safari"
    elif "python" in ua_l or "httpx" in ua_l or "curl" in ua_l:
        browser = "Automated Client"
    else:
        browser = "Other Browser"

    if "windows nt 10.0" in ua_l or "windows nt 11.0" in ua_l:
        os_name = "Windows 10/11"
    elif "windows" in ua_l:
        os_name = "Windows"
    elif "iphone" in ua_l or "ipad" in ua_l:
        os_name = "iOS"
    elif "android" in ua_l:
        os_name = "Android"
    elif "mac os x" in ua_l or "macintosh" in ua_l:
        os_name = "macOS"
    elif "linux" in ua_l:
        os_name = "Linux"
    else:
        os_name = "Unknown OS"

    if "mobile" in ua_l or "iphone" in ua_l or ("android" in ua_l and "tablet" not in ua_l):
        device_type = "Mobile"
    elif "ipad" in ua_l or "tablet" in ua_l:
        device_type = "Tablet"
    elif browser == "Automated Client":
        device_type = "API Client"
    else:
        device_type = "Desktop"

    return browser, os_name, device_type


def ensure_security_schema(db: sqlite3.Connection) -> None:
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS admin_mfa (
            uid INTEGER PRIMARY KEY,
            totp_secret_enc TEXT NOT NULL DEFAULT '',
            totp_enabled INTEGER NOT NULL DEFAULT 0,
            enrolled_at INTEGER,
            last_totp_step INTEGER NOT NULL DEFAULT 0,
            recovery_generated_at INTEGER,
            updated_at INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS admin_enrollment_tokens (
            token_hash TEXT PRIMARY KEY,
            uid INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            used INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS admin_recovery_codes (
            id INTEGER PRIMARY KEY,
            uid INTEGER NOT NULL,
            code_hash TEXT NOT NULL,
            used_at INTEGER,
            created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS admin_auth_challenges (
            id TEXT PRIMARY KEY,
            uid INTEGER NOT NULL,
            challenge_type TEXT NOT NULL,
            challenge_data TEXT NOT NULL DEFAULT '',
            ip_address TEXT NOT NULL DEFAULT '',
            user_agent TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            used INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS admin_login_attempts (
            id INTEGER PRIMARY KEY,
            scope TEXT NOT NULL,
            identifier TEXT NOT NULL,
            fail_count INTEGER NOT NULL DEFAULT 0,
            first_fail_at INTEGER NOT NULL DEFAULT 0,
            last_fail_at INTEGER NOT NULL DEFAULT 0,
            locked_until INTEGER NOT NULL DEFAULT 0,
            UNIQUE(scope, identifier)
        );
        CREATE TABLE IF NOT EXISTS admin_security_logs (
            id INTEGER PRIMARY KEY,
            uid INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            success INTEGER NOT NULL,
            auth_method TEXT NOT NULL DEFAULT '',
            ip_address TEXT NOT NULL DEFAULT '',
            browser TEXT NOT NULL DEFAULT '',
            os TEXT NOT NULL DEFAULT '',
            device_type TEXT NOT NULL DEFAULT '',
            user_agent TEXT NOT NULL DEFAULT '',
            details TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS admin_passkeys (
            id INTEGER PRIMARY KEY,
            uid INTEGER NOT NULL,
            credential_id TEXT UNIQUE NOT NULL,
            public_key TEXT NOT NULL,
            sign_count INTEGER NOT NULL DEFAULT 0,
            name TEXT NOT NULL DEFAULT 'Passkey',
            transports TEXT NOT NULL DEFAULT '[]',
            aaguid TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL,
            last_used_at INTEGER
        );
        """
    )

    sess_cols = {r[1] for r in db.execute("PRAGMA table_info(sessions)")}
    session_additions = [
        ("created_at", "INTEGER NOT NULL DEFAULT 0"),
        ("last_activity", "INTEGER NOT NULL DEFAULT 0"),
        ("absolute_expires", "INTEGER NOT NULL DEFAULT 0"),
        ("ip_address", "TEXT NOT NULL DEFAULT ''"),
        ("browser", "TEXT NOT NULL DEFAULT ''"),
        ("os", "TEXT NOT NULL DEFAULT ''"),
        ("device_type", "TEXT NOT NULL DEFAULT ''"),
        ("user_agent", "TEXT NOT NULL DEFAULT ''"),
        ("auth_method", "TEXT NOT NULL DEFAULT 'password'"),
        ("strong_auth_at", "INTEGER NOT NULL DEFAULT 0"),
        ("csrf_token", "TEXT NOT NULL DEFAULT ''"),
    ]
    for col, col_def in session_additions:
        if col not in sess_cols:
            db.execute(f"ALTER TABLE sessions ADD COLUMN {col} {col_def}")

    notif_cols = {r[1] for r in db.execute("PRAGMA table_info(notifications)")}
    if "meta" not in notif_cols:
        db.execute("ALTER TABLE notifications ADD COLUMN meta TEXT NOT NULL DEFAULT ''")


def _rate_identifiers(ip: str, email: str) -> list[str]:
    return [f"email:{email}", f"ip:{ip}"]


def check_admin_rate_limit(db: sqlite3.Connection, scope: str, ip: str, email: str) -> None:
    now = int(time.time())
    for ident in _rate_identifiers(ip, email):
        row = db.execute(
            "SELECT fail_count, first_fail_at, locked_until FROM admin_login_attempts WHERE scope=? AND identifier=?",
            (scope, ident),
        ).fetchone()
        if not row:
            continue
        fail_count, first_fail_at, locked_until = row
        if locked_until and now < locked_until:
            remaining = max(1, locked_until - now)
            mins = (remaining + 59) // 60
            raise HTTPException(
                429,
                f"Too many failed {scope} attempts. Security cooldown active for {mins} minute(s).",
                headers={"Retry-After": str(remaining)},
            )
        if locked_until and now >= locked_until:
            db.execute(
                "DELETE FROM admin_login_attempts WHERE scope=? AND identifier=?",
                (scope, ident),
            )
        elif now - first_fail_at > RATE_COOLDOWN_SECONDS:
            db.execute(
                "DELETE FROM admin_login_attempts WHERE scope=? AND identifier=?",
                (scope, ident),
            )


def record_admin_failure(
    db: sqlite3.Connection,
    scope: str,
    ip: str,
    email: str,
    uid: int | None = None,
    ua: str = "",
) -> int:
    now = int(time.time())
    max_fails = 0
    newly_locked = False
    for ident in _rate_identifiers(ip, email):
        row = db.execute(
            "SELECT fail_count, first_fail_at FROM admin_login_attempts WHERE scope=? AND identifier=?",
            (scope, ident),
        ).fetchone()
        if not row or (now - row[1] > RATE_COOLDOWN_SECONDS):
            fail_count = 1
            first_fail_at = now
        else:
            fail_count = row[0] + 1
            first_fail_at = row[1]
        locked_until = now + RATE_COOLDOWN_SECONDS if fail_count >= RATE_MAX_ATTEMPTS else 0
        if fail_count == RATE_MAX_ATTEMPTS:
            newly_locked = True
        db.execute(
            """INSERT INTO admin_login_attempts(scope, identifier, fail_count, first_fail_at, last_fail_at, locked_until)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(scope, identifier) DO UPDATE SET
                 fail_count=excluded.fail_count,
                 first_fail_at=excluded.first_fail_at,
                 last_fail_at=excluded.last_fail_at,
                 locked_until=excluded.locked_until""",
            (scope, ident, fail_count, first_fail_at, now, locked_until),
        )
        max_fails = max(max_fails, fail_count)

    if uid is not None and newly_locked:
        browser, os_name, device_type = parse_user_agent(ua)
        log_security_event(
            db,
            uid=uid,
            event_type="rate_limited",
            success=False,
            auth_method=scope,
            ip=ip,
            ua=ua,
            details=f"Temporary 15-minute cooldown triggered after {RATE_MAX_ATTEMPTS} failed {scope} attempts.",
        )
        notify_admin_security(
            db,
            uid=uid,
            event_type="Repeated unsuccessful login attempts",
            status="Blocked (15m cooldown)",
            ip=ip,
            browser=browser,
            os_name=os_name,
            dedup_key=f"sec:ratelimit:{scope}:{now // 300}",
            email_subject="LeetApptitude Security Alert: Repeated Failed Admin Login Attempts",
        )

    # Progressive delay for repeated failures (skipped in automated test mode if LEET_TESTING=1)
    if max_fails >= 2 and os.getenv("LEET_TESTING") != "1":
        delay = min(2 ** (max_fails - 2), 4)
        time.sleep(delay)
    return max_fails


def clear_admin_failures(db: sqlite3.Connection, scope: str, ip: str, email: str) -> None:
    for ident in _rate_identifiers(ip, email):
        db.execute(
            "DELETE FROM admin_login_attempts WHERE scope=? AND identifier=?",
            (scope, ident),
        )


def log_security_event(
    db: sqlite3.Connection,
    *,
    uid: int,
    event_type: str,
    success: bool,
    auth_method: str,
    ip: str,
    ua: str,
    details: str = "",
) -> int:
    now = int(time.time())
    browser, os_name, device_type = parse_user_agent(ua)
    cur = db.execute(
        """INSERT INTO admin_security_logs(
               uid, event_type, success, auth_method, ip_address, browser, os, device_type, user_agent, details, created_at
           ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (uid, event_type, 1 if success else 0, auth_method, ip, browser, os_name, device_type, ua[:300], details[:500], now),
    )
    return cur.lastrowid


def notify_admin_security(
    db: sqlite3.Connection,
    *,
    uid: int,
    event_type: str,
    status: str,
    ip: str,
    browser: str,
    os_name: str,
    dedup_key: str,
    email_subject: str | None = None,
) -> None:
    now = int(time.time())
    ist_str = format_ist(now)
    title = f"Security · {event_type} ({status})"
    meta = json.dumps(
        {
            "event_type": event_type,
            "time_ist": ist_str,
            "browser": browser,
            "os": os_name,
            "ip": ip,
            "status": status,
        }
    )
    db.execute(
        """INSERT OR IGNORE INTO notifications(uid, kind, title, feedback_id, created_at, dedup_key, meta)
           VALUES(?, 'security', ?, 0, ?, ?, ?)""",
        (uid, title, now, dedup_key, meta),
    )
    if email_subject and os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"):
        row = db.execute("SELECT email FROM users WHERE id=?", (uid,)).fetchone()
        if row:
            body = (
                f"LeetApptitude Administrator Security Alert\n\n"
                f"Event: {event_type}\n"
                f"Status: {status}\n"
                f"Time (IST): {ist_str}\n"
                f"Browser: {browser}\n"
                f"Operating System: {os_name}\n"
                f"IP Address: {ip}\n\n"
                f"If you did not perform this action, open the Security Center immediately and revoke active sessions."
            )
            db.execute(
                "INSERT OR IGNORE INTO mail_jobs(id, recipient, subject, body, expires) VALUES(?,?,?,?,?)",
                (f"mail:{dedup_key}", row[0], email_subject, body, now + 3600),
            )


def is_new_device(db: sqlite3.Connection, uid: int, ip: str, browser: str, os_name: str) -> bool:
    row = db.execute(
        """SELECT 1 FROM admin_security_logs
           WHERE uid=? AND event_type='login_success' AND success=1
             AND ip_address=? AND browser=? AND os=? LIMIT 1""",
        (uid, ip, browser, os_name),
    ).fetchone()
    return row is None


def create_enrollment_token(db: sqlite3.Connection, uid: int) -> str:
    raw = secrets.token_urlsafe(18)
    now = int(time.time())
    db.execute("DELETE FROM admin_enrollment_tokens WHERE expires_at<=? OR used=1", (now,))
    db.execute(
        "INSERT INTO admin_enrollment_tokens(token_hash, uid, created_at, expires_at, used) VALUES(?,?,?,?,0)",
        (hash_token(raw), uid, now, now + ENROLL_TOKEN_TTL),
    )
    return raw


def _generate_recovery_codes(db: sqlite3.Connection, uid: int) -> list[str]:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    codes: list[str] = []
    now = int(time.time())
    db.execute("DELETE FROM admin_recovery_codes WHERE uid=?", (uid,))
    for _ in range(RECOVERY_CODE_COUNT):
        parts = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3)]
        code = "-".join(parts)
        codes.append(code)
        db.execute(
            "INSERT INTO admin_recovery_codes(uid, code_hash, used_at, created_at) VALUES(?,?,NULL,?)",
            (uid, hash_recovery_code(code), now),
        )
    db.execute("UPDATE admin_mfa SET recovery_generated_at=?, updated_at=? WHERE uid=?", (now, now, uid))
    return codes


def issue_admin_session(
    db: sqlite3.Connection,
    response: Response,
    request: Request,
    uid: int,
    email: str,
    name: str,
    picture: str,
    auth_method: str,
) -> dict[str, Any]:
    token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    now = int(time.time())
    ua = request.headers.get("user-agent", "")
    ip = client_ip(request)
    browser, os_name, device_type = parse_user_agent(ua)
    expires = now + ADMIN_IDLE_TTL
    abs_expires = now + ADMIN_ABSOLUTE_TTL

    db.execute("DELETE FROM sessions WHERE expires<=? OR (absolute_expires>0 AND absolute_expires<=?)", (now, now))
    db.execute(
        """INSERT INTO sessions(
               token, user_id, expires, created_at, last_activity, absolute_expires,
               ip_address, browser, os, device_type, user_agent, auth_method, strong_auth_at, csrf_token
           ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            hash_token(token),
            uid,
            expires,
            now,
            now,
            abs_expires,
            ip,
            browser,
            os_name,
            device_type,
            ua[:300],
            auth_method,
            now,
            csrf_token,
        ),
    )

    https_only = os.getenv("LEET_HTTPS") == "1"
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=ADMIN_ABSOLUTE_TTL,
        httponly=True,
        samesite="strict",
        secure=https_only,
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=ADMIN_ABSOLUTE_TTL,
        httponly=False,
        samesite="strict",
        secure=https_only,
    )
    return {
        "id": uid,
        "email": email,
        "name": name or "",
        "picture": picture or "",
        "admin": True,
        "session_expires_at": expires,
        "session_absolute_expires_at": abs_expires,
        "strong_auth_at": now,
    }


def verify_admin_csrf(request: Request, session_csrf: str) -> None:
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    cookie_csrf = request.cookies.get(CSRF_COOKIE, "")
    header_csrf = request.headers.get("x-csrf-token", "")
    if not cookie_csrf or not header_csrf or not session_csrf:
        raise HTTPException(403, "Security verification failed (missing CSRF token). Please refresh and try again.")
    if not (secrets.compare_digest(cookie_csrf, session_csrf) and secrets.compare_digest(header_csrf, session_csrf)):
        raise HTTPException(403, "Security verification failed (invalid CSRF token). Please refresh and try again.")


def _rp_config(request: Request) -> tuple[str, list[str]]:
    env_rp_id = os.getenv("LEET_RP_ID", "").strip()
    env_origin = os.getenv("LEET_RP_ORIGIN", "").strip()
    origin_hdr = request.headers.get("origin", "").strip()
    host_hdr = request.headers.get("host", "localhost:8000").strip()

    if env_rp_id and env_origin:
        return env_rp_id, [env_origin]

    if origin_hdr:
        parsed = urlparse(origin_hdr)
        hostname = parsed.hostname or "localhost"
        return hostname, [origin_hdr]

    hostname = host_hdr.split(":")[0] or "localhost"
    scheme = "https" if os.getenv("LEET_HTTPS") == "1" else "http"
    return hostname, [f"{scheme}://{host_hdr}"]


def _qr_data_url(uri: str) -> str:
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#111111", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


# ---------- Pydantic Models ----------

class EnrollStartRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=256)
    enrollment_token: str = Field(min_length=8, max_length=128)


class EnrollVerifyRequest(BaseModel):
    enroll_challenge: str = Field(min_length=8, max_length=128)
    code: str = Field(min_length=6, max_length=12)


class MfaVerifyRequest(BaseModel):
    challenge_token: str = Field(min_length=8, max_length=128)
    code: str = Field(min_length=6, max_length=12)


class RecoveryLoginRequest(BaseModel):
    challenge_token: str = Field(min_length=8, max_length=128)
    password: str = Field(min_length=1, max_length=256)
    recovery_code: str = Field(min_length=6, max_length=32)


class PasskeyRegisterVerifyRequest(BaseModel):
    challenge_token: str = Field(min_length=8, max_length=128)
    name: str = Field(default="Security Key", min_length=1, max_length=64)
    credential: dict[str, Any]


class PasskeyLoginOptionsRequest(BaseModel):
    email: str = Field(default=ADMIN_EMAIL, max_length=254)


class PasskeyLoginVerifyRequest(BaseModel):
    challenge_token: str = Field(min_length=8, max_length=128)
    credential: dict[str, Any]


class PasskeyRenameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class RevokeSessionRequest(BaseModel):
    mode: str = Field(default="single")  # single | others | all
    session_id: str | None = Field(default=None, max_length=64)


class RegenerateRecoveryRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class ChangeAdminPasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)
    totp_code: str = Field(min_length=6, max_length=12)


class ReauthRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    totp_code: str = Field(min_length=6, max_length=12)


def install_admin_security(app, connect, password_hash, get_admin_user):
    router = APIRouter()

    def _require_recent_strong_auth(admin: dict[str, Any]) -> None:
        now = int(time.time())
        strong_at = admin.get("strong_auth_at", 0)
        if now - strong_at > RECENT_AUTH_WINDOW:
            raise HTTPException(
                403,
                "Recent strong authentication required for this security action. Please verify your identity.",
            )

    @router.post("/api/admin/mfa/enroll/start")
    def enroll_start(data: EnrollStartRequest, request: Request):
        email = data.email.strip().lower()
        if email != ADMIN_EMAIL:
            raise HTTPException(403, "Enrollment is restricted to the administrator account.")
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            check_admin_rate_limit(db, "password", ip, email)
            row = db.execute("SELECT id, salt, hash FROM users WHERE email=?", (email,)).fetchone()
            if not row or not db.execute("SELECT 1 FROM administrators WHERE uid=?", (row[0],)).fetchone():
                raise HTTPException(403, "Administrator account not found.")
            uid, salt, pw_hash = row
            digest = password_hash(data.password, salt)
            if not secrets.compare_digest(digest, pw_hash):
                record_admin_failure(db, "password", ip, email, uid=uid, ua=ua)
                log_security_event(
                    db, uid=uid, event_type="enrollment_failed_password", success=False,
                    auth_method="enrollment", ip=ip, ua=ua, details="Invalid password during 2FA enrollment."
                )
                db.commit()
                raise HTTPException(401, "Administrator password is incorrect.")

            mfa = db.execute("SELECT totp_enabled FROM admin_mfa WHERE uid=?", (uid,)).fetchone()
            if mfa and mfa[0] == 1:
                raise HTTPException(403, "Two-factor authentication is already enabled. Unauthorized re-enrollment is blocked.")

            tok_hash = hash_token(data.enrollment_token.strip())
            etok = db.execute(
                "SELECT expires_at, used FROM admin_enrollment_tokens WHERE token_hash=? AND uid=?",
                (tok_hash, uid),
            ).fetchone()
            if not etok or etok[1] == 1 or now > etok[0]:
                record_admin_failure(db, "password", ip, email, uid=uid, ua=ua)
                db.commit()
                raise HTTPException(
                    403,
                    "Invalid, expired, or already-used local enrollment authorization code. Generate a new one via: python setup_admin.py --enroll-token",
                )

            clear_admin_failures(db, "password", ip, email)
            cur = db.execute(
                "UPDATE admin_enrollment_tokens SET used=1 WHERE token_hash=? AND used=0",
                (tok_hash,),
            )
            if cur.rowcount != 1:
                raise HTTPException(409, "Enrollment authorization code has already been used.")

            totp_secret = pyotp.random_base32()
            enc_secret = encrypt_secret(totp_secret)
            db.execute(
                """INSERT INTO admin_mfa(uid, totp_secret_enc, totp_enabled, updated_at)
                   VALUES(?, ?, 0, ?)
                   ON CONFLICT(uid) DO UPDATE SET totp_secret_enc=excluded.totp_secret_enc, totp_enabled=0, updated_at=excluded.updated_at""",
                (uid, enc_secret, now),
            )

            enroll_challenge = secrets.token_urlsafe(32)
            db.execute("DELETE FROM admin_auth_challenges WHERE expires_at<=?", (now,))
            db.execute(
                """INSERT INTO admin_auth_challenges(id, uid, challenge_type, ip_address, user_agent, created_at, expires_at)
                   VALUES(?, ?, 'enroll_totp', ?, ?, ?, ?)""",
                (hash_token(enroll_challenge), uid, ip, ua[:300], now, now + 600),
            )

        uri = pyotp.TOTP(totp_secret, digits=6, interval=30).provisioning_uri(
            name=ADMIN_EMAIL, issuer_name=ISSUER_NAME
        )
        return {
            "enroll_challenge": enroll_challenge,
            "qr_data_url": _qr_data_url(uri),
            "manual_key": totp_secret,
            "issuer": ISSUER_NAME,
            "account": ADMIN_EMAIL,
        }

    @router.post("/api/admin/mfa/enroll/verify")
    def enroll_verify(data: EnrollVerifyRequest, request: Request, response: Response):
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())
        code = "".join(ch for ch in data.code if ch.isdigit())
        if len(code) != 6:
            raise HTTPException(422, "Enter a valid 6-digit authentication code.")

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            check_admin_rate_limit(db, "otp", ip, ADMIN_EMAIL)
            ch = db.execute(
                "SELECT uid, expires_at, attempts, used FROM admin_auth_challenges WHERE id=? AND challenge_type='enroll_totp'",
                (hash_token(data.enroll_challenge),),
            ).fetchone()
            if not ch:
                raise HTTPException(404, "Enrollment session not found. Start enrollment again.")
            uid, expires_at, attempts, used = ch
            if used or now > expires_at:
                raise HTTPException(410, "Enrollment session expired. Start enrollment again.")
            if attempts >= MAX_OTP_ATTEMPTS_PER_CHALLENGE:
                raise HTTPException(429, "Too many incorrect verification codes.")

            mfa = db.execute("SELECT totp_secret_enc, totp_enabled FROM admin_mfa WHERE uid=?", (uid,)).fetchone()
            if not mfa or not mfa[0]:
                raise HTTPException(400, "TOTP secret not initialized.")
            if mfa[1] == 1:
                raise HTTPException(403, "Two-factor authentication is already active.")

            secret = decrypt_secret(mfa[0])
            totp = pyotp.TOTP(secret, digits=6, interval=30)
            current_step = int(now // 30)
            matched_step = None
            for offset in (0, -1, 1):
                candidate_step = current_step + offset
                if secrets.compare_digest(totp.at(candidate_step * 30), code):
                    matched_step = candidate_step
                    break

            if matched_step is None:
                db.execute(
                    "UPDATE admin_auth_challenges SET attempts=attempts+1 WHERE id=?",
                    (hash_token(data.enroll_challenge),),
                )
                record_admin_failure(db, "otp", ip, ADMIN_EMAIL, uid=uid, ua=ua)
                db.commit()
                raise HTTPException(
                    401,
                    "Invalid 6-digit authentication code. Ensure your phone time is set to automatic network time, delete any older LeetApptitude entries in Google Authenticator, and enter the latest code.",
                )

            step = matched_step
            clear_admin_failures(db, "otp", ip, ADMIN_EMAIL)
            db.execute("UPDATE admin_auth_challenges SET used=1 WHERE id=?", (hash_token(data.enroll_challenge),))
            db.execute(
                "UPDATE admin_mfa SET totp_enabled=1, enrolled_at=?, last_totp_step=?, updated_at=? WHERE uid=?",
                (now, step, now, uid),
            )
            recovery_codes = _generate_recovery_codes(db, uid)
            urow = db.execute("SELECT email, name, picture FROM users WHERE id=?", (uid,)).fetchone()
            user_obj = issue_admin_session(db, response, request, uid, urow[0], urow[1], urow[2], "enrollment+totp")

            browser, os_name, _ = parse_user_agent(ua)
            log_security_event(
                db, uid=uid, event_type="mfa_enrolled", success=True,
                auth_method="enrollment+totp", ip=ip, ua=ua, details="Google Authenticator 2FA activated."
            )
            notify_admin_security(
                db, uid=uid, event_type="Two-factor authentication activated", status="Success",
                ip=ip, browser=browser, os_name=os_name, dedup_key=f"sec:enroll:{now}",
                email_subject="LeetApptitude Security Alert: Two-Factor Authentication Activated",
            )
        return {"user": user_obj, "recovery_codes": recovery_codes}

    @router.post("/api/admin/mfa/verify")
    def verify_mfa(data: MfaVerifyRequest, request: Request, response: Response):
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())
        code = "".join(ch for ch in data.code if ch.isdigit())
        if len(code) != 6:
            raise HTTPException(422, "Enter the 6-digit code from Google Authenticator.")

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            check_admin_rate_limit(db, "otp", ip, ADMIN_EMAIL)

            ch_id = hash_token(data.challenge_token)
            ch = db.execute(
                "SELECT uid, expires_at, attempts, used FROM admin_auth_challenges WHERE id=? AND challenge_type='totp'",
                (ch_id,),
            ).fetchone()
            if not ch:
                raise HTTPException(404, "Authentication challenge not found. Please log in again.")
            uid, expires_at, attempts, used = ch
            if used:
                raise HTTPException(409, "This authentication challenge has already been used.")
            if now > expires_at:
                raise HTTPException(410, "Authentication challenge expired. Please log in again.")
            if attempts >= MAX_OTP_ATTEMPTS_PER_CHALLENGE:
                raise HTTPException(429, "Maximum verification attempts reached for this login. Please log in again.")

            mfa = db.execute("SELECT totp_secret_enc, totp_enabled, last_totp_step FROM admin_mfa WHERE uid=?", (uid,)).fetchone()
            if not mfa or mfa[1] != 1:
                raise HTTPException(400, "Two-factor authentication is not configured.")

            secret = decrypt_secret(mfa[0])
            totp = pyotp.TOTP(secret, interval=30)

            # Find exact matching step in valid_window=1 so we can prevent replay
            matched_step = None
            current_step = int(now // 30)
            for offset in (0, -1, 1):
                candidate_step = current_step + offset
                if secrets.compare_digest(totp.at(candidate_step * 30), code):
                    matched_step = candidate_step
                    break

            if matched_step is None:
                db.execute("UPDATE admin_auth_challenges SET attempts=attempts+1 WHERE id=?", (ch_id,))
                record_admin_failure(db, "otp", ip, ADMIN_EMAIL, uid=uid, ua=ua)
                log_security_event(
                    db, uid=uid, event_type="login_failed_otp", success=False,
                    auth_method="password+totp", ip=ip, ua=ua, details="Incorrect 6-digit TOTP code."
                )
                db.commit()
                raise HTTPException(401, "Invalid authentication code. Please try again.")

            if matched_step <= mfa[2]:
                db.execute("UPDATE admin_auth_challenges SET attempts=attempts+1 WHERE id=?", (ch_id,))
                log_security_event(
                    db, uid=uid, event_type="login_failed_otp_replay", success=False,
                    auth_method="password+totp", ip=ip, ua=ua, details="Attempted reuse of already-accepted TOTP code."
                )
                db.commit()
                raise HTTPException(401, "This code has already been used. Wait for the next 30-second code.")

            cur = db.execute("UPDATE admin_auth_challenges SET used=1 WHERE id=? AND used=0", (ch_id,))
            if cur.rowcount != 1:
                raise HTTPException(409, "This authentication challenge has already been used.")

            db.execute("UPDATE admin_mfa SET last_totp_step=?, updated_at=? WHERE uid=?", (matched_step, now, uid))
            clear_admin_failures(db, "otp", ip, ADMIN_EMAIL)

            browser, os_name, _ = parse_user_agent(ua)
            new_dev = is_new_device(db, uid, ip, browser, os_name)
            urow = db.execute("SELECT email, name, picture FROM users WHERE id=?", (uid,)).fetchone()
            user_obj = issue_admin_session(db, response, request, uid, urow[0], urow[1], urow[2], "password+totp")

            log_security_event(
                db, uid=uid, event_type="login_success", success=True,
                auth_method="password+totp", ip=ip, ua=ua,
                details="New device login." if new_dev else "Administrator signed in."
            )
            ev_label = "Login from a new device" if new_dev else "Successful administrator login"
            notify_admin_security(
                db, uid=uid, event_type=ev_label, status="Success (TOTP)",
                ip=ip, browser=browser, os_name=os_name,
                dedup_key=f"sec:login:{uid}:{now}",
                email_subject=f"LeetApptitude Security Alert: {ev_label}" if new_dev else None,
            )
        return user_obj

    @router.post("/api/admin/mfa/recovery")
    def verify_recovery(data: RecoveryLoginRequest, request: Request, response: Response):
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            check_admin_rate_limit(db, "otp", ip, ADMIN_EMAIL)

            ch_id = hash_token(data.challenge_token)
            ch = db.execute(
                "SELECT uid, expires_at, attempts, used FROM admin_auth_challenges WHERE id=? AND challenge_type='totp'",
                (ch_id,),
            ).fetchone()
            if not ch:
                raise HTTPException(404, "Authentication challenge not found. Please log in again.")
            uid, expires_at, attempts, used = ch
            if used or now > expires_at:
                raise HTTPException(410, "Authentication challenge expired. Please log in again.")
            if attempts >= MAX_OTP_ATTEMPTS_PER_CHALLENGE:
                raise HTTPException(429, "Maximum attempts reached for this login.")

            urow = db.execute("SELECT email, salt, hash, name, picture FROM users WHERE id=?", (uid,)).fetchone()
            if not urow or not secrets.compare_digest(password_hash(data.password, urow[1]), urow[2]):
                record_admin_failure(db, "otp", ip, ADMIN_EMAIL, uid=uid, ua=ua)
                db.commit()
                raise HTTPException(401, "Administrator password verification failed.")

            rc_hash = hash_recovery_code(data.recovery_code)
            rc_row = db.execute(
                "SELECT id FROM admin_recovery_codes WHERE uid=? AND code_hash=? AND used_at IS NULL LIMIT 1",
                (uid, rc_hash),
            ).fetchone()
            if not rc_row:
                db.execute("UPDATE admin_auth_challenges SET attempts=attempts+1 WHERE id=?", (ch_id,))
                record_admin_failure(db, "otp", ip, ADMIN_EMAIL, uid=uid, ua=ua)
                log_security_event(
                    db, uid=uid, event_type="login_failed_recovery", success=False,
                    auth_method="password+recovery", ip=ip, ua=ua, details="Invalid or already-used recovery code."
                )
                db.commit()
                raise HTTPException(401, "Invalid or already-used recovery code.")

            cur_rc = db.execute(
                "UPDATE admin_recovery_codes SET used_at=? WHERE id=? AND used_at IS NULL",
                (now, rc_row[0]),
            )
            if cur_rc.rowcount != 1:
                raise HTTPException(409, "This recovery code has already been used.")

            db.execute("UPDATE admin_auth_challenges SET used=1 WHERE id=?", (ch_id,))
            clear_admin_failures(db, "otp", ip, ADMIN_EMAIL)

            remaining = db.execute(
                "SELECT COUNT(*) FROM admin_recovery_codes WHERE uid=? AND used_at IS NULL", (uid,)
            ).fetchone()[0]

            browser, os_name, _ = parse_user_agent(ua)
            user_obj = issue_admin_session(db, response, request, uid, urow[0], urow[3], urow[4], "password+recovery")
            log_security_event(
                db, uid=uid, event_type="recovery_used", success=True,
                auth_method="password+recovery", ip=ip, ua=ua,
                details=f"Emergency recovery code used. {remaining} codes remaining."
            )
            notify_admin_security(
                db, uid=uid, event_type="Recovery code usage", status=f"Used ({remaining} left)",
                ip=ip, browser=browser, os_name=os_name, dedup_key=f"sec:recovery:{rc_row[0]}",
                email_subject="LeetApptitude Security Alert: Emergency Recovery Code Used",
            )
        user_obj["recovery_codes_remaining"] = remaining
        return user_obj

    # ---------- WebAuthn Passkeys ----------

    @router.post("/api/admin/passkeys/login/options")
    def passkey_login_options(data: PasskeyLoginOptionsRequest, request: Request):
        email = data.email.strip().lower()
        if email != ADMIN_EMAIL:
            raise HTTPException(403, "Passkey login is only available for the administrator.")
        rp_id, _ = _rp_config(request)
        now = int(time.time())
        with closing(connect()) as db, db:
            row = db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
            if not row:
                raise HTTPException(404, "Administrator account not found.")
            uid = row[0]
            pks = db.execute("SELECT credential_id FROM admin_passkeys WHERE uid=?", (uid,)).fetchall()
            if not pks:
                raise HTTPException(404, "No passkeys registered for this administrator account.")
            allow_creds = [
                PublicKeyCredentialDescriptor(id=webauthn.base64url_to_bytes(cid))
                for (cid,) in pks
            ]
            opts = webauthn.generate_authentication_options(
                rp_id=rp_id,
                allow_credentials=allow_creds,
                user_verification=UserVerificationRequirement.REQUIRED,
            )
            ch_token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM admin_auth_challenges WHERE expires_at<=?", (now,))
            db.execute(
                """INSERT INTO admin_auth_challenges(id, uid, challenge_type, challenge_data, ip_address, user_agent, created_at, expires_at)
                   VALUES(?, ?, 'webauthn_login', ?, ?, ?, ?, ?)""",
                (
                    hash_token(ch_token),
                    uid,
                    base64.urlsafe_b64encode(opts.challenge).decode("ascii").rstrip("="),
                    client_ip(request),
                    request.headers.get("user-agent", "")[:300],
                    now,
                    now + CHALLENGE_TTL,
                ),
            )
        return {"challenge_token": ch_token, "options": json.loads(webauthn.options_to_json(opts))}

    @router.post("/api/admin/passkeys/login/verify")
    def passkey_login_verify(data: PasskeyLoginVerifyRequest, request: Request, response: Response):
        rp_id, expected_origins = _rp_config(request)
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            check_admin_rate_limit(db, "otp", ip, ADMIN_EMAIL)
            ch_id = hash_token(data.challenge_token)
            ch = db.execute(
                "SELECT uid, challenge_data, expires_at, used FROM admin_auth_challenges WHERE id=? AND challenge_type='webauthn_login'",
                (ch_id,),
            ).fetchone()
            if not ch:
                raise HTTPException(404, "Passkey challenge not found.")
            uid, ch_b64, expires_at, used = ch
            if used or now > expires_at:
                raise HTTPException(410, "Passkey challenge expired.")

            cred_id = (data.credential.get("id") or data.credential.get("rawId") or "").strip()
            pk = db.execute(
                "SELECT id, public_key, sign_count, name FROM admin_passkeys WHERE uid=? AND credential_id=?",
                (uid, cred_id),
            ).fetchone()
            if not pk:
                raise HTTPException(404, "Passkey not recognized.")
            pk_id, pub_b64, sign_count, pk_name = pk

            try:
                verified = webauthn.verify_authentication_response(
                    credential=data.credential,
                    expected_challenge=webauthn.base64url_to_bytes(ch_b64),
                    expected_rp_id=rp_id,
                    expected_origin=expected_origins,
                    credential_public_key=webauthn.base64url_to_bytes(pub_b64),
                    credential_current_sign_count=sign_count,
                    require_user_verification=True,
                )
            except Exception as exc:
                record_admin_failure(db, "otp", ip, ADMIN_EMAIL, uid=uid, ua=ua)
                log_security_event(
                    db, uid=uid, event_type="login_failed_passkey", success=False,
                    auth_method="passkey", ip=ip, ua=ua, details=f"Passkey verification failed: {type(exc).__name__}"
                )
                db.commit()
                raise HTTPException(401, "Passkey verification failed.") from exc

            cur = db.execute("UPDATE admin_auth_challenges SET used=1 WHERE id=? AND used=0", (ch_id,))
            if cur.rowcount != 1:
                raise HTTPException(409, "Passkey challenge already used.")

            db.execute(
                "UPDATE admin_passkeys SET sign_count=?, last_used_at=? WHERE id=?",
                (verified.new_sign_count, now, pk_id),
            )
            clear_admin_failures(db, "otp", ip, ADMIN_EMAIL)

            browser, os_name, _ = parse_user_agent(ua)
            new_dev = is_new_device(db, uid, ip, browser, os_name)
            urow = db.execute("SELECT email, name, picture FROM users WHERE id=?", (uid,)).fetchone()
            user_obj = issue_admin_session(db, response, request, uid, urow[0], urow[1], urow[2], "passkey")
            log_security_event(
                db, uid=uid, event_type="login_success", success=True,
                auth_method="passkey", ip=ip, ua=ua, details=f"Signed in with passkey '{pk_name}'."
            )
            ev_label = "Login from a new device" if new_dev else "Successful administrator login"
            notify_admin_security(
                db, uid=uid, event_type=ev_label, status="Success (Passkey)",
                ip=ip, browser=browser, os_name=os_name, dedup_key=f"sec:pklogin:{uid}:{now}",
                email_subject=f"LeetApptitude Security Alert: {ev_label}" if new_dev else None,
            )
        return user_obj

    @router.post("/api/admin/passkeys/register/options")
    def passkey_register_options(request: Request):
        admin = get_admin_user(request)
        _require_recent_strong_auth(admin)
        rp_id, _ = _rp_config(request)
        now = int(time.time())

        with closing(connect()) as db, db:
            pks = db.execute("SELECT credential_id FROM admin_passkeys WHERE uid=?", (admin["id"],)).fetchall()
            exclude_creds = [
                PublicKeyCredentialDescriptor(id=webauthn.base64url_to_bytes(cid))
                for (cid,) in pks
            ]
            opts = webauthn.generate_registration_options(
                rp_id=rp_id,
                rp_name=ISSUER_NAME,
                user_id=str(admin["id"]).encode("utf-8"),
                user_name=ADMIN_EMAIL,
                user_display_name="LeetApptitude Administrator",
                exclude_credentials=exclude_creds,
                authenticator_selection=AuthenticatorSelectionCriteria(
                    resident_key=ResidentKeyRequirement.PREFERRED,
                    user_verification=UserVerificationRequirement.REQUIRED,
                ),
            )
            ch_token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM admin_auth_challenges WHERE expires_at<=?", (now,))
            db.execute(
                """INSERT INTO admin_auth_challenges(id, uid, challenge_type, challenge_data, ip_address, user_agent, created_at, expires_at)
                   VALUES(?, ?, 'webauthn_reg', ?, ?, ?, ?, ?)""",
                (
                    hash_token(ch_token),
                    admin["id"],
                    base64.urlsafe_b64encode(opts.challenge).decode("ascii").rstrip("="),
                    client_ip(request),
                    request.headers.get("user-agent", "")[:300],
                    now,
                    now + CHALLENGE_TTL,
                ),
            )
        return {"challenge_token": ch_token, "options": json.loads(webauthn.options_to_json(opts))}

    @router.post("/api/admin/passkeys/register/verify", status_code=201)
    def passkey_register_verify(data: PasskeyRegisterVerifyRequest, request: Request):
        admin = get_admin_user(request)
        _require_recent_strong_auth(admin)
        rp_id, expected_origins = _rp_config(request)
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            ch_id = hash_token(data.challenge_token)
            ch = db.execute(
                "SELECT uid, challenge_data, expires_at, used FROM admin_auth_challenges WHERE id=? AND challenge_type='webauthn_reg'",
                (ch_id,),
            ).fetchone()
            if not ch or ch[0] != admin["id"]:
                raise HTTPException(404, "Passkey registration challenge not found.")
            if ch[3] or now > ch[2]:
                raise HTTPException(410, "Passkey registration challenge expired.")

            try:
                verified = webauthn.verify_registration_response(
                    credential=data.credential,
                    expected_challenge=webauthn.base64url_to_bytes(ch[1]),
                    expected_rp_id=rp_id,
                    expected_origin=expected_origins,
                    require_user_verification=True,
                )
            except Exception as exc:
                raise HTTPException(400, f"Passkey registration verification failed: {type(exc).__name__}") from exc

            cur = db.execute("UPDATE admin_auth_challenges SET used=1 WHERE id=? AND used=0", (ch_id,))
            if cur.rowcount != 1:
                raise HTTPException(409, "Registration challenge already used.")

            cred_id_b64 = base64.urlsafe_b64encode(verified.credential_id).decode("ascii").rstrip("=")
            pub_key_b64 = base64.urlsafe_b64encode(verified.credential_public_key).decode("ascii").rstrip("=")
            transports = json.dumps(data.credential.get("response", {}).get("transports", []))
            clean_name = " ".join(data.name.strip().split())[:64] or "Passkey"

            pk_id = db.execute(
                """INSERT INTO admin_passkeys(uid, credential_id, public_key, sign_count, name, transports, aaguid, created_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (admin["id"], cred_id_b64, pub_key_b64, verified.sign_count, clean_name, transports, str(verified.aaguid), now),
            ).lastrowid

            browser, os_name, _ = parse_user_agent(ua)
            log_security_event(
                db, uid=admin["id"], event_type="passkey_added", success=True,
                auth_method="passkey", ip=ip, ua=ua, details=f"Registered passkey '{clean_name}'."
            )
            notify_admin_security(
                db, uid=admin["id"], event_type="Passkey registered", status="Success",
                ip=ip, browser=browser, os_name=os_name, dedup_key=f"sec:pkadd:{pk_id}",
                email_subject="LeetApptitude Security Alert: New Passkey Registered",
            )
        return {"id": pk_id, "name": clean_name, "created_at": now}

    @router.patch("/api/admin/passkeys/{passkey_id}")
    def rename_passkey(passkey_id: int, data: PasskeyRenameRequest, request: Request):
        admin = get_admin_user(request)
        _require_recent_strong_auth(admin)
        clean_name = " ".join(data.name.strip().split())[:64]
        if not clean_name:
            raise HTTPException(422, "Enter a passkey name.")
        with closing(connect()) as db, db:
            cur = db.execute(
                "UPDATE admin_passkeys SET name=? WHERE id=? AND uid=?",
                (clean_name, passkey_id, admin["id"]),
            )
            if cur.rowcount == 0:
                raise HTTPException(404, "Passkey not found.")
        return {"ok": True, "name": clean_name}

    @router.delete("/api/admin/passkeys/{passkey_id}")
    def delete_passkey(passkey_id: int, request: Request):
        admin = get_admin_user(request)
        _require_recent_strong_auth(admin)
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())
        with closing(connect()) as db, db:
            row = db.execute("SELECT name FROM admin_passkeys WHERE id=? AND uid=?", (passkey_id, admin["id"])).fetchone()
            if not row:
                raise HTTPException(404, "Passkey not found.")
            db.execute("DELETE FROM admin_passkeys WHERE id=? AND uid=?", (passkey_id, admin["id"]))
            browser, os_name, _ = parse_user_agent(ua)
            log_security_event(
                db, uid=admin["id"], event_type="passkey_removed", success=True,
                auth_method="session", ip=ip, ua=ua, details=f"Removed passkey '{row[0]}'."
            )
            notify_admin_security(
                db, uid=admin["id"], event_type="Passkey removed", status="Success",
                ip=ip, browser=browser, os_name=os_name, dedup_key=f"sec:pkdel:{passkey_id}:{now}",
                email_subject="LeetApptitude Security Alert: Passkey Removed",
            )
        return {"ok": True}

    # ---------- Security Center & Session Endpoints ----------

    @router.get("/api/admin/security/session-status")
    def session_status(request: Request):
        # Explicitly does NOT extend session inactivity timeout
        admin = get_admin_user(request, touch=False)
        return {
            "active": True,
            "expires_at": admin["session_expires_at"],
            "absolute_expires_at": admin["session_absolute_expires_at"],
            "strong_auth_at": admin["strong_auth_at"],
            "server_time": int(time.time()),
        }

    @router.post("/api/admin/security/keepalive")
    def session_keepalive(request: Request):
        admin = get_admin_user(request, touch=True)
        return {
            "ok": True,
            "expires_at": admin["session_expires_at"],
            "absolute_expires_at": admin["session_absolute_expires_at"],
            "server_time": int(time.time()),
        }

    @router.post("/api/admin/security/reauth")
    def admin_reauth(data: ReauthRequest, request: Request):
        admin = get_admin_user(request, touch=True)
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())
        code = "".join(ch for ch in data.totp_code if ch.isdigit())

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            check_admin_rate_limit(db, "otp", ip, ADMIN_EMAIL)
            urow = db.execute("SELECT salt, hash FROM users WHERE id=?", (admin["id"],)).fetchone()
            if not urow or not secrets.compare_digest(password_hash(data.password, urow[0]), urow[1]):
                record_admin_failure(db, "otp", ip, ADMIN_EMAIL, uid=admin["id"], ua=ua)
                db.commit()
                raise HTTPException(401, "Current password is incorrect.")

            mfa = db.execute("SELECT totp_secret_enc, totp_enabled, last_totp_step FROM admin_mfa WHERE uid=?", (admin["id"],)).fetchone()
            if not mfa or mfa[1] != 1:
                raise HTTPException(400, "2FA is not enabled.")
            totp = pyotp.TOTP(decrypt_secret(mfa[0]), interval=30)
            current_step = int(now // 30)
            matched_step = next(
                (current_step + off for off in (0, -1, 1) if len(code) == 6 and secrets.compare_digest(totp.at((current_step + off) * 30), code)),
                None,
            )
            if matched_step is None or matched_step <= mfa[2]:
                record_admin_failure(db, "otp", ip, ADMIN_EMAIL, uid=admin["id"], ua=ua)
                db.commit()
                raise HTTPException(401, "Invalid or already-used 6-digit authenticator code.")

            db.execute("UPDATE admin_mfa SET last_totp_step=?, updated_at=? WHERE uid=?", (matched_step, now, admin["id"]))
            db.execute("UPDATE sessions SET strong_auth_at=? WHERE token=?", (now, admin["session_token_hash"]))
            clear_admin_failures(db, "otp", ip, ADMIN_EMAIL)
        return {"ok": True, "strong_auth_at": now}

    @router.get("/api/admin/security/overview")
    def security_overview(request: Request):
        admin = get_admin_user(request)
        now = int(time.time())
        with closing(connect()) as db:
            mfa = db.execute(
                "SELECT totp_enabled, enrolled_at, recovery_generated_at FROM admin_mfa WHERE uid=?",
                (admin["id"],),
            ).fetchone()
            active_sessions = db.execute(
                "SELECT COUNT(*) FROM sessions WHERE user_id=? AND expires>? AND (absolute_expires=0 OR absolute_expires>?)",
                (admin["id"], now, now),
            ).fetchone()[0]
            recovery_remaining = db.execute(
                "SELECT COUNT(*) FROM admin_recovery_codes WHERE uid=? AND used_at IS NULL",
                (admin["id"],),
            ).fetchone()[0]
            passkeys_count = db.execute(
                "SELECT COUNT(*) FROM admin_passkeys WHERE uid=?",
                (admin["id"],),
            ).fetchone()[0]
            last_login = db.execute(
                """SELECT created_at, ip_address, browser, os, auth_method
                   FROM admin_security_logs
                   WHERE uid=? AND event_type='login_success' AND success=1
                   ORDER BY id DESC LIMIT 1""",
                (admin["id"],),
            ).fetchone()
            passkeys = db.execute(
                "SELECT id, name, created_at, last_used_at FROM admin_passkeys WHERE uid=? ORDER BY id DESC",
                (admin["id"],),
            ).fetchall()
        return {
            "totp_enabled": bool(mfa and mfa[0] == 1),
            "authenticator": "Google Authenticator" if (mfa and mfa[0] == 1) else "Not configured",
            "enrolled_at": mfa[1] if mfa else None,
            "enrolled_at_ist": format_ist(mfa[1]) if (mfa and mfa[1]) else None,
            "recovery_generated_at_ist": format_ist(mfa[2]) if (mfa and mfa[2]) else None,
            "active_sessions": active_sessions,
            "recovery_codes_remaining": recovery_remaining,
            "passkeys_count": passkeys_count,
            "passkeys": [
                {
                    "id": pid,
                    "name": pname,
                    "created_at": pcreated,
                    "created_at_ist": format_ist(pcreated),
                    "last_used_at": plast,
                    "last_used_at_ist": format_ist(plast) if plast else None,
                }
                for pid, pname, pcreated, plast in passkeys
            ],
            "last_successful_login": {
                "timestamp": last_login[0],
                "time_ist": format_ist(last_login[0]),
                "ip_address": last_login[1],
                "browser": last_login[2],
                "os": last_login[3],
                "auth_method": last_login[4],
            } if last_login else None,
            "session_expires_at": admin["session_expires_at"],
            "session_absolute_expires_at": admin["session_absolute_expires_at"],
            "strong_auth_at": admin["strong_auth_at"],
            "recent_auth_valid": (now - admin.get("strong_auth_at", 0)) <= RECENT_AUTH_WINDOW,
        }

    @router.get("/api/admin/security/sessions")
    def list_sessions(request: Request):
        admin = get_admin_user(request)
        now = int(time.time())
        cur_hash = admin["session_token_hash"]
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT token, created_at, last_activity, expires, ip_address, browser, os, device_type, auth_method
                   FROM sessions
                   WHERE user_id=? AND expires>? AND (absolute_expires=0 OR absolute_expires>?)
                   ORDER BY last_activity DESC""",
                (admin["id"], now, now),
            ).fetchall()
        return {
            "sessions": [
                {
                    "session_id": tok[:16],
                    "is_current": secrets.compare_digest(tok, cur_hash),
                    "created_at_ist": format_ist(created_at) if created_at else "Unknown",
                    "last_activity": last_activity,
                    "last_activity_ist": format_ist(last_activity) if last_activity else "Unknown",
                    "expires_ist": format_ist(expires),
                    "ip_address": ip_address or "Unknown",
                    "browser": browser or "Unknown",
                    "os": os_name or "Unknown",
                    "device_type": device_type or "Desktop",
                    "auth_method": auth_method or "password",
                }
                for tok, created_at, last_activity, expires, ip_address, browser, os_name, device_type, auth_method in rows
            ]
        }

    @router.post("/api/admin/security/sessions/revoke")
    def revoke_sessions(data: RevokeSessionRequest, request: Request, response: Response):
        admin = get_admin_user(request)
        cur_hash = admin["session_token_hash"]
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())

        if data.mode in ("others", "all"):
            _require_recent_strong_auth(admin)

        with closing(connect()) as db, db:
            if data.mode == "all":
                db.execute("DELETE FROM sessions WHERE user_id=?", (admin["id"],))
                response.delete_cookie(COOKIE_NAME)
                response.delete_cookie(CSRF_COOKIE)
                log_security_event(
                    db, uid=admin["id"], event_type="session_revoked", success=True,
                    auth_method="session", ip=ip, ua=ua, details="Logged out all administrator devices."
                )
                return {"ok": True, "logged_out_current": True}

            if data.mode == "others":
                cur = db.execute("DELETE FROM sessions WHERE user_id=? AND token!=?", (admin["id"], cur_hash))
                log_security_event(
                    db, uid=admin["id"], event_type="session_revoked", success=True,
                    auth_method="session", ip=ip, ua=ua, details=f"Logged out {cur.rowcount} other session(s)."
                )
                return {"ok": True, "revoked": cur.rowcount, "logged_out_current": False}

            if data.mode == "single" and data.session_id:
                rows = db.execute("SELECT token FROM sessions WHERE user_id=?", (admin["id"],)).fetchall()
                target = next((t for (t,) in rows if t.startswith(data.session_id)), None)
                if not target:
                    raise HTTPException(404, "Session not found.")
                if not secrets.compare_digest(target, cur_hash):
                    _require_recent_strong_auth(admin)
                db.execute("DELETE FROM sessions WHERE token=?", (target,))
                logged_out_current = secrets.compare_digest(target, cur_hash)
                if logged_out_current:
                    response.delete_cookie(COOKIE_NAME)
                    response.delete_cookie(CSRF_COOKIE)
                log_security_event(
                    db, uid=admin["id"], event_type="session_revoked", success=True,
                    auth_method="session", ip=ip, ua=ua, details="Revoked selected administrator session."
                )
                return {"ok": True, "logged_out_current": logged_out_current}

        raise HTTPException(422, "Invalid session revocation request.")

    @router.get("/api/admin/security/history")
    def security_history(request: Request):
        admin = get_admin_user(request)
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT id, event_type, success, auth_method, ip_address, browser, os, device_type, details, created_at
                   FROM admin_security_logs WHERE uid=? ORDER BY id DESC LIMIT 100""",
                (admin["id"],),
            ).fetchall()
        return {
            "events": [
                {
                    "id": eid,
                    "event_type": event_type,
                    "success": bool(success),
                    "auth_method": auth_method,
                    "ip_address": ip_address,
                    "browser": browser,
                    "os": os_name,
                    "device_type": device_type,
                    "details": details,
                    "timestamp": created_at,
                    "date_ist": datetime.fromtimestamp(created_at, tz=INDIA_TZ).strftime("%d %b %Y"),
                    "time_ist": datetime.fromtimestamp(created_at, tz=INDIA_TZ).strftime("%I:%M:%S %p IST"),
                }
                for eid, event_type, success, auth_method, ip_address, browser, os_name, device_type, details, created_at in rows
            ]
        }

    @router.post("/api/admin/security/recovery-codes/regenerate")
    def regenerate_recovery_codes(data: RegenerateRecoveryRequest, request: Request):
        admin = get_admin_user(request)
        _require_recent_strong_auth(admin)
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            urow = db.execute("SELECT salt, hash FROM users WHERE id=?", (admin["id"],)).fetchone()
            if not urow or not secrets.compare_digest(password_hash(data.password, urow[0]), urow[1]):
                raise HTTPException(401, "Administrator password is incorrect.")
            mfa = db.execute("SELECT totp_enabled FROM admin_mfa WHERE uid=?", (admin["id"],)).fetchone()
            if not mfa or mfa[0] != 1:
                raise HTTPException(400, "Enable two-factor authentication first.")
            codes = _generate_recovery_codes(db, admin["id"])
            browser, os_name, _ = parse_user_agent(ua)
            log_security_event(
                db, uid=admin["id"], event_type="recovery_regenerated", success=True,
                auth_method="session", ip=ip, ua=ua, details="Regenerated 10 emergency recovery codes; old codes invalidated."
            )
            notify_admin_security(
                db, uid=admin["id"], event_type="Security setting changes", status="Recovery codes regenerated",
                ip=ip, browser=browser, os_name=os_name, dedup_key=f"sec:rcregen:{now}",
                email_subject="LeetApptitude Security Alert: Recovery Codes Regenerated",
            )
        return {"recovery_codes": codes}

    @router.post("/api/admin/security/password")
    def change_admin_password(data: ChangeAdminPasswordRequest, request: Request):
        admin = get_admin_user(request)
        ip = client_ip(request)
        ua = request.headers.get("user-agent", "")
        now = int(time.time())
        code = "".join(ch for ch in data.totp_code if ch.isdigit())

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            check_admin_rate_limit(db, "otp", ip, ADMIN_EMAIL)
            urow = db.execute("SELECT salt, hash FROM users WHERE id=?", (admin["id"],)).fetchone()
            if not urow or not secrets.compare_digest(password_hash(data.current_password, urow[0]), urow[1]):
                record_admin_failure(db, "otp", ip, ADMIN_EMAIL, uid=admin["id"], ua=ua)
                db.commit()
                raise HTTPException(401, "Current administrator password is incorrect.")

            mfa = db.execute("SELECT totp_secret_enc, totp_enabled, last_totp_step FROM admin_mfa WHERE uid=?", (admin["id"],)).fetchone()
            if not mfa or mfa[1] != 1:
                raise HTTPException(400, "Two-factor authentication must be enabled before changing password.")

            totp = pyotp.TOTP(decrypt_secret(mfa[0]), interval=30)
            current_step = int(now // 30)
            matched_step = next(
                (current_step + off for off in (0, -1, 1) if len(code) == 6 and secrets.compare_digest(totp.at((current_step + off) * 30), code)),
                None,
            )
            if matched_step is None or matched_step <= mfa[2]:
                record_admin_failure(db, "otp", ip, ADMIN_EMAIL, uid=admin["id"], ua=ua)
                db.commit()
                raise HTTPException(401, "Invalid or already-used 6-digit authenticator code.")

            new_salt = secrets.token_bytes(16)
            new_hash = password_hash(data.new_password, new_salt)
            db.execute("UPDATE users SET salt=?, hash=? WHERE id=?", (new_salt, new_hash, admin["id"]))
            db.execute("UPDATE admin_mfa SET last_totp_step=?, updated_at=? WHERE uid=?", (matched_step, now, admin["id"]))
            # Revoke all other sessions when password changes
            db.execute("DELETE FROM sessions WHERE user_id=? AND token!=?", (admin["id"], admin["session_token_hash"]))
            clear_admin_failures(db, "otp", ip, ADMIN_EMAIL)

            browser, os_name, _ = parse_user_agent(ua)
            log_security_event(
                db, uid=admin["id"], event_type="password_changed", success=True,
                auth_method="password+totp", ip=ip, ua=ua, details="Administrator password updated; other sessions revoked."
            )
            notify_admin_security(
                db, uid=admin["id"], event_type="Password changed", status="Success",
                ip=ip, browser=browser, os_name=os_name, dedup_key=f"sec:pwchg:{now}",
                email_subject="LeetApptitude Security Alert: Administrator Password Changed",
            )
        return {"ok": True}

    app.include_router(router)
