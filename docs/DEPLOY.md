# Blanket Run — Deployment & Pre-Judging Checklist

## 1. Redeploy Backend (`blanketrun-api` Lambda)

1. Rebuild `backend/lambda/lambda.zip` (bundles `handler.py`, synced `claims.py`, `urgency.py`, and `trip.py`):
   ```bash
   cd backend
   python lambda/build_zip.py
   ```
2. Open **AWS Console → Lambda → `blanketrun-api`** (region `ap-south-1`).
3. Click **Code → Upload from → .zip file**, select `backend/lambda/lambda.zip`, and click **Save**.
4. Verify:
   - **Runtime**: Python 3.12
   - **Handler**: `handler.lambda_handler`
   - **Timeout / Memory**: `15 sec` / `256 MB`
   - **VPC**: `None` (required so `urgency.py` can reach `api.open-meteo.com`)
5. Smoke test:
   ```bash
   curl "https://<YOUR_API_ID>.execute-api.ap-south-1.amazonaws.com/requests?demoTemp=4"
   ```

## 2. Rebuild & Redeploy Frontend (AWS Amplify Hosting)

1. Inside `frontend/`, confirm `.env` contains your live API Gateway HTTP API Invoke URL (no trailing slash):
   ```env
   VITE_API_URL=https://<YOUR_API_ID>.execute-api.ap-south-1.amazonaws.com
   ```
   *(Vite bakes `VITE_API_URL` into the bundle at build time — always edit `.env` before building.)*
2. Install dependencies (if needed) and build `dist/`:
   ```bash
   cd frontend
   npm install
   npm run build
   ```
3. Compress the contents of `frontend/dist/` into `dist.zip`.
4. Open **AWS Console → AWS Amplify → `blanket-run`** → **Deploy without Git** → drag and drop `dist.zip` → **Save and deploy**.

## 3. What to Reset Before Judging

1. Run the one-command demo reset from `backend/`:
   ```bash
   python reset_demo.py
   ```
2. Verify baseline state:
   - `Bundles`: `School` (`30`), `Temple Hall` (`20`), `Shop` (`15`)
   - `Shelters`: `Shelter A`, `Shelter B`, `Shelter C` (all `APPROVED`)
   - `Requests`: `req-shelter-c` (`40`), `req-shelter-a` (`25`), `req-shelter-b` (`6` remaining)
   - `Claims`: `0` items
3. On your demo devices, open the Amplify `https://` URL, turn **4 °C** demo temperature ON under **Organiser**, and confirm `Shelter C` (`CRITICAL`), `Shelter A` (`HIGH`), and `Shelter B` (`NORMAL`) appear in order.
