# LeetApptitude — Complete Issue Register (Audit-Only)

| ID | Severity | Component | Description | Evidence | Recommended Fix | Complexity |
|---|---|---|---|---|---|---|
| **ISS-01** | **CRITICAL** | Data / Scale | Single-file SQLite (`18.82 MB`) + in-process `BattleHub`/rate-limits prevent multi-worker scaling (500–1,000+ concurrent users) | `server.py`, `battle.py`, `SCALABILITY_AUDIT_REPORT.md` | Migrate to PostgreSQL 16+ (PgBouncer) + Redis 7+ (Phases 5–6) | High |
| **ISS-02** | **CRITICAL** | Recovery | No automated off-host encrypted backups or PITR | Manual local files in `backups/` only | Schedule nightly encrypted `pg_dump` to S3/R2 + monthly restore drills | Medium |
| **ISS-03** | **HIGH** | Availability | No `Dockerfile`, `docker-compose.yml`, CI/CD pipeline, `/healthz`+`/readyz`, or process supervisor | Repo root inspection | Add containers, GitHub Actions, readiness/liveness probes | Medium |
| **ISS-04** | **HIGH** | Security | `Content-Security-Policy` is `Report-Only` | `server.py` middleware | Verify 0 violations in logged-in browser, then enforce | Low |
| **SEC-02** | **HIGH** | Security | Hardcoded admin email in `src/main.jsx:21` and 4 backend files | Source grep | Move to DB `users.role` + backend-only `ADMIN_EMAIL` env var | Low |
| **ISS-05** | **HIGH** | Observability | Stdlib `logging` only — no structured JSON logs, request IDs, metrics, or Sentry | Backend grep | Add JSON logging + Prometheus/OTel + error tracking | Medium |
| **ISS-06** | **MEDIUM** | Security | `dangerouslySetInnerHTML` used without `DOMPurify` | `SharedUI.jsx`, `campus.jsx`, `fire.jsx`, `weekly.jsx`, `BattlePage.jsx`, `CompaniesPage.jsx` | Wrap SVG/KaTeX HTML with `DOMPurify` | Low |
| **ISS-07** | **MEDIUM** | Security | No fail-fast check if `LEET_MFA_MASTER_KEY` is missing in `APP_ENV=production` | `admin_security.py:51` | Raise startup error in production if key absent | Low |
| **ISS-08** | **MEDIUM** | Security | No explicit `CORSMiddleware` allowlist for split-origin deployments | Backend grep | Add strict origin allowlist env var if split-origin | Low |
| **ISS-09** | **MEDIUM** | Maintainability | `src/campus.jsx` uses imperative DOM delegation + `flushSync` + continuous 500ms timer | `src/campus.jsx` | Incremental React component refactor (Phase 8) | High |
| **ISS-10** | **MEDIUM** | Reliability | `weekly.py` uses deprecated `@app.on_event` daemon SMTP thread | `weekly.py:83,86` | Migrate to FastAPI `lifespan` + dedicated worker (Phase 7) | Medium |
| **ISS-11** | **MEDIUM** | Performance | `/api/admin/feedback` and `/api/feedback/mine` lack pagination | `server.py` | Add limit/offset pagination + `LEFT JOIN`/batch replies | Low |
| **ISS-12** | **MEDIUM** | QA / UX | No automated WCAG/axe scan, Lighthouse CWV, or real-device mobile check | Audit scope | Run axe + Lighthouse + mobile viewport pass | Low |
| **ISS-13** | **LOW** | Deps | Firebase packages list `node >=22/24` (built cleanly on Node `20.19.0`) | `npm ci` warnings | Use Node `22 LTS` in CI/Vercel | Low |
| **ISS-14** | **LOW** | Deps | `protobuf 7.37.1` vs `google-ai-generativelanguage` warning + `gmpy2` Windows DLL notice | `pip` / pytest warnings | Pin clean `requirements.lock` | Low |
| **ISS-15** | **LOW** | Tooling | `git` CLI not installed locally | `Get-Command git` | Install Git for Windows and commit milestone | Low |
| **ISS-16** | **LOW** | Assets | KaTeX ships `.ttf`/`.woff` alongside `.woff2` (~600 KB extra) | `dist/assets/KaTeX_*` | Optionally emit `.woff2` only | Low |
