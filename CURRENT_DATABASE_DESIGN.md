# LeetApptitude — Current Database Design

> **Engine:** SQLite 3 (`LeetApptitude-React/accounts.sqlite3`, configurable via `LEET_DB`)
> **Schema Footprint:** **67 tables**, **30 custom indexes**, `schema_migrations` at version **2**

---

## 1. Runtime PRAGMA Configuration (Verified)

Queried directly against `accounts.sqlite3` using a standard connection matching `server.py:94-95` (`sqlite3.connect(db_path(), timeout=10)`):

| PRAGMA | Current Value | Production Impact |
|---|---|---|
| `journal_mode` | `delete` | **Critical:** Every write locks the entire database file and blocks concurrent readers. Should be `WAL` for SQLite or migrated to PostgreSQL. |
| `foreign_keys` | `0` (OFF) | **Critical:** `PRAGMA foreign_keys = ON` is only executed in `migrations.py:164`, **never** in `connect()`. All `ON DELETE CASCADE` / `SET NULL` constraints are unenforced at runtime. |
| `synchronous` | `2` (FULL) | Safe durability, slowest write latency under `delete` journal mode. |
| `busy_timeout` | `5000` ms | Conflicts with `timeout=10` passed to `sqlite3.connect` (SQLite default shown on fresh connection without `connect()`). |
| `page_size` | `4096` bytes | Standard default. |

---

## 2. Schema Inventory by Domain (67 Tables)

### 2.1 Identity, Auth & Admin Security (11 tables)
| Table | PK / Unique | Purpose |
|---|---|---|
| `users` | `id` PK, `email` UNIQUE, partial unique `idx_users_firebase_uid` | Accounts (`salt`, `hash`, `name`, `phone`, `google_sub`, `firebase_uid`, `picture`, `auth_provider`, `email_verified`, `status`, `suspended_at`) |
| `administrators` | `uid` PK | Flag table identifying admin users |
| `sessions` | `token` (SHA-256 hash) PK | Student & admin sessions with device metadata, idle/absolute expiry, `strong_auth_at`, `csrf_token` |
| `link_challenges` | `id` PK | Temporary account-linking tokens between local password and Firebase accounts |
| `admin_mfa` | `uid` PK | Fernet-encrypted TOTP secret, enabled flag, `last_totp_step` (replay protection) |
| `admin_enrollment_tokens` | `token_hash` PK | One-time MFA bootstrap tokens |
| `admin_recovery_codes` | `id` PK | HMAC-SHA256 hashed backup recovery codes |
| `admin_auth_challenges` | `id` PK | Short-lived MFA/WebAuthn login & registration challenges |
| `admin_login_attempts` | `id` PK, UNIQUE(`scope`, `identifier`) | Persistent rate-limiting & lockout state for admin auth |
| `admin_security_logs` | `id` PK | Admin auth/security event log |
| `admin_passkeys` | `id` PK, `credential_id` UNIQUE | WebAuthn passkey public keys & sign counters |

### 2.2 Legacy Game & Progress Tables (7 tables)
| Table | PK | Notes |
|---|---|---|
| `mastery` | `(uid, q)` | Questions answered correctly in mock tests |
| `runs` | `(uid, id)` | Mock test submissions (`signature`, `score`, `day`, JSON `receipt`) |
| `misses` | `(uid, q)` | Legacy missed questions table (superseded by `mistake_notebook`) |
| `daily_answers` | `(uid, day, q)` | Legacy daily answer tracking |
| `fire_solves` | `(uid, day, q)` | Daily Fire 3-question solves |
| `fire_days` | `(uid, day)` | Days all 3 Daily Fire questions were completed |
| `learn_solves` | `(uid, q)` | Questions solved correctly in Learn mode |

### 2.3 Normalized Learning, Analytics & Revision Tables (9 tables)
| Table | PK / Unique | Notes |
|---|---|---|
| `question_attempts` | `id` AUTOINCREMENT | Append-only attempt log (`uid`, `question_id`, `topic_id`, `difficulty`, `source`, `selected_answer`, `is_correct`, `time_spent_ms`, `attempt_date`, `created_at`) |
| `daily_activity` | `(uid, activity_date)` | Daily rollups including JSON `topics_json` |
| `topic_progress` | `(uid, topic_id)` | Per-topic attempt/correct/unique-solved/time rollups |
| `streak_history` | `(uid, streak_date, source)` | Streak tracking table |
| `mistake_notebook` | `id` PK, UNIQUE(`uid`, `question_id`) | Auto-captured wrong answers with spaced repetition (`revision_stage`, `next_revision_at`) |
| `revision_schedule` | `id` PK | Scheduled spaced-repetition review records |
| `recommendation_history` | `id` PK | Log of recommended next topics |
| `bookmark_collections` | `id` PK, UNIQUE(`uid`, `name`) | User bookmark folders |
| `bookmarks` | `id` PK, UNIQUE(`uid`, `question_id`) | Saved questions + notes |
| `personal_notes` | `(uid, question_id)` | Standalone personal question notes |

### 2.4 Question Bank Overrides & Content (5 tables)
| Table | PK | Notes |
|---|---|---|
| `question_overrides` | `question_id` PK | Admin edits and custom questions overriding `src/bank.js` |
| `question_revisions` | `id` PK | Audit trail of question edits (`payload_json`) |
| `question_reports` | `id` PK | Student-submitted question error reports |
| `topic_settings` | `topic_id` PK | Topic enabled flag & custom formula notes |
| `company_tracks` | `slug` PK | 12 seeded company prep tracks |

### 2.5 Competitive Features: Weekly & Live Battle (7 tables)
| Table | PK / Unique | Notes |
|---|---|---|
| `weekly_papers` | `week` PK | JSON array of 25 question IDs for each Sunday |
| `weekly_entries` | `(week, uid)` | JSON `answers`, `score`, `finished` |
| `battle_rooms` | `id` PK, `room_code` UNIQUE | Room config, status, `current_index`, `question_started_at`, `expires_at` |
| `battle_players` | `(room_id, uid)` | Role, ready, connected, score, correct_count, total_time_ms |
| `battle_questions` | `(room_id, q_index)` | Ordered question list per room |
| `battle_answers` | `(room_id, uid, q_index)` | Submitted answers, correctness, speed-bonus points |
| `battle_results` | `room_id` PK | Winner, draw flag, JSON `summary_json` |

### 2.6 Gamification, Profiles, Comms & Ops (17 tables)
| Domain | Tables |
|---|---|
| Profiles & Prefs | `user_profiles`, `user_preferences`, `notification_preferences` |
| Gamification | `achievements` (14 seeded), `user_achievements`, `certificates`, `leaderboard_snapshots`, `company_assessments` |
| Feedback & Notifs | `feedback`, `feedback_replies`, `notifications`, `announcements` |
| Mail & Ops | `mail_jobs`, `backup_history`, `security_audit_logs`, `schema_migrations`, `sqlite_sequence` |

### 2.7 Hybrid AI Tutor Subsystem (9 tables)
`ai_cache` (legacy simple cache), `ai_explanations`, `ai_explanation_revisions`, `ai_usage_logs`, `ai_daily_provider_usage`, `ai_error_logs`, `ai_generation_jobs`, `ai_feedback`, `ai_reports`, `ai_settings`.

---

## 3. Data Integrity & Design Issues

1. **Foreign Keys Disabled at Runtime:** `PRAGMA foreign_keys` is `0` on every `connect()`. Deleting a user or battle room will leave orphan rows in child tables despite `ON DELETE CASCADE` declarations.
2. **Duplicate / Split Source of Truth:**
   - Progress is stored simultaneously in legacy tables (`mastery`, `learn_solves`, `runs`, `fire_solves`, `fire_days`, `misses`) AND new tables (`question_attempts`, `daily_activity`, `topic_progress`, `streak_history`, `mistake_notebook`).
   - `battle.py` leaderboard has to query *both* `question_attempts` and `learn_solves` (`max(uniq, ls)`) and reconcile them at read time.
   - `ai_cache` (legacy) coexists alongside `ai_explanations`.
   - Two separate audit log tables exist: `admin_security_logs` and `security_audit_logs`.
3. **JSON-in-SQLite Anti-patterns:**
   - `weekly_entries.answers`, `weekly_papers.items`, `daily_activity.topics_json`, `battle_results.summary_json`, `company_assessments.question_ids_json` / `answers_json`, `runs.signature` / `receipt` store structured relational data as raw JSON strings, preventing SQL-level indexing and aggregation.
4. **Missing Indexes on Hot Queries:**
   - `sessions(user_id)` — needed for session revocation/listing.
   - `sessions(expires)` — needed for expired session cleanup (`DELETE FROM sessions WHERE expires<=?` runs on every login!).
   - `notifications(uid, read_at)` — polled continuously by every connected client.
   - `feedback(uid)` and `feedback_replies(feedback_id)` — queried in feedback threads.
   - `battle_players(uid)` — queried in `battle_history` and leaderboard.
   - `battle_results(winner_uid)` — queried **per user** in `/api/leaderboard`!
   - `weekly_entries(uid)` — queried in leaderboard and history.
   - `question_attempts(uid, topic_id, is_correct)` — composite covering index for `record_attempt` unique solved count.
   - `user_achievements(uid)` and `fire_days(uid)` — queried on leaderboard & profile.
5. **Question Bank Split Across 4 Sources:** Questions live primarily in `src/bank.js` (5.68 MB JS file), answer keys in `keys.json`, options in `choices.json`, book solutions in `data/0.json..38.json`, and admin edits in SQLite `question_overrides`. There is no single transactional canonical `questions` table.
6. **Unused / Unpopulated Tables:** `leaderboard_snapshots` and `streak_history` exist in the schema but are not populated in the primary read/write paths reviewed.
7. **Timestamp Inconsistency:** Mix of Unix epoch integers (`created_at`), floats (`submitted_at`, `question_started_at`), and IST date strings (`attempt_date`, `day`, `week`).

---

## 4. Target Production Database Recommendations (PostgreSQL)
When approved for migration:
1. Move to **PostgreSQL 16+** with connection pooling (e.g., `psycopg`/`asyncpg` + PgBouncer or SQLAlchemy async pool).
2. Migrate `src/bank.js`, `keys.json`, `choices.json`, and `data/*.json` into canonical `topics`, `questions`, `question_options`, and `question_solutions` tables (never exposing answer keys to clients).
3. Enforce real foreign keys, `TIMESTAMPTZ` (UTC) timestamps, and `JSONB` only where genuinely schemaless.
4. Keep SQLite backup compatibility strictly as an offline export step; maintain zero data loss via an idempotent ETL script with row-count and checksum verification.
