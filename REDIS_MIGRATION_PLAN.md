# LeetApptitude — In-Memory State Audit & Redis Migration Plan (`REDIS_MIGRATION_PLAN.md`)

> **Current Status:** All components below work reliably on a **single FastAPI worker process**. Migrating them to **Redis 7+** is required before scaling to multiple API replicas horizontally. No breaking changes were introduced locally.

## 1. Audited In-Memory Structures

| Module & Symbol | Purpose | Multi-Replica Risk | Target Redis Structure | TTL / Cleanup |
|---|---|---|---|---|
| `server.py` (`_failed_logins`, `RATE_WINDOW=300`, `RATE_MAX_ATTEMPTS=5`) | Login brute-force throttling per `(ip, email)` | Attackers can bypass limit across replicas | `INCR rl:login:{ip}:{sha256(email)}` + `EXPIRE 300` | 300 s |
| `questions_api.py` (`_reveal_rate`, `REVEAL_WINDOW_SEC`) | Per-user Learn reveal rate limit (20/min/user) | Users can burst `20 * N` reveals across `N` replicas | Sliding window sorted set `ZADD rl:reveal:{uid}` or fixed window `INCR` | 60 s |
| `battle.py` (`BattleHub`) | Live 1v1 WebSocket rooms, matchmaking & broadcast | Players connected to different replicas cannot see/match each other | Redis Pub/Sub channels (`battle:room:{id}`) + Hash room state (`battle:state:{id}`) | 15 min idle TTL |
| `ai/services/explanation_cache.py` (`_l1_cache` `OrderedDict`, `_inflight_locks`) | In-process L1 LRU cache + single-flight dedup lock | Cache misses duplicated across workers; redundant Gemini/Ollama spend | Redis string cache `ai:cache:{key}` + `SET ai:lock:{key} 1 NX EX 60` | Lock: 60 s; Cache: 24 h (DB remains permanent source of truth) |
| `ai/providers/ollama_provider.py` (`_ollama_sem_lock`) | Local Ollama concurrency guard (`max=1`) | Multiple workers could overload local GPU/CPU | Redis semaphore/lock `ai:sem:ollama` | 120 s safety TTL |
| `ai/providers/gemini_provider.py` (`self._lock`) | Thread lock for Gemini daily budget tracking | Budget counter drifts across replicas | `INCR ai:budget:gemini:{YYYY-MM-DD}` | 48 h |
| `ai/services/usage_tracker.py` | DB-backed hourly/daily fair-use AI quotas | Already DB-backed; optionally mirror in Redis to reduce write contention | Optional `INCR ai:quota:{uid}:{hour}` | 1 h / 24 h |

## 2. Recommended Rollout (Zero-Downtime, Reversible)
1. Provision Redis 7+ with TLS and auth (`REDIS_URL` in `PRODUCTION_ENV_TEMPLATE.md`).
2. Add an optional `redis_client.py` wrapper that gracefully falls back to the existing in-memory structures when `REDIS_URL` is unset (preserving local dev & offline tests).
3. Migrate in order of impact:
   1. Rate limiters (`_failed_logins`, `_reveal_rate`).
   2. AI single-flight locks & Gemini daily budget counter.
   3. `BattleHub` Pub/Sub + room state hash.
4. Load-test with 2+ API replicas via `docker compose` / staging to verify cross-replica WebSocket delivery and rate-limit enforcement.
