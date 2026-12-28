# LeetApptitude — End-to-End Functional QA Report (`E2E_TEST_REPORT.md`)

> **Date:** 2026-12-28
> **Target Server:** `http://127.0.0.1:8000` (live) + isolated temporary copy of `accounts.sqlite3` (zero mutations to production DB, `src/bank.js`, or backups).
> **Bundle Verified:** `dist/assets/index-CF8vGofg.js` → `dist/assets/campus-HLA9Lqkj.js` (`campus-*.js` protected with `HTTP 401` when unauthenticated).

---

## 1. Module-by-Module Status

| # | Module | Status | Method / Evidence |
|---|---|---|---|
| 1 | Authentication (login, session, CSRF, logout, unauth blocks) | **PASS** (API/E2E) / **BLOCKED** (live browser sign-in) | Invalid login → `401`, valid login → `200`, session persistence `/api/me` → `200`, CSRF missing → `403`, logout → `200`, post-logout `/api/me` → `401`. All 8 live unauthenticated protected endpoints → `401`. |
| 2 | Home Dashboard & Topics | **PASS** (API/E2E) | `/api/topics` → `200`, returns exact **39** topics from DB. Unauthenticated landing & navigation visually verified. |
| 3 | Learn | **PASS** (API/E2E) | `/api/topics/{id}/questions` → `200` (`200` items), `0` leaked answer/solution keys, bulk `/api/solutions/1` → `410 Gone`, single `POST /api/learn/{id}/reveal` blocked without CSRF (`403`) and succeeds with CSRF (`200`). All 6/6 `dangerouslySetInnerHTML` sinks sanitized via DOMPurify. |
| 4 | Mock Test | **PASS** (Full Lifecycle E2E) | `/api/mock/availability` → `200`, `/api/mock/start` → `201`, questions sanitized (no `correct_answer`), `/api/mock/active` recovery → `200`, save answer `A` → `200`, change answer to `B` → `200`, active mock blocks Learn reveal (`403`), `/api/mock/{id}/submit` → `200`, duplicate submit idempotent (`200`), `/api/mock/history` → `200`, `/api/mock/{id}/result` → `200`. |
| 5 | Weekly Challenge | **PASS** (API/E2E) | `/api/weekly` → `200` (outside Sunday 7–8 PM IST live window, status/history returns cleanly). |
| 6 | Daily Fire | **PASS** (API/E2E) | `/api/fire/today` → `200`, returns exactly **3** daily questions. |
| 7 | Live Battle / Leaderboard | **PASS** (API/E2E) / **BLOCKED** (2-browser live WS match) | `/api/leaderboard` → `200` (constant 7 SELECTs). Live 2-user WebSocket battle match requires 2 signed-in sessions. |
| 8 | Profile | **PASS** (API/E2E) | `/api/me` → `200`, returns user fields with zero sensitive leakage (`password`, `hash`, `salt`, `totp_secret` absent). |
| 9 | Admin & Feedback | **PASS** (RBAC & Pagination E2E) | Student blocked from `/api/admin/feedback`, `/api/admin/students`, `/api/admin/overview` (`403`). `/api/feedback/mine?limit=10&offset=0` → `200`. Admin MFA/Passkey covered by `test_admin_security.py`. |
| 10 | Responsive UI (`1280x800` & `375x812`) | **PASS** (Landing/Login) | Zero horizontal overflow at `375x812`, intact Crystal 3D desktop UI at `1280x800`, `.skip-link` hidden by default and visible on `Tab` focus. |
| 11 | Security & Browser Diagnostics | **PASS** (`Report-Only` CSP Active) | Live headers verified: `Content-Security-Policy-Report-Only`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `X-Request-ID`. Enforcing `Content-Security-Policy` absent (as required). `0` JS console errors, `0` CSP warnings on login screen. |

---

## 2. Exact Test Counts
- **Isolated E2E functional script (`run_e2e_qa.py`):** **`33 PASSED, 0 FAILED`**
- **Backend regression suite (`pytest -q`):** **`56 passed, 0 failed`** (`17` non-blocking warnings)
- **Frontend test suite (`npm test`):** **`5 passed, 0 failed, 0 skipped`**
- **Production build (`vite build`, Node `v20.19.0`):** **PASS** (`index-CF8vGofg.js`, `657.03 kB` / `186.82 kB` gzip)
- **Legacy `BOOK` / answer-key / admin-email leak scan:** **`0` hits** across 16 JS bundles

---

## 3. Bugs / Issues Discovered & Root Causes
1. **Stale browser chunk error (`campus-Db1EMO06.js`):** Not a code bug — user's browser tab held an older cached `index-*.js` from before rebuild. Current server serves `index-CF8vGofg.js` referencing `campus-HLA9Lqkj.js`. Fix: hard refresh (`Ctrl+Shift+R`).
2. **Test observation (non-bug):** `/api/mock/start` returns `201 Created` (correct REST semantics); `run_e2e_qa.py` updated to assert `(200, 201)`.

---

## 4. Files Modified During This QA Pass
- **Created:** `E2E_TEST_REPORT.md` (this report).
- **Application code modified:** **None** (no production bugs required patching).
- **Temporary isolated DB:** Created in `%TEMP%` and deleted immediately after the script completed.

---

## 5. Data & Backup Protection Verification
- `LeetApptitude-React/accounts.sqlite3`: **`integrity_check=ok`, `0` FK violations** (`19,730,432` bytes, `users=1`, `topics=39`, `questions=5,532`, `sessions=1` — checksum updated solely by the live user login session to `f7676ebf35b7dc9498af91018e08965e901354af22f189572d2196e69a631617`; zero test rows written).
- `LeetApptitude-React/src/bank.js`: **UNCHANGED** (SHA-256 `589744a613c53f5b5b88ae85a341f6e2b1a1c1e5e1c0e258c8c53b615f7216b9`).
- All 5 verified SQLite backups in `backups/`: **UNCHANGED**.

---

## 6. Remaining Manual / External Blockers
- **Authenticated browser UI sweep** across the built-in browser pane (`http://127.0.0.1:8000`) — required before flipping `LEET_ENFORCE_CSP=1`.
- **Live 2-user WebSocket battle match** and **Sunday 7–8 PM IST live Weekly Challenge window** test.
- **External infrastructure:** Git, Docker daemon, staging PostgreSQL 16+, Redis 7+, dedicated worker queue, S3/R2 encrypted backup credentials, Sentry DSN, and staging k6 load testing.

---

## 7. Honest Readiness Assessment
- **Single-node functional & security QA:** **PASS** (`33/33` isolated E2E + `56/56` backend pytest + `5/5` frontend tests).
- **Deployment classification:** **STAGING READY / BETA READY (controlled single-node beta)** — *not yet Production Ready* until authenticated browser CSP sweep, Git/Docker, off-site backups, and PostgreSQL/Redis staging validation are complete.
