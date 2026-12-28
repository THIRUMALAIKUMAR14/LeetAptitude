# LeetApptitude — Performance Audit

> **Scope:** Measured bundle sizes, backend query patterns, SQLite configuration, I/O bottlenecks, and frontend rendering architecture.

---

## 1. Critical Frontend Bundle Bottlenecks (Measured)

From `LeetApptitude-React/dist/`:

| Asset | Size (KB) | Issue |
|---|---|---|
| `assets/campus-Db1EMO06.js` | **5,332.1 KB** (~5.33 MB) | **Critical:** Contains the entire `src/bank.js` (5.68 MB) question bank, formulas, charts, and answer keys in a single JS chunk downloaded on every fresh login! |
| `assets/index-BWP-vkMZ.js` | **606.9 KB** | Large initial entrypoint (React + Firebase Auth SDK + Lucide + app code). |
| `assets/PieChart-CULHB3kU.js` | **473.1 KB** | Recharts bundle (lazy-loaded on Analytics page, good). |
| `assets/sculpture-BtoxjBad.js` | **469.7 KB** | Three.js 3D sculpture bundle. |
| `assets/KaTeX_*` fonts | ~900 KB total | Ships `.ttf`, `.woff`, AND `.woff2` variants of every KaTeX font family (modern browsers only need `.woff2`). |
| `assets/index-BffU8pLj.css` | 76.7 KB | All 4 CSS files merged (`style.css`, `crystal.css`, `ultimate.css`, `prism.css`). |

### Missing HTTP Compression
- FastAPI (`server.py`) has **no `GZipMiddleware`** (or reverse-proxy gzip/brotli). The 5.33 MB `campus-*.js` and 606.9 KB `index-*.js` are transferred uncompressed over HTTP!
- `/api/solutions/{chapter}` (JSON files up to **151 KB**, e.g. `data/3.json`) are also served uncompressed.

---

## 2. Critical Database & Backend Query Bottlenecks

### 2.1 Global Leaderboard N+1 Query Storm (`battle.py:661-785`)
`GET /api/leaderboard` fetches **every active user** into Python memory and then executes **4–6 SQLite queries per user**:
- `SELECT ... FROM question_attempts WHERE uid=?` (or `battle_players` / `weekly_entries`)
- `SELECT COUNT(*) FROM learn_solves WHERE uid=?`
- `SELECT COUNT(*) FROM battle_results WHERE winner_uid=?` (executed **twice** in the `else` branch!)
- `SELECT day FROM fire_days WHERE uid=?`
- `SELECT a.title FROM user_achievements JOIN achievements WHERE uid=? LIMIT 3`

| Active Users | Queries per Leaderboard Request | Impact |
|---|---|---|
| 100 | ~500 queries | Noticeable latency |
| 1,000 | ~5,000 queries | Severe event-loop/threadpool stall |
| 10,000 | ~50,000 queries | Complete timeout / DoS |

**Fix:** Replace with a single aggregated SQL query (`GROUP BY uid` / CTEs) or precomputed materialized `leaderboard_snapshots` refreshed periodically (the table already exists!).

### 2.2 SQLite `DELETE` Journal Mode + Per-Request Connections
- Every request calls `sqlite3.connect(db_path(), timeout=10)` (`server.py:94-95`) with **no connection pooling** and `journal_mode = delete`.
- Writers block all concurrent readers and vice versa. Combined with background polling (`weekly.py` every 30s + frontend `/api/notifications` polling), lock contention escalates rapidly under load.

### 2.3 Expensive Work Inside `record_attempt()` (`learning_features.py:59-145`)
Every single submitted answer (Learn, Daily Fire, Mock, Battle, Company Assessment) performs:
1. `get_question()` (checks `question_overrides` + loads cached `bank.js` dict).
2. `INSERT INTO question_attempts`.
3. `SELECT` + `UPDATE/INSERT` on `daily_activity` (JSON deserialize + re-serialize `topics_json`).
4. **`SELECT COUNT(DISTINCT question_id) FROM question_attempts WHERE uid=? AND topic_id=? AND is_correct=1`** — full scan of user's topic attempts on *every* single answer!
5. `SELECT` + `UPDATE/INSERT` on `topic_progress`.
6. On wrong answer: `SELECT` + `UPDATE/INSERT` on `mistake_notebook` + `INSERT INTO revision_schedule`.

For a 50-question Mock Test submission (`POST /api/game/run`), this runs **300+ SQLite statements inside a single `BEGIN IMMEDIATE` write lock!**

### 2.4 Other N+1 Queries & Unbounded Responses
- **Feedback inbox & history** (`server.py:599-650`): Loads all feedback threads with **no pagination** and runs `SELECT ... FROM feedback_replies WHERE feedback_id=?` in a Python loop (N+1).
- **Admin student list & export** (`admin_dashboard.py:177-260`): Two correlated subqueries on `question_attempts` per student row.
- **Admin question search** (`admin_dashboard.py:263-279`): Linear scan calling `get_question()` (which executes a SQL query) per eligible question until `limit` matches.
- **Unbounded arrays in `/api/game`** (`game.py:44-57`): Returns every solved ID in `mastery` and `learn_solves` on every refresh/login.
- **Synchronous `time.sleep` in `admin_security.py:338`:** Progressive failure delay blocks a FastAPI worker thread for up to 4 seconds per failed admin login.
- **Missing hot-path indexes:** No indexes on `sessions(user_id)`, `sessions(expires)`, `notifications(uid, read_at)`, `battle_results(winner_uid)`, `battle_players(uid)`, `weekly_entries(uid)`, `feedback(uid)`, `feedback_replies(feedback_id)`.

### 2.5 Startup & Memory Overhead
- `question_bank.py:_load_bank_assets()` uses regex (`re.search(r"const BOOK=(\[.*?\]);\r?\n", bank_text)`) to parse the 5.68 MB `src/bank.js` into Python dicts on first access inside every worker process.
- `game.py` loads `keys.json` (117 KB) at module import.
- `weekly.py` loads `choices.json` (94 KB) at module import.

---

## 3. Frontend Runtime Performance Notes
- `src/campus.jsx` calls `flushSync(...)` on every navigation, click, option pick, and reveal, bypassing React 18 concurrent batching.
- Global `setInterval(tick, 500)` runs continuously even when no timed mock test is active.
- `document.addEventListener("click")` is attached without cleanup inside `campus.jsx`.
- No virtual scrolling or memoization on large lists (e.g., all 39 topics, large question jump dropdowns, full feedback inbox).
- Google Fonts loaded externally in `index.html` without `font-display: swap` fallback tuning or self-hosting.
