# Blanket Run

A mobile-first volunteer coordination app that matches donated blankets and jackets at collection points with shelter requests—**guaranteeing no item is ever promised twice** and serving the **neediest shelter first** on cold nights.

## Problem & Solution
- **Problem:** During winter drives, multiple volunteers accidentally claim the same donated stack via spreadsheets or WhatsApp, while smaller/colder shelters wait unnoticed.
- **Solution:** Blanket Run backs every claim, pickup, delivery, release, and expiry with **DynamoDB `TransactWriteItems` + `ConditionExpression`s**, ranks requests using a **Cold Night Urgency Score**, suggests a nearby **Suggested Trip**, and verifies handoffs with **QR codes** and an **in-app shelter alert**.

## Key Features
- **Zero Double-Promises:** Atomic DynamoDB transactions check `available >= qty` and remaining request need in a single all-or-nothing write (`409 "Only X left"` on conflict).
- **Cold Night Urgency Score:** Combines Open-Meteo minimum temperature forecast, shelter headcount, shortage ratio, and wait time (`CRITICAL >= 70`, `HIGH >= 45`, `NORMAL`).
- **Smart Bundle ("Suggested Trip"):** Greedy Haversine planner picks up to 3 nearby collection stops within 15 km; **Claim All** executes atomic `POST /claims` per stop with automatic rollback on partial failure.
- **QR Handoff:** Collection points display QR codes (`{claimId, token}`); volunteers scan at `/pickup` (with real-count adjustment) and shelters scan at `/deliver` (with received-count confirmation). Both endpoints enforce `qrToken` inside DynamoDB `ConditionExpression`s.
- **In-App Shelter Alert:** Claim creation writes a human-readable `"notice"` (e.g. `"Ravi will deliver 20 blankets at about 1:45 PM"`) displayed in the Shelter **Incoming Deliveries** panel with a live countdown (simulating SMS for the demo).
- **Auto-Expiry:** Unpicked claims carry a 2-hour TTL (`expiresAt`) and are atomically released by an EventBridge `rate(10 minutes)` schedule.

## Architecture

```mermaid
flowchart LR
  User["Mobile / Browser\n(React + Vite on AWS Amplify)"] -->|"HTTPS + CORS"| APIGW["API Gateway HTTP API\n($default proxy)"]
  APIGW --> Lambda["AWS Lambda\n(blanketrun-api, Python 3.12)"]
  EB["EventBridge Schedule\n(rate(10 minutes))"] -->|"source: aws.events"| Lambda
  Lambda -->|"TransactWriteItems /\nConditionExpressions"| DDB["Amazon DynamoDB\n(Bundles, Shelters, Requests, Claims)"]
  Lambda -->|"3s timeout + 30m cache"| Weather["Open-Meteo API\n(min temp forecast)"]
```

## API Routes
| Method & Path | Action |
|---|---|
| `GET /bundles`, `POST /bundles` | List bundles (`available > 0` first) / add donated stock |
| `GET /requests`, `POST /requests`, `PATCH /requests/{id}` | List urgency-sorted requests / create (403 if shelter `PENDING`) / update need |
| `GET /shelters`, `POST /shelters`, `POST /shelters/{id}/approve` | List shelters (`?status=PENDING`) / register / approve |
| `GET /trip?lat=&lng=&demoTemp=` | Read-only Smart Bundle trip suggestion (up to 3 stops within 15 km) |
| `POST /claims`, `GET /claims?volunteer=&bundleId=&requestId=` | Atomic claim (`409` on conflict) / list claims (`qrToken` stripped on `requestId`) |
| `GET /claims/{id}/qr?volunteer=NAME` | Owner-only QR token lookup (`403` for other volunteers) |
| `POST /claims/{id}/pickup`, `/deliver`, `/release` | QR-verified pickup (`real_qty`) / delivery (`received_qty`) / idempotent release |

## How the No-Double-Promise Guarantee Works
Every state change runs in `backend/claims.py` via `TransactWriteItems`:
- `claim_bundle` atomically decrements `Bundles.available` (`available >= :q`), increments `Requests.onTheWay` (`needed - delivered - onTheWay >= :q`), and inserts the `Claims` item (`attribute_not_exists(claimId)`).
- `mark_picked_up` and `mark_delivered` verify both `status` and `qrToken` inside the same DynamoDB `ConditionExpression`.
- `release_claim` and `expire_claims` require `status == "claimed"`, so double-releases or duplicate EventBridge runs never return stock twice.

## How the Urgency Score Works
`score = coldFactor * 40 + peopleFactor * 25 + shortageFactor * 25 + waitFactor * 10`
- `coldFactor = clamp((20 - tempC) / 20, 0, 1)` (`0` if weather is unavailable)
- `peopleFactor = min(peopleCount / 100, 1)`
- `shortageFactor = clamp(remaining / needed, 0, 1)`
- `waitFactor = min(hoursWaiting / 24, 1)`
- Labels: **`CRITICAL`** (`>= 70`), **`HIGH`** (`>= 45`), **`NORMAL`** (`< 45`).

## Setup & Deployment Docs
- Backend setup & IAM policies: [backend/README.md](file:///c:/Users/ADMIN/Desktop/BLANKET%20RUN/backend/README.md)
- Frontend setup & Amplify Hosting: [frontend/README.md](file:///c:/Users/ADMIN/Desktop/BLANKET%20RUN/frontend/README.md)
- Redeploy & Pre-Judging Reset: [docs/DEPLOY.md](file:///c:/Users/ADMIN/Desktop/BLANKET%20RUN/docs/DEPLOY.md)
- 3-Minute Two-Device Demo Script: [docs/DEMO.md](file:///c:/Users/ADMIN/Desktop/BLANKET%20RUN/docs/DEMO.md)
- DynamoDB Tables & Transactions: [docs/ARCHITECTURE.md](file:///c:/Users/ADMIN/Desktop/BLANKET%20RUN/docs/ARCHITECTURE.md)

## Known Limitations (Post-Hackathon Roadmap)
- **No real authentication:** Roles and identities (`Ravi`, `Priya`, `Shelter A/B/C`, `School/Temple Hall/Shop`, `Organiser`) are hard-coded for the hackathon demo; **Amazon Cognito** is the planned next step.
- **Simulated cold night:** Because local night lows are above 20 °C, the Organiser screen includes a `demoTemp` toggle (`4 °C` / `10 °C`) to simulate cold-night urgency scoring.
- **SMS via SNS is future work:** Real SMS notifications require **Amazon SNS** sandbox phone verification and, for India, DLT/sender ID registration; for the demo, the Shelter **Incoming Deliveries** in-app alert simulates it.
- **Shared QR token per claim:** Each claim currently uses a single `qrToken` shared between pickup and delivery (rather than rotating to a fresh delivery token after pickup).

