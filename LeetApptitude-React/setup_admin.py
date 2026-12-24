from getpass import getpass
import secrets
import sys
from contextlib import closing
from admin_security import create_enrollment_token, ensure_security_schema
from server import ADMIN, connect, password_hash


def provision(password):
    if not 12 <= len(password) <= 256:
        raise ValueError("Choose a strong administrator password between 12 and 256 characters.")
    salt = secrets.token_bytes(16)
    with closing(connect()) as db, db:
        ensure_security_schema(db)
        db.execute(
            """INSERT INTO users(email,salt,hash) VALUES(?,?,?)
               ON CONFLICT(email) DO UPDATE SET salt=excluded.salt, hash=excluded.hash""",
            (ADMIN, salt, password_hash(password, salt)),
        )
        uid = db.execute("SELECT id FROM users WHERE email=?", (ADMIN,)).fetchone()[0]
        # Revoke active sessions on password reset, but NEVER disable 2FA, recovery codes, or passkeys
        db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        db.execute("INSERT OR IGNORE INTO administrators VALUES(?)", (uid,))
        mfa = db.execute("SELECT totp_enabled FROM admin_mfa WHERE uid=?", (uid,)).fetchone()
        if not mfa or mfa[0] != 1:
            tok = create_enrollment_token(db, uid)
            print("\n2FA is not yet enabled. Single-use local enrollment authorization code (valid 30 min):")
            print(" ", tok)


def generate_enroll_token():
    with closing(connect()) as db, db:
        ensure_security_schema(db)
        row = db.execute("SELECT id FROM users WHERE email=?", (ADMIN,)).fetchone()
        if not row:
            raise SystemExit("Administrator account does not exist yet. Run setup_admin.py first.")
        uid = row[0]
        mfa = db.execute("SELECT totp_enabled FROM admin_mfa WHERE uid=?", (uid,)).fetchone()
        if mfa and mfa[0] == 1:
            raise SystemExit("Two-factor authentication is already enabled. Unauthorized re-enrollment is blocked.")
        tok = create_enrollment_token(db, uid)
        print("Single-use local enrollment authorization code (valid 30 minutes):")
        print(tok)


if __name__ == "__main__":
    if "--enroll-token" in sys.argv:
        generate_enroll_token()
    else:
        print("Set the LeetApptitude admin login password for", ADMIN)
        password = getpass("New application password (min 12 chars): ")
        if password != getpass("Confirm application password: "):
            raise SystemExit("Passwords do not match.")
        provision(password)
        print("Admin login ready.")
