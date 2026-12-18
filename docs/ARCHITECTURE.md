# Blanket Run — Architecture & Data Model

## DynamoDB Tables (`ap-south-1`, `PAY_PER_REQUEST`)

Only key attributes are declared in `AttributeDefinitions`; all other attributes are schemaless.

### 1. `Bundles`
- **Primary Key:** `bundleId` (`S`, Partition Key)
- **Attributes:** `collectionPoint` (`S`), `itemType` (`S`), `total` (`N`), `available` (`N`), `lat` (`N`), `lng` (`N`)

### 2. `Shelters`
- **Primary Key:** `shelterId` (`S`, Partition Key)
- **Attributes:** `name` (`S`), `lat` (`N`), `lng` (`N`), `phone` (`S`), `peopleCount` (`N`), `status` (`S`: `PENDING` | `APPROVED`)

### 3. `Requests`
- **Primary Key:** `requestId` (`S`, Partition Key)
- **Attributes:** `shelterId` (`S`), `shelterName` (`S`), `itemType` (`S`), `needed` (`N`), `delivered` (`N`), `onTheWay` (`N`), `createdAt` (`N`, Unix epoch seconds)

### 4. `Claims`
- **Primary Key:** `claimId` (`S`, Partition Key)
- **Global Secondary Index:** `byBundle` on `bundleId` (`S`, Projection: `ALL`)
- **Attributes:** `bundleId` (`S`), `requestId` (`S`), `volunteerName` (`S`), `quantity` (`N`), `status` (`S`: `claimed | picked_up | delivered | released | needs_review | expired`), `createdAt` (`N`), `expiresAt` (`N`: `createdAt + 7200`), `qrToken` (`S`), `audit` (`L` of `{event, qty, ts}`)

---

## How the Claim Transaction Works (Plain English)

Every claim runs inside **one DynamoDB `TransactWriteItems` call** across three tables. Either all three writes succeed together, or none of them happen:

1. **Subtract from `Bundles`:** Set `available = available - qty`, **only if** the bundle exists and `available >= qty`.
2. **Add to `Requests`:** Set `onTheWay = onTheWay + qty`, **only if** the request exists, `needed` and `delivered` still match what we just read, and `onTheWay <= needed - delivered - qty` (meaning the shelter still needs at least `qty` more items).
3. **Insert into `Claims`:** Put the new claim with `status = "claimed"`, `expiresAt = createdAt + 7200`, `qrToken`, and the initial `audit` entry, **only if** `claimId` does not already exist.

If two volunteers press **Claim** at the exact same millisecond on a bundle with 30 left and each asks for 20:
- Volunteer 1's transaction commits (`available` becomes `10`, `onTheWay` becomes `20`).
- Volunteer 2's transaction fails at step 1 (`ConditionalCheckFailed` because `10 < 20`), rolls back steps 2 and 3 automatically, and returns `409` with `"Only 10 left"`.

### State Transitions (`claims.py`)
- **`mark_picked_up(claimId, real_qty)`**: Allowed only when `status == "claimed"`. Adjusts `Bundles.available/total` and `Requests.onTheWay` in the same transaction if `real_qty` differs.
- **`mark_delivered(claimId, received_qty)`**: Allowed only when `status == "picked_up"`. Atomically moves quantity from `Requests.onTheWay` to `Requests.delivered` and sets `status = "delivered"`.
- **`release_claim(claimId, target_status)`**: Allowed only when `status == "claimed"`. Atomically returns `qty` to `Bundles.available`, subtracts `qty` from `Requests.onTheWay`, and sets `status` to `"released"` (manual cancel) or `"expired"` (EventBridge cleanup). Calling it twice can never return stock twice because `#st = :claimed` fails on the second call.
