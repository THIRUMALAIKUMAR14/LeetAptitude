# LeetApptitude — Scalability Gaps

> **Goal:** Identify every structural blocker preventing LeetApptitude from scaling reliably from a single local laptop to thousands of concurrent students in production.

---

## 1. Horizontal Scaling Blockers (Multi-Worker / Multi-Instance)

Running more than 1 Uvicorn worker (`--workers 4`) or deploying 2+ containers behind a load balancer will **break core features** today:

| Component | Location | Why It Breaks Under Multi-Worker / Multi-Node | Target Production Solution |
|---|---|---|---|
| **Live 1v1 Battle Hub** | `battle.py:42-67` | `BattleHub.connections` (active WebSockets) and `BattleHub.timers` (`asyncio.Task` timers) live strictly in process memory. Two players connected to different workers cannot see each other's moves or receive timer advances. | Redis Pub/Sub for WebSocket fan-out + Redis/Celery/arq delayed jobs (or single-owner room routing) for timers. |
| **Auth & AI Rate Limiting** | `server.py:66` (`_failed_logins`), `ai/routes.py:32` (`_burst_rate`) | In-memory `defaultdict(list)` dicts. Limits reset on restart and are divided independently across workers. | Redis sliding-window / token-bucket counters. |
| **AI Single-Flight Locks & L1 Cache** | `ai/services/explanation_cache.py` | In-memory locks & LRU cache mean multiple workers can trigger duplicate paid Gemini calls for the same uncached question. | Redis distributed lock (`SET NX PX`) + Redis L1 cache backed by PostgreSQL. |
| **Weekly Mail Worker** | `weekly.py:76-87` | `threading.Thread` starts inside **every** worker process via deprecated `@app.on_event('startup')`. Multiple workers contend on SQLite `mail_jobs` and SMTP throughput is capped synchronously. | Dedicated background worker service (Celery / arq / Dramatiq) consuming a durable queue with transactional email provider (SES / Resend / Postmark). |
| **SQLite Database** | `server.py:94-95`, `accounts.sqlite3` | Single-file DB with `delete` journal mode cannot handle high concurrent write throughput or be shared across multiple container hosts/nodes. | Managed PostgreSQL 16+ with connection pooling (PgBouncer) and read replicas for analytics/leaderboards. |
| **Local Disk Artifacts** | `admin_dashboard.py:27` (`backups_store/`), `.mfa_master.key` | Local filesystem paths break in ephemeral/autoscaled containers. | S3-compatible object storage for backups/exports; Secrets Manager / Vault / KMS for `LEET_MFA_MASTER_KEY` and API keys. |

---

## 2. Database Scalability Gaps
- **Write Lock Serialization:** During peak Sunday **Weekly Challenge (7–8 PM IST)**, hundreds of students saving answers simultaneously (`POST /api/weekly` runs `BEGIN IMMEDIATE`) plus active `record_attempt()` calls will collide on SQLite's single-writer lock.
- **Unindexed Full-Table Scans:** Missing indexes on `sessions(expires)`, `sessions(user_id)`, `notifications(uid, read_at)`, `battle_results(winner_uid)`, `weekly_entries(uid)`, `feedback(uid)` will degrade linearly with table growth.
- **O(N) Leaderboard Computation:** `/api/leaderboard` does not scale beyond a few hundred users due to per-user N+1 queries. Needs precomputed ranked tables / Redis Sorted Sets (`ZADD`/`ZREVRANGE`).
- **Dual-Write Schema Bloat:** Maintaining both legacy tables (`mastery`, `runs`, `learn_solves`, `fire_solves`) and normalized tables (`question_attempts`, `topic_progress`, `daily_activity`) doubles write load and creates drift risk.
- **No Data Retention / Archival Policy:** `question_attempts`, `ai_usage_logs`, `ai_error_logs`, `admin_security_logs`, `security_audit_logs`, `mail_jobs`, and expired `sessions`/`admin_auth_challenges` grow unbounded.

---

## 3. Operational & Reliability Gaps
1. **No Containerization or IaC:** No `Dockerfile`, `docker-compose.yml`, reverse proxy config (Nginx/Caddy/Traefik), or automated CI/CD pipeline (build, lint, test, deploy).
2. **No Environment Separation:** Single hardcoded `ADMIN` email and local `.env` workflow; no explicit `dev` / `staging` / `prod` configuration validation (fail-fast on missing secrets like `LEET_MFA_MASTER_KEY` or `LEET_HTTPS=1`).
3. **No Observability:**
   - Standard `logging` only — no structured JSON logs, request correlation IDs, or centralized log shipping.
   - No metrics (Prometheus/OpenTelemetry): request latency, error rates, WS active rooms, DB pool saturation, AI cache hit rate, queue depth.
   - No error tracking (e.g., Sentry).
   - Single `/api/health` endpoint does not distinguish liveness vs. readiness (DB connectivity, migrations version, Redis health).
4. **No Automated Backup / PITR:** Backups are manual button clicks stored on the same local disk (`backups_store/`). Production requires automated daily encrypted snapshots + WAL/PITR off-host with periodic automated restore drills.
5. **No Graceful Shutdown for Active Battles:** Stopping the server kills all in-memory `asyncio.Task` battle timers, leaving active rooms stuck in `status='active'` until manually reconciled.
6. **Frontend Delivery:** Static assets are served by FastAPI/Uvicorn instead of a CDN / object storage + Nginx with HTTP/2, Brotli/Gzip, and immutable cache headers on hashed `/assets/*`.
7. **Monolithic Frontend Question Bank:** Delivering 5.33 MB of questions inside JS blocks mobile/low-bandwidth growth. Question metadata & items must be paginated/fetched via CDN-cached or API endpoints.

---

## 4. Recommended Phased Transformation Roadmap

*(For discussion — awaiting your approval before making any changes)*

1. **Phase 1 — Immediate Security & Quick Wins (Zero Migration Risk)**
   - Add security headers middleware (`CSP`, `HSTS`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`).
   - Add `GZipMiddleware` in FastAPI.
   - Enable `PRAGMA foreign_keys = ON` and `PRAGMA journal_mode = WAL` in `connect()`.
   - Add the 8–10 missing SQLite indexes.
   - Fix CSV formula injection in `export_students_csv`.
   - Fix `X-Forwarded-For` trust check, disable `/docs`/`/redoc` in prod, add CSRF protection to student mutations, respect privacy flags on weekly podium.
2. **Phase 2 — Assessment Integrity & API Refactor**
   - Move `src/bank.js` questions/keys strictly to backend DB/API (never expose `correct_answer` or solutions in client JS bundle!).
   - Shrink `campus-*.js` from **5.33 MB → ~200 KB**.
   - Implement server-side Mock Test sessions with server-enforced deadlines and scoring.
   - Fix `/api/leaderboard` N+1 storm with single-query aggregation + snapshot caching.
   - Remove hardcoded admin email from source/frontend; adopt DB RBAC roles.
3. **Phase 3 — Production Infrastructure & Horizontal Scale**
   - Containerize (`Dockerfile`, `docker-compose.yml` with FastAPI + PostgreSQL + Redis + dedicated worker + Nginx).
   - Migrate SQLite → PostgreSQL 16+ with an idempotent, verified zero-data-loss ETL script.
   - Move `BattleHub` Pub/Sub, rate limiters, single-flight AI locks, and L1 cache to Redis.
   - Extract `weekly.py` email loop & AI batch queue to a dedicated background worker.
   - Add structured logging, Prometheus/OpenTelemetry metrics, liveness/readiness probes, and CI/CD pipeline.
4. **Phase 4 — Frontend Modernization & Testing**
   - Refactor `src/campus.jsx` from imperative DOM delegation + `flushSync` to clean React components + router.
   - Add automated load testing (e.g., k6/Locust) targeting the Sunday Weekly Challenge peak and concurrent Live Battles.
