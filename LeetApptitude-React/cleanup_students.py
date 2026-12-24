import argparse
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ADMIN_EMAIL = "thirumalaikumarc.9489@gmail.com"


def resolve_db_path() -> Path:
    raw = os.environ.get("LEET_DB", "").strip()
    path = Path(raw) if raw else ROOT / "accounts.sqlite3"
    return path.resolve()


def existing_tables(db: sqlite3.Connection) -> set[str]:
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def verify_admin(db: sqlite3.Connection) -> tuple[int, str, bytes]:
    admins = db.execute(
        """SELECT u.id, u.email, u.hash
           FROM users u JOIN administrators a ON a.uid = u.id"""
    ).fetchall()
    if len(admins) != 1:
        raise SystemExit(
            f"Ambiguous administrator state: expected 1 administrator, found {len(admins)}. Stopping."
        )
    uid, email, pwd_hash = admins[0]
    if email.lower() != ADMIN_EMAIL:
        raise SystemExit(
            f"Administrator email mismatch: expected {ADMIN_EMAIL}, found {email}. Stopping."
        )
    return uid, email, pwd_hash


def collect_counts(db: sqlite3.Connection, admin_uid: int, admin_email: str) -> dict[str, int]:
    tables = existing_tables(db)
    counts: dict[str, int] = {}

    if "users" in tables:
        counts["users"] = db.execute("SELECT COUNT(*) FROM users WHERE id != ?", (admin_uid,)).fetchone()[0]
    if "sessions" in tables:
        counts["sessions"] = db.execute("SELECT COUNT(*) FROM sessions WHERE user_id != ?", (admin_uid,)).fetchone()[0]

    for tbl in ("mastery", "runs", "misses", "daily_answers", "fire_solves", "fire_days", "learn_solves", "weekly_entries"):
        if tbl in tables:
            counts[tbl] = db.execute(f"SELECT COUNT(*) FROM {tbl} WHERE uid != ?", (admin_uid,)).fetchone()[0]

    if "feedback_replies" in tables:
        counts["feedback_replies"] = db.execute(
            """SELECT COUNT(*) FROM feedback_replies
               WHERE uid != ? OR feedback_id IN (SELECT id FROM feedback WHERE uid != ?)""",
            (admin_uid, admin_uid),
        ).fetchone()[0]
    if "feedback" in tables:
        counts["feedback"] = db.execute("SELECT COUNT(*) FROM feedback WHERE uid != ?", (admin_uid,)).fetchone()[0]
    if "notifications" in tables:
        counts["notifications"] = db.execute(
            """SELECT COUNT(*) FROM notifications
               WHERE uid != ? OR feedback_id IN (SELECT id FROM feedback WHERE uid != ?)""",
            (admin_uid, admin_uid),
        ).fetchone()[0]
    if "otp_challenges" in tables:
        counts["otp_challenges"] = db.execute("SELECT COUNT(*) FROM otp_challenges").fetchone()[0]
    if "mail_jobs" in tables:
        counts["mail_jobs"] = db.execute(
            "SELECT COUNT(*) FROM mail_jobs WHERE lower(recipient) != ?",
            (admin_email.lower(),),
        ).fetchone()[0]

    return counts


def create_backup(db_path: Path, backup_dir: Path) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = backup_dir / f"{db_path.stem}-backup-{stamp}{db_path.suffix}"
    with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(dest)) as dst:
        src.backup(dst)
    return dest


def apply_cleanup(db: sqlite3.Connection, admin_uid: int, admin_email: str) -> None:
    tables = existing_tables(db)
    db.execute("BEGIN IMMEDIATE")
    if "notifications" in tables:
        db.execute(
            """DELETE FROM notifications
               WHERE uid != ? OR feedback_id IN (SELECT id FROM feedback WHERE uid != ?)""",
            (admin_uid, admin_uid),
        )
    if "feedback_replies" in tables:
        db.execute(
            """DELETE FROM feedback_replies
               WHERE uid != ? OR feedback_id IN (SELECT id FROM feedback WHERE uid != ?)""",
            (admin_uid, admin_uid),
        )
    if "feedback" in tables:
        db.execute("DELETE FROM feedback WHERE uid != ?", (admin_uid,))
    if "sessions" in tables:
        db.execute("DELETE FROM sessions WHERE user_id != ?", (admin_uid,))

    for tbl in ("mastery", "runs", "misses", "daily_answers", "fire_solves", "fire_days", "learn_solves", "weekly_entries"):
        if tbl in tables:
            db.execute(f"DELETE FROM {tbl} WHERE uid != ?", (admin_uid,))

    if "otp_challenges" in tables:
        db.execute("DELETE FROM otp_challenges")
    if "mail_jobs" in tables:
        db.execute("DELETE FROM mail_jobs WHERE lower(recipient) != ?", (admin_email.lower(),))
    if "users" in tables:
        db.execute("DELETE FROM users WHERE id != ?", (admin_uid,))
    db.commit()


def main():
    parser = argparse.ArgumentParser(description="One-time cleanup of non-admin LeetApptitude student accounts.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Inspect and print counts without modifying the database (default).")
    mode.add_argument("--apply", action="store_true", help="Create a backup and delete all non-admin student accounts and records.")
    parser.add_argument("--yes", action="store_true", help="Skip interactive confirmation prompt when using --apply.")
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=Path.home() / "LeetApptitude-backups",
        help="Directory outside the project for the pre-cleanup SQLite backup.",
    )
    args = parser.parse_args()

    db_path = resolve_db_path()
    if not db_path.is_file():
        raise SystemExit(f"Database file not found: {db_path}")

    with closing(sqlite3.connect(db_path, timeout=10)) as db:
        admin_uid, admin_email, admin_hash_before = verify_admin(db)
        counts = collect_counts(db, admin_uid, admin_email)

        print(f"Database path : {db_path}")
        print(f"Preserved admin: id={admin_uid}, email={admin_email}")
        print("Records to remove:")
        for tbl, cnt in counts.items():
            print(f"  - {tbl}: {cnt}")

        if not args.apply:
            print("\nDry run complete. No changes were made.")
            return

        if not args.yes:
            confirm = input("\nType CLEANUP to back up and delete all non-admin accounts: ").strip()
            if confirm != "CLEANUP":
                raise SystemExit("Aborted. No changes were made.")

        backup_path = create_backup(db_path, args.backup_dir.resolve())
        print(f"\nBackup created : {backup_path}")
        apply_cleanup(db, admin_uid, admin_email)

        # Post-cleanup verification
        remaining_users = db.execute("SELECT id, email, hash FROM users").fetchall()
        remaining_admins = db.execute("SELECT uid FROM administrators").fetchall()
        assert remaining_users == [(admin_uid, admin_email, admin_hash_before)], "Admin account verification failed!"
        assert remaining_admins == [(admin_uid,)], "Administrator role verification failed!"
        print("Cleanup applied and verified: only the preserved admin account remains.")


if __name__ == "__main__":
    main()
