# Blanket Run — Phase 3 (React Frontend)

Minimal, mobile-first React + Vite frontend (`fetch` + plain CSS, no extra UI/router/state libraries).

## Local Development

1. **Create `.env` from `.env.example`** (never commit `.env`):
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and set `VITE_API_URL` to your API Gateway HTTP API Invoke URL (no trailing slash), e.g.:
   ```env
   VITE_API_URL=https://abc123xyz.execute-api.ap-south-1.amazonaws.com
   ```

2. **Install dependencies and run locally**:
   ```bash
   npm install
   npm run dev
   ```

3. **Build production bundle (`dist/`)**:
   > **Important:** Vite bakes `VITE_API_URL` into the static JavaScript bundle at **build time** (it is not read at runtime). Always set or update `.env` **before** running `npm run build`, and re-run `npm run build` after any change to `VITE_API_URL`.
   ```bash
   npm run build
   ```

## Deploy to AWS Amplify Hosting (Manual, Without Git)

1. Verify `.env` has your real `VITE_API_URL` and run `npm run build` inside `frontend/`.
2. Compress the **contents** (or folder) of `frontend/dist/` into a zip file (e.g., right-click `dist` → **Compress to ZIP file**, or zip the `dist/` folder).
3. Open **AWS Console → AWS Amplify** (region `ap-south-1`) → **Create new app** (or **Host web app**).
4. Choose **Deploy without Git** → **Next**.
5. Enter an App name (e.g. `blanket-run`) and Environment name (`prod`).
6. Drag and drop your `dist.zip` into the upload area → **Save and deploy**.
7. Copy the generated `https://...amplifyapp.com` URL and open it on your phone or browser.

## Testing CORS from the Deployed URL

1. **Browser check**: Open your deployed `https://...amplifyapp.com` URL → open **DevTools → Network** → select **Volunteer** → confirm `GET /requests`, `GET /bundles`, and `GET /claims` return `200` with `Access-Control-Allow-Origin: *` and no CORS errors in the Console.
2. **Command-line preflight check** (replace `<YOUR_API_URL>` and `<YOUR_AMPLIFY_URL>`):
   ```bash
   curl -i -X OPTIONS "<YOUR_API_URL>/claims" \
     -H "Origin: <YOUR_AMPLIFY_URL>" \
     -H "Access-Control-Request-Method: POST" \
     -H "Access-Control-Request-Headers: Content-Type"
   ```
   Confirm the response includes HTTP `200` (or `204`) and headers:
   - `access-control-allow-origin: *`
   - `access-control-allow-methods: GET,POST,PATCH,OPTIONS`
   - `access-control-allow-headers: Content-Type`
