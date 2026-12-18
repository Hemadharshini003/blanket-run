# Blanket Run — 3-Minute Two-Device Demo Script

> **Transparency note:** Because Coimbatore's live night low is above 20 °C, this demo uses the built-in **simulated cold night** toggle (`demoTemp = 4 °C`) so judges can see `CRITICAL`, `HIGH`, and `NORMAL` urgency scoring in action.

## Pre-Demo Checklist (Do 5 Minutes Before Pitching)

1. Run the one-command reset from `backend/`:
   ```bash
   python reset_demo.py
   ```
   Confirm it clears `Claims`, prunes extra test items, and resets `School (30)`, `Temple Hall (20)`, `Shop (15)` and `Shelters A / B / C`.
2. Open the deployed Amplify **`https://`** URL (HTTPS is required for mobile QR camera scanning) on:
   - **Device 1 (laptop / primary phone):** Select **Volunteer → Ravi** (keep tabs handy for **Organiser**, **Collection Point → School**, and **Shelter → Shelter C**).
   - **Device 2 (second phone):** Select **Volunteer → Priya**.
3. Keep a pre-recorded backup video ready on your laptop in case venue Wi-Fi drops.

---

## 3-Minute Live Script

### (a) 0:00 – 0:25 · Organiser Approves a New Shelter
1. On a **Shelter** tab, register a new shelter — it starts `PENDING` (`"Waiting for approval"`) and gets `403` if it tries to post a request.
2. Switch to **Organiser**, tap **Approve**, and show that unapproved shelters cannot spam the volunteer feed.

### (b) 0:25 – 0:50 · Simulated Cold Night & Urgency Sorting
1. On **Organiser**, tap **4 °C** under **Cold Night Demo Temperature** (note aloud that this cold night is simulated via `demoTemp=4`).
2. Switch to **Volunteer (Ravi)** on **Device 1** and point to **"Demo: simulated cold night"** and the sorted cards:
   - **Shelter C** (`CRITICAL` red badge, `75.8`, `4 °C`)
   - **Shelter A** (`HIGH` orange badge, `69.1`, `4 °C`)
   - **Shelter B** (`NORMAL` green badge, `43.3`, `4 °C`)

### (c) 0:50 – 1:25 · Two-Device Race: Zero Double-Promises
1. On **Device 1 (Ravi)** and **Device 2 (Priya)**, scroll to **Claim Items** and select **School (30)** → **Shelter C** → quantity **`20`**.
2. Count `"3, 2, 1"` and tap **Claim Bundle** simultaneously on both devices.
3. **Result:** One device wins (`Claimed 20 items`, `School` drops to `10 left`); the second device immediately shows **`"Only 10 left"`** (`409`).

### (d) 1:25 – 2:00 · Suggested Trip + Claim All + Rollback + Shelter Alert
1. Run `python reset_demo.py` (or release the claim) so `School` is back to `30`.
2. Show Ravi's **Suggested Trip**: `Deliver 40 blankets to Shelter C: 30 at School (0 km) + 10 at Shop (1.76 km)`.
3. Have **Device 2 (Priya)** claim `10` from **Shop** first, then Ravi taps **Claim All**: Stop 1 (`School`, `30`) succeeds, Stop 2 (`Shop`, `10`) hits `409`, and the frontend automatically rolls Stop 1 back via `POST /claims/{id}/release`.
4. After Priya releases (or reset), let Ravi claim `20` from **School**. Open **Shelter → Shelter C** to show the **Incoming Deliveries** alert panel (`"Ravi will deliver 20 blankets at about ..."` with live `mm:ss` countdown, replacing SMS for the demo).

### (e) 2:00 – 2:40 · QR Handoff (Pickup & Delivery)
1. Open **Collection Point → School** to display the QR code (`{claimId, token}`) for `"Ravi picking up 20 blankets"`.
2. On **Ravi → My Claims**, tap **Scan QR at pickup**, scan the QR (or enter the token manually), confirm count `20` -> status becomes `picked_up`.
3. Tap **Show Delivery QR** on Ravi's claim; on **Shelter → Shelter C**, tap **Scan QR to confirm delivery**, scan Ravi's QR, confirm received count `20` -> `delivered`, `Shelter C` remaining drops from `40` to `20`.

### (f) 2:40 – 3:00 · 2-Hour Expiry Protection
1. Point to the live `mm:ss` countdown (`expiresAt = createdAt + 7200s`) on any `claimed` item.
2. Explain that EventBridge (`rate(10 minutes)`) invokes the same Lambda to atomically expire overdue unpicked claims and return stock to `Bundles.available`.

---

## Backup Plan If Venue Internet Fails
- Play the pre-recorded screen recording showing the two-device `409 Only 10 left` race, `Suggested Trip` rollback, QR handoff, and backend test output while walking through `README.md`.
