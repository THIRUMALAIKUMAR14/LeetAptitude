# Phase 2 Regression & Security Test Plan

> **Rule:** Every existing test (27 tests from Phase 1 baseline) plus every new Phase 2 test below must pass before Phase 2 is marked complete.

---

## 1. Content Preservation & Parity Tests
- [ ] All 39 topics imported with exact names, formula counts, video IDs, and prerequisites.
- [ ] All 5,532 base questions imported with exact IDs (`{c}-{s}-{n}`), options, and SHA-256 content match.
- [ ] All 5,513 entries in `keys.json` match `questions.correct_answer` 100% (`0` extra keys).
- [ ] All **19 unmatched records** are accounted for verbatim with `eligible=0` and NO invented answer keys:
  - `3` source-conflict rows: `10-0-372`, `23-0-206`, `36-0-30` (`source_conflict=1`).
  - `16` empty-text stubs in Topic 5: `5-0-68`..`5-0-83` (`has_text=0`).
- [ ] `eligible` count matches `2,203` and `2,203 + 3,310 + 3 + 16 = 5,532`.
- [ ] **Admin override preservation:** Existing `question_overrides` (edits & custom questions) and `question_revisions` remain untouched after re-running the idempotent import script and still take precedence on `get_question()`.
- [ ] All 58 chart SVGs are preserved verbatim.

## 2. Answer-Key Leakage & Reveal Security Tests (Critical)
- [ ] Scan every built file in `dist/assets/*.js`: assert **zero** occurrences of `const BOOK=`, no question text dump, and no answer-key array.
- [ ] Assert `dist/assets/campus-*.js` drops from **5,332.1 KB** to well under **500 KB** (target ~150 KB).
- [ ] `GET /api/questions/{id}` omits `correct_answer`, `solution`, and `book_solution`.
- [ ] `GET /api/fire/today` omits `correct_answer` and `solution` for all 3 Daily Fire items.
- [ ] `GET /api/weekly` (when `live=true`) omits `correct_answer` and `solution` for all 25 items.
- [ ] `POST /api/mock/questions` omits `correct_answer` and `solution` and activates the Mock Test block.
- [ ] **Bulk solution deprecation:** `GET /api/solutions/{chapter}` **always** returns HTTP `410 Gone` and never exposes chapter worked solutions (even outside active assessments).
- [ ] **Single-question Learn reveal:** `POST /api/learn/{id}/reveal` returns only the requested question's solution outside active assessments, and returns `403` during any active Mock Test, Live Battle, Weekly Challenge, or Company Assessment.
- [ ] **AptiAI blocked during active Mock Tests:** `POST /api/ai/explain` returns `403` while a student has an active (non-expired) Mock Test lock.
- [ ] **Abandoned Mock Test expiry:** Expired Mock Test lock auto-transitions to `expired`, unblocks Learn reveal & AptiAI, and preserves all legitimate saved student progress (`runs`, `mastery`, `question_attempts`).
- [ ] **Multi-browser session isolation:** Opening a second authenticated session/client for the same `uid` during an active Mock Test **cannot** bypass `POST /api/learn/{id}/reveal` or AptiAI blocking (`403`).
- [ ] **Unauthorized reveal:** Unauthenticated or suspended user gets `401`/`403` on `POST /api/learn/{id}/reveal`.
- [ ] **Bulk reveal & ID enumeration rate limiting:** Rapid repeated `POST /api/learn/{id}/reveal` requests trigger `429 Too Many Requests`.
- [ ] Unauthenticated requests to all new question/topic endpoints return `401`.

## 3. Functional Feature Tests
- [ ] **Learn Mode:** Topic list, jump dropdown, question rendering (including chart SVG question from chapters 35–38), interactive lab sliders, `Submit answer`, and `Show worked answer` reveal all work.
- [ ] **Daily Fire:** Loads 3 items, rejects invalid answer, records streak on 3/3 solved.
- [ ] **Weekly Challenge:** Renders 25 live questions without `bank.js`, saves answers, rejects post-finish edits, computes podium & anonymity correctly.
- [ ] **Mock Test:** Availability count matches baseline, selects random items by topic/difficulty, grades server-side, returns worked answers in review receipt, updates personal best & mastery.
- [ ] **Live 1v1 Battle:** WebSocket room flow, timer, scoring, and post-battle solutions remain green.
- [ ] **AI Tutor:** Explains questions accurately using DB-backed `question_bank.py`, preserves math verification and active-assessment blocking.
- [ ] **Admin Dashboard:** Search, create, edit question override, and view revisions work seamlessly.

## 4. Existing Suite Regression Check
- [ ] All 9 tests in `tests/test_admin_security.py` pass.
- [ ] All 7 tests in `tests/test_hybrid_ai.py` pass.
- [ ] All 3 tests in `tests/test_ultimate_features.py` pass.
- [ ] All 8 tests in `tests/test_phase1_security.py` pass.
