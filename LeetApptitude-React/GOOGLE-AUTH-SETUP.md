# Google Sign-In Setup Guide for LeetApptitude

Follow these steps to enable **Continue with Google** for students on all email domains (Gmail, Google Workspace, Outlook, college domains, etc.).

## 1. Create a Google Cloud Project
1. Open [Google Cloud Console](https://console.cloud.google.com/).
2. Click the project selector at the top and choose **New Project**.
3. Name it `LeetApptitude` and click **Create**.
4. Make sure the new project is selected.

## 2. Configure Google Auth Platform Branding
1. In the left menu, go to **Google Auth Platform** (or **APIs & Services → OAuth consent screen**).
2. Click **Get Started** (or **Branding**).
3. Enter **App name**: `LeetApptitude`.
4. Select your **User support email** and **Developer contact information**.

## 3. Select External Audience
1. Under **Audience** (User Type), choose **External** so students with personal `@gmail.com`, college, and other eligible Google accounts can sign in.
2. Do **not** restrict to Internal / Organization-only.

## 4. Configure Required Identity Scopes
1. Under **Data Access / Scopes**, ensure these standard non-sensitive identity scopes are included:
   - `openid`
   - `.../auth/userinfo.email`
   - `.../auth/userinfo.profile`
2. Save and continue.

## 5. Create an OAuth 2.0 Web Application Client ID
1. Go to **Clients** (or **Credentials → Create Credentials → OAuth client ID**).
2. Set **Application type** to **Web application**.
3. Name it `LeetApptitude Web`.

## 6. Configure Authorized JavaScript Origins
Add the local development origins actually used by LeetApptitude:
- `http://localhost:8000`
- `http://127.0.0.1:8000`
- `http://localhost:5173` (if running Vite dev server)

## 7. Redirect URIs
LeetApptitude uses Google Identity Services (`google.accounts.id`) with an in-page callback to `/api/auth/google`, which relies on **Authorized JavaScript origins** above. You do not need custom redirect URIs for this flow unless you later add a redirect-based flow.

## 8. Localhost and Production Domains
When deploying to a college or public HTTPS domain (e.g. `https://aptitude.yourcollege.edu`), add that exact `https://...` origin under **Authorized JavaScript origins** in the same OAuth Client (or a dedicated production Client ID).

## 9. Add the Client ID to Your Local Project
1. Open PowerShell in the folder containing `server.py`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Open `.env` in a text editor and set your Web Client ID:
   ```env
   GOOGLE_CLIENT_ID=1234567890-abcdefg.apps.googleusercontent.com
   ```
   Never commit `.env` or share secrets in chat.

## 10. Restart the Application
Start (or restart) FastAPI so it loads `.env`:
```powershell
python -m uvicorn server:app --port 8000
```
Or double-click `Start-LeetApptitude.cmd`.

## 11. Test Google Sign-In
1. Open `http://localhost:8000` or `http://127.0.0.1:8000`.
2. Click **Continue with Google** on the Login or Signup screen.
3. Select any Google account (Gmail or non-Gmail Google account) and confirm you land on the student home page and see your name, email, and picture in **My Profile**.

## 12. Make Available to All External Users in Production
While the OAuth app is in **Testing** mode, only listed **Test users** can sign in with Google.
When you are ready for all students to sign in:
1. Go to **Google Auth Platform → Audience**.
2. Click **Publish App** to move the status to **In Production**.
