# LeetApptitude — Crystal 3D Edition

LeetApptitude is a full-stack aptitude learning and assessment platform built with **React 18 + Vite** and **FastAPI + SQLite** (with staging blueprints for **PostgreSQL 16+**, **Redis 7+**, **Docker**, and **GitHub Actions CI**).

## Key Features
- **39 aptitude topics** and **5,532 questions** served from the backend database (zero answer keys or legacy `BOOK` data in the frontend bundle).
- **Server-authoritative Mock Test engine** with server timing, browser-refresh recovery, multi-tab locks, and server-side evaluation.
- **Learn Mode** with KaTeX mathematical rendering, inline SVG charts (sanitized with DOMPurify), and rate-limited individual solution reveals (`POST /api/learn/{id}/reveal`).
- **Daily Fire**, **Weekly Challenge** (Sunday 7–8 PM IST), **Live 1v1 Battles** (WebSockets), **Leaderboard**, **Roadmap**, **Company Prep**, **QR-verified PDF Certificates**, and **Hybrid AI Tutor (AptiAI)**.
- **Security**: Student CSRF enforcement (`LEET_ENFORCE_STUDENT_CSRF=1`), deprecated bulk solutions (`LEET_DEPRECATE_BULK_SOLUTIONS=1` -> HTTP `410`), DOMPurify on all `dangerouslySetInnerHTML` sinks, zero hardcoded admin email in frontend UX, admin TOTP MFA + WebAuthn Passkeys, fail-fast `LEET_MFA_MASTER_KEY` validation in production, structured JSON logging with `X-Request-ID`, and `Content-Security-Policy-Report-Only` (with `LEET_ENFORCE_CSP=1` toggle ready after authenticated browser sweep).

## Running Locally
### Backend (FastAPI)
```powershell
cd LeetApptitude-React
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

### Frontend Build & Tests (Node.js 20+)
```powershell
cd LeetApptitude-React
npm run build
npm test
```

### Backend Tests
```powershell
cd LeetApptitude-React
python -m pytest -q
```

## Health Endpoints
- `GET /healthz` — liveness probe (`{"status":"ok"}`)
- `GET /readyz` — readiness probe including DB migration version
- `GET /api/health` — legacy build health check

## Key Documentation
- [PROGRESS.md](PROGRESS.md) — current implementation & hardening tracker
- [PRODUCTION_READINESS_AUDIT.md](PRODUCTION_READINESS_AUDIT.md) — 22-item audit matrix
- [PRODUCTION_RECTIFICATION_REPORT.md](PRODUCTION_RECTIFICATION_REPORT.md) — rectification evidence
- [CSP_ENFORCEMENT_PLAN.md](CSP_ENFORCEMENT_PLAN.md) — CSP hash & enforcement checklist
- [REDIS_MIGRATION_PLAN.md](REDIS_MIGRATION_PLAN.md) — in-memory state → Redis 7+ plan
- [DEPLOYMENT_CHECKLIST.md](DEPLOYMENT_CHECKLIST.md) — production launch checklist
- [ROLLBACK_PLAN.md](ROLLBACK_PLAN.md) — rollback & verified backup recovery steps
- [PRODUCTION_ENV_TEMPLATE.md](PRODUCTION_ENV_TEMPLATE.md) — redacted environment template
