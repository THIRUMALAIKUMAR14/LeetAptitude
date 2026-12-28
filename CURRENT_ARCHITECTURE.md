# LeetApptitude — Current Architecture

> **Status:** Read-only baseline audit of the existing codebase (`build: crystal-repair-1`). No application code was modified.
> **Verified Root:** `LeetApptitude-React/`

---

## 1. High-Level System Overview

LeetApptitude is a single-process, full-stack monolith consisting of:
- **Backend:** Python **FastAPI** (`>=0.115,<1`) served by **Uvicorn** (`>=0.30,<1`) on `127.0.0.1:8000` (local single-worker process).
- **Database:** Local **SQLite 3** file (`accounts.sqlite3`, overridden via `LEET_DB` env var) with **67 tables** and **30 custom indexes**.
- **Frontend:** **React 18** (`^18.3.1`) bundled by **Vite** (`^6.4.6`) into static assets under `LeetApptitude-React/dist/`, mounted directly at `/` by FastAPI (`StaticFiles(directory=ROOT / "dist", html=True)`).
- **External / Optional Integrations:**
  - **Firebase Auth** (`firebase` JS SDK `^13.5.0`, `firebase-admin` Python `>=6,<8`) for Google Sign-In and email/password student auth (project ID `leetaptitude`).
  - **Google Gemini API** (`google-genai >=1,<3`) for AI Tutor explanations (Priority 2 provider).
  - **Local Ollama** (`qwen3:1.7b` default at `http://127.0.0.1:11434`) for offline AI Tutor explanations (Priority 3 provider).
  - **SMTP (Gmail)** via stdlib `smtplib` for weekly challenge reminder emails and admin security alerts.
  - **SymPy** (`>=1.13,<2`) for mathematical verification of AI explanations.
  - **WebAuthn** (`webauthn >=2.7,<4`) and **TOTP** (`pyotp >=2.9,<3`) + **Fernet** (`cryptography`) for administrator MFA/passkeys.
  - **Three.js** (`^0.174.0`) for 3D visual sculpture, **Recharts** (`^3.11.3`) for analytics charts, **KaTeX** (`^0.19.1`) for math rendering, **Lucide React** (`^1.91.0`) for icons.

```mermaid
flowchart TD
    Browser["Browser (React 18 + Vite SPA)"]
    Browser -->|"HTTP / Cookies / CSRF"| FastAPI["FastAPI + Uvicorn (server.py)"]
    Browser -->|"WebSocket /ws/battle/{room_id}"| Battle["BattleHub (in-memory)"]
    Browser -->|"Firebase Auth SDK"| Firebase["Firebase Authentication"]
    FastAPI --> Modules["Routers: game, weekly, learning_features, battle, gamification, admin_security, admin_dashboard, ai"]
    Modules --> SQLite[("SQLite (accounts.sqlite3) - 67 tables")]
    Modules --> StaticData["data/0.json..38.json, keys.json, choices.json, src/bank.js"]
    Modules --> Gemini["Gemini API (optional)"]
    Modules --> Ollama["Local Ollama (optional)"]
    FastAPI --> SMTP["SMTP Thread (weekly.py)"]
    FastAPI --> Dist["Static dist/ (includes 5.33 MB campus-*.js)"]
```

---

## 2. Backend Architecture

### 2.1 Entrypoint & Module Registration (`server.py`, 829 lines)
`server.py` initializes Firebase Admin, ensures schema creation + migrations on import (`with closing(connect()) as _db, _db: ensure_schema(_db)`), attaches an HTTP middleware (`protect`) that guards `/assets/campus-*` and sets `Cache-Control: private, no-store...` on `/api/` and `/assets/campus-*`, and installs all feature modules:

| Module | Lines | Responsibility |
|---|---|---|
| `server.py` | 829 | Auth (`/api/login`, `/api/logout`, `/api/me`, Firebase login/link), feedback, notifications, `/api/solutions/{chapter}`, `/api/health`, static mount |
| `admin_security.py` | 1,549 | Admin MFA (TOTP), encrypted secrets (Fernet), recovery codes, WebAuthn passkeys, CSRF verification, session management, rate limiting, security audit logs |
| `learning_features.py` | 1,190 | Preferences, profiles, IST heatmap, analytics, topic recommendations, bookmark collections, mistake notebook + spaced repetition, question reports |
| `battle.py` | 810 | Live 1v1 Battle REST + WebSocket (`BattleHub`), matchmaking, global leaderboard (`/api/leaderboard`) |
| `admin_dashboard.py` | 631 | Admin overview, student management (suspend/reactivate/revoke/CSV export), question overrides & revisions, topic settings, report resolution, announcements, SQLite backups & isolated test-restore, system health |
| `gamification.py` | 590 | Achievements engine, certificate claiming/revocation, QR-code PDF rendering (Pillow), public verification, 12 company prep tracks & assessments, announcements |
| `question_bank.py` | 263 | Parses `src/bank.js` via regex at runtime (`@lru_cache`), merges `keys.json`, `choices.json`, `data/*.json`, and DB `question_overrides` |
| `weekly.py` | 127 | Weekly Challenge paper generation (25 Qs from 25 topics), Sunday 7–8 PM IST window enforcement, scoring, podium, background SMTP mail thread |
| `game.py` | 120 | `/api/game`, `/api/fire/answer` (Daily Fire 3 Qs), `/api/learn/solve`, `/api/game/run` (Mock Test submission) |
| `ai_tutor.py` + `ai/` | ~1,400 | Hybrid AI Tutor router (`Cache -> Gemini -> Ollama -> Original Solution`), math verification (SymPy), usage quotas, background generation queue, admin AI review routes |
| `migrations.py` | ~850 | Versioned SQLite migrations (`schema_migrations`, currently at version 2) |
| `setup_admin.py` / `cleanup_students.py` | — | CLI scripts for admin setup/MFA enrollment token generation and student cleanup |

### 2.2 API Surface Summary
Approximately **130 HTTP + WebSocket endpoints** grouped under:
- **Core Auth & Account:** `POST /api/login`, `POST /api/logout`, `GET /api/me`, `POST /api/auth/firebase`, `POST /api/auth/firebase/link`
- **Admin Security (18 routes):** `/api/admin/mfa/*`, `/api/admin/passkeys/*`, `/api/admin/security/*`
- **Admin Dashboard (27 routes):** `/api/admin/overview`, `/students/*`, `/questions/*`, `/topics/*`, `/reports/*`, `/feedback/*`, `/weekly`, `/battles`, `/certificates/*`, `/companies/*`, `/announcements/*`, `/backups/*`, `/system-health`
- **Admin AI (18 routes):** `/api/admin/ai/*` (overview, providers, settings, explanations, reviews, revisions, generation queue, analytics)
- **Student Learning (22 routes):** `/api/preferences`, `/api/notifications/preferences`, `/api/profile`, `/api/heatmap`, `/api/analytics`, `/api/recommendations`, `/api/bookmark-collections/*`, `/api/bookmarks/*`, `/api/mistakes/*`, `/api/questions/{id}/report`
- **Core Practice & Mock Tests (5 routes):** `GET /api/game`, `POST /api/fire/answer`, `POST /api/learn/solve`, `POST /api/game/run`, `GET /api/solutions/{chapter}`
- **Weekly Challenge (2 routes):** `GET /api/weekly`, `POST /api/weekly`
- **Live Battle & Leaderboard (7 routes):** `POST /api/battle/rooms`, `/rooms/join`, `/quick-match`, `GET /rooms/{id}`, `GET /battle/history`, `WS /ws/battle/{room_id}`, `GET /api/leaderboard`
- **Gamification & Companies (10 routes):** `/api/achievements`, `/api/certificates/*`, `/api/verify-certificate/{id}`, `/api/companies/*`, `/api/announcements`
- **Student AI (5 routes):** `/api/ai/status`, `/usage`, `/explain`, `/feedback`, `/report`
- **Feedback & Notifications (8 routes):** `/api/feedback`, `/api/feedback/mine`, `/api/admin/feedback`, `/api/admin/feedback/{id}/reply`, `/api/notifications/*`
- **Health:** `GET /api/health` → `{"status":"ok","build":"crystal-repair-1"}`

---

## 3. Frontend Architecture

### 3.1 Routing & Shell
- **No client-side router library** (`react-router` is not installed); routing uses `location.hash` (`#home`, `#learn/0/0`, `#mock`, `#weekly`, `#battle`, `#leaderboard`, `#companies`, `#analytics`, `#bookmarks`, `#mistakes`, `#settings`, `#profile`, `#security`, `#verify-certificate/{id}`).
- `src/main.jsx` handles the unauthenticated Auth shell (Firebase email/password + Google Sign-In + Admin password/MFA/passkey login) and lazy-loads `src/campus.jsx`.
- `src/campus.jsx` (742 lines) is a **hybrid React + imperative DOM shell**:
  - Uses React lazy imports for newer pages (`AnalyticsPage`, `BattlePage`, `LeaderboardPage`, `BookmarksPage`, `MistakesPage`, `CompaniesPage`, `SettingsPage`, `VerifyCertificatePage`, `AdminDashboard`).
  - Uses **global `document.addEventListener("click")`**, `app.addEventListener("change"/"input")`, `setInterval(tick, 500)`, and `flushSync` for Learn, Browse, and Mock Test flows.
  - Statically imports the entire 5.68 MB question bank (`src/bank.js`), producing a **5.33 MB `campus-*.js` bundle**.

### 3.2 Key Functional Flows

| Feature | Frontend | Backend | Current Implementation Notes |
|---|---|---|---|
| **Authentication** | `src/main.jsx`, `src/firebase.js`, `src/adminMfa.jsx`, `src/webauthn.js` | `server.py`, `admin_security.py` | Dual flow: Firebase ID token exchange for students (7-day `httponly`, `samesite=strict` cookie); password + mandatory TOTP/Passkey MFA for single hardcoded admin (15-min idle / 12-hr absolute TTL + CSRF double-submit cookie). |
| **Mock Test** | `src/campus.jsx` (`Browse`, `Attempt`, `Results`) | `game.py` (`POST /api/game/run`) | Topic selection, Easy/Medium/Hard tiers computed client-side, timer computed & enforced client-side (`localStorage`), answers graded locally and submitted in batch with an offline `localStorage` outbox. Server re-scores against `keys.json` on submission and stores receipt in `runs` (idempotent by UUID). |
| **Weekly Challenge** | `src/weekly.jsx` | `weekly.py` | 25 questions sampled from 25 topics per Sunday 7–8 PM IST. Server enforces window, prevents re-submission after `finish=true`, and computes podium with `DENSE_RANK()`. |
| **User Progress & Leaderboard** | `src/profile.jsx`, `src/pages/AnalyticsPage.jsx`, `src/pages/LeaderboardPage.jsx` | `learning_features.py`, `battle.py` | Progress tracked in both legacy tables (`mastery`, `learn_solves`, `runs`, `fire_solves`, `fire_days`) and newer normalized tables (`question_attempts`, `daily_activity`, `topic_progress`, `mistake_notebook`). Leaderboard supports `all_time`, `daily`, `weekly`, `monthly`, `topic`, `battle`, and `weekly_challenge`. |
| **Live 1v1 Battle** | `src/pages/BattlePage.jsx` | `battle.py` | Private room code or public quick-match, WebSocket sync, server-side question timer via `asyncio.create_task`, speed-bonus scoring, post-battle recording into `question_attempts`. |
| **Admin Dashboard** | `src/pages/AdminDashboard.jsx`, `src/pages/AdminAIManagement.jsx`, `src/SecurityCenter.jsx` | `admin_dashboard.py`, `admin_security.py`, `ai/admin_routes.py` | Full dashboard with student management, question overrides/revisions, report moderation, announcements, AI review queue, SQLite backup & isolated test-restore, MFA/passkey Security Center. |

---

## 4. Deployment Configuration
- **Launcher:** `Start-LeetApptitude.cmd` (Windows batch script) installs `requirements.txt`, checks port 8000, optionally starts local Ollama, optionally configures Gmail SMTP credentials via `%LOCALAPPDATA%\LeetApptitude\gmail.credential`, and launches `uvicorn server:app --host 127.0.0.1 --port 8000`.
- **No containerization or PaaS config:** No `Dockerfile`, `docker-compose.yml`, `Procfile`, `nginx.conf`, CI/CD workflow (`.github/workflows`), or `pyproject.toml`.
- **Environment config:** `.env.example` documents Firebase, Fernet MFA key, WebAuthn RP overrides, Gemini, Ollama, and AI quota variables.
- **Tests:** `tests/` contains `test_admin_security.py`, `test_hybrid_ai.py`, and `test_ultimate_features.py` (pytest-based).
- **No GZip/Brotli middleware, no structured logging, no process supervisor, no health readiness/liveness split.**

---

## 5. Key Architectural Strengths (Preserve These)
- Clean separation of feature modules via `install_*(app, connect, ...)` factory pattern.
- Strong admin security design: Fernet-encrypted TOTP secrets, WebAuthn passkeys, recovery codes, CSRF double-submit token, DB-backed rate limiting, idle + absolute session expiry, re-authentication windows, and dedicated security audit log.
- Server-side AI restriction guard (`check_active_assessment_block`) prevents AptiAI abuse during active Battles, Weekly Challenges, and Company Assessments.
- Hybrid AI architecture with single-flight deduplication, SymPy math verification, permanent DB caching, per-user quotas, and Gemini circuit breaker.
- Idempotent UUID-keyed mock test submission (`runs` table) and `client_id` deduplication for feedback/replies.
