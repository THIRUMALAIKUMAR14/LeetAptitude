# LeetApptitude — Prioritized Implementation Roadmap

> **Current State:** **C. BETA TESTING READY** (Phases 1–4 complete locally; `38/38` tests passing).

---

## Stage 1 — Quick Pre-Production Hardening (No External Infra Required)
1. Complete manual logged-in browser walkthrough (`Learn → Mock Test → Daily Fire → Weekly Challenge → Profile → Roadmap`).
2. Promote `Content-Security-Policy-Report-Only` → enforcing `Content-Security-Policy`.
3. Remove hardcoded admin email from `src/main.jsx` and backend modules (rely on `users.role` + `ADMIN_EMAIL` env).
4. Add `DOMPurify` wrapper for `dangerouslySetInnerHTML`, fail-fast check for `LEET_MFA_MASTER_KEY` in production, and optional `CORSMiddleware` allowlist.
5. Add `/healthz` + `/readyz` probes and structured JSON logging with request correlation IDs.
6. Paginate `/api/admin/feedback` and `/api/feedback/mine`; add `Dockerfile.api`, `Dockerfile.worker`, `docker-compose.yml`, and GitHub Actions CI.
7. Install Git for Windows and commit the verified baseline milestone.

## Stage 2 — Cloud Scale & Reliability (Phases 5–7)
- **Phase 5:** Provision staging **PostgreSQL 16+** + PgBouncer → run idempotent ETL + SHA-256 parity check → verify all `38+` tests on PostgreSQL.
- **Phase 6:** Provision **Redis 7+** → move `BattleHub` Pub/Sub, rate limiters, AI single-flight locks/L1 cache, and leaderboard cache to Redis.
- **Phase 7:** Extract **dedicated background worker** (`arq` / Celery) replacing `weekly.py` daemon thread (`@app.on_event`); schedule automated encrypted backups to S3/R2.

## Stage 3 — Frontend Polish, Deployment & Load Testing (Phases 8–10)
- **Phase 8:** Refactor `src/campus.jsx` away from `flushSync`/imperative DOM delegation; run axe/WCAG + mobile viewport audit + Lighthouse Core Web Vitals.
- **Phase 9:** Deploy **Vercel CDN** + production FastAPI/Worker containers + Sentry/Prometheus alerts + execute full restore drill.
- **Phase 10:** Execute **k6/Locust** progressive load test (`10 → 50 → 200 → 500 → 1,000+` VUs + 30–60 min soak test) before claiming production concurrency capacity.
