# Phase 2 API Design — Secure Question Delivery & Answer Verification

> **Auth Requirement:** All endpoints below require a valid student/admin session cookie (`current_user`).
> **Security Rule:** Active test responses (`mock`, `weekly`, `battle`, `company`, `fire`) **never** include `correct_answer`, `solution`, or `book_solution`.

---

## 1. Endpoints Overview

| Method | Path | Purpose | Returns Answer Key? | Blocked During Active Test? |
|---|---|---|---|---|
| `GET` | `/api/topics` | List 39 topics with eligible counts & enabled state | No | No |
| `GET` | `/api/topics/{topic_id}/questions` | Paginated metadata list of questions for Learn jump dropdown (`id`, `set_index`, `q_num`, `set_title`, `difficulty`, `is_practice`, `solved`) | No | No |
| `GET` | `/api/questions/{question_id}` | Single sanitized question payload (`text`, `options`, `chart_svg`, `difficulty`, `hold`, `source_conflict`) | **NEVER** | No |
| `POST` | `/api/learn/{question_id}/reveal` | Return **only** the single requested question's `correct_answer` + `solution` / `book_solution` + `book_page` for Learn study mode. Rate-limited per user (e.g., max 20 reveals/min, burst-guarded). Never returns chapter dumps. | **Yes (single Q only)** | **YES (`403` during active Battle/Weekly/Company/Mock Test)** |
| `GET` | `/api/fire/today` | Return today's 3 Daily Fire questions (sanitized, no keys) + `fire_solved` + `fire_streak` | **NEVER** | No |
| `GET` | `/api/weekly` *(enhanced)* | Same existing payload **plus** `questions: [...]` (sanitized objects for live paper) when `live=true` | **NEVER** | N/A |
| `GET` | `/api/mock/availability` | Return available question counts by selected topics + difficulty tier (`easy`/`medium`/`hard`) | No | No |
| `POST` | `/api/mock/questions` | Fetch sanitized question objects for a selected mock batch and register a **per-user (`uid`)** server-side active mock lock with `expires_at` (cannot be bypassed by opening another browser session) so `check_active_assessment_block()` blocks reveals & AptiAI until submit/expiry *(full server timer/grading completed in Phase 3)* | **NEVER** | N/A |
| `GET` | `/api/solutions/{chapter}` *(deprecated)* | **No longer returns chapter solutions.** Always returns **HTTP `410 Gone`** (`{"detail": "Bulk chapter solutions have been deprecated. Use POST /api/learn/{question_id}/reveal for single-question study."}`) | **NEVER** | **Always `410 Gone`** |

---

## 2. Exact Response Schemas

### 2.1 Sanitized Question Object (Used Everywhere During Active Practice/Tests)
```json
{
  "id": "10-0-1",
  "topic_id": 10,
  "topic_name": "Percentage",
  "set_index": 0,
  "set_title": "Exercise",
  "q_num": 1,
  "text": "Question text...",
  "options": { "A": "...", "B": "...", "C": "...", "D": "..." },
  "difficulty": "easy",
  "difficulty_score": 0.24,
  "chart_svg": null,
  "hold": false,
  "source_conflict": false,
  "is_practice": true
}
```
*Strictly omitted fields:* `correct_answer`, `solution`, `book_solution`, `book_page`.

### 2.2 Learn Reveal Response (`POST /api/learn/{question_id}/reveal`)
```json
{
  "id": "10-0-1",
  "correct_answer": "C",
  "solution": "Short solution...",
  "book_solution": ["Step 1...", "Step 2..."],
  "book_page": "214",
  "source_conflict": false
}
```

### 2.3 Existing Answer-Verification Endpoints (Preserved)
- `POST /api/learn/solve` — already checks `KEYS[body.id][0]` server-side! Enhance response optionally with `correct_answer` + `solution` after submission when requested.
- `POST /api/fire/answer` — already checks `KEYS[body.id][0]` server-side!
- `POST /api/weekly` — already scores against `KEYS` server-side!
- `POST /api/game/run` — already scores against `KEYS` server-side! (Return per-question review objects with `correct_answer` & `solution` in the submission receipt so Results page renders worked answers without `bank.js`!)
