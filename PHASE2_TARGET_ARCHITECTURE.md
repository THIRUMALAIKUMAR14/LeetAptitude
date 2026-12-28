# Phase 2 Target Architecture — Backend-Only Question Bank

> **Status:** Design specification — **awaiting approval before implementation.**
> **Core Guarantee:** Zero answer keys, zero solutions, and zero bulk question arrays in any Vite frontend bundle.

---

## 1. Before vs. After Data Flow

```mermaid
flowchart LR
    subgraph Before["Current (Insecure + 5.33 MB Bundle)"]
        B1["src/bank.js (5.68 MB)\nQuestions + KEYS + Solutions"] --> B2["Vite dist/assets/campus-*.js\n(5.33 MB sent to browser)"]
        B3["data/0..38.json"] --> B4["GET /api/solutions/{c}\n(Always accessible!)"]
    end

    subgraph After["Phase 2 Target (Secure + ~150 KB Bundle)"]
        A1["SQLite/PG Canonical Tables\ntopics + questions (keys server-only)"] --> A2["question_bank.py\n(single repository layer)"]
        A2 --> A3["FastAPI Question APIs\ninclude_answer=False during tests"]
        A3 --> A4["React Frontend\n+ tiny src/topicsMeta.js (~8 KB)"]
    end
```

---

## 2. Structural Changes

### 2.1 Backend Canonical Storage
- Add **two additive tables** (do **not** drop any legacy table or file):
  - `topics` (39 rows — names, lesson intros, formulas, video title/ID, prerequisites, enabled flag)
  - `questions` (5,532 rows — `id`, `topic_id`, `set_index`, `q_num`, `set_title`, `text`, `options_json`, `correct_answer`, `solution_text`, `book_solution_json`, `book_page`, `formula`, `difficulty_score`, `difficulty_tier`, `chart_key`, `chart_svg`, `is_practice`, `hold`, `source_conflict`, `eligible`, `is_custom`, `active`, `revision_no`, `content_sha256`, `updated_at`)
- Move `src/bank.js` **outside** `src/` (e.g. `archive/bank.js.source` or read-only backup) *only after* the canonical DB import passes 100% checksum verification — keeping `question_bank.py` reading strictly from the database (with `question_overrides` merged/imported safely).

### 2.2 Frontend Minimal Metadata Module (`src/topicsMeta.js`)
- Extract **only** lines 2–42 (`topics` tuples with names, lesson descriptions, interactive lab lambdas), `VIDEOS`, and `FORM` into a tiny **~8 KB** `src/topicsMeta.js`.
- **Zero** questions, **zero** options, **zero** answer keys, **zero** solutions, **zero** chart SVGs in `src/topicsMeta.js`.
- Update the 9 metadata-only files (`AdminAIManagement.jsx`, `AdminDashboard.jsx`, `BattlePage.jsx`, `BookmarksPage.jsx`, `LeaderboardPage.jsx`, `MistakesPage.jsx`, `game.jsx`, `profile.jsx`, `roadmap.jsx`) to import `{ topics } from '../topicsMeta'`.
- Result: `campus-*.js` drops from **5,332.1 KB → ~150 KB** (over **97% reduction**).

### 2.3 Deprecate Bulk Solutions, Active Mock Test & AI Tutor Protection (Mandatory in Phase 2)
- **Deprecate `GET /api/solutions/{chapter}` completely:** It must **no longer** return entire chapter worked solutions. Return **HTTP `410 Gone`** with a clear message pointing clients to single-question `POST /api/learn/{question_id}/reveal` (do not rely solely on active-assessment blocking to protect bulk solutions).
- **Extend `check_active_assessment_block()` in `ai/routes.py` during Phase 2** to detect **active Mock Tests** per **user ID (`uid`)** (stored server-side in `active_mock_locks` / `mock_sessions` — NOT browser session/cookie, so opening another browser/tab/device **cannot** bypass the lock!).
- **Single-check consistency:** `check_active_assessment_block()` uniformly blocks **all three** during any active Live Battle, Weekly Challenge, Company Assessment, **or active Mock Test**:
  1. `POST /api/learn/{question_id}/reveal` (`403`)
  2. `POST /api/ai/explain` / AptiAI (`403`)
  3. Any legacy bulk solution path (`410 Gone`)
- **Abandoned Mock Test Expiry & Safe Cleanup:**
  - Server assigns `expires_at` on creation (computed from difficulty/question count + modest grace window, e.g., 2 hours max for untimed `easy` sessions).
  - Read-time check in `check_active_assessment_block()` auto-marks expired rows (`status='expired'`) before blocking, and periodic cleanup removes stale locks.
  - Expiring an abandoned lock **never** deletes legitimate submitted `runs`, `mastery`, or `question_attempts` progress.
- **Reveal Endpoint Hardening:** `POST /api/learn/{question_id}/reveal` returns **only** the single requested question's solution (never a chapter dump), verifies valid session ownership & assessment state, and applies per-user rate limiting (`429`) to prevent bulk answer extraction / ID enumeration.

### 2.4 Backward Compatibility Guarantee
- Preserve exact question IDs (`{c}-{s}-{n}`), topic IDs (`0..38`), option keys (`A`..`E`), set indices, ordering, and `is_practice` flags.
- Preserve existing `question_overrides` custom admin questions and revisions by seeding/merging them on top of base rows with their current `revision_no`.
- Keep `keys.json` and `choices.json` on disk untouched as read-only verification baselines until post-Phase-2 sign-off.
