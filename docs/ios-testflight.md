# NEXA iOS / TestFlight preparation

This guide prepares the existing Next.js frontend for a Capacitor iOS container. It does not publish an app or replace the existing web/Electron builds.

## Current status

- The web frontend can be statically exported to `frontend/out`.
- Capacitor configuration is stored in `frontend/capacitor.config.json`.
- The app bundle identifier `ai.nexa.app` is provisional and must be confirmed/registered before App Store Connect submission.
- The API must be reachable over HTTPS. The iOS app must never fall back to `127.0.0.1` or `localhost`.
- iOS signing, simulator/device testing, archive creation, and TestFlight upload require macOS with Xcode. Windows can prepare and validate the web bundle, but cannot produce the signed iOS archive.

## Prepare on Windows

From PowerShell:

```powershell
cd frontend
npm run ios:install
$env:NEXA_IOS_API_BASE_URL = "https://YOUR-REAL-API-HOST"
npm run ios:web-build
```

Replace the placeholder with the real public HTTPS API base URL before building. Do not commit credentials or secrets into this value. The value is embedded in the client bundle, so it must be a public API URL, never an API key.

The export must produce `frontend/out/index.html`. The install command also updates `frontend/package.json` and `frontend/package-lock.json`; commit both files to the iOS branch and push them before moving to the Mac. This keeps the Capacitor dependency versions reproducible for `npm ci`.

## Finish on macOS

After the branch is checked out on a Mac:

```bash
cd frontend
npm ci
npm run ios:add
npm run ios:sync
npm run ios:open
```

In Xcode, confirm the bundle identifier, signing team, supported iPhone/iPad orientations, deployment target, app icons, launch screen, privacy declarations, and device capabilities. Then run on physical iPhone and iPad devices, create an Archive, and upload it to App Store Connect for TestFlight processing.

## Backend requirements before device testing

The Capacitor iOS WebView uses the origin `capacitor://localhost`. The backend CORS allow-list now includes that origin. Because the app calls a separate HTTPS API with cookie-based sessions, configure the production backend for cross-site secure cookies:

- `AUTH_COOKIE_SAMESITE=none`
- `AUTH_COOKIE_SECURE=true`
- Keep `CORS_ALLOWED_ORIGINS` limited to the required web origins and `capacitor://localhost`.

The backend must return credentialed CORS responses (the existing FastAPI CORS middleware does this) and the iOS app must be tested for login, logout, session restoration, file upload, streaming chat, OAuth return flows, and account deletion. Do not assume that a successful static export means authentication works in WKWebView.

## Important limitations

- This work does not deploy the API or create a public server endpoint.
- TestFlight distribution still requires an Apple Developer account and App Store Connect access. Since the project owner is under 18, account enrollment and any paid membership must be handled with a parent/guardian.
- Do not upload a build until the backend URL, cookie behavior, privacy disclosures, and all device flows have been verified.
