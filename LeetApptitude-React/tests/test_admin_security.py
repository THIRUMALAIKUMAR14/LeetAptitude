import base64
import hashlib
import json
import os
import secrets
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

import cbor2
import pyotp
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import admin_security
import server
import setup_admin

TEST_ADMIN_PW = "TestAdmin#Secure2026!"
TEST_STUDENT_EMAIL = "student.test@example.com"
TEST_STUDENT_PW = "StudentPass#2026!"


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


@pytest.fixture()
def env_app(tmp_path, monkeypatch):
    db_file = tmp_path / "isolated_test.sqlite3"
    master_key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("LEET_DB", str(db_file))
    monkeypatch.setenv("LEET_MFA_MASTER_KEY", master_key)
    monkeypatch.setenv("LEET_TESTING", "1")
    monkeypatch.setenv("LEET_RP_ID", "testserver")
    monkeypatch.setenv("LEET_RP_ORIGIN", "http://testserver")

    with closing(server.connect()) as db, db:
        server.ensure_schema(db)
        # Provision synthetic admin & synthetic student
        setup_admin.provision(TEST_ADMIN_PW)
        s_salt = secrets.token_bytes(16)
        db.execute(
            "INSERT INTO users(email, salt, hash, name, email_verified) VALUES(?,?,?,?,1)",
            (TEST_STUDENT_EMAIL, s_salt, server.password_hash(TEST_STUDENT_PW, s_salt), "Test Student"),
        )

    client = TestClient(server.app, base_url="http://testserver")
    return client, db_file


def _enroll_admin(client: TestClient, db_file: Path):
    with closing(sqlite3.connect(db_file)) as db, db:
        uid = db.execute("SELECT id FROM users WHERE email=?", (server.ADMIN,)).fetchone()[0]
        enroll_tok = admin_security.create_enrollment_token(db, uid)

    r1 = client.post(
        "/api/admin/mfa/enroll/start",
        json={"email": server.ADMIN, "password": TEST_ADMIN_PW, "enrollment_token": enroll_tok},
    )
    assert r1.status_code == 200, r1.text
    data = r1.json()
    assert data["issuer"] == "LeetApptitude"
    assert data["account"] == server.ADMIN
    assert data["qr_data_url"].startswith("data:image/png;base64,")

    totp = pyotp.TOTP(data["manual_key"], interval=30)
    r2 = client.post(
        "/api/admin/mfa/enroll/verify",
        json={"enroll_challenge": data["enroll_challenge"], "code": totp.now()},
    )
    assert r2.status_code == 200, r2.text
    res = r2.json()
    assert res["user"]["admin"] is True
    assert len(res["recovery_codes"]) == 10
    return data["manual_key"], res["recovery_codes"]


def _csrf_headers(client: TestClient) -> dict[str, str]:
    csrf = client.cookies.get("leet_csrf", "")
    return {"X-CSRF-Token": csrf} if csrf else {}


def test_enrollment_requires_local_token_and_blocks_reenrollment(env_app):
    client, db_file = env_app
    # Attacker knowing only password cannot enroll without valid local token
    bad = client.post(
        "/api/admin/mfa/enroll/start",
        json={"email": server.ADMIN, "password": TEST_ADMIN_PW, "enrollment_token": "forged-token-12345"},
    )
    assert bad.status_code == 403

    # Password login before enrollment does not grant session
    pre = client.post("/api/login", json={"email": server.ADMIN, "password": TEST_ADMIN_PW})
    assert pre.status_code == 200
    assert pre.json().get("mfa_enrollment_required") is True
    assert client.get("/api/admin/security/overview").status_code == 401

    secret, _ = _enroll_admin(client, db_file)

    # Unauthorized re-enrollment is blocked
    with closing(sqlite3.connect(db_file)) as db, db:
        uid = db.execute("SELECT id FROM users WHERE email=?", (server.ADMIN,)).fetchone()[0]
        tok2 = admin_security.create_enrollment_token(db, uid)
    re_enroll = client.post(
        "/api/admin/mfa/enroll/start",
        json={"email": server.ADMIN, "password": TEST_ADMIN_PW, "enrollment_token": tok2},
    )
    assert re_enroll.status_code == 403

    # Verify TOTP secret is encrypted at rest in DB (plaintext secret does not appear)
    with closing(sqlite3.connect(db_file)) as db:
        enc = db.execute("SELECT totp_secret_enc FROM admin_mfa").fetchone()[0]
    assert secret not in enc


def test_login_totp_valid_invalid_expired_and_replay(env_app, monkeypatch):
    client, db_file = env_app
    secret, _ = _enroll_admin(client, db_file)
    client.post("/api/logout")

    # Step 1: password only -> mfa_required, no session issued
    r = client.post("/api/login", json={"email": server.ADMIN, "password": TEST_ADMIN_PW})
    assert r.status_code == 200
    body = r.json()
    assert body["mfa_required"] is True
    ch = body["challenge_token"]
    assert client.get("/api/admin/security/overview").status_code == 401

    # Wrong OTP
    wrong = client.post("/api/admin/mfa/verify", json={"challenge_token": ch, "code": "000000"})
    assert wrong.status_code == 401

    # Expired OTP (3 minutes ago)
    totp = pyotp.TOTP(secret, interval=30)
    old_code = totp.at(int(time.time()) - 180)
    expired = client.post("/api/admin/mfa/verify", json={"challenge_token": ch, "code": old_code})
    assert expired.status_code == 401

    # Valid OTP (use a future step > enrollment step so it's not blocked by enrollment step)
    future_ts = int(time.time()) + 60
    monkeypatch.setattr(admin_security.time, "time", lambda: float(future_ts))
    monkeypatch.setattr(server.time, "time", lambda: float(future_ts))
    valid_code = totp.at(future_ts)
    ok = client.post("/api/admin/mfa/verify", json={"challenge_token": ch, "code": valid_code})
    assert ok.status_code == 200, ok.text
    assert ok.json()["admin"] is True

    # Replay same TOTP code on a new login challenge in same 30s window
    client.post("/api/logout")
    r2 = client.post("/api/login", json={"email": server.ADMIN, "password": TEST_ADMIN_PW})
    ch2 = r2.json()["challenge_token"]
    replay = client.post("/api/admin/mfa/verify", json={"challenge_token": ch2, "code": valid_code})
    assert replay.status_code == 401
    assert "already been used" in replay.json()["detail"].lower()


def test_rate_limiting_and_challenge_expiration(env_app, monkeypatch):
    client, db_file = env_app
    _enroll_admin(client, db_file)
    client.post("/api/logout")

    # 5 invalid password attempts -> 429 cooldown
    for _ in range(5):
        res = client.post("/api/login", json={"email": server.ADMIN, "password": "WrongPassword123!"})
        assert res.status_code == 401
    locked = client.post("/api/login", json={"email": server.ADMIN, "password": TEST_ADMIN_PW})
    assert locked.status_code == 429

    # Persistence check: clear only by advancing time past 15-minute cooldown
    future = int(time.time()) + 905
    monkeypatch.setattr(admin_security.time, "time", lambda: float(future))
    monkeypatch.setattr(server.time, "time", lambda: float(future))

    ok = client.post("/api/login", json={"email": server.ADMIN, "password": TEST_ADMIN_PW})
    assert ok.status_code == 200
    ch = ok.json()["challenge_token"]

    # Challenge expiration after 5 minutes
    way_later = future + 360
    monkeypatch.setattr(admin_security.time, "time", lambda: float(way_later))
    monkeypatch.setattr(server.time, "time", lambda: float(way_later))
    exp = client.post("/api/admin/mfa/verify", json={"challenge_token": ch, "code": "123456"})
    assert exp.status_code == 410


def test_recovery_codes_single_use_and_notifications(env_app):
    client, db_file = env_app
    _, codes = _enroll_admin(client, db_file)
    client.post("/api/logout")

    r = client.post("/api/login", json={"email": server.ADMIN, "password": TEST_ADMIN_PW})
    ch = r.json()["challenge_token"]

    # Recovery requires password + valid recovery code
    rc_ok = client.post(
        "/api/admin/mfa/recovery",
        json={"challenge_token": ch, "password": TEST_ADMIN_PW, "recovery_code": codes[0]},
    )
    assert rc_ok.status_code == 200, rc_ok.text
    assert rc_ok.json()["recovery_codes_remaining"] == 9

    # Check security notifications were created
    notifs = client.get("/api/notifications").json()["items"]
    sec_notifs = [n for n in notifs if n["kind"] == "security"]
    assert len(sec_notifs) >= 2
    assert any("IST" in (n.get("meta", {}).get("time_ist", "")) for n in sec_notifs)

    # Reuse same recovery code -> rejected
    client.post("/api/logout")
    r2 = client.post("/api/login", json={"email": server.ADMIN, "password": TEST_ADMIN_PW})
    ch2 = r2.json()["challenge_token"]
    rc_reuse = client.post(
        "/api/admin/mfa/recovery",
        json={"challenge_token": ch2, "password": TEST_ADMIN_PW, "recovery_code": codes[0]},
    )
    assert rc_reuse.status_code == 401


def test_inactivity_timeout_polling_and_session_revocation(env_app, monkeypatch):
    client, db_file = env_app
    _enroll_admin(client, db_file)

    t0 = int(time.time())
    # Polling /api/notifications or /api/admin/security/session-status must NOT extend expires
    before = client.get("/api/admin/security/session-status").json()["expires_at"]
    monkeypatch.setattr(server.time, "time", lambda: float(t0 + 100))
    monkeypatch.setattr(admin_security.time, "time", lambda: float(t0 + 100))
    assert client.get("/api/notifications").status_code == 200
    after_poll = client.get("/api/admin/security/session-status").json()["expires_at"]
    assert after_poll == before

    # Advance past 15-minute inactivity timeout -> automatically expired on backend
    monkeypatch.setattr(server.time, "time", lambda: float(before + 5))
    monkeypatch.setattr(admin_security.time, "time", lambda: float(before + 5))
    assert client.get("/api/admin/security/overview").status_code == 401

    # Re-login and test session revocation
    monkeypatch.setattr(server.time, "time", lambda: float(t0 + 1000))
    monkeypatch.setattr(admin_security.time, "time", lambda: float(t0 + 1000))
    secret_row = sqlite3.connect(db_file).execute("SELECT totp_secret_enc FROM admin_mfa").fetchone()[0]
    secret = admin_security.decrypt_secret(secret_row)
    r = client.post("/api/login", json={"email": server.ADMIN, "password": TEST_ADMIN_PW})
    ch = r.json()["challenge_token"]
    v = client.post(
        "/api/admin/mfa/verify",
        json={"challenge_token": ch, "code": pyotp.TOTP(secret).at(t0 + 1000)},
    )
    assert v.status_code == 200

    rev = client.post(
        "/api/admin/security/sessions/revoke",
        json={"mode": "all"},
        headers=_csrf_headers(client),
    )
    assert rev.status_code == 200
    assert client.get("/api/admin/security/overview").status_code == 401


def test_student_cannot_access_admin_and_student_login_preserved(env_app):
    client, db_file = env_app
    _enroll_admin(client, db_file)
    client.post("/api/logout")

    s_login = client.post("/api/login", json={"email": TEST_STUDENT_EMAIL, "password": TEST_STUDENT_PW})
    assert s_login.status_code == 200
    assert s_login.json()["admin"] is False
    assert client.get("/api/me").status_code == 200

    # Student blocked from all admin endpoints
    assert client.get("/api/admin/feedback").status_code == 403
    assert client.get("/api/admin/security/overview").status_code == 403
    assert client.get("/api/admin/security/history").status_code == 403
    assert client.post("/api/admin/security/sessions/revoke", json={"mode": "all"}).status_code == 403


def test_webauthn_passkey_registration_and_login(env_app):
    client, db_file = env_app
    _enroll_admin(client, db_file)

    # Generate an EC P-256 keypair simulating a hardware authenticator / Windows Hello
    priv_key = ec.generate_private_key(ec.SECP256R1())
    pub_nums = priv_key.public_key().public_numbers()
    cose_key = cbor2.dumps({
        1: 2,   # EC2
        3: -7,  # ES256
        -1: 1,  # P-256
        -2: pub_nums.x.to_bytes(32, "big"),
        -3: pub_nums.y.to_bytes(32, "big"),
    })
    cred_id = secrets.token_bytes(32)

    reg_opts_res = client.post(
        "/api/admin/passkeys/register/options",
        json={},
        headers=_csrf_headers(client),
    )
    assert reg_opts_res.status_code == 200, reg_opts_res.text
    reg_ch_tok = reg_opts_res.json()["challenge_token"]
    reg_opts = reg_opts_res.json()["options"]

    client_data_reg = json.dumps({
        "type": "webauthn.create",
        "challenge": reg_opts["challenge"],
        "origin": "http://testserver",
        "crossOrigin": False,
    }).encode("utf-8")
    rp_id_hash = hashlib.sha256(b"testserver").digest()
    flags_attested = bytes([0x45])  # UP (0x01) + UV (0x04) + AT (0x40)
    sign_count = (1).to_bytes(4, "big")
    aaguid = bytes(16)
    cred_len = len(cred_id).to_bytes(2, "big")
    auth_data = rp_id_hash + flags_attested + sign_count + aaguid + cred_len + cred_id + cose_key
    att_obj = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})

    reg_verify = client.post(
        "/api/admin/passkeys/register/verify",
        json={
            "challenge_token": reg_ch_tok,
            "name": "Test YubiKey",
            "credential": {
                "id": _b64url(cred_id),
                "rawId": _b64url(cred_id),
                "type": "public-key",
                "response": {
                    "attestationObject": _b64url(att_obj),
                    "clientDataJSON": _b64url(client_data_reg),
                    "transports": ["internal"],
                },
            },
        },
        headers=_csrf_headers(client),
    )
    assert reg_verify.status_code == 201, reg_verify.text

    # Logout and sign in using the Passkey
    client.post("/api/logout")
    auth_opts_res = client.post("/api/admin/passkeys/login/options", json={"email": server.ADMIN})
    assert auth_opts_res.status_code == 200, auth_opts_res.text
    auth_ch_tok = auth_opts_res.json()["challenge_token"]
    auth_opts = auth_opts_res.json()["options"]

    client_data_auth = json.dumps({
        "type": "webauthn.get",
        "challenge": auth_opts["challenge"],
        "origin": "http://testserver",
        "crossOrigin": False,
    }).encode("utf-8")
    auth_data_get = rp_id_hash + bytes([0x05]) + (2).to_bytes(4, "big")  # UP + UV
    sig = priv_key.sign(auth_data_get + hashlib.sha256(client_data_auth).digest(), ec.ECDSA(hashes.SHA256()))

    auth_verify = client.post(
        "/api/admin/passkeys/login/verify",
        json={
            "challenge_token": auth_ch_tok,
            "credential": {
                "id": _b64url(cred_id),
                "rawId": _b64url(cred_id),
                "type": "public-key",
                "response": {
                    "authenticatorData": _b64url(auth_data_get),
                    "clientDataJSON": _b64url(client_data_auth),
                    "signature": _b64url(sig),
                    "userHandle": None,
                },
            },
        },
    )
    assert auth_verify.status_code == 200, auth_verify.text
    assert auth_verify.json()["admin"] is True


def test_setup_admin_password_reset_does_not_disable_2fa(env_app):
    client, db_file = env_app
    _enroll_admin(client, db_file)
    client.post("/api/logout")

    setup_admin.provision("NewResetAdminPass#2026!")
    with closing(sqlite3.connect(db_file)) as db:
        totp_enabled = db.execute("SELECT totp_enabled FROM admin_mfa").fetchone()[0]
    assert totp_enabled == 1

    # Logging in with new password still requires MFA
    res = client.post("/api/login", json={"email": server.ADMIN, "password": "NewResetAdminPass#2026!"})
    assert res.status_code == 200
    assert res.json().get("mfa_required") is True


def test_enrollment_clock_tolerance_and_leading_zero_preservation(env_app, monkeypatch):
    client, db_file = env_app
    with closing(sqlite3.connect(db_file)) as db, db:
        uid = db.execute("SELECT id FROM users WHERE email=?", (server.ADMIN,)).fetchone()[0]
        enroll_tok = admin_security.create_enrollment_token(db, uid)

    r1 = client.post(
        "/api/admin/mfa/enroll/start",
        json={"email": server.ADMIN, "password": TEST_ADMIN_PW, "enrollment_token": enroll_tok},
    )
    assert r1.status_code == 200
    data = r1.json()
    secret = data["manual_key"]
    totp = pyotp.TOTP(secret, digits=6, interval=30)

    # Find a timestamp whose TOTP starts with '0' to verify leading zeros are preserved
    base_ts = int(time.time())
    zero_ts = next(ts for ts in range(base_ts, base_ts + 3000, 30) if totp.at(ts).startswith("0"))
    zero_code = totp.at(zero_ts)
    assert len(zero_code) == 6 and zero_code.startswith("0")

    # Keep the chosen future timestamp inside the isolated test challenge's TTL window
    # without weakening CHALLENGE_TTL in production code.
    with closing(sqlite3.connect(db_file)) as db, db:
        db.execute(
            "UPDATE admin_auth_challenges SET expires_at=? WHERE id=?",
            (float(zero_ts + 300), admin_security.hash_token(data["enroll_challenge"])),
        )

    # Verify with +1 step clock tolerance (server is 30s ahead of authenticator)
    monkeypatch.setattr(admin_security.time, "time", lambda: float(zero_ts + 30))
    r2 = client.post(
        "/api/admin/mfa/enroll/verify",
        json={"enroll_challenge": data["enroll_challenge"], "code": zero_code},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["user"]["admin"] is True

