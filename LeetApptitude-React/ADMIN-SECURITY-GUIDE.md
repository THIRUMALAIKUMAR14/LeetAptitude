# LeetApptitude Administrator Security Guide

## 1. First-Time Google Authenticator Enrollment
1. On the server, generate a single-use local enrollment authorization code:
   ```bash
   python setup_admin.py --enroll-token
   ```
2. Open `http://127.0.0.1:8000/#admin-enroll` (or sign in as `thirumalaikumarc.9489@gmail.com`).
3. Enter your administrator password and the single-use enrollment authorization code.
4. Scan the QR code with **Google Authenticator** (Issuer: `LeetApptitude`, Account: `thirumalaikumarc.9489@gmail.com`).
5. Enter the 6-digit code from Google Authenticator to activate mandatory 2FA.
6. Copy or download the **10 Emergency Recovery Codes** and store them offline.

## 2. Passkey & Biometric Setup
1. Sign in to the administrator dashboard and open **Security Center**.
2. In **Passkey Management**, enter a device label (e.g., `Windows Hello`) and click **Add Passkey**.
3. Approve the device prompt (Windows Hello, Touch ID, Face ID, PIN, or hardware security key).
4. On future logins, click **Sign in with Passkey** on the login screen or verification screen.

## 3. Emergency Recovery Procedure
- **If you have a recovery code:** On the 2FA verification screen, click **Use a recovery code**, enter your administrator password and one unused recovery code.
- **If you lost both your authenticator device and all recovery codes (local server owner only):**
  1. Stop the server and back up `accounts.sqlite3`.
  2. Connect locally to the server machine (SSH/console) and reset MFA state in `accounts.sqlite3` for the admin `uid` (`DELETE FROM admin_mfa WHERE uid=...;`), then run `python setup_admin.py --enroll-token` to generate a fresh single-use enrollment code and re-enroll a new authenticator.
