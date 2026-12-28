# Phase 2 Migration Plan — 100% Content-Preserving Import

> **Status:** Plan only — **do not run DB migration until approved.**
> **Requirement:** Preserve 100% of existing question text, options, keys, formulas, charts, book solutions, IDs, difficulty tiers, ordering, and admin overrides.

---

## 1. Pre-Migration Safeguards
1. Stop server and take a verified backup via `sqlite3.Connection.backup()` → `backups/pre-phase2-accounts.sqlite3` + SHA-256 + `PRAGMA integrity_check == 'ok'`.
2. Record baseline checksums of source files:
   - `src/bank.js` (`589744a613c53f5b...`, 5,687,442 bytes)
   - `keys.json` (`dbb9d7a3d968fc5d...`, 5,513 entries)
   - `choices.json` (`ca09e5c07c3137b8...`, 5,516 entries)
   - `data/0.json..38.json` (39 files, 1,607,067 bytes)

---

## 2. Additive Schema Migration (Idempotent)
1. Create `topics` and `questions` tables in `migrations.py` (version 3 — **strictly additive**, zero tables dropped, zero existing rows modified).
2. Create indexes:
   - `idx_questions_topic_tier ON questions(topic_id, difficulty_tier) WHERE active=1 AND eligible=1`
   - `idx_questions_topic_set ON questions(topic_id, set_index, q_num) WHERE active=1`

---

## 3. Idempotent Import Script (`scripts/import_question_bank.py`)
1. Reads `src/bank.js`, `keys.json`, `choices.json`, and `data/0.json..38.json` verbatim.
2. Computes `is_practice` using the exact existing rule from `src/campus.jsx:646`.
3. Computes `content_sha256` per question row for drift detection.
4. Inserts/upserts all `39` topics and all `5,532` base question rows:
   - **Matched rows (`5,513`):** `correct_answer` copied verbatim from `keys.json` (`2,203` eligible + `3,310` practice/ineligible).
   - **Unmatched rows (`19`):** preserved verbatim with `eligible=0`, **no invented answer keys**:
     - `3` `sourceConflict` rows (`10-0-372`, `23-0-206`, `36-0-30`) marked `source_conflict=1, eligible=0, correct_answer=NULL` (raw `q_row` retained only in `raw_meta`/source).
     - `16` empty-text stub rows in Topic 5 (`5-0-68`..`5-0-83`) preserved with `has_text=0, eligible=0, active=0, correct_answer=NULL`.
5. **Admin Override Preservation Guarantee:**
   - **Never** overwrite or delete any row in `question_overrides` or `question_revisions`.
   - Base import writes strictly to `questions` using `WHERE is_custom = 0`; `question_bank.get_question()` continues applying `question_overrides` with highest precedence (preserving all custom questions, admin edits, and revision history).
6. Does **not** rewrite any text, math symbols, or answer keys.

---

## 4. Automated Parity Verification (`scripts/verify_question_bank.py`)
Abort cutover if **any** check fails:
- `topics` count == **39**.
- `questions` base count == **5,532** (`2,203 + 3,310 + 3 + 16 = 5,532`).
- `keys.json` matched count == **5,513**; extra keys not in `questions` == **0**.
- `eligible` count == **2,203**.
- `source_conflict` count == **3** (`10-0-372`, `23-0-206`, `36-0-30`).
- `empty_stub` count == **16** (`5-0-68`..`5-0-83`).
- Every single key in `keys.json` (`5,513`) matches `questions.correct_answer` 100%.
- Every single existing row in `question_overrides` and `question_revisions` is intact and takes precedence on read.
- Every single question ID in `mastery`, `learn_solves`, `fire_solves`, `question_attempts`, `bookmarks`, `mistake_notebook`, `weekly_papers`, `battle_questions` exists in `questions`.
- Spot-check 58 `CHARTS` SVGs and 39 chapter `book_solution_json` payloads match source JSON verbatim.

---

## 5. Safe Cutover & Rollback
1. **Step A:** Deploy backend reading from canonical `questions` table while keeping `keys.json`/`choices.json` fallback flag (`LEET_BANK_SOURCE=db|legacy`).
2. **Step B:** Add new secure API endpoints (`/api/topics`, `/api/questions/{id}`, `/api/learn/{id}/reveal`, `/api/fire/today`, enhanced `/api/weekly`, `/api/mock/availability`).
3. **Step C:** Update frontend (`src/topicsMeta.js`, `campus.jsx`, `fire.jsx`, `weekly.jsx`, and the 9 metadata-only files).
4. **Step D:** Rebuild `dist/` (requires Node.js 20 LTS) and verify zero answer keys in `dist/assets/*.js`.
5. **Step E:** Deprecate `GET /api/solutions/{chapter}` to return **HTTP `410 Gone`** (zero bulk chapter solutions exposed); enforce `check_active_assessment_block()` (including active Mock Tests keyed by `uid` with safe `expires_at` cleanup) on both `POST /api/learn/{question_id}/reveal` and AptiAI (`POST /api/ai/explain`).
6. **Rollback:** Restore `backups/pre-phase2-accounts.sqlite3`, flip `LEET_BANK_SOURCE=legacy`, and revert Phase 2 files. Nothing from `keys.json`, `choices.json`, `data/*.json`, or legacy tables is deleted.
