# LeetApptitude — Production Environment Variable Template (`PRODUCTION_ENV_TEMPLATE.md`)

> Store real values in a secret manager or host environment — **never commit `.env`**.

```env
# --- Core Runtime ---
APP_ENV=production
LEET_HTTPS=1
LOG_LEVEL=INFO
LEET_PUBLIC_URL=https://leetapptitude.example.com

# --- Security Flags ---
LEET_DEPRECATE_BULK_SOLUTIONS=1
LEET_ENFORCE_STUDENT_CSRF=1
LEET_BANK_SOURCE=db
FIREBASE_CHECK_REVOKED=1
CORS_ALLOWED_ORIGINS=https://leetapptitude.example.com
TRUSTED_PROXIES=127.0.0.1

# --- Admin & MFA (Secrets — inject from secret manager) ---
ADMIN_EMAIL=admin@example.com
# 32-byte URL-safe base64 Fernet key. Generate with:
# python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
LEET_MFA_MASTER_KEY=<REQUIRED_SECRET_FERNET_KEY>
LEET_RP_ID=leetapptitude.example.com
LEET_RP_ORIGIN=https://leetapptitude.example.com

# --- Firebase Admin ---
FIREBASE_PROJECT_ID=<YOUR_FIREBASE_PROJECT_ID>
GOOGLE_APPLICATION_CREDENTIALS=/run/secrets/firebase-service-account.json

# --- Database & Redis (Future Multi-Replica Production) ---
DATABASE_URL=postgresql://leetapp:<STRONG_PASSWORD>@postgres:5432/leetapptitude?sslmode=require
REDIS_URL=rediss://:<STRONG_PASSWORD>@redis:6379/0

# --- Email / SMTP (Weekly Challenge Notifications) ---
SMTP_HOST=<SMTP_HOST>
SMTP_PORT=587
SMTP_FROM=no-reply@leetapptitude.example.com
SMTP_USER=<SMTP_USER>
SMTP_PASSWORD=<SECRET_SMTP_PASSWORD>

# --- AI Tutor (Backend-only; NEVER use VITE_ prefix for secrets) ---
AI_ENABLED=true
AI_PROVIDER_MODE=hybrid
GEMINI_ENABLED=true
GEMINI_API_KEY=<SECRET_GEMINI_API_KEY>
OLLAMA_ENABLED=false

# --- Observability & Backups ---
SENTRY_DSN=<OPTIONAL_SENTRY_DSN>
BACKUP_S3_BUCKET=<OPTIONAL_ENCRYPTED_BACKUP_BUCKET>
```
