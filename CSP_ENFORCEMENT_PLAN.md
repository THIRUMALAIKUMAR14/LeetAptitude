# LeetApptitude — CSP Enforcement Plan (`CSP_ENFORCEMENT_PLAN.md`)

> **Current Status:** `Content-Security-Policy-Report-Only` is active on all responses from `server.py`. Enforcing `Content-Security-Policy` is **intentionally deferred** until authenticated browser verification confirms zero violations.

## 1. Current Policy (`server.py`)
```http
default-src 'self';
script-src 'self' 'unsafe-inline' https://apis.google.com https://www.gstatic.com;
style-src 'self' 'unsafe-inline' https://fonts.googleapis.com;
font-src 'self' https://fonts.gstatic.com data:;
img-src 'self' data: blob: https://lh3.googleusercontent.com https://*.googleusercontent.com;
connect-src 'self' ws: wss: https://identitytoolkit.googleapis.com https://securetoken.googleapis.com https://firebase.googleapis.com https://firebaseinstallations.googleapis.com https://www.googleapis.com;
frame-src 'self' https://leetaptitude.firebaseapp.com https://accounts.google.com;
object-src 'none';
base-uri 'self';
frame-ancestors 'none';
form-action 'self'
```

## 2. Known `'unsafe-inline'` Blocker Verified
- [index.html](file:///c:/Users/chand/Downloads/LeetApptitude-Crystal-3D-Fixed/LeetApptitude-React/index.html) contains **one** inline `<script>` (initializes `data-theme` and `reduced-motion` before first paint).
- **Exact SHA-256 hash:**
  ```text
  'sha256-usGivXalxz2pG66nvY4gLtF0zrVjEBdUrVU96ETFRXQ='
  ```
- Replacing `'unsafe-inline'` in `script-src` with that hash preserves zero-flash theme loading while blocking injected inline scripts. (Recompute hash whenever that `<script>` changes.)
- `style-src` currently retains `'unsafe-inline'` because React inline `style={{...}}` props, KaTeX positioning styles, and Recharts SVG sizing emit runtime inline styles. Removing it requires a broader refactor or nonce strategy.

## 3. Authenticated Route Sweep Required Before Enforcement
Sign in as a student (and separately as admin) and check DevTools Console for any `[Report Only]` CSP messages across:
1. Login / Google Sign-In popup (`apis.google.com`, `accounts.google.com`, `gstatic.com`).
2. Learn (KaTeX math rendering + SVG chart rendering via DOMPurify).
3. Mock Test (start, answer, refresh recovery, submit, result).
4. Daily Fire (3 daily questions + streak).
5. Weekly Challenge (live Sunday window / history / podium).
6. Live Battle (WebSocket `ws:`/`wss:` connection).
7. Profile, Roadmap, Leaderboard, AptiAI tutor.
8. Admin Dashboard, MFA QR/TOTP, WebAuthn Passkey.

## 4. Safe Enforcement Cutover
1. Replace `'unsafe-inline'` in `script-src` with `'sha256-usGivXalxz2pG66nvY4gLtF0zrVjEBdUrVU96ETFRXQ='` while keeping **Report-Only**.
2. Complete the 8-route authenticated sweep above with **zero** violations.
3. Add a feature-flagged toggle (e.g. `LEET_ENFORCE_CSP=1`) so rollback to Report-Only is a single env flip without redeploying code.
4. Keep `Content-Security-Policy-Report-Only` rollback ready in `ROLLBACK_PLAN.md`.
