# LeetApptitude — Deployment Architecture

> **Environments:** Separate **Local**, **Staging**, and **Production** environments with strict secret isolation.
> **Frontend Hosting:** Vercel CDN.
> **Backend & Worker Hosting:** Containerized FastAPI + Background Worker + Managed PostgreSQL + Managed Redis + Object Storage.

---

## 1. Environment Topology

| Component | Local Dev | Staging | Production |
|---|---|---|---|
| **Frontend (React 18 + Vite)** | Vite dev server / FastAPI `dist/` | Vercel Preview / Staging project | Vercel Production CDN (`leetapptitude.*`) |
| **API Server (FastAPI)** | Uvicorn single worker (`127.0.0.1:8000`) | 1 container (`gunicorn`/Uvicorn, 2 workers) | 2+ containers behind TLS load balancer |
| **Background Worker** | Local worker CLI | 1 small worker container | 1+ worker container(s) |
| **Database** | SQLite WAL or Docker PostgreSQL | Managed PostgreSQL (staging DB) | Managed PostgreSQL 16+ (PITR + automated backups) |
| **Cache / Pub/Sub / Queue** | Optional Docker Redis | Managed Redis 7+ (staging) | Managed Redis 7+ (persistence + TLS) |
| **Object Storage** | Local `backups_store/` | Staging S3/R2 bucket | Production S3/R2 bucket (encrypted, versioned) |
| **Email** | Console / Mailpit / SMTP test | Sandbox SMTP | Transactional provider (SES / Resend / Postmark) |
| **AI Providers** | Optional Ollama / Gemini test key | Budget-capped Gemini key | Budget-capped Gemini + optional fallback |

---

## 2. Routing & Origin Design

- **Frontend (`Vercel`):** `https://app.<domain>` (static SPA build from `LeetApptitude-React/`).
- **API Rewrite / Subdomain:** Either:
  - **Preferred (same-origin cookies + simplest CSRF):** Vercel `vercel.json` rewrite `/api/*` → backend HTTPS origin and direct WSS `wss://api.<domain>/ws/battle/*`, **OR**
  - Dedicated `https://api.<domain>` with strict CORS allowlist (never `*` with credentials) and `SameSite=Lax`/`None; Secure` + mandatory `X-CSRF-Token`.
- **Trusted Proxies:** Configure Uvicorn `--proxy-headers --forwarded-allow-ips=<CIDR>` and `TRUSTED_PROXIES` env var so rate limiting and audit logs see real client IPs without spoofing.

---

## 3. Container & Process Layout (Created in Phase 9)

- `Dockerfile.api` — Multi-stage slim Python 3.12 image, non-root user, runs `uvicorn` (or `gunicorn -k uvicorn.workers.UvicornWorker`).
- `Dockerfile.worker` — Shares the same backend image with worker entrypoint (`arq` / `celery`).
- `docker-compose.yml` — Local full-stack parity (`api`, `worker`, `postgres`, `redis`, `nginx`).
- **Health Endpoints:**
  - `GET /healthz` — Liveness probe (process alive, no external dependencies).
  - `GET /readyz` — Readiness probe (verifies DB connection, migration version check, and Redis ping; returns `503` if degraded).
  - Preserve `GET /api/health` returning `{"status":"ok","build":"..."}` for backward compatibility.

---

## 4. Environment Configuration & Secret Rules

| Variable | Scope | Secret? | Notes |
|---|---|---|---|
| `APP_ENV` | Backend/Worker | No | `local` \| `staging` \| `production` |
| `DATABASE_URL` | Backend/Worker | **Yes** | PostgreSQL DSN (TLS required in prod) |
| `REDIS_URL` | Backend/Worker | **Yes** | Redis TLS DSN |
| `LEET_MFA_MASTER_KEY` | Backend | **Yes** | Fernet key (required at startup in staging/prod) |
| `ADMIN_EMAIL` | Backend | No | Bootstrap admin only; RBAC stored in DB |
| `FIREBASE_PROJECT_ID` | Backend | No | `leetaptitude` (separate project for staging recommended) |
| `GOOGLE_APPLICATION_CREDENTIALS` / JSON secret | Backend | **Yes** | Never stored inside repo or image |
| `GEMINI_API_KEY` | Backend/Worker | **Yes** | Never prefix with `VITE_` |
| `SMTP_*` / Email API key | Worker | **Yes** | Transactional email |
| `S3_*` / R2 credentials | Backend/Worker | **Yes** | Backups & exports |
| `LEET_RP_ID`, `LEET_RP_ORIGIN` | Backend | No | Exact HTTPS domain for WebAuthn passkeys |
| `TRUSTED_PROXIES` | Backend | No | Allowed proxy IPs/CIDRs |
| `VITE_FIREBASE_*` | Frontend (Vercel) | Public | Web client config only |

---

## 5. CI/CD Pipeline (GitHub Actions)

1. **On Pull Request:**
   - Backend: `ruff` lint, `pytest` (all existing + regression tests), `pip-audit`.
   - Frontend: `npm ci`, `npm run build`, bundle size check (fail if any JS chunk unexpectedly embeds answer keys or exceeds budget), `npm audit --production`.
   - Security: secret scan (Gitleaks).
2. **On Merge to `staging`:**
   - Build & push container images → run DB migrations → deploy staging API/worker → deploy Vercel staging → run smoke tests & `/readyz`.
3. **On Release Tag / Merge to `main` (manual approval gate):**
   - Trigger pre-deploy DB backup → run backward-compatible DB migrations → rolling deploy production API/worker → Vercel production promote → post-deploy smoke test (`/readyz`, auth flow, health).
