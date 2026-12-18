"""
End-to-end Lambda handler test against real DynamoDB tables (without deploying).

Re-seeds baseline data, invokes handler.lambda_handler with API Gateway HTTP API v2
events and an EventBridge expiry event, and asserts status codes + DB state.
"""

from __future__ import annotations

import json
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

# Ensure backend/ (for seed_data) and backend/lambda/ (for handler & claims) are importable.
LAMBDA_DIR = Path(__file__).resolve().parent
BACKEND_DIR = LAMBDA_DIR.parent
sys.path.insert(0, str(LAMBDA_DIR))
sys.path.insert(0, str(BACKEND_DIR))

import claims  # noqa: E402
import handler  # noqa: E402
from seed_data import seed  # noqa: E402


def _api_event(
    method: str,
    raw_path: str,
    body: dict[str, Any] | None = None,
    query: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Construct a minimal API Gateway HTTP API v2.0 proxy event."""
    return {
        "version": "2.0",
        "rawPath": raw_path,
        "requestContext": {"http": {"method": method.upper(), "path": raw_path}},
        "queryStringParameters": query,
        "body": json.dumps(body) if body is not None else None,
        "isBase64Encoded": False,
    }


def _invoke(label: str, event: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    res = handler.lambda_handler(event, None)
    status = res["statusCode"]
    payload = json.loads(res["body"])
    print(f"[{status}] {label} -> {json.dumps(payload)}")
    return status, payload


def run_tests() -> None:
    print("=== 0. Re-seed baseline data ===")
    seed()

    print("\n=== 1. List bundles ===")
    st, data = _invoke("GET /bundles", _api_event("GET", "/bundles"))
    assert st == 200 and len(data["bundles"]) >= 3

    print("\n=== 2. Register shelter (starts PENDING) ===")
    st, data = _invoke(
        "POST /shelters",
        _api_event(
            "POST",
            "/shelters",
            {
                "name": "Gandhipuram Night Shelter",
                "lat": 11.0183,
                "lng": 76.9674,
                "phone": "+919876500001",
                "peopleCount": 55,
            },
        ),
    )
    assert st == 201 and data["shelter"]["status"] == "PENDING"
    shelter_id = data["shelter"]["shelterId"]

    print("\n=== 3. Create request as PENDING shelter (expect 403) ===")
    st, _ = _invoke(
        "POST /requests (unapproved)",
        _api_event(
            "POST",
            "/requests",
            {"shelterId": shelter_id, "itemType": "blankets", "needed": 50},
        ),
    )
    assert st == 403, f"Expected 403 for PENDING shelter, got {st}"

    print("\n=== 4. Approve shelter ===")
    st, data = _invoke(
        f"POST /shelters/{shelter_id}/approve",
        _api_event("POST", f"/shelters/{shelter_id}/approve"),
    )
    assert st == 200 and data["shelter"]["status"] == "APPROVED"

    print("\n=== 5. Create request as APPROVED shelter (expect 201) ===")
    st, data = _invoke(
        "POST /requests (approved)",
        _api_event(
            "POST",
            "/requests",
            {"shelterId": shelter_id, "itemType": "blankets", "needed": 50},
        ),
    )
    assert st == 201
    request_id = data["request"]["requestId"]

    print("\n=== 6. Claim 20 from bundle-school (expect 201) ===")
    st, data = _invoke(
        "POST /claims (20 from 30)",
        _api_event(
            "POST",
            "/claims",
            {
                "bundleId": "bundle-school",
                "requestId": request_id,
                "volunteerName": "Asha",
                "quantity": 20,
            },
        ),
    )
    assert st == 201
    claim1_id = data["claim"]["claimId"]
    claim1_token = data["claim"]["qrToken"]

    print("\n=== 7. Claim 20 again from bundle-school (expect 409 'Only 10 left') ===")
    st, data = _invoke(
        "POST /claims (20 from 10)",
        _api_event(
            "POST",
            "/claims",
            {
                "bundleId": "bundle-school",
                "requestId": request_id,
                "volunteerName": "Vikram",
                "quantity": 20,
            },
        ),
    )
    assert st == 409 and data.get("message") == "Only 10 left", f"Unexpected 409 response: {st} {data}"

    print("\n=== 7b. QR visibility & negative QR checks ===")
    st, data = _invoke("GET /claims?bundleId=bundle-school", _api_event("GET", "/claims", query={"bundleId": "bundle-school"}))
    assert st == 200 and any(c.get("qrToken") == claim1_token for c in data["claims"])

    st, data = _invoke(f"GET /claims?requestId={request_id}", _api_event("GET", "/claims", query={"requestId": request_id}))
    assert st == 200 and all("qrToken" not in c for c in data["claims"])

    st, _ = _invoke(f"GET /claims/{claim1_id}/qr (wrong volunteer -> 403)", _api_event("GET", f"/claims/{claim1_id}/qr", query={"volunteer": "Vikram"}))
    assert st == 403

    st, data = _invoke(f"GET /claims/{claim1_id}/qr (owner -> 200)", _api_event("GET", f"/claims/{claim1_id}/qr", query={"volunteer": "Asha"}))
    assert st == 200 and data["qrToken"] == claim1_token

    st, data = _invoke(f"POST /claims/{claim1_id}/deliver before pickup (expect 409)", _api_event("POST", f"/claims/{claim1_id}/deliver", {"qrToken": claim1_token}))
    assert st == 409

    st, data = _invoke(f"POST /claims/{claim1_id}/pickup missing token (expect 400)", _api_event("POST", f"/claims/{claim1_id}/pickup"))
    assert st == 400 and data["message"] == "Invalid QR code"

    st, data = _invoke(f"POST /claims/{claim1_id}/pickup wrong token (expect 403)", _api_event("POST", f"/claims/{claim1_id}/pickup", {"qrToken": "wrong-token"}))
    assert st == 403 and data["message"] == "Invalid QR code"

    print("\n=== 8. Pickup claim #1 with valid qrToken and real_qty=15 (claimed 20) ===")
    st, data = _invoke(
        f"POST /claims/{claim1_id}/pickup (real_qty=15)",
        _api_event("POST", f"/claims/{claim1_id}/pickup", {"qrToken": claim1_token, "real_qty": 15}),
    )
    assert st == 200 and data["status"] == "picked_up" and data["quantity"] == 15

    # Verify stock corrected atomically: bundle-school went 30 -> 10 on claim, now 10 -> 15 on real_qty=15.
    ddb_check = claims.get_dynamodb_resource()
    b_after_pickup = ddb_check.Table(claims.BUNDLES_TABLE).get_item(
        Key={"bundleId": "bundle-school"}, ConsistentRead=True
    )["Item"]
    assert int(b_after_pickup["available"]) == 15, f"Expected 15 available, got {b_after_pickup['available']}"

    print("\n=== 9. Deliver claim #1 (wrong token -> 403, then valid token -> 200) ===")
    st, data = _invoke(
        f"POST /claims/{claim1_id}/deliver wrong token",
        _api_event("POST", f"/claims/{claim1_id}/deliver", {"qrToken": "bad-qr"}),
    )
    assert st == 403 and data["message"] == "Invalid QR code"

    st, data = _invoke(
        f"POST /claims/{claim1_id}/deliver (received_qty=12 vs picked 15 -> mismatch)",
        _api_event("POST", f"/claims/{claim1_id}/deliver", {"qrToken": claim1_token, "received_qty": 12}),
    )
    assert (
        st == 200
        and data["status"] == "delivered"
        and data["quantity"] == 12
        and data["countMismatch"] is True
        and data["pickedUpQty"] == 15
        and data["deliveredQty"] == 12
    )

    print("\n=== 9a. Organiser summary stats, mismatch list, and shelter reject ===")
    st, summary = _invoke("GET /organiser/summary", _api_event("GET", "/organiser/summary"))
    assert st == 200 and summary["stats"]["totalDonated"] >= 65
    assert any(m["claimId"] == claim1_id for m in summary["mismatches"])

    st, rej_sh = _invoke(
        "POST /shelters (to reject)",
        _api_event(
            "POST",
            "/shelters",
            {"name": "Fake Shelter", "lat": 11.01, "lng": 76.95, "phone": "+910000000000", "peopleCount": 10},
        ),
    )
    assert st == 201
    rej_id = rej_sh["shelter"]["shelterId"]
    st, rej_res = _invoke(f"POST /shelters/{rej_id}/reject", _api_event("POST", f"/shelters/{rej_id}/reject"))
    assert st == 200 and rej_res["shelter"]["status"] == "REJECTED"
    st, _ = _invoke(
        "POST /requests (rejected -> 403)",
        _api_event("POST", "/requests", {"shelterId": rej_id, "itemType": "blankets", "needed": 10}),
    )
    assert st == 403

    print("\n=== 9b. Reduce request need below active claim -> flags needs_review ===")
    st, c_need = _invoke(
        "POST /claims (15 from bundle-temple-hall)",
        _api_event(
            "POST",
            "/claims",
            {
                "bundleId": "bundle-temple-hall",
                "requestId": request_id,
                "volunteerName": "Ravi",
                "quantity": 15,
            },
        ),
    )
    assert st == 201
    c_need_id = c_need["claim"]["claimId"]
    st, patch_res = _invoke(
        f"PATCH /requests/{request_id} (needed=20 -> 8 remaining < 15 claimed)",
        _api_event("PATCH", f"/requests/{request_id}", {"needed": 20}),
    )
    assert st == 200 and c_need_id in patch_res["flaggedClaims"]

    print("\n=== 10. Expire an overdue claim via EventBridge event ===")
    st, data = _invoke(
        "POST /claims (remaining 15 from bundle-school for req-shelter-c)",
        _api_event(
            "POST",
            "/claims",
            {
                "bundleId": "bundle-school",
                "requestId": "req-shelter-c",
                "volunteerName": "Meera",
                "quantity": 15,
            },
        ),
    )
    assert st == 201
    claim2_id = data["claim"]["claimId"]

    # Force expiresAt into the past so EventBridge expire action picks it up immediately.
    ddb = claims.get_dynamodb_resource()
    ddb.Table(claims.CLAIMS_TABLE).update_item(
        Key={"claimId": claim2_id},
        UpdateExpression="SET expiresAt = :past",
        ExpressionAttributeValues={":past": Decimal(int(time.time()) - 120)},
    )

    st, data = _invoke("EventBridge expire #1", {"source": "aws.events"})
    assert st == 200 and claim2_id in data["expiredIds"]

    # Running expire a second time must be a safe no-op (stock returned only once).
    st, data = _invoke("EventBridge expire #2 (idempotent)", {"source": "aws.events"})
    assert st == 200 and data["expiredCount"] == 0

    bundle_school = ddb.Table(claims.BUNDLES_TABLE).get_item(
        Key={"bundleId": "bundle-school"}, ConsistentRead=True
    )["Item"]
    assert int(bundle_school["available"]) == 15, f"Expected 15 available, got {bundle_school['available']}"

    print("\n[PASS] All Phase 2 handler routes and EventBridge expiry passed.")


if __name__ == "__main__":
    run_tests()
