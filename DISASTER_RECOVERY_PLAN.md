# LeetApptitude — Disaster Recovery Plan

> **Objective:** Protect all student accounts, progress history, Weekly Challenge rankings, certificates, AI explanations, and admin security configurations against data loss, corruption, bad deploys, or provider outages.
> **Note:** Exact RPO/RTO values below are **target design goals** to be validated during real restore drills in Phase 9.

---

## 1. Recovery Objectives (Target Goals — To Be Validated)

| Scenario | Target RPO | Target RTO | Primary Mechanism |
|---|---|---|---|
| Bad application release | 0 (no data loss) | Minutes | Instant container rollback / Vercel deployment rollback |
| Database corruption / accidental delete | ≤ 5–15 min (PITR) | < 1 hour | Managed PostgreSQL Point-in-Time Recovery + encrypted off-host backups |
| Complete region/host loss | ≤ 24 hours (or PITR) | Hours | Restore latest encrypted backup from S3/R2 to fresh DB + redeploy from IaC/CI |
| Redis loss | 0 for persistent data | Minutes | Redis is ephemeral cache/pub-sub; PostgreSQL holds all canonical state |
| MFA master key loss | **Prevent via secret manager** | N/A | Encrypted key escrow in cloud KMS / offline password manager backup (loss forces admin MFA re-enrollment) |

---

## 2. Automated Backup Strategy

1. **PostgreSQL Automated Backups:**
   - Managed continuous WAL archiving / PITR (7–30 day retention).
   - Daily logical `pg_dump --format=custom` uploaded by the worker to **encrypted, versioned S3/R2 Object Storage** with SHA-256 checksum recorded in `backup_history`.
   - Separate retention tiers: 14 daily, 8 weekly, 6 monthly snapshots.
2. **Pre-Migration / Pre-Release Snapshots:** Mandatory automated snapshot immediately before any production schema migration or cutover (including the Phase 5 SQLite → PostgreSQL migration).
3. **Existing SQLite Safeguard:** During transition, preserve the original `accounts.sqlite3`, `.mfa_master.key`, and `.env` in encrypted offline storage.
4. **Object Storage Versioning:** Enabled for certificate PDFs and backup archives to prevent accidental overwrite/deletion.

---

## 3. Isolated Restore Verification Drill

Never trust an untested backup. Run monthly (automated in staging + manual sign-off):
1. Download latest encrypted backup from S3/R2 to an **isolated temporary database**.
2. Verify SHA-256 checksum matches `backup_history`.
3. Restore backup (`pg_restore` / isolated SQLite `PRAGMA integrity_check`).
4. Run `scripts/verify_migration.py`-style integrity checks:
   - Table count and row counts for `users`, `question_attempts`, `weekly_entries`, `battle_results`, `certificates`, `admin_mfa`, `admin_passkeys`, `ai_explanations`.
   - Confirm application boots against the restored DB and `/readyz` succeeds.
5. Record drill timestamp, duration (actual RTO), and pass/fail result in `backup_history` / ops log.
6. Destroy temporary restore database.

---

## 4. Incident Response Runbooks

### 4.1 Bad Deployment Rollback
1. Revert FastAPI/worker container to previous immutable image tag.
2. Revert Vercel frontend deployment to previous production build.
3. Because migrations follow **expand-and-contract** (additive first, destructive only in later releases), rollbacks remain schema-safe.

### 4.2 Database Outage / Restore
1. Put maintenance banner on frontend (`503` retry-after).
2. Provision clean PostgreSQL instance (or PITR target timestamp prior to incident).
3. Restore latest verified backup, run integrity check script, update `DATABASE_URL` secret, restart API/worker pods.
4. Verify login, Learn, Mock Test, Weekly Challenge, Live Battle, and Admin MFA before lifting maintenance banner.

### 4.3 Redis Outage
- **Graceful degradation:** Rate limiters fall back safely (tighter local fallback or fail-closed on admin auth); AI tutor skips L1 Redis cache and reads PostgreSQL L2 directly; Leaderboard reads `leaderboard_snapshots` from PostgreSQL; Live Battle informs clients of temporary disconnect and preserves DB room state.

### 4.4 Compromised Admin Session / Key Rotation
1. Revoke all admin sessions via Security Center or CLI (`DELETE FROM sessions WHERE user_id IN (SELECT uid FROM administrators)`).
2. Rotate `LEET_MFA_MASTER_KEY` using a dual-key re-encryption script (decrypt with old key, encrypt `admin_mfa.totp_secret_enc` with new key).
3. Review `admin_security_logs` and `security_audit_logs` for unauthorized actions.
