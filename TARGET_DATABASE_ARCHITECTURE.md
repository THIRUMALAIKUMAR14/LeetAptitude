# LeetApptitude — Target Database Architecture (Revised)

> **Status:** Revised pre-implementation specification — **awaiting explicit approval before modifying code.**
> **Target Engine:** PostgreSQL 16+ (staging & production) with SQLite WAL compatibility retained strictly for local dev/tests during transition.
> **Baseline:** 67 SQLite tables, 30 custom indexes, `journal_mode=delete`, `foreign_keys=0` (`CURRENT_DATABASE_DESIGN.md`).
> **Strict Rule:** Do **not** drop existing database tables or delete legacy data without separate explicit approval.

---

## 1. Read-Only SQLite Integrity & Orphan Scan (Verified Baseline)

Executed read-only (`file:accounts.sqlite3?mode=ro`) on `2026-12-28`:

| Check | Result |
|---|---|
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | **0 violations** |
| `sessions.user_id -> users.id` | 0 orphans |
| `administrators.uid -> users.id` | 0 orphans |
| `feedback.uid -> users.id` | 0 orphans |
| `feedback_replies.feedback_id -> feedback.id` | 0 orphans |
| `notifications.uid -> users.id` | 0 orphans |
| `mastery.uid -> users.id` | 0 orphans |
| `runs.uid -> users.id` | 0 orphans |
| `learn_solves.uid -> users.id` | 0 orphans |
| `fire_solves.uid -> users.id` | 0 orphans |
| `fire_days.uid -> users.id` | 0 orphans |
| `weekly_entries.uid -> users.id` | 0 orphans |
| `admin_mfa.uid -> users.id` | 0 orphans |
| `admin_passkeys.uid -> users.id` | 0 orphans |
| `admin_recovery_codes.uid -> users.id` | 0 orphans |
| `ai_feedback.uid -> users.id` | 0 orphans |
| `ai_reports.uid -> users.id` | 0 orphans |

**Operational Note:** The local workspace `accounts.sqlite3` is a fresh baseline copy (1 `users` row, 14 `achievements`, 12 `company_tracks`, 2 `schema_migrations`). **Mandatory Gate Before Enabling `PRAGMA foreign_keys = ON` on Any Production/Populated Copy:**
1. Create a verified backup using SQLite Online Backup API (`src_db.backup(dst_db)`) + SHA-256 checksum.
2. Run the read-only orphan scan script against the production copy.
3. If **any** violations exist, report them and get approval before reconciling — never silently delete orphan rows.

---

## 2. Exact SQLite → PostgreSQL Schema Verification Rule

Every existing table migrated to PostgreSQL **must** be generated/verified directly against live `PRAGMA table_info(<table>)` output from the actual SQLite schema — **never** from assumptions. Verified core type mappings from `CURRENT_DATABASE_DESIGN.md`:

| SQLite Table | Actual SQLite Columns & Types | PostgreSQL Mapping (Verified) |
|---|---|---|
| `users` | `id INTEGER PK`, `email TEXT UNIQUE`, `salt BLOB`, `hash BLOB`, `name TEXT`, `phone TEXT`, `phone_verified INTEGER`, `google_sub TEXT`, `firebase_uid TEXT`, `picture TEXT`, `auth_provider TEXT`, `email_verified INTEGER`, `status TEXT`, `suspended_at INTEGER` | `id BIGSERIAL PK`, `email TEXT UNIQUE NOT NULL`, `salt BYTEA NOT NULL`, `hash BYTEA NOT NULL`, `phone_verified BOOLEAN`, `email_verified BOOLEAN`, `suspended_at BIGINT` (or `TIMESTAMPTZ` after explicit dual-read conversion) |
| `sessions` | `token TEXT PK`, `user_id INTEGER`, `expires INTEGER`, `created_at INTEGER`, `last_activity INTEGER`, `absolute_expires INTEGER`, `ip_address TEXT`, `browser TEXT`, `os TEXT`, `device_type TEXT`, `user_agent TEXT`, `auth_method TEXT`, `strong_auth_at INTEGER`, `csrf_token TEXT` | Keep exact column names; `token TEXT PK`, `user_id BIGINT REFERENCES users(id) ON DELETE CASCADE`, epoch fields mapped consistently |
| `runs` | `uid INTEGER`, `id TEXT`, `signature TEXT`, `score INTEGER`, `day TEXT`, `receipt TEXT`, `PRIMARY KEY(uid, id)` | Preserve `id TEXT` (UUID string format stored in SQLite) — do **not** force cast until validated |
| `battle_answers` | `submitted_at REAL` | `DOUBLE PRECISION` (preserves sub-second precision for speed-bonus scoring) |
| `battle_rooms` | `id TEXT PK`, `room_code TEXT UNIQUE`, `question_started_at REAL` | `id TEXT PK`, `question_started_at DOUBLE PRECISION` |
| `certificates` | `id TEXT PK` (`LA-<12-hex>`), `uid INTEGER`, `cert_type TEXT`, `reference_key TEXT` | Preserve `id TEXT PK` (`LA-...` format) |
| `weekly_entries` | `week TEXT`, `uid INTEGER`, `answers TEXT`, `score INTEGER`, `finished INTEGER`, `PRIMARY KEY(week, uid)` | `answers JSONB` (validated JSON), `finished BOOLEAN` |

**Legacy Tables Preserved (No Drops Allowed):**
`mastery`, `runs`, `misses`, `daily_answers`, `fire_solves`, `fire_days`, `learn_solves`, `ai_cache`, `administrators` — all preserved intact alongside newer tables.

---

## 3. Phase 1 Database Changes (Additive Only — Zero Destructive Changes)

Phase 1 makes **only** safe, reversible, additive changes:
1. **Runtime PRAGMAs in `server.py:connect()`:**
   - `PRAGMA foreign_keys = ON` (after orphan scan passes!)
   - `PRAGMA journal_mode = WAL` (only when file-backed DB and not `:memory:`; safe revert via `PRAGMA journal_mode = DELETE`)
   - `PRAGMA busy_timeout = 10000`
2. **One additive column (via safe `ALTER TABLE ... ADD COLUMN` if absent):**
   - `users.role TEXT NOT NULL DEFAULT 'student'` — backfilled `'admin'` for every `uid` present in `administrators` (keeping `administrators` table untouched as source of truth during transition).
3. **11 additive `CREATE INDEX IF NOT EXISTS` statements** (zero table rewrites, zero data changes):
   - `idx_sessions_user_id ON sessions(user_id)`
   - `idx_sessions_expires ON sessions(expires)`
   - `idx_notifications_uid_read ON notifications(uid, read_at, id DESC)`
   - `idx_feedback_uid ON feedback(uid, id DESC)`
   - `idx_feedback_replies_fid ON feedback_replies(feedback_id, id ASC)`
   - `idx_battle_players_uid ON battle_players(uid, room_id)`
   - `idx_battle_results_winner ON battle_results(winner_uid)`
   - `idx_weekly_entries_uid ON weekly_entries(uid, week DESC)`
   - `idx_qa_uid_topic_cor_q ON question_attempts(uid, topic_id, is_correct, question_id)`
   - `idx_user_ach_uid_earned ON user_achievements(uid, earned_at DESC)`
   - `idx_fire_days_uid_day ON fire_days(uid, day)`

---

## 4. New Canonical Tables (Planned for Phases 2–3 Only — Not Phase 1)

- `topics` (39 rows seeded verbatim from `question_bank.py` / `src/bank.js`)
- `questions` (exact verbatim text, options, keys, formulas, chart SVGs, book solutions, SHA-256 content checksum; **keys never sent to clients before submit/reveal**)
- `mock_sessions` (server-authoritative timer, locked question list, server-side scoring)

---

## 5. Non-Destructive SQLite → PostgreSQL Migration Gate (Phase 5)

No migration runs directly in production. Mandatory sequence:
1. Encrypted, integrity-checked backup of production SQLite (`src_db.backup()` + SHA-256).
2. Staging schema creation verified against actual `PRAGMA table_info()` dump.
3. Idempotent ETL (`scripts/migrate_sqlite_to_pg.py`) in staging — sequences reset via `setval()`.
4. Automated parity report (`scripts/verify_migration.py`): exact row count match for all 67+ tables + deterministic SHA-256 content checksums for critical tables (`users`, `sessions`, `runs`, `mastery`, `learn_solves`, `weekly_entries`, `battle_results`, `certificates`, `ai_explanations`, `admin_mfa`, `admin_passkeys`).
5. Full pytest suite + manual regression tests against staging PostgreSQL.
6. Explicit rollback plan: keep untouched read-only SQLite snapshot for the full rollback window.
