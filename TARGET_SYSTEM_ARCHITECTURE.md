# LeetApptitude — Target System Architecture

> **Status:** Proposed target architecture — awaiting approval before modifying application code.
> **Baseline Sources:** `CURRENT_ARCHITECTURE.md`, `CURRENT_DATABASE_DESIGN.md`, `SECURITY_AUDIT.md`, `PERFORMANCE_AUDIT.md`, `SCALABILITY_GAPS.md`.
> **Guiding Principle:** Evolve the existing modular FastAPI + React 18 monolith into a production-grade, horizontally scalable EdTech platform **without** rebuilding from scratch or introducing unnecessary microservices.

---

## 1. Layered Production Architecture

Aligned with the target 5-layer blueprint:

```mermaid
flowchart TD
    L1["Layer 1 — Users & Access\nStudents · Admins · Mobile · Desktop"]
    L2["Layer 2 — Delivery & Protection\nVercel CDN · HTTPS/TLS 1.3 · Security Headers · WAF · Edge Rate Limits"]
    L3["Layer 3 — React 18 + Vite Frontend\nLearn · Mock Test · Weekly Challenge · Live Battle · Profile · Admin\n(No answer keys in bundle, code-split routes)"]
    L4["Layer 4 — FastAPI Application (Stateless API Pods)\nAuth (Firebase + Admin MFA/WebAuthn) · Assessment Engine\nAI Tutor · Gamification · Admin APIs · WebSocket Gateway"]

    PG[("PostgreSQL 16+\nPersistent canonical DB\n+ PgBouncer Pool")]
    Redis[("Redis 7+\nBattleHub Pub/Sub · Rate Limits\nAI Cache & Locks · Leaderboard ZSETs")]
    Workers["Background Workers\n(arq / Celery)\nEmail Jobs · AI Batch Queue · Snapshots"]
    Obj["Object Storage (S3 / R2)\nEncrypted DB Backups · CSV/PDF Exports"]
    Obs["Monitoring & Recovery\nStructured JSON Logs · Prometheus/OTel Metrics\nAlerts · Automated Backups · Restore Drills"]

    L1 --> L2 --> L3 -->|"HTTPS REST + WSS"| L4
    L4 --> PG
    L4 --> Redis
    L4 -->|"Enqueue jobs"| Redis
    Redis --> Workers
    Workers --> PG
    Workers --> Obj
    L4 --> Obj
    L4 -.-> Obs
    Workers -.-> Obs
    PG -.-> Obs
    Redis -.-> Obs
```

---

## 2. Layer-by-Layer Design

### Layer 1 — Users & Access
- **Students:** Mobile and desktop browsers; authenticate via Firebase Auth (Google Sign-In or email/password with email verification).
- **Admins:** Desktop/mobile browsers; authenticate via password + **mandatory TOTP MFA or WebAuthn Passkey** (preserving `admin_security.py`).
- **Public Verification:** Unauthenticated read-only certificate verification (`GET /api/verify-certificate/{id}`).

### Layer 2 — Delivery & Protection
- **Vercel CDN** hosts the static React 18 + Vite build (`dist/`), serving hashed assets with HTTP/2, Brotli/Gzip, and immutable caching (`Cache-Control: public, max-age=31536000, immutable`).
- **API Edge / Reverse Proxy:** HTTPS termination (TLS 1.2/1.3), HSTS, WAF, trusted proxy IP forwarding (`X-Forwarded-For` accepted **only** from trusted proxy CIDRs), and baseline edge rate limiting.
- **Security Headers:** `Content-Security-Policy`, `Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`.

### Layer 3 — React 18 + Vite Frontend (Zero Answer Keys)
- **Preserve visual identity:** Keep the existing Crystal-3D aesthetic, pastel Light / Dark / System themes, and 39-topic structure.
- **Eliminate `src/bank.js` from client bundle:** Replace the 5.33 MB `campus-*.js` chunk with server-paginated API fetches (`GET /api/topics`, `GET /api/topics/{id}/questions`, `GET /api/questions/{id}`). Target initial app chunk < 250 KB gzipped.
- **Remove imperative DOM delegation + `flushSync`:** Incrementally migrate `src/campus.jsx`'s Learn, Browse, and Mock Test views to clean React components with `react-router` (or hash-compatible wrapper preserving `#learn/...`, `#weekly`, `#battle`, `#verify-certificate/...` URLs).
- **UX Improvements (non-destructive):** Faster topic search/filter, clear formula drawer, persistent mock-test progress indicator, streamlined mistake review queue, and accessible keyboard navigation/focus states.
- **Cookie + CSRF strategy:** Same-origin proxy via Vercel rewrites (`/api/*` → FastAPI backend) or apex/subdomain cookies (`Secure; HttpOnly; SameSite=Lax/Strict`) with `X-CSRF-Token` attached on all mutating requests for both students and admins.

### Layer 4 — FastAPI Application (Stateless, Multi-Worker Safe)
Keep the existing modular `install_*` router structure — refactor internals, don't split into microservices:

| Module | Target Responsibility | Key Change from Current |
|---|---|---|
| `core/config.py` (new) | Typed settings (`APP_ENV`, DB URL, Redis URL, secrets validation) | Fail-fast in `staging`/`prod` if secrets missing; remove hardcoded `ADMIN_EMAIL` |
| `core/db.py` (new) | SQLAlchemy/asyncpg or psycopg3 connection pool + repository helpers | Replaces per-request `sqlite3.connect()`; supports SQLite (local/tests) during transition & PostgreSQL (staging/prod) |
| `server.py` | App factory, lifespan hooks, security headers, `GZipMiddleware`, `/healthz` + `/readyz` | Replaces deprecated `@app.on_event`; adds structured request logging + correlation IDs |
| `auth` (`server.py` + `admin_security.py`) | Firebase student auth + Admin MFA/WebAuthn + RBAC roles | Preserve all MFA/passkey flows; extend CSRF check to students; add `check_revoked` option |
| `question_bank.py` + new question routes | Canonical DB-backed question delivery (no answer keys until submitted/revealed in Learn mode) | Replaces regex parsing of `src/bank.js` |
| `mock_engine.py` (new, evolving `game.py`) | **Server-authoritative mock test engine** (`start`, `answer`, `state`, `submit`) | Server owns question set, deadline, timing, and scoring; preserves idempotent receipts |
| `weekly.py` | Weekly Challenge (Sunday 7–8 PM IST) | Reads questions/keys from canonical DB; respects user anonymity flags on podium; dispatches reminders to worker queue |
| `battle.py` | Live 1v1 Battle REST + WebSocket gateway | `BattleHub` broadcasts via **Redis Pub/Sub**; timers coordinated via Redis/worker; graceful reconnect |
| `leaderboard` (extracted from `battle.py`) | Single-query SQL CTE + Redis ZSET/snapshot cache | Eliminates 5,000+ N+1 queries per request |
| `learning_features.py` | Profile, heatmap, analytics, bookmarks, mistakes, spaced repetition | Uses indexed rollups instead of full `COUNT(DISTINCT)` scans per answer |
| `gamification.py` | Achievements, certificates (PDF cached in object storage), company tracks | Same eligibility rules; caches generated PDFs |
| `ai/` | Hybrid AI Tutor (`Cache -> Gemini -> Ollama -> Original`) | Single-flight locks & L1 cache moved to **Redis**; batch queue processed by background worker |
| `admin_dashboard.py` | Admin CRUD, CSV export (formula-safe), backups to Object Storage | Enforces DB RBAC role; async/streaming exports |

### Layer 5 — Data, Async & Recovery
- **PostgreSQL 16+:** Single source of truth for users, sessions, questions, options, solutions, mock sessions, weekly challenges, battles, analytics, AI cache, and audit logs.
- **Redis 7+:**
  1. `battle:{room_id}` Pub/Sub channel for cross-worker WebSocket fan-out.
  2. Sliding-window rate limiters (`rl:auth:*`, `rl:ai:*`, `rl:api:*`).
  3. AI L1 cache (`ai:exp:{cache_key}`) + distributed single-flight lock (`lock:ai:{cache_key}`).
  4. Leaderboard sorted sets/cached JSON payloads (`lb:{mode}:{key}`, short TTL + event invalidation).
  5. Job queue backend for background workers.
- **Background Workers:** Single worker service running asynchronous jobs:
  - Transactional email delivery (weekly reminders, admin security alerts) with exponential backoff & dead-letter tracking.
  - AI explanation background generation queue (`ai_generation_jobs`).
  - Periodic leaderboard snapshot refresh & expired session/challenge cleanup.
- **Object Storage (S3 / Cloudflare R2):** Encrypted nightly DB backups, cached certificate PDFs, and large admin CSV exports.

---

## 3. Dependency-Aware 10-Phase Roadmap

| Phase | Scope | Depends On | Risk |
|---|---|---|---|
| **Phase 1** | Critical security fixes: headers, `GZipMiddleware`, `PRAGMA foreign_keys=ON`/`WAL`, missing SQLite indexes, CSV sanitization, `X-Forwarded-For` proxy trust, student CSRF, weekly podium anonymity, hide `/docs` in prod, remove hardcoded admin email from frontend | None | Low |
| **Phase 2** | Move questions, options, keys & solutions to backend API (`src/bank.js` removed from client bundle); add Learn/Daily/Weekly/Battle APIs that never leak answer keys | Phase 1 | Medium |
| **Phase 3** | Server-authoritative Mock Test engine (`POST /api/mock/start`, `/answer`, `/submit`) with server deadlines & timing | Phase 2 | Medium |
| **Phase 4** | Optimize `/api/leaderboard` (eliminate N+1), `record_attempt()`, feedback pagination, admin student queries | Phase 1 | Low |
| **Phase 5** | Migrate SQLite → PostgreSQL 16+ via dual-engine config + idempotent ETL + zero-data-loss verification in staging | Phases 2–4 | High |
| **Phase 6** | Introduce Redis for distributed `BattleHub` Pub/Sub, rate limiting, AI locks/cache, and leaderboard caching | Phase 5 | Medium |
| **Phase 7** | Dedicated background worker (email, AI batch queue, cleanup, snapshots) replacing `weekly.py` daemon thread | Phase 6 | Medium |
| **Phase 8** | React performance & UX polish: remove imperative DOM delegation/`flushSync`, route code splitting, lazy charts/3D, accessible topic/formula/mistake UX | Phases 2–3 | Low–Med |
| **Phase 9** | Monitoring, alerting, CI/CD, Vercel + backend/worker deployment, automated backups & restore drill | Phases 5–7 | Medium |
| **Phase 10** | Progressive load testing (k6/Locust) across normal browsing, Mock Test burst, Weekly Challenge Sunday peak, and Live Battles | Phase 9 | Low |

---

## 4. Non-Negotiable Constraints Check
- **No rebuild from scratch:** All 19 existing pytest suites stay green and expand each phase.
- **No question content changes:** Exact text, options, keys, formulas, charts, and book solutions from `src/bank.js`, `keys.json`, `choices.json`, `data/*.json` are imported verbatim with checksum verification.
- **Zero data loss:** Staging dry-run + row-count & content-hash parity check before any production cutover.
- **No fabricated SLAs:** Concurrency capacity and uptime targets will only be claimed after Phase 10 load tests produce measured evidence.
