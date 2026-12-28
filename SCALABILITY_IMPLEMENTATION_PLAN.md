# LeetApptitude — Scalability Implementation Plan

> **Goal:** Remove every single-process bottleneck identified in `PERFORMANCE_AUDIT.md` and `SCALABILITY_GAPS.md` so FastAPI scales horizontally across multiple workers/instances.
> **Capacity Policy:** Exact concurrency numbers and latency SLOs will **only** be stated after Phase 10 load testing produces measured evidence.

---

## 1. Bottleneck-to-Solution Mapping

| Current Bottleneck | Phase | Target Solution |
|---|---|---|
| 5.33 MB `campus-*.js` uncompressed JS bundle | Phase 1 & 2 | Phase 1: `GZipMiddleware` immediate relief. Phase 2: remove `src/bank.js` from client bundle; serve questions via paginated API |
| SQLite `delete` journal mode + no pooling | Phase 1 & 5 | Phase 1: `WAL` mode + `busy_timeout` + missing indexes. Phase 5: PostgreSQL 16+ with connection pooling (`psycopg_pool` / PgBouncer) |
| `/api/leaderboard` N+1 (4–6 queries/user) | Phase 4 & 6 | Phase 4: single SQL CTE aggregation + `leaderboard_snapshots` refresh. Phase 6: Redis ZSET / short-TTL cache |
| `record_attempt()` full `COUNT(DISTINCT)` scan | Phase 4 | Track unique solves incrementally; batch mock test submission inserts |
| In-memory `BattleHub` WebSockets & timers | Phase 6 | Redis Pub/Sub channel per room (`battle:{room_id}`) + Redis-backed timer coordination with graceful recovery on restart |
| In-memory rate limiters (`_failed_logins`, `_burst_rate`) | Phase 6 | Redis atomic sliding-window counters shared across all API instances |
| In-memory AI single-flight locks & L1 cache | Phase 6 | Redis distributed lock (`SET NX PX`) + Redis L1 cache backed by PostgreSQL `ai_explanations` |
| `weekly.py` in-process SMTP daemon thread | Phase 7 | Dedicated background worker (`arq` or `Celery` on Redis) with retries, exponential backoff, and dead-letter visibility |
| Synchronous feedback inbox & unbounded `/api/game` | Phase 4 | Cursor/offset pagination on feedback, admin students, and solved-ID endpoints (retaining backward-compatible defaults) |
| Imperative DOM + `flushSync` in `campus.jsx` | Phase 8 | Standard React state/hooks, memoized lists, code-split routes, conditional timer interval (only when mock test is active) |

---

## 2. Distributed Live Battle Design (Phase 6)

```mermaid
sequenceDiagram
    participant P1 as Player 1 (Browser)
    participant API1 as FastAPI Pod A
    participant R as Redis Pub/Sub
    participant API2 as FastAPI Pod B
    participant P2 as Player 2 (Browser)
    participant PG as PostgreSQL

    P1->>API1: WS submit_answer (q_index, answer)
    API1->>PG: Atomic INSERT battle_answers + UPDATE battle_players
    API1->>R: PUBLISH battle:{room_id} state_update
    R-->>API1: state_update
    R-->>API2: state_update
    API1-->>P1: Push state_update
    API2-->>P2: Push state_update
```

- **State authority:** PostgreSQL remains the source of truth for room state, scores, and answers (atomic `ON CONFLICT DO NOTHING` prevents double scoring).
- **Fan-out:** Each FastAPI pod subscribes to Redis channels only for rooms with active local sockets.
- **Timer resilience:** Store `question_deadline` in PostgreSQL; scheduled timer job checks room state idempotently (`current_index == expected_index`) before advancing.

---

## 3. Background Worker Architecture (Phase 7)
Replace ad-hoc `threading.Thread` workers with a single stateless worker process consuming Redis queues:
- **`email` queue:** Weekly challenge reminders (batched, rate-limited for SMTP/provider quotas), admin security alerts.
- **`ai` queue:** Background explanation generation jobs (`ai_generation_jobs`) respecting daily Gemini budget and Ollama concurrency limit (`1`).
- **`maintenance` cron jobs:** Expired session/challenge cleanup, `leaderboard_snapshots` refresh, nightly DB backup to Object Storage.

---

## 4. Caching Policy
| Data | Layer | TTL / Invalidation |
|---|---|---|
| Static frontend JS/CSS/fonts | Vercel CDN | Immutable (content-hashed filenames) |
| Topics list & formula metadata | CDN / Redis | 1 hour; invalidated on admin topic update |
| Question text/options (NO keys) | Redis | 15 min; invalidated on admin question override |
| Leaderboard pages | Redis + `leaderboard_snapshots` | 30–60s TTL |
| AI verified explanations | Redis L1 + PostgreSQL L2 | Persistent; invalidated on question revision change |
| Auth sessions & active assessment state | PostgreSQL (never stale cache) | Strongly consistent |

---

## 5. Performance Validation Targets (To Be Measured, Not Assumed)
Track before/after metrics in `IMPLEMENTATION_PROGRESS.md`:
- Frontend `campus` bundle size (baseline: **5,332.1 KB** uncompressed).
- `/api/leaderboard` SQL query count (baseline: **~5 × N users** → target: **1–2 queries** or cache hit).
- `POST /api/game/run` / mock submit latency (p50, p95, p99).
- Weekly Challenge peak save latency (p50, p95, p99) under simulated concurrent load.
- Live Battle WebSocket message delivery latency under multi-worker deployment.
