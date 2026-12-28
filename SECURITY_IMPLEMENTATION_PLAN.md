# LeetApptitude — Security Implementation Plan (Revised)

> **Status:** Revised pre-implementation plan — **awaiting explicit approval before modifying code.**
> **Preservation Guarantee:** All existing Firebase Auth, Google Sign-In, Admin MFA (TOTP + recovery codes), WebAuthn passkeys, `scrypt` password hashing, KaTeX, charts, AI Tutor, and student features remain intact.

---

## 1. Source-Verified Content Security Policy (CSP) Analysis

Every external origin and inline requirement verified from `index.html`, `src/firebase.js`, `src/components/SharedUI.jsx`, `src/campus.jsx`, `package.json`:

| Feature | Required CSP Directives | Verified Source |
|---|---|---|
| **App scripts & inline theme script** | `script-src 'self' 'unsafe-inline'` *(initially, or SHA-256 hash for the 7-line theme script in `index.html:7-15`)* + `https://apis.google.com` + `https://www.gstatic.com` | `index.html:7-15`, Firebase Google Sign-In popup SDK |
| **Google Fonts** | `style-src 'self' 'unsafe-inline' https://fonts.googleapis.com`; `font-src 'self' https://fonts.gstatic.com data:` | `index.html:17-19` |
| **KaTeX math rendering** | `style-src 'unsafe-inline'`; `font-src 'self' data:` (bundled KaTeX fonts in `dist/assets/`) | `SharedUI.jsx:2-3, 215` |
| **Firebase Auth / Google Sign-In** | `connect-src 'self' wss: ws: https://identitytoolkit.googleapis.com https://securetoken.googleapis.com https://firebase.googleapis.com https://firebaseinstallations.googleapis.com https://www.googleapis.com`; `frame-src 'self' https://leetaptitude.firebaseapp.com https://accounts.google.com` | `src/firebase.js:14-22` |
| **User Google avatars & QR/PDF** | `img-src 'self' data: blob: https://lh3.googleusercontent.com https://*.googleusercontent.com` | Google Sign-In `picture` field, QR data URLs in `admin_security.py:567` |
| **Charts (inline SVG + Recharts)** | `img-src 'self' data:`; `style-src 'unsafe-inline'` | `campus.jsx:46`, `BattlePage.jsx:305`, `AnalyticsPage.jsx` |
| **Live Battle WebSocket** | `connect-src 'self' ws: wss:` (restricted to app origin in production) | `BattlePage.jsx` (`/ws/battle/{room_id}`) |
| **Object/Frame protection** | `object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'` | Defense in depth |

**Safe Rollout Strategy (Phase 1):**
1. Ship `Content-Security-Policy-Report-Only` first in local/staging testing — verify Firebase login, Google Sign-In popup, KaTeX, Recharts, inline chart SVGs, Three.js sculpture, AI Tutor, Admin MFA QR code, and WebAuthn passkeys produce **zero violations**.
2. Switch to enforcing `Content-Security-Policy` once verified clean.
3. Replace `'unsafe-inline'` on `script-src` by hashing the exact inline theme script in `index.html` (keeping `'unsafe-inline'` only on `style-src` for KaTeX/Recharts inline styles).

Other headers enforced immediately on all responses:
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: camera=(), microphone=(), geolocation=()` (do **not** block `publickey-credentials-*` for WebAuthn!)
- `Strict-Transport-Security: max-age=31536000; includeSubDomains` (**only** when `LEET_HTTPS=1` or `APP_ENV=production`)

---

## 2. Student CSRF Protection (Zero-Breakage Rollout)

**Current gap verified by scanning every `fetch(` call in `src/`:**
- `src/components/SharedUI.jsx` (`apiJson`), `src/main.jsx` (`api`), and `src/webauthn.js` (`adminApi`) **already send `X-CSRF-Token`** when `leet_csrf` cookie exists.
- These **5 files make direct mutating `fetch()` calls without `X-CSRF-Token`:**
  1. `src/campus.jsx:557` (`POST /api/learn/solve`) & `:580` (`POST /api/game/run`)
  2. `src/feedback.jsx:55` (`POST /api/feedback`) & `:203` (`POST /api/admin/feedback/{fid}/reply`)
  3. `src/fire.jsx:33` (`POST /api/fire/answer`)
  4. `src/notifications.jsx:57` (`POST /api/notifications/{id}/read`) & `:69` (`POST /api/notifications/read-all`)
  5. `src/weekly.jsx:6` (`POST /api/weekly`)

**Safe Rollout Sequence (Phase 1):**
1. **Issue `leet_csrf` cookie on student sessions too** (`server.py:issue_session()`) — `httponly=False, samesite="strict", secure=(https_only)`. Store hash/value in existing `sessions.csrf_token` column.
2. **Do NOT break existing logged-in sessions during rollout:** Existing pre-Phase-1 sessions in SQLite have `csrf_token = ''`. Provide a migration/backfill or auto-issue on `GET /api/me` if `csrf_token` is empty so no user gets locked out on refresh.
3. **Update the 5 frontend files above** to include `X-CSRF-Token: getCookie('leet_csrf')` on every non-GET request (using a shared helper or `apiJson`).
4. **Enforce CSRF in backend** for all cookie-authenticated mutating `/api/*` routes **except** unauthenticated login/auth bootstrap routes (`/api/login`, `/api/auth/firebase`, `/api/auth/firebase/link`, `/api/admin/mfa/*`, `/api/admin/passkeys/login/*`).
5. **Preserve** existing `verify_admin_csrf` behavior and all 9 tests in `tests/test_admin_security.py`.
6. Note: Prebuilt `dist/` must be rebuilt (`npm run build`) **or** kept consistent — since Node.js is not installed on this machine, we will verify whether Node/npm is available before changing frontend files!

---

## 3. GZip Compression Side-Channel (BREACH) Risk Assessment

Enabling blanket `GZipMiddleware` on all HTTP responses carries a **BREACH/CRIME-style side-channel risk** if a compressed response reflects **both** attacker-controlled input **and** a secret (such as CSRF tokens, session tokens, or password reset tokens) in the same body.

**Safe GZip Strategy (Phase 1):**
- **DO compress:** Static JS/CSS/SVG/WOFF assets (e.g., `campus-*.js`, `index-*.js`, `*.css`) and non-secret read-only question/solution JSON (`/api/solutions/{chapter}`), where compression cuts payload size ~70–80%.
- **DO NOT compress:** Any auth/security/CSRF-bearing or secret-bearing endpoint:
  - `/api/login`, `/api/logout`, `/api/auth/*`, `/api/me`
  - `/api/admin/mfa/*`, `/api/admin/passkeys/*`, `/api/admin/security/*`
  - `/api/certificates/*/pdf` (already binary PDF)
- Implement a small selective compression wrapper (or apply compression only to safe content-types/paths excluding `/api/auth/`, `/api/login`, `/api/me`, `/api/admin/mfa/`, `/api/admin/passkeys/`, `/api/admin/security/`) rather than blind global `GZipMiddleware`.

---

## 4. Phase 1 Exact Scope (Reviewable Commit Breakdown)

| Commit | Files Modified | Exact Change |
|---|---|---|
| **1a — DB safety & indexes** | `server.py` | Add `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL` (file DB only), `PRAGMA busy_timeout = 10000` in `connect()`. Add 11 `CREATE INDEX IF NOT EXISTS` statements and additive `users.role` column in `ensure_schema()`. |
| **1b — Security headers & selective GZip** | `server.py`, `core/config.py` (new, optional minimal helper) | Security headers middleware (`CSP-Report-Only` first), `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, HSTS (HTTPS only). Selective GZip excluding auth/MFA/security endpoints. Disable `/docs`, `/redoc`, `/openapi.json` when `APP_ENV=production`. |
| **1c — Proxy trust, CSV injection & podium privacy** | `admin_security.py`, `admin_dashboard.py`, `weekly.py` | Check `TRUSTED_PROXIES` before trusting `X-Forwarded-For` in `client_ip()`. Sanitize CSV formula prefixes (`= + - @ \t \r`) in `export_students_csv()`. Apply `anonymous_leaderboard`/`anonymous_alias`/`public_profile` on weekly podium (`weekly.py:102`). |
| **1d — Student CSRF (backend + frontend)** | `server.py`, `src/campus.jsx`, `src/feedback.jsx`, `src/fire.jsx`, `src/notifications.jsx`, `src/weekly.jsx` | Issue `leet_csrf` cookie in `issue_session()` (and backfill on `/api/me` if empty). Send `X-CSRF-Token` from the 5 direct-fetch files. *(Requires `npm run build` for `dist/` — see Remaining Risks below.)* |
| **1e — Regression tests** | `tests/test_phase1_security.py` (new) | Tests for headers, CSP-Report-Only, selective GZip exclusion on auth routes, FK enforcement, `X-Forwarded-For` spoofing, CSV injection escaping, weekly podium anonymity, student CSRF, `/docs` disabled in prod. |

### Database Tables & Columns Modified in Phase 1
- **`users`**: Add 1 nullable-safe column with default: `role TEXT NOT NULL DEFAULT 'student'` (backfill `'admin'` for UIDs in `administrators`; `administrators` table untouched).
- **11 new indexes** (`CREATE INDEX IF NOT EXISTS`) on `sessions`, `notifications`, `feedback`, `feedback_replies`, `battle_players`, `battle_results`, `weekly_entries`, `question_attempts`, `user_achievements`, `fire_days`.
- **Zero tables dropped, zero rows deleted, zero existing columns altered.**

### Note on Remaining Risk: Node.js Not Installed Locally
During baseline setup, `node` and `npm` were **not** found on this Windows machine. Because `server.py` serves the prebuilt `LeetApptitude-React/dist/` folder, **Commit 1d's frontend edits (`src/*.jsx`) cannot be rebuilt into `dist/` locally without installing Node.js** (or running the build in CI/another machine). Commit 1a, 1b, 1c, and 1e are 100% pure Python backend changes and can be tested immediately with pytest.
