# LeetApptitude — Deployment Checklist (`DEPLOYMENT_CHECKLIST.md`)

> Do **not** deploy to public production until every item in Sections 1–5 is checked and signed off.

## 1. Pre-Deployment Verification
- [ ] All automated tests pass (`python -m pytest -q`).
- [ ] Frontend production build succeeds (`npm ci && npm audit --audit-level=high && npm run build`).
- [ ] Legacy `BOOK` / answer-key leak scan returns `0` hits on `dist/assets/*.js`.
- [ ] Read-only DB check passes (`python scripts/pg_migration_readiness.py` -> `integrity_check=ok`, `foreign_key_violations=0`).
- [ ] Verified pre-deployment backup stored off-host and restore-tested.

## 2. Environment & Secrets
- [ ] Copy values from `PRODUCTION_ENV_TEMPLATE.md` into your secret manager (never commit `.env`).
- [ ] `APP_ENV=production` and `LEET_HTTPS=1`.
- [ ] `LEET_MFA_MASTER_KEY` is a valid, persistent 32-byte URL-safe base64 Fernet key (fail-fast enforced at startup).
- [ ] `LEET_DEPRECATE_BULK_SOLUTIONS=1` and `LEET_ENFORCE_STUDENT_CSRF=1`.
- [ ] `FIREBASE_CHECK_REVOKED=1` and valid `FIREBASE_PROJECT_ID` / service account path.
- [ ] `CORS_ALLOWED_ORIGINS` restricted to the exact production frontend domain(s) (no wildcard `*`).
- [ ] `ADMIN_EMAIL` configured in backend environment.
- [ ] `LEET_RP_ID` and `LEET_RP_ORIGIN` match the HTTPS production domain for WebAuthn passkeys.

## 3. Infrastructure & Data Layer
- [ ] PostgreSQL 16+ provisioned with TLS, automated daily backups, and point-in-time recovery (PITR).
- [ ] Staging migration executed and verified (row counts, FK integrity, 39 topics, 5,532 questions, user progress).
- [ ] Redis 7+ provisioned with auth and TLS for distributed rate limits, AI locks, and `BattleHub` pub/sub.
- [ ] Dedicated worker (`Dockerfile.worker`) deployed for scheduled Weekly Challenge emails and cleanup jobs.
- [ ] Database and Redis ports are **private** (never exposed directly to the public internet).

## 4. HTTPS, Domain & Security Headers
- [ ] TLS certificate active (auto-renew enabled) with HTTP→HTTPS redirect.
- [ ] Reverse proxy forwards `X-Forwarded-Proto` / `X-Forwarded-For` and `TRUSTED_PROXIES` is configured.
- [ ] Confirm logged-in routes produce zero `Content-Security-Policy-Report-Only` violations before switching to enforcing CSP.

## 5. Post-Deployment Smoke Checks
- [ ] `GET /healthz` returns `200 {"status":"ok"}` with `X-Request-ID`.
- [ ] `GET /readyz` returns `200 {"status":"ready", ...}`.
- [ ] `GET /api/solutions/1` returns `410 Gone`.
- [ ] `GET /api/topics` unauthenticated returns `401`.
- [ ] Student login, Learn reveal, Mock Test start/submit, Daily Fire, Weekly Challenge, and Admin MFA/Passkey login verified.
- [ ] Error monitoring and uptime alerts verified active.
