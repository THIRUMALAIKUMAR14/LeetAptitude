# LeetApptitude — Performance Audit Report (Audit-Only)

> **All numbers below are directly measured** (not estimated).

---

## 1. Frontend Asset Sizes (Measured `dist/`)
- **Total JS across `16` chunks:** `1,832.2 KB` uncompressed
- **`campus-*.js`:** **`136.76 kB` (`41.41 kB` gzipped)** — down **97.4%** from `5,332.1 KB`
- **`index-*.js`:** `621.43 kB` (`173.35 kB` gzipped)
- **`PieChart-*.js` (lazy):** `484.42 kB` (`138.29 kB` gzipped)
- **`sculpture-*.js` (lazy):** `481.02 kB` (`120.91 kB` gzipped)
- **`index-*.css`:** `76.7 KB` (`19.59 kB` gzipped)
- **KaTeX fonts:** Ships `.ttf`, `.woff`, AND `.woff2` (dropping legacy `.ttf`/`.woff` saves ~600 KB of asset payload).

## 2. Measured Backend Latency (50-User Isolated DB, Local `TestClient`)
| Endpoint | `p50` | `p95` | `max` |
|---|---:|---:|---:|
| `GET /api/health` | `8.13 ms` | `9.43 ms` | `250.16 ms` |
| `GET /api/topics` | `55.66 ms` | `61.49 ms` | `89.31 ms` |
| `GET /api/questions/0-0-1` | `32.31 ms` | `35.57 ms` | `39.13 ms` |
| `GET /api/topics/0/questions?limit=50` | `36.25 ms` | `37.37 ms` | `38.65 ms` |
| `GET /api/leaderboard?mode=all_time&page=1&page_size=20` | **`34.67 ms`** | **`36.11 ms`** | `39.49 ms` |

- **Leaderboard SQL query count:** **`7` constant `O(1)` SELECTs** (50 users) vs `~250+` before.

## 3. Not Verified Yet
- Core Web Vitals (**LCP, FCP, CLS, INP**) via Lighthouse (not installed locally).
- Multi-worker / high-concurrency load test (k6/Locust) on staging PostgreSQL + Redis.

## 4. Remaining Optimization Opportunities
1. Cache `GET /api/topics` in memory/Redis (rarely changes; currently `p50=55.66ms`).
2. Add pagination to `/api/admin/feedback` and `/api/feedback/mine`.
3. Replace correlated subqueries in `admin_dashboard.py` (`/students`, `/students/export`) with `GROUP BY` joins.
4. Remove `flushSync` and continuous 500ms `setInterval(tick)` in `src/campus.jsx` when no timed mock test is active.
5. Configure Vite to emit `.woff2` only for KaTeX fonts if supporting modern browsers exclusively.
