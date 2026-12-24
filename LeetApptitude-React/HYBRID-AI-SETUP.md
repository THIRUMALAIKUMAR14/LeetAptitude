# LeetApptitude Hybrid AI Tutor — Setup Guide

## Architecture (Automatic Priority)
1. **Priority 1 — Verified Permanent Explanation Database (`ai_explanations` + L1 LRU memory cache)**
2. **Priority 2 — Google Gemini API (official `google-genai` SDK, free-tier eligible model)**
3. **Priority 3 — Local Ollama (`qwen3:1.7b` default, `qwen3:4b` optional, CPU/8GB-RAM friendly)**
4. **Priority 4 — Existing Verified Original Worked Solution, Formulas & Hint**

Students never need to choose a provider.

## 1. Python Dependencies
```powershell
python -m pip install -r requirements.txt
```
Includes `google-genai>=1,<3` and `sympy>=1.13,<2`.

## 2. Optional Google Gemini Configuration (`.env`)
Copy `.env.example` or add missing keys to your existing `.env` (**never commit `.env` and never use `VITE_` for secret keys**):
```env
GEMINI_ENABLED=true
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=
GEMINI_TIMEOUT_SECONDS=35
GEMINI_MAX_RETRIES=2
GEMINI_DAILY_REQUEST_BUDGET=50
GEMINI_AUTO_BILLING_ALLOWED=false
```
- When `GEMINI_MODEL` is blank, the backend queries the authenticated model listing and selects a supported Flash model automatically.
- `GEMINI_DAILY_REQUEST_BUDGET` is an application-side safety limit (IST daily reset). Auto-billing is permanently disabled in code.

## 3. Optional Local Ollama Setup (8GB RAM Recommended)
1. Install Ollama from the official Windows installer: https://ollama.com/download/windows
2. Pull the lightweight Qwen3 model:
   ```powershell
   ollama pull qwen3:1.7b
   ```
   *(Optional higher quality: `ollama pull qwen3:4b`, then set `OLLAMA_MODEL=qwen3:4b` in `.env` or Admin → AI Management → Provider Settings.)*
3. `Start-LeetApptitude.cmd` automatically detects Ollama on `http://127.0.0.1:11434` and starts it non-blockingly if installed.
4. Default local settings in `.env`:
   ```env
   OLLAMA_ENABLED=true
   OLLAMA_BASE_URL=http://127.0.0.1:11434
   OLLAMA_MODEL=qwen3:1.7b
   OLLAMA_TIMEOUT_SECONDS=90
   OLLAMA_MAX_CONCURRENT_REQUESTS=1
   OLLAMA_CONTEXT_LENGTH=2048
   ```

## 4. Starting the Application
Run `Start-LeetApptitude.cmd`. It checks Python & AI packages, detects Ollama without blocking, applies idempotent SQLite migrations, and starts FastAPI on `http://127.0.0.1:8000`.
