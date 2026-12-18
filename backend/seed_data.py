"""
Idempotent seed script for Blanket Run (Phase 1).

Safe to re-run at any time:
- Clears any existing Claims so tests start from a clean slate.
- Overwrites fixed-ID Bundles, Shelters, and Requests with fresh Coimbatore test data.
"""

from __future__ import annotations

import time
from decimal import Decimal

from claims import (
    BUNDLES_TABLE,
    CLAIMS_TABLE,
    REQUESTS_TABLE,
    SHELTERS_TABLE,
    get_dynamodb_resource,
)


def _clear_claims(ddb) -> int:
    """Delete all items in Claims so re-seeding resets active/test claims."""
    table = ddb.Table(CLAIMS_TABLE)
    deleted = 0
    scan_kwargs = {"ProjectionExpression": "claimId"}

    while True:
        resp = table.scan(**scan_kwargs)
        items = resp.get("Items", [])
        for item in items:
            # Use DeleteItem directly (not batch_writer/BatchWriteItem) to stay within least-privilege IAM.
            table.delete_item(Key={"claimId": item["claimId"]})
            deleted += 1
        if "LastEvaluatedKey" not in resp:
            break
        scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return deleted


def seed() -> None:
    """Reset Claims and upsert deterministic Bundles, Shelters, and Requests."""
    ddb = get_dynamodb_resource()
    now = Decimal(int(time.time()))

    cleared = _clear_claims(ddb)
    print(f"[SEED] Cleared {cleared} existing item(s) from {CLAIMS_TABLE}.")

    # DynamoDB requires Decimal (not float) for numeric attributes like coordinates.
    bundles = [
        {
            "bundleId": "bundle-school",
            "collectionPoint": "School",
            "itemType": "blankets",
            "total": Decimal(30),
            "available": Decimal(30),
            "lat": Decimal("11.0168"),
            "lng": Decimal("76.9558"),
        },
        {
            "bundleId": "bundle-temple-hall",
            "collectionPoint": "Temple Hall",
            "itemType": "jackets",
            "total": Decimal(20),
            "available": Decimal(20),
            "lat": Decimal("11.0045"),
            "lng": Decimal("76.9616"),
        },
        {
            "bundleId": "bundle-shop",
            "collectionPoint": "Shop",
            "itemType": "blankets",
            "total": Decimal(15),
            "available": Decimal(15),
            "lat": Decimal("11.0242"),
            "lng": Decimal("76.9701"),
        },
    ]

    shelters = [
        {
            "shelterId": "shelter-a",
            "name": "Shelter A",
            "lat": Decimal("11.0102"),
            "lng": Decimal("76.9504"),
            "phone": "+919876543210",
            "peopleCount": Decimal(45),
            "status": "APPROVED",
        },
        {
            "shelterId": "shelter-b",
            "name": "Shelter B",
            "lat": Decimal("11.0189"),
            "lng": Decimal("76.9682"),
            "phone": "+919876543211",
            # Smaller shelter + partial shortage keeps Shelter B in NORMAL at demoTemp=4.
            "peopleCount": Decimal(15),
            "status": "APPROVED",
        },
        {
            "shelterId": "shelter-c",
            "name": "Shelter C",
            "lat": Decimal("11.0315"),
            "lng": Decimal("76.9589"),
            "phone": "+919876543212",
            "peopleCount": Decimal(65),
            "status": "APPROVED",
        },
    ]

    requests = [
        {
            "requestId": "req-shelter-a",
            "shelterId": "shelter-a",
            "shelterName": "Shelter A",
            "itemType": "blankets",
            "needed": Decimal(25),
            "delivered": Decimal(0),
            "onTheWay": Decimal(0),
            "createdAt": now - Decimal(2 * 3600),
        },
        {
            "requestId": "req-shelter-b",
            "shelterId": "shelter-b",
            "shelterName": "Shelter B",
            "itemType": "jackets",
            "needed": Decimal(20),
            "delivered": Decimal(14),
            "onTheWay": Decimal(0),
            "createdAt": now,
        },
        {
            "requestId": "req-shelter-c",
            "shelterId": "shelter-c",
            "shelterName": "Shelter C",
            "itemType": "blankets",
            "needed": Decimal(40),
            "delivered": Decimal(0),
            "onTheWay": Decimal(0),
            "createdAt": now - Decimal(6 * 3600),
        },
    ]

    bundles_table = ddb.Table(BUNDLES_TABLE)
    for item in bundles:
        # put_item overwrites any previous item with the same bundleId, resetting available=total.
        bundles_table.put_item(Item=item)

    shelters_table = ddb.Table(SHELTERS_TABLE)
    for item in shelters:
        shelters_table.put_item(Item=item)

    requests_table = ddb.Table(REQUESTS_TABLE)
    for item in requests:
        requests_table.put_item(Item=item)

    print(
        f"[SEED] Reset {len(bundles)} bundles, {len(shelters)} shelters, "
        f"and {len(requests)} requests."
    )


if __name__ == "__main__":
    seed()
