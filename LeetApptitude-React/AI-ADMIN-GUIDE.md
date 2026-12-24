# LeetApptitude — Admin AI Management Guide

Open the protected **Admin Dashboard** (requires existing password + Google Authenticator 2FA session + CSRF) and select **AI Management**.

## Tabs
1. **Overview**: Real recorded KPIs — Total Requests, Gemini Requests, Ollama Requests, Cached Responses, Cache Hit %, API Calls Avoided, Total Eligible Questions, Verified Explanations, Pending Generations, Failed Generations, Awaiting Review, Avg Response Time, Gemini Daily Remaining, and Ollama Status.
2. **Provider Settings**:
   - Enable/disable AI, Gemini, Ollama, caching, and mathematical verification.
   - Switch preferred provider mode (`hybrid`, `gemini`, `ollama`, `local_only`).
   - Configure model names, daily Gemini budget, student hourly/daily limits, Ollama concurrency, and batch size.
   - Test Gemini and Ollama connectivity safely. Secret API keys are **never** shown or editable in the UI.
3. **Explanation Library**: Filter stored explanations by topic, language, provider, and validation status. Approve, reject, or edit entries (revision history is preserved automatically).
4. **Background Generation**:
   - Bulk generation **never** starts automatically on server startup.
   - Defaults to **local Ollama** with concurrency `1` for 8GB RAM laptops.
   - Choose topic (or all), mode, language, provider, and batch limit, then click **Queue & Start**.
   - Supports **Pause**, **Resume**, **Cancel**, and **Retry Failed**.
5. **Review Queue**: Inspect explanations marked `NEEDS_REVIEW`, `CONFLICTING_ANSWER`, or outdated after a question edit. Compare side-by-side with the original question, official answer, and worked solution. Approve, reject, or edit with revision history.
6. **AI Error Logs**: Redacted provider errors (`RATE_LIMITED`, `BUDGET_EXHAUSTED`, `TIMEOUT`, `UNAVAILABLE`, `JOB_FAILED`).
7. **Usage Analytics**: Interactive charts for Daily Requests vs Cached, Provider Distribution, and Most Requested Topics.

## Gradual Generation Strategy (2,203 Eligible Questions / 39 Topics)
1. Start with one topic (`limit=10`, `provider=ollama`, `mode=explain`, `language=english`).
2. Review any flagged items in **Review Queue**.
3. Gradually expand to `beginner`, `tamil`, `tanglish`, `formula`, and `shortcut`.
4. All generated explanations are persisted permanently in `ai_explanations`.
