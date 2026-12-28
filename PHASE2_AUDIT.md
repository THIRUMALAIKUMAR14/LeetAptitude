# Phase 2 Audit — `src/bank.js` & Answer-Key Exposure

> **Status:** AUDIT-ONLY — no application code or database records were modified.
> **Goal:** Eliminate all answer keys, solutions, and bulk question payloads from client JavaScript bundles while preserving 100% of existing question content, IDs, ordering, difficulty tiers, and student features.

---

## 1. Verified Question Bank Inventory

Measured directly via read-only inspection of `LeetApptitude-React/question_bank.py`, `src/bank.js`, `keys.json`, `choices.json`, and `data/0.json..38.json`:

| Asset | Verified Count / Size | SHA-256 Prefix | Contains Secrets? |
|---|---|---|---|
| `src/bank.js` | `5,687,442` bytes (5.68 MB, 49 lines) | `589744a613c53f5b` | **YES — contains `BOOK` with all answer keys (`q[2]`) & embedded `solution` text** |
| `keys.json` | `5,513` entries (`117,715` bytes) | `dbb9d7a3d968fc5d` | **YES — canonical answer keys + practice/hold flag `[key, isPracticeOrHold]`** |
| `choices.json` | `5,516` entries (`94,891` bytes) | `ca09e5c07c3137b8` | No (valid option letters only) |
| `data/0.json..38.json` | `39` files (`1,607,067` bytes) | — | **YES — book worked solutions (should only be served post-submit or on explicit Learn reveal)** |
| **Topics** | `39` | — | No (names, lesson intros, formulas, YouTube IDs, interactive lab formulas) |
| **Total Questions** | `5,532` | — | — |
| **Eligible (mock/weekly/battle)** | `2,203` | — | — |
| **Source Conflict** | `3` | — | `10-0-372`, `23-0-206`, `36-0-30` — marked `sourceConflict=true` (study-only, excluded from `keys.json`) |
| **Empty Text Stubs (Topic 5)** | `16` | — | `5-0-68`..`5-0-83` — `has_text=False`, `eligible=False` (already filtered out by `campus.jsx:644`) |
| **Hold** | `0` | — | — |
| **Exact Parity Equation** | **`5,532`** | — | `2,203 (eligible) + 3,310 (practice) + 3 (source_conflict) + 16 (empty stubs) = 5,532` |
| **Chart SVGs (`CHARTS`)** | `58` | — | No (data-interpretation inline SVGs) |
| **Videos (`VIDEOS`)** | `39` | — | No (YouTube titles + video IDs) |
| **Formulas (`FORM`)** | `39` topic arrays | — | No (public formula notebooks) |

### Top-Level Structure of `src/bank.js`
- **Line 2–42:** `const topics = [...]` — 39 tuples `[name, lessonText, label0, label1, default0, default1, calcFn, prompt]`
- **Line 44:** `const BOOK = [...]` — 39 chapters → `sets[]` → `questions[]` (`[qNum, ..., answerKey, difficultyVal, detailObj]`)
- **Line 45:** `const CHARTS = {...}` — 58 inline SVG strings keyed by `context-{c}-{s}-{n}`
- **Line 46:** `const VIDEOS = [...]` — 39 `[title, youtubeId]` pairs
- **Line 47:** `const FORM = [...]` — 39 arrays of formula strings
- **Line 49:** `export {BOOK,topics,CHARTS,FORM,VIDEOS};`

---

## 2. Complete Reference Map (Every File Verified)

### 2.1 Frontend Imports (12 files total)

| File | Imported Symbols | Contains Answers? | Migration Impact |
|---|---|---|---|
| `src/campus.jsx:16` | `BOOK, CHARTS, FORM, VIDEOS, topics` | **YES (`BOOK`)** | **Primary refactor target** — replace `BOOK` & `CHARTS` with backend API fetches |
| `src/fire.jsx:3` | `CHARTS, topics` | No (uses `lookup` prop from `campus.jsx`) | Fetch Daily Fire items from backend `/api/fire/today` |
| `src/weekly.jsx:3` | `CHARTS, topics` | No (uses `lookup` prop from `campus.jsx`) | Fetch Weekly question payloads (without keys) from `/api/weekly` |
| `src/game.jsx:12` | `topics` | No | Switch import to lightweight `src/topicsMeta.js` |
| `src/profile.jsx:3` | `topics` | No | Switch import to `src/topicsMeta.js` |
| `src/roadmap.jsx:3` | `topics` | No | Switch import to `src/topicsMeta.js` |
| `src/pages/BattlePage.jsx:3` | `topics` | No | Switch import to `src/topicsMeta.js` |
| `src/pages/BookmarksPage.jsx:3` | `topics` | No | Switch import to `src/topicsMeta.js` |
| `src/pages/LeaderboardPage.jsx:3` | `topics` | No | Switch import to `src/topicsMeta.js` |
| `src/pages/MistakesPage.jsx:3` | `topics` | No | Switch import to `src/topicsMeta.js` |
| `src/pages/AdminDashboard.jsx:18` | `topics` | No | Switch import to `src/topicsMeta.js` |
| `src/pages/AdminAIManagement.jsx:32` | `topics` | No | Switch import to `src/topicsMeta.js` |

**Critical insight:** Out of **12 frontend files**, **9 only import `topics`**. Only **1 file (`src/campus.jsx`)** imports `BOOK`.

### 2.2 Backend Files Reading Data Directly (3 files)
- `question_bank.py:82,92,93` — parses `src/bank.js` via regex at runtime + loads `keys.json` & `choices.json`.
- `game.py:11` — loads `keys.json` directly into memory (`KEYS`).
- `weekly.py:18` — loads `choices.json` directly into memory (`CHOICES`).

### 2.3 Backend Modules Consuming `question_bank.py` (6 files)
- `admin_dashboard.py:24` (`TOPIC_NAMES`, `get_question`, `list_eligible_questions`, `total_eligible_by_topic`)
- `battle.py:18` (`TOPIC_NAMES`, `get_correct_answer`, `get_question`, `list_eligible_questions`)
- `gamification.py:21` (`TOPIC_NAMES`, `get_correct_answer`, `get_question`, `list_eligible_questions`, `total_eligible_by_topic`)
- `learning_features.py:15` (analytics, recommendations, bookmarks, mistake notebook)
- `ai/services/generation_queue.py:32`
- `ai/services/hybrid_router.py:38`
- Plus `server.py:832` (`GET /api/solutions/{chapter}`) serves raw `data/{chapter}.json` directly to any logged-in student!

---

## 3. Where Answers & Solutions Are Currently Exposed

| Vector | Exposure Mechanism | Risk |
|---|---|---|
| **1. `dist/assets/campus-*.js` (5.33 MB)** | Contains entire `BOOK` array with `q[2]` answer key and `detail.solution` | **Critical** — any logged-in student can read the answer key for **every** Mock Test, Weekly Challenge, Daily Fire, and Learn question |
| **2. `GET /api/solutions/{chapter}`** | Returns entire chapter JSON (`data/{chapter}.json`) containing worked solutions for all questions in that topic | **High** — **deprecated in Phase 2** (returns `410 Gone`); replaced by single-question `POST /api/learn/{question_id}/reveal` |
| **3. `src/bank.js` inside repo** | If left inside `src/`, `question_bank.py` still depends on it via regex | **Medium** — moving canonical data to `backend_data/` (or SQLite `questions` table) removes any risk of Vite accidentally importing it |

---

## 4. Feature Dependency Trace

| Feature | Current Data Source | Already Server-Safe? | Changes Required |
|---|---|---|---|
| **Learn Mode** | `campus.jsx` reads `chapters[c][i]` from `BOOK` + `/api/solutions/{c}` | Partial (`POST /api/learn/solve` checks server-side) | Fetch question list & single question from backend API; fetch solution only via `POST /api/learn/{qid}/reveal` |
| **Daily Fire (3 Qs)** | `/api/game` returns IDs; `fire.jsx` looks up text/chart in `lookup` (`BOOK`) | Partial (`POST /api/fire/answer` checks server-side) | Return sanitized question objects (no keys/solutions) from `/api/fire/today` or `/api/game` |
| **Weekly Challenge** | `/api/weekly` returns 25 IDs; `weekly.jsx` looks up text/chart in `lookup` (`BOOK`) | Partial (window & scoring are server-side!) | Return sanitized 25 question objects (no keys/solutions) inside `/api/weekly` when `live=true` |
| **Mock Test** | `campus.jsx` picks from `tiers` (`BOOK`), checks answers locally, sends batch to `/api/game/run` | **No** (Phase 2 removes keys; Phase 3 moves timer/session server-side) | Fetch sanitized question pool/items from backend; stop reading `r.key` locally |
| **Live 1v1 Battle** | `battle.py` already sends sanitized `current_question` via WebSocket (`include_answer=False`) | **Yes** (only leaked via `bank.js` bundle!) | Zero API shape breakage; removing `bank.js` closes the leak immediately |
| **Company Assessments** | `gamification.py` already returns sanitized questions (`include_answer=False`) | **Yes** | Zero breakage |
| **Bookmarks / Mistakes** | `learning_features.py` already fetches via `get_question(qid, include_answer=...)` | **Yes** | Zero breakage |
| **AI Tutor (`AptiAI`)** | Backend-only (`ai/services/hybrid_router.py` uses `question_bank.get_question`) | **Yes** (blocks Battle/Weekly/Company) | Extend `check_active_assessment_block()` in **Phase 2** to also block AptiAI during active Mock Tests (server-side per `uid`, not browser session) |

---

## 5. Preservation Risks to Watch
- **Question IDs (`{c}-{s}-{n}`)** MUST remain 100% identical so `mastery`, `learn_solves`, `fire_solves`, `question_attempts`, `bookmarks`, `mistake_notebook`, `weekly_papers`, `battle_questions`, and `ai_explanations` continue joining seamlessly.
- **Difficulty tiers (`easy`/`medium`/`hard`)** currently differ slightly between frontend (`campus.jsx:709` heuristic) and backend (`question_bank.py:67` `diff_val`). Phase 2 must preserve the exact numeric `difficulty_score` from `bank.js` AND mark `is_practice` identically (`campus.jsx:646`: `Math.round((i+1)*k/len) > Math.round(i*k/len)`).
- **Topic interactive labs** in `src/bank.js:2-42` contain JS lambda functions `(a,b)=>a%b` — keep those in the tiny **`src/topicsMeta.js`** (no questions/keys inside).
