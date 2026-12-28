# Phase 2 Final Review — Mandatory Corrections & Readiness

> **Status:** Audit & documentation complete. **No application code, database, or `src/bank.js` was modified.**
> **Awaiting explicit user approval before beginning Phase 2 implementation.**

---

## 1. Original Issues Identified
1. Active Mock Tests were deferred to Phase 3 inside `check_active_assessment_block()`, leaving a window where Mock Test takers could hit `GET /api/solutions/{chapter}` or `POST /api/learn/{id}/reveal`.
2. `POST /api/learn/{question_id}/reveal` did not explicitly specify per-user rate limiting, bulk extraction prevention, or single-question-only scoping.
3. The 19-question gap between `5,532` total questions and `5,513` entries in `keys.json` was unenumerated.
4. Admin `question_overrides` and `question_revisions` preservation needed explicit non-overwrite guarantees and dedicated migration tests.
5. Security test plan needed explicit tests for Mock Test solution blocking, unauthorized reveal, bulk reveal/ID enumeration rate limiting, all 19 unmatched records, and admin override preservation.

---

## 2. Corrections Applied to Documentation (Verified Read-Only)
All 5 Phase 2 documents were updated:
- **`PHASE2_AUDIT.md`** — Added exact verified breakdown of all **5,532** questions (`2,203` eligible + `3,310` practice + `3` source-conflict + `16` empty stubs = `5,532`, `0` extra keys). Marked `GET /api/solutions/{chapter}` as **deprecated (`410 Gone`)** and AptiAI active Mock Test blocking as **Phase 2**.
- **`PHASE2_TARGET_ARCHITECTURE.md`** — Deprecated `GET /api/solutions/{chapter}` (`410 Gone`, no bulk solution delivery). Extended `check_active_assessment_block()` in Phase 2 to block **both** `POST /api/learn/{id}/reveal` **and** AptiAI during active Mock Tests (keyed by `uid`, not browser session). Added abandoned Mock Test `expires_at` auto-expiry & safe cleanup.
- **`PHASE2_API_DESIGN.md`** — Specified `410 Gone` deprecation on `GET /api/solutions/{chapter}`, rate limiting (`429`) and single-question scoping on `POST /api/learn/{id}/reveal`, and per-`uid` `expires_at` lock on `POST /api/mock/questions`.
- **`PHASE2_MIGRATION_PLAN.md`** — Explicit handling of all 19 unmatched records (zero invented answers), non-overwrite guarantee for `question_overrides` / `question_revisions`, `410 Gone` deprecation of bulk solutions, and consistent AptiAI + reveal Mock Test blocking.
- **`PHASE2_TEST_PLAN.md`** — Added tests for bulk solution `410 Gone`, single-question reveal, AptiAI blocking during active Mock Tests, abandoned Mock Test expiry, multi-browser bypass prevention, rate limiting, all 19 unmatched records, and admin override preservation.

---

## 3. Final Migration Sequence (When Approved)
1. **Verified Backup:** Stop server → `sqlite3.Connection.backup()` → `backups/pre-phase2-accounts.sqlite3` + SHA-256 + `PRAGMA integrity_check`.
2. **Additive Schema Migration (v3):** Create `topics`, `questions`, and lightweight `active_mock_locks` (`uid`, `lock_id`, `expires_at`, `status`) tables + indexes (zero drops, zero modifications to existing tables).
3. **Idempotent Import (`scripts/import_question_bank.py`):** Import all 39 topics + 5,532 base rows (preserving 19 unmatched rows with `eligible=0` and zero invented answers; never touching `question_overrides` / `question_revisions`).
4. **Automated Parity Check (`scripts/verify_question_bank.py`):** Assert exact counts (`39`, `5,532`, `5,513`, `2,203`, `3`, `16`), SHA-256 content match, and override precedence.
5. **Backend APIs & Guards:** Add `/api/topics`, `/api/topics/{id}/questions`, `/api/questions/{id}`, rate-limited `/api/learn/{id}/reveal`, `/api/fire/today`, enhanced `/api/weekly`, `/api/mock/availability`, `/api/mock/questions`. Deprecate `GET /api/solutions/{chapter}` to **HTTP `410 Gone`**. Extend `check_active_assessment_block()` (per `uid`, with auto-expiry) to active Mock Tests for both Learn reveal and AptiAI.
6. **Frontend Cutover (requires Node.js 20 LTS):** Add `src/topicsMeta.js` (~8 KB), update the 12 frontend files (switching Learn reveal to `POST /api/learn/{id}/reveal`), rebuild `dist/`, verify **zero** answer keys in `dist/assets/*.js`, and verify `campus-*.js` drops from **5.33 MB → ~150 KB**.
7. **Full Regression Suite:** Re-run all 27 Phase 1 tests + all new Phase 2 parity & security tests.

---

## 4. Security Guarantees After Phase 2
- **Zero answer keys in client JS bundles** (`dist/assets/*.js`).
- **Zero bulk chapter solution delivery:** `GET /api/solutions/{chapter}` always returns **HTTP `410 Gone`**.
- **Consistent active-assessment protection (per `uid`, multi-browser safe):** Live Battle, Weekly Challenge, Company Assessment, and **active Mock Tests** all uniformly block `POST /api/learn/{id}/reveal` and **AptiAI** (`403`), with safe auto-expiry for abandoned Mock Test locks.
- **Bulk extraction mitigated:** Single-question reveal only + per-user rate limit (`429`).
- **Zero data loss & zero invented answers:** All 5,532 questions, 5,513 keys, 19 unmatched records, 58 chart SVGs, 39 solution files, and all admin overrides preserved verbatim.

---

## 5. Rollback Procedure
1. Stop server.
2. Restore `backups/pre-phase2-accounts.sqlite3` over `accounts.sqlite3` (remove `-wal`/`-shm` sidecars if needed).
3. Flip `LEET_BANK_SOURCE=legacy` to revert `question_bank.py` to original file-based reads.
4. Restore previous code/dist files (since `keys.json`, `choices.json`, `data/*.json`, and legacy tables are untouched, rollback is lossless).
5. Restart server and verify `GET /api/health` + 27-test baseline.

---

## 6. Remaining Risks
1. **Node.js/npm missing locally:** Backend Phase 2 steps (1–5, 7 backend tests) can run immediately in Python, but rebuilding `dist/` (Step 6) requires installing Node.js 20 LTS (or building in CI).
2. **`git` missing locally:** No real Git commits can be created until Git is installed.
3. **Interim Mock Test timing (until Phase 3):** Phase 2 removes answer keys and blocks reveals/solutions during active Mock Tests, while strict server-enforced Mock Test deadlines/timers complete in Phase 3.
4. **In-memory reveal rate limiter:** Phase 2 uses per-process sliding-window limiting (matching `ai/routes.py`); Phase 6 moves all rate limiters to Redis for multi-worker consistency.
