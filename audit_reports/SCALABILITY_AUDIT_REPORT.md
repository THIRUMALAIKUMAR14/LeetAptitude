# LeetApptitude — Scalability Audit Report (Audit-Only)

> **Policy:** Clearly separates **measured evidence** from **architectural estimates**. No unmeasured concurrency capacity is claimed as guaranteed.

---

## 1. Hypothetical Load Capacity Assessment

| Concurrent Users | Current Single-Node SQLite Assessment | Basis |
|---|---|---|
| **10 users** | Comfortable | **Measured** (6 concurrent mock starts + 5 concurrent submits passed cleanly; `p50` 8–56ms on 50-user DB) |
| **50 users** | Likely comfortable for read-heavy usage | **Partially measured** (`O(1)` leaderboard = 7 queries, `p95=36.11ms`; full 50-VU HTTP+WS test not run) |
| **100 users** | Borderline during simultaneous Weekly Challenge writes | **Estimate** — SQLite WAL handles concurrent reads well, but `BEGIN IMMEDIATE` writes serialize |
| **500 users** | **Bottleneck expected** | **Estimate** — single SQLite writer lock + per-request connections + in-process `BattleHub` + synchronous SMTP loop |
| **1,000+ users** | **Not supported by current single-node stack** | **Architectural certainty** — requires PostgreSQL + PgBouncer + Redis + dedicated worker + multi-instance FastAPI |

## 2. Structural Blockers to Multi-Worker / Multi-Node Scale
1. **SQLite single-file DB (`18.82 MB`)** — cannot be shared across containers; writes serialize.
2. **In-memory `BattleHub` (`battle.py`)** — WebSocket rooms and `asyncio.Task` timers are isolated per process.
3. **In-memory rate limiters** — `_failed_logins`, `_reveal_rate`, `_burst_rate` are per process.
4. **In-memory AI single-flight locks & L1 cache** — multiple workers can duplicate upstream Gemini calls.
5. **In-process SMTP daemon thread (`weekly.py`)** — starts inside every worker using deprecated `@app.on_event`.
6. **Local filesystem backups (`backups/`) & `.mfa_master.key`** — ephemeral containers lose local files.

## 3. Required Infrastructure for 1,000+ Concurrent Users
- **PostgreSQL 16+** + **PgBouncer** connection pooling (Phase 5)
- **Redis 7+** for `BattleHub` Pub/Sub, rate limiting, AI locks/cache, leaderboard cache (Phase 6)
- **Dedicated Background Worker** (`arq` / Celery) for email, AI batch queue, cleanup, snapshots (Phase 7)
- **Vercel CDN** for static frontend + **2+ FastAPI containers** behind TLS load balancer + **S3/R2** backups (Phase 9)
- **k6/Locust** validation at `10 → 50 → 200 → 500 → 1,000+` VUs (Phase 10)
