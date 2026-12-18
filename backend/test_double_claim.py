"""
Concurrency and idempotency test for Blanket Run (Phase 1).

1. Re-seeds the database (bundle-school has 30 blankets; req-shelter-c needs 40).
2. Races two Barrier-synchronized threads claiming 20 blankets each at the same instant.
3. Proves only ONE succeeds, the other gets "Only 10 left", and counts stay exact.
4. Releases the winning claim TWICE and proves stock returns to 30 only once.
"""

from __future__ import annotations

import json
import threading
from typing import Any

from claims import (
    BUNDLES_TABLE,
    CLAIMS_TABLE,
    REQUESTS_TABLE,
    claim_bundle,
    get_dynamodb_resource,
    release_claim,
    to_json_safe,
)
from seed_data import seed


def _read_all_claims(ddb) -> list[dict[str, Any]]:
    """Scan all Claims items (test helper)."""
    table = ddb.Table(CLAIMS_TABLE)
    items: list[dict[str, Any]] = []
    scan_kwargs: dict[str, Any] = {"ConsistentRead": True}
    while True:
        resp = table.scan(**scan_kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            break
        scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return items


def run_test() -> None:
    print("=== Step 1: Re-seeding test data ===")
    seed()

    print("\n=== Step 2: Racing two simultaneous claims of 20 on bundle-school (30 available) ===")
    barrier = threading.Barrier(2)
    results: dict[str, dict[str, Any]] = {}

    def worker(volunteer: str) -> None:
        # Hold both threads until both are ready so DynamoDB sees concurrent transactions.
        barrier.wait()
        results[volunteer] = claim_bundle(
            bundle_id="bundle-school",
            request_id="req-shelter-c",
            volunteer=volunteer,
            qty=20,
        )

    t1 = threading.Thread(target=worker, args=("Volunteer-1",))
    t2 = threading.Thread(target=worker, args=("Volunteer-2",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    for name, res in results.items():
        print(f"  {name}: {json.dumps(res)}")

    succeeded = [r for r in results.values() if r.get("ok") is True]
    failed = [r for r in results.values() if r.get("ok") is False]

    assert len(succeeded) == 1, f"Expected exactly 1 success, got {len(succeeded)}: {results}"
    assert len(failed) == 1, f"Expected exactly 1 failure, got {len(failed)}: {results}"
    assert failed[0]["message"] == "Only 10 left", f"Unexpected failure message: {failed[0]}"

    ddb = get_dynamodb_resource()
    bundle = to_json_safe(
        ddb.Table(BUNDLES_TABLE).get_item(Key={"bundleId": "bundle-school"}, ConsistentRead=True)["Item"]
    )
    request = to_json_safe(
        ddb.Table(REQUESTS_TABLE).get_item(Key={"requestId": "req-shelter-c"}, ConsistentRead=True)["Item"]
    )
    claims = to_json_safe(_read_all_claims(ddb))

    print(f"  Winner claimId: {succeeded[0]['claim']['claimId']}")
    print(f"  Rejected reason: {failed[0]['message']}")
    print(f"  Final Bundles.available: {bundle['available']}")
    print(f"  Final Requests.onTheWay: {request['onTheWay']}")
    print(f"  Claims count: {len(claims)}")

    assert bundle["available"] == 10, f"Expected available=10, got {bundle['available']}"
    assert request["onTheWay"] == 20, f"Expected onTheWay=20, got {request['onTheWay']}"
    assert len(claims) == 1, f"Expected 1 claim item, got {len(claims)}"
    print("  [PASS] Double-claim race prevented; counts match.")

    print("\n=== Step 3: Releasing the winning claim TWICE (idempotency check) ===")
    winning_claim_id = succeeded[0]["claim"]["claimId"]
    rel1 = release_claim(winning_claim_id)
    rel2 = release_claim(winning_claim_id)
    print(f"  Release #1: {json.dumps(rel1)}")
    print(f"  Release #2: {json.dumps(rel2)}")

    assert rel1.get("ok") is True, f"First release should succeed: {rel1}"
    assert rel2.get("ok") is False, f"Second release must be rejected: {rel2}"

    bundle_after = to_json_safe(
        ddb.Table(BUNDLES_TABLE).get_item(Key={"bundleId": "bundle-school"}, ConsistentRead=True)["Item"]
    )
    request_after = to_json_safe(
        ddb.Table(REQUESTS_TABLE).get_item(Key={"requestId": "req-shelter-c"}, ConsistentRead=True)["Item"]
    )
    print(f"  Bundles.available after 2 releases: {bundle_after['available']}")
    print(f"  Requests.onTheWay after 2 releases: {request_after['onTheWay']}")

    assert bundle_after["available"] == 30, f"Expected available=30, got {bundle_after['available']}"
    assert request_after["onTheWay"] == 0, f"Expected onTheWay=0, got {request_after['onTheWay']}"
    print("  [PASS] Stock returned to 30 only once.")


if __name__ == "__main__":
    run_test()
