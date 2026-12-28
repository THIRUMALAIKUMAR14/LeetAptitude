# LeetApptitude — Load Test Plan

> **Purpose:** Measure real, evidence-backed throughput, latency, error rates, and bottlenecks against **staging** before claiming any production concurrency capacity or SLO.
> **Tooling:** **k6** (preferred for HTTP + WebSocket scripting) or **Locust**.
> **Rule:** Never run load tests against production user data or live paid Gemini API quotas (mock/cache AI providers in load tests).

---

## 1. Progressive Concurrency Ramp

Run each stage on **staging** matching target production sizing, recording CPU, RAM, DB connections, Redis memory, and p50/p95/p99 latency:

| Stage | Virtual Users (VUs) | Duration | Goal |
|---|---|---|---|
| **S1 — Baseline** | 10 VUs | 2 min | Sanity check scripts, zero errors, baseline latency |
| **S2 — Light Load** | 50 VUs | 5 min | Verify connection pooling, cache hit rates |
| **S3 — Moderate Load** | 200 VUs | 5 min | Identify first CPU/DB/memory knee |
| **S4 — Peak Simulation** | 500 VUs | 10 min | Simulate Sunday Weekly Challenge rush + concurrent browsing |
| **S5 — Stress Test** | 1,000+ VUs (ramp) | 10 min | Find breaking point, graceful degradation & recovery behavior |
| **S6 — Soak Test** | 150 VUs | 30–60 min | Detect memory leaks, connection leaks, or timer/task accumulation |

---

## 2. Test Scenarios

1. **Public & Static Entry**
   - Load `/` and static assets via CDN, `/api/health`, `/readyz`, `/api/verify-certificate/{id}`.
2. **Normal Student Browsing (Mixed Read)**
   - Authenticate test pool → `GET /api/me`, `/api/game`, `/api/topics`, `/api/notifications`, `/api/analytics`, `/api/heatmap`, `/api/leaderboard` (multiple modes + pagination).
3. **Server-Authoritative Mock Test Burst**
   - `POST /api/mock/start` → submit sequential answers → `POST /api/mock/{id}/submit`.
   - Verify no double-scoring under duplicate retry requests and exact DB write integrity.
4. **Sunday Weekly Challenge Peak**
   - Synchronized wave of users opening `GET /api/weekly` at window start (`19:00 IST` simulated), saving answers repeatedly via `POST /api/weekly`, finishing simultaneously.
5. **Live 1v1 Battle (WebSocket)**
   - Open pairs of `WSS /ws/battle/{room_id}` across **multiple API workers** to prove Redis Pub/Sub fan-out, timer accuracy, and zero lost/duplicate answers.
6. **AI Tutor Cache & Quota Protection**
   - Burst identical question requests (verify single-flight deduplication — max 1 upstream call, remaining served from cache).
   - Verify quota enforcement returns clean fallback when exceeded.
7. **Admin Read/Write Under Load**
   - Concurrent admin dashboard overview, student search, and CSV export while student traffic runs (ensure admin queries do not starve student endpoints).

---

## 3. Pass / Fail Criteria (Record Actual Measured Results)

| Metric | Target Threshold to Evaluate |
|---|---|
| HTTP error rate (non-429 expected limits) | `< 1%` at target peak |
| Read API latency (`p95`) | Track and compare before/after each optimization |
| Write API latency (`p95` — mock submit, weekly save) | Track DB lock wait time = 0 / minimal pool wait |
| WebSocket delivery (`p95` message fan-out) | Track across 2+ workers |
| DB pool exhaustion / deadlock errors | `0` |
| Data integrity post-test | Row counts & receipts match exactly; no orphaned battle rooms |

---

## 4. Reporting Template (Fill After Phase 10 Execution)
For every run, record:
- Date, commit SHA, staging instance sizes, DB/Redis tiers, worker count.
- Measured VUs, RPS, p50/p95/p99 latency, error rate, bottleneck observed.
- Exact actions taken and delta vs. previous run.
