# LeetApptitude — Security Audit Report (Audit-Only)

> **Baseline:** OWASP Top 10 aligned defensive review. Zero exploits run against external systems; zero files modified.

---

## 1. Controls Verified Passing (PASS)
- **Password Hashing:** `hashlib.scrypt(n=2**15, r=8, p=1)` + constant-time `secrets.compare_digest` (`server.py`).
- **Admin MFA & Passkeys:** Fernet-encrypted TOTP secrets, replay step check (`last_totp_step`), HMAC-SHA256 single-use recovery codes, WebAuthn passkeys, 15-min idle / 12-hr absolute expiry, 10-min recent-auth window (`admin_security.py`).
- **Answer-Key & Bulk Solution Protection:** `src/bank.js` removed from Vite bundle (`0` leaks in `16` JS files); `GET /api/solutions/{chapter}` returns **HTTP `410 Gone`** by default.
- **CSRF Protection:** Double-submit cookie `leet_csrf` + `X-CSRF-Token` enforced on **both** admin and student mutations by default (`LEET_ENFORCE_STUDENT_CSRF=1`).
- **Session Fixation & Cookie Flags:** New `leet_session` token issued on every login; `HttpOnly; SameSite=strict`; `Secure` when `LEET_HTTPS=1` or `APP_ENV=production`.
- **Injection & Access Control:** Parameterized SQL throughout; path traversal blocked; IDOR tests (`403`) pass on mock sessions, locks, and admin routes; brute-force rate limit (`429`) passes.
- **AptiAI & Assessment Guard:** `check_active_assessment_block()` blocks Learn reveal & AptiAI (`403`) during active Mock Tests, Live Battles, Weekly Challenges, and Company Assessments across multiple browsers.

## 2. Open Security Findings

| ID | Severity | Vulnerability | Affected File | Remediation |
|---|---|---|---|---|
| **SEC-01** | High | `Content-Security-Policy` is `Report-Only` (not yet enforcing) | `server.py` | Confirm 0 violations in logged-in browser, then promote header to `Content-Security-Policy` |
| **SEC-02** | High | Hardcoded admin email in public frontend bundle & backend modules | `src/main.jsx:21`, `server.py:42`, `admin_security.py:30`, `weekly.py:19`, `cleanup_students.py:9` | Remove from frontend; rely on DB `users.role` + backend-only `ADMIN_EMAIL` env var |
| **SEC-03** | Medium | In-memory rate limiters reset on restart & don't share across workers | `server.py:66`, `ai/routes.py:32`, `questions_api.py:24` | Move to Redis sliding-window counters (Phase 6) |
| **SEC-04** | Medium | `dangerouslySetInnerHTML` without `DOMPurify` | `SharedUI.jsx:215`, `campus.jsx`, `fire.jsx`, `weekly.jsx`, `BattlePage.jsx`, `CompaniesPage.jsx` | Wrap SVG/KaTeX HTML with `DOMPurify` |
| **SEC-05** | Medium | No fail-fast check if `LEET_MFA_MASTER_KEY` is missing in production | `admin_security.py:51` | Refuse startup in `APP_ENV=production` if key missing |
| **SEC-06** | Medium | No explicit `CORSMiddleware` configured for split-origin Vercel deploy | `server.py` | Add strict origin allowlist only if frontend & API use separate origins |
| **SEC-07** | Low | `firebase_auth.verify_id_token(..., check_revoked=False)` | `server.py:324` | Enable `check_revoked=True` via env toggle for high-assurance flows |
| **SEC-08** | Low | `google-ai-generativelanguage` `protobuf<6` vs installed `7.37.1` warning | Python env | Pin clean compatible dependency set in `requirements.lock` |
