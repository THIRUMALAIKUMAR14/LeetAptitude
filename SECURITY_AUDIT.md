# LeetApptitude — Security Audit

> **Scope:** Full static audit of backend (`*.py`, `ai/*.py`), frontend (`src/`), config, and deployment scripts.
> **Note:** Findings are verified directly against source files. No exploits were executed and no code was modified.

---

## Executive Summary

| Severity | Count | Headline Risk |
|---|---|---|
| **Critical** | 2 | All question answer keys & solutions shipped to every logged-in student inside `campus-*.js` (5.33 MB); missing HTTP security headers & no trusted-proxy validation on `X-Forwarded-For` rate limiting |
| **High** | 4 | Client-side Mock Test timer/question selection & tamperable `localStorage` state; CSV formula injection in admin student export; no CSRF token check on student mutation routes; `foreign_keys` disabled at runtime |
| **Medium** | 5 | Hardcoded admin email in 6 files; `dangerouslySetInnerHTML` for chart SVGs/KaTeX; `firebase_auth.verify_id_token(..., check_revoked=False)`; in-memory rate limiters lost on restart/multi-worker; `accounts.sqlite3` & `LEET_HTTPS` defaults |
| **Low** | 4 | Weekly podium leaks sequential user IDs (`Student {uid}`); Swagger/OpenAPI docs exposed in production (`/docs`, `/redoc`, `/openapi.json`); `SMTP` credentials/password handling in `Start-LeetApptitude.cmd`; `pip` protobuf version conflict |

---

## Detailed Findings

### [CRITICAL-1] Answer Keys & Full Solutions Shipped to Client Browser
- **Location:** `LeetApptitude-React/src/bank.js` (5.68 MB), imported by `src/campus.jsx:16` → compiled into `dist/assets/campus-*.js` (5.33 MB).
- **Evidence:** `server.py:782` protects `/assets/campus-*` from *unauthenticated* requests, **but every authenticated student receives the entire question bank including `q[2]` (the answer key) and full solutions.**
- **Impact:** Any student can open browser DevTools → Sources / Network and read the correct answer for **every Mock Test, Daily Fire, Learn, and Weekly Challenge question** (`weekly.jsx` fetches IDs from `/api/weekly` and renders from `lookup` backed by `src/bank.js`). This completely defeats assessment integrity for Weekly Challenges, Mock Tests, and Certificates.
- **Remediation:** Move question delivery strictly server-side (`GET /api/questions/...` returning questions *without* `correct_answer` or `solution`). Never bundle `keys.json` or `q[2]` into Vite output.

### [CRITICAL-2] Missing HTTP Security Headers
- **Location:** `server.py:782-792` (`protect` middleware).
- **Evidence:** Only `Cache-Control` and `Pragma` headers are set on `/api/` and `/assets/campus-*`. A codebase-wide scan found **zero** occurrences of:
  - `Content-Security-Policy`
  - `Strict-Transport-Security` (HSTS)
  - `X-Frame-Options` (clickjacking protection)
  - `X-Content-Type-Options: nosniff`
  - `Referrer-Policy`
  - `Permissions-Policy`
- **Impact:** Clickjacking, MIME-sniffing, and expanded XSS blast radius.
- **Remediation:** Add a security-headers middleware applying all standard headers (with HSTS enabled behind HTTPS).

### [HIGH-1] Client-Controlled Mock Test Timing, Selection & Offline Submission
- **Location:** `src/campus.jsx:575-593, 687-715`; `game.py:91-120` (`POST /api/game/run`).
- **Evidence:**
  - `deadline` is stored in client `localStorage` and checked by `Date.now() >= session.deadline`.
  - `POST /api/game/run` accepts arbitrary `ids`, `answers`, `topics`, `level`, and `times_ms` directly from the client without a server-issued test session.
- **Impact:** Students can tamper with the timer, pause indefinitely, cherry-pick questions, forge `times_ms` (gaming the `speed_accuracy` achievement badge), and submit perfected answers using `bank.js` keys.
- **Remediation:** Implement server-side mock test sessions (`POST /api/mock/start` creates session + server-enforced `expires_at` + locked `question_ids`; `POST /api/mock/{id}/submit` validates expiry and computes timing server-side).

### [HIGH-2] Spoofable `X-Forwarded-For` Header in Admin Rate Limiting
- **Location:** `admin_security.py:95-99` (`client_ip`).
- **Evidence:**
  ```python
  forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
  if forwarded:
      return forwarded[:64]
  ```
- **Impact:** Without validating that the peer IP is a trusted reverse proxy, an attacker can send a different `X-Forwarded-For` header on every request to bypass IP-based admin rate limiting (email-based lockout still triggers after 5 attempts, which allows targeted admin lockout DoS while bypassing IP bans) and pollute `admin_security_logs`.
- **Remediation:** Only trust `X-Forwarded-For` when the direct socket peer is in an explicit `TRUSTED_PROXIES` allowlist (or via Uvicorn `--proxy-headers --forwarded-allow-ips`).

### [HIGH-3] No CSRF Protection on Student State-Changing Endpoints
- **Location:** `server.py:239-247` (`issue_session`), `game.py`, `weekly.py`, `learning_features.py`, `battle.py`, `gamification.py`, `ai/routes.py`.
- **Evidence:** `verify_admin_csrf` protects admin mutations via double-submit cookie + `X-CSRF-Token`. Student mutations rely solely on `SameSite=strict` cookies without CSRF tokens or `Origin` validation.
- **Impact:** Defense-in-depth gap if the app is ever deployed across subdomains or if a browser edge case allows cross-site requests.
- **Remediation:** Extend double-submit CSRF token or `Origin`/`Sec-Fetch-Site` verification to all state-changing `/api/*` endpoints.

### [HIGH-4] CSV Formula Injection in Admin Student Export
- **Location:** `admin_dashboard.py:239-260` (`export_students_csv`).
- **Evidence:** `writer.writerow(r)` writes raw user-controlled `name` and `college_name` directly to CSV without prefixing cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r`.
- **Impact:** If a student sets their name/college to a spreadsheet formula payload and an admin opens `leetapptitude-students-report.csv` in Excel/Google Sheets, arbitrary formulas execute.
- **Remediation:** Sanitize CSV cells starting with formula trigger characters by prefixing `'`.

### [MEDIUM-1] Hardcoded Administrator Email Across Codebase
- **Location:** `server.py:42`, `admin_security.py:30`, `weekly.py:19`, `cleanup_students.py:9`, `Start-LeetApptitude.cmd:52`, `src/main.jsx:21`.
- **Impact:** Leaks the admin login identifier in the public frontend bundle (`index-*.js`), prevents role-based multi-admin management, and makes email rotation error-prone.
- **Remediation:** Move admin authorization strictly to DB roles (`administrators` / RBAC `role` column) and environment config (`ADMIN_EMAIL` backend-only). Remove admin email from frontend source.

### [MEDIUM-2] `dangerouslySetInnerHTML` Usage
- **Location:** `SharedUI.jsx:215` (KaTeX), `BattlePage.jsx:305`, `CompaniesPage.jsx:104`, `campus.jsx:46`, `fire.jsx:108`, `weekly.jsx:107` (chart SVGs).
- **Evidence:** Static/trusted SVG charts and KaTeX HTML are injected directly without a sanitizer (e.g., DOMPurify).
- **Impact:** Low immediate risk while SVGs remain static/read-only, but any future admin-edited or AI-generated HTML/SVG would create a stored XSS vector.
- **Remediation:** Sanitize SVG/HTML via `DOMPurify` (or render safe React SVG components).

### [MEDIUM-3] Firebase Revocation Check Disabled & `LEET_HTTPS` Default
- **Location:** `server.py:324` (`verify_id_token(data.id_token, check_revoked=False, ...)`), `server.py:246` (`secure=os.getenv("LEET_HTTPS") == "1"`).
- **Impact:** Revoked/disabled Firebase tokens remain accepted until expiry; if someone forgets `LEET_HTTPS=1` in production, session & CSRF cookies lack the `Secure` attribute.
- **Remediation:** Default `secure=True` in production mode (`APP_ENV=production`) and optionally enable `check_revoked=True` for sensitive flows.

### [MEDIUM-4] In-Memory Rate Limiters & Non-Persistent Burst Protection
- **Location:** `server.py:66` (`_failed_logins`), `ai/routes.py:32` (`_burst_rate`).
- **Impact:** Restarting the server or running multiple workers resets rate-limit counters. Students can also hit `/api/solutions/{chapter}` or `/api/leaderboard` without any rate limiting.
- **Remediation:** Move all rate limiting (auth, AI, API) to Redis or a shared DB-backed sliding window.

### [MEDIUM-5] Foreign Keys Disabled at Runtime
- **Location:** `server.py:94-95` (`connect()`).
- **Impact:** Security-adjacent integrity risk: deleting a user leaves orphan `sessions`, `bookmarks`, `question_attempts`, and `battle_players` rows.

### [LOW-1] Minor Privacy & Exposure Items
- **Weekly podium ID disclosure:** `weekly.py:102` returns `Student {uid}` regardless of user privacy settings (`anonymous_leaderboard` / `anonymous_alias` / `public_profile`).
- **API documentation exposed:** FastAPI serves `/docs`, `/redoc`, and `/openapi.json` unconditionally (verify enabled in `app_dump.txt`). Disable in production.
- **Public Firebase API key in `.env.example` & `src/firebase.js`:** Standard for client Firebase web apps, but ensure Firebase Console restricts HTTP referrers and enforces Email/Google Auth rules strictly.
- **Dependency conflict:** `pip` reported `google-ai-generativelanguage 0.6.15 requires protobuf<6.0.0dev` while `protobuf 7.37.1` was installed by `firebase-admin`.

---

## What Is Already Well-Secured (Preserve)
- Passwords hashed with `hashlib.scrypt(n=2**15, r=8, p=1)` and compared via `secrets.compare_digest`.
- Session tokens hashed with SHA-256 before DB storage; cookies set `httponly=True, samesite="strict"`.
- Admin MFA: Fernet-encrypted TOTP secrets, replay step check (`last_totp_step`), HMAC-SHA256 recovery codes, WebAuthn passkeys, 15-min idle + 12-hr absolute expiry, 10-min recent-auth window for sensitive ops, CSRF double-submit protection.
- WebSocket authentication checks `leet_session` cookie, session expiry, suspension status, and room membership (`battle.py:528-555`).
- All SQL queries checked use parameterized `?` placeholders (no SQL injection found).
- Path traversal prevented in `admin_dashboard.py:600` (`Path(body.filename).name`) and `server.py:768` (`chapter: int`).
- Server-side AptiAI block during active Battles, Weekly Challenges, and Company Assessments (`ai/routes.py:46-88`).
