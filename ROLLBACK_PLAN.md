# LeetApptitude — Rollback Plan (`ROLLBACK_PLAN.md`)

> Never overwrite or delete verified backups in `backups/`.

## 1. Application Rollback (Code / Container)
- **Container deployment:** Redeploy the previous known-good image tag (`api:<prev-sha>` / `worker:<prev-sha>`) and verify `GET /healthz` and `GET /readyz`.
- **Frontend static rollback:** Serve the previous verified build (local safety copy exists at `backups/pre-step26-dist/` for pre-cutover reference). Revalidate `index.html` (`Cache-Control: no-cache, must-revalidate`).

## 2. Feature-Flag Rollback (Zero-Downtime)
If a specific hardening feature causes an incident:
- Question bank source rollback: `LEET_BANK_SOURCE=legacy` (restores legacy file-backed reads).
- Bulk solution endpoint rollback (temporary emergency only): `LEET_DEPRECATE_BULK_SOLUTIONS=0`.
- Student CSRF emergency rollback (temporary only): `LEET_ENFORCE_STUDENT_CSRF=0`.
- CSP enforcement rollback (once enabled): revert header to `Content-Security-Policy-Report-Only`.

## 3. SQLite Database Rollback (Current Single-Node Setup)
Verified intact backups currently on disk in `backups/`:
- `pre-hardening-accounts.sqlite3` (`19,730,432` bytes, SHA-256 `afc4f850b9543065a31aad762aacc005896ff46a267e03b406d429d38f137289`)
- `pre-phase3-accounts.sqlite3` (`19,714,048` bytes, SHA-256 `c53ff40dfd77a777e4ef2860e19360fc6cd8eab54ff87cf00b9df70645e0bbf0`)
- `pre-step26-accounts.sqlite3` (`19,714,048` bytes, SHA-256 `c53ff40dfd77a777e4ef2860e19360fc6cd8eab54ff87cf00b9df70645e0bbf0`)
- `pre-phase2-accounts.sqlite3` (`675,840` bytes, SHA-256 `210260dec9eef8aa43daad0682977314eed6eee2ac0a46e412b27d6a2a14d53a`)
- `pre-phase1-accounts.sqlite3` (`630,784` bytes, SHA-256 `c330b7b4218a1a8ec0bef24bfa82ce217eb7c8de028c9b5bac253609e5c77ee8`)

Steps:
1. Stop the API process cleanly.
2. Copy (never move) the current `accounts.sqlite3` (+ `-wal`/`-shm` if present) to a timestamped incident backup.
3. Verify SHA-256 of the chosen backup in `backups/`.
4. Copy the backup into `LeetApptitude-React/accounts.sqlite3`, remove stale `-wal`/`-shm` files, and run `PRAGMA integrity_check` and `PRAGMA foreign_key_check`.
5. Restart the API and confirm `GET /readyz` returns `200`.

## 4. PostgreSQL Cutover Rollback (Future)
1. During staging/cutover, retain the read-only final SQLite snapshot.
2. On critical post-cutover failure, point `DATABASE_URL` back to the prior verified snapshot (or restore PostgreSQL PITR to the pre-migration timestamp).
3. Verify row counts, `users`, `topics` (`39`), `questions` (`5,532`), and student progress before reopening traffic.
