"""
One-command demo reset for Blanket Run (Phase 6).

Run before every live demo to restore all 4 DynamoDB tables to the clean baseline:
- Deletes any extra items added during previous tests/demos across Bundles, Shelters, Requests.
- Clears all Claims and re-seeds the 3 baseline bundles, 3 shelters, and 3 requests.
"""

from __future__ import annotations

from botocore.exceptions import ClientError

from claims import (
    BUNDLES_TABLE,
    DONATIONS_TABLE,
    REQUESTS_TABLE,
    SHELTERS_TABLE,
    get_dynamodb_resource,
)
from seed_data import seed

SEED_BUNDLES = {"bundle-school", "bundle-temple-hall", "bundle-shop"}
SEED_SHELTERS = {"shelter-a", "shelter-b", "shelter-c"}
SEED_REQUESTS = {"req-shelter-a", "req-shelter-b", "req-shelter-c"}


def _prune_extra_items(ddb, table_name: str, pk_name: str, keep_ids: set[str]) -> int:
    """Remove non-seed items created by prior test/demo runs."""
    table = ddb.Table(table_name)
    removed = 0
    scan_kwargs = {"ProjectionExpression": pk_name}

    while True:
        resp = table.scan(**scan_kwargs)
        for item in resp.get("Items", []):
            key_val = item[pk_name]
            if key_val not in keep_ids:
                table.delete_item(Key={pk_name: key_val})
                removed += 1
        if "LastEvaluatedKey" not in resp:
            break
        scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return removed


def reset_demo() -> None:
    ddb = get_dynamodb_resource()

    for table_name, pk_name, keep_ids in (
        (BUNDLES_TABLE, "bundleId", SEED_BUNDLES),
        (SHELTERS_TABLE, "shelterId", SEED_SHELTERS),
        (REQUESTS_TABLE, "requestId", SEED_REQUESTS),
    ):
        try:
            removed = _prune_extra_items(ddb, table_name, pk_name, keep_ids)
            print(f"[RESET] Removed {removed} extra item(s) from {table_name}.")
        except ClientError as exc:
            print(f"[WARN] Could not prune {table_name}: {exc.response['Error'].get('Message', exc)}")

    # Clears Claims, Donations (if table exists), and resets baseline Bundles, Shelters, and Requests.
    try:
        removed_don = _prune_extra_items(ddb, DONATIONS_TABLE, "donationId", set())
        print(f"[RESET] Cleared {removed_don} item(s) from {DONATIONS_TABLE}.")
    except ClientError as exc:
        print(f"[WARN] Could not clear {DONATIONS_TABLE}: {exc.response['Error'].get('Message', exc)}")

    seed()
    print("[RESET] Demo state is clean and ready.")


if __name__ == "__main__":
    reset_demo()
