"""
End-to-end test for Donor flow (Donations table + nearby points + pledge + confirm + cancel).

Verifies:
1. GET /points/nearby sorts collection points nearest-first.
2. POST /donations creates PLEDGED without changing Bundles.available or total.
3. POST /donations/{id}/confirm atomically marks RECEIVED and adds real received_qty to Bundles.
4. Confirming twice returns 409 without double-adding stock.
5. POST /donations/{id}/cancel cancels PLEDGED and returns 409 on already RECEIVED.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

LAMBDA_DIR = Path(__file__).resolve().parent
BACKEND_DIR = LAMBDA_DIR.parent
sys.path.insert(0, str(LAMBDA_DIR))
sys.path.insert(0, str(BACKEND_DIR))

import claims  # noqa: E402
import handler  # noqa: E402
from reset_demo import reset_demo  # noqa: E402


def _ev(method: str, path: str, body=None, query=None):
    return {
        "version": "2.0",
        "rawPath": path,
        "requestContext": {"http": {"method": method, "path": path}},
        "queryStringParameters": query,
        "body": json.dumps(body) if body is not None else None,
    }


def _call(label: str, event):
    res = handler.lambda_handler(event, None)
    data = json.loads(res["body"])
    print(f"[{res['statusCode']}] {label} -> {json.dumps(data)}")
    return res["statusCode"], data


def run_tests() -> None:
    reset_demo()

    st, pts = _call(
        "GET /points/nearby",
        _ev("GET", "/points/nearby", query={"lat": "11.0168", "lng": "76.9558"}),
    )
    assert st == 200 and len(pts["points"]) >= 3
    dists = [p["distanceKm"] for p in pts["points"]]
    assert dists == sorted(dists)
    assert pts["points"][0]["collectionPoint"] == "School"

    # Pledge 8 blankets to School (currently 30 available / 30 total)
    st, don1 = _call(
        "POST /donations (pledge 8 blankets)",
        _ev(
            "POST",
            "/donations",
            {"donorId": "Ananya", "item": "blankets", "quantity": 8, "pointId": "bundle-school"},
        ),
    )
    assert st == 201 and don1["donation"]["status"] == "PLEDGED"
    d1_id = don1["donation"]["donationId"]

    # Verify pledge did NOT change stock
    ddb = claims.get_dynamodb_resource()
    school_before = ddb.Table(claims.BUNDLES_TABLE).get_item(
        Key={"bundleId": "bundle-school"}, ConsistentRead=True
    )["Item"]
    assert int(school_before["available"]) == 30 and int(school_before["total"]) == 30

    # Confirm receipt with real count = 6 -> stock must increase from 30 to 36
    st, conf1 = _call(
        f"POST /donations/{d1_id}/confirm (received_qty=6)",
        _ev("POST", f"/donations/{d1_id}/confirm", {"received_qty": 6}),
    )
    assert st == 200 and conf1["status"] == "RECEIVED" and conf1["receivedQuantity"] == 6

    school_after = ddb.Table(claims.BUNDLES_TABLE).get_item(
        Key={"bundleId": "bundle-school"}, ConsistentRead=True
    )["Item"]
    assert int(school_after["available"]) == 36 and int(school_after["total"]) == 36

    # Confirming twice must return 409 and NOT double-add stock
    st, _ = _call(
        f"POST /donations/{d1_id}/confirm #2 (expect 409)",
        _ev("POST", f"/donations/{d1_id}/confirm"),
    )
    assert st == 409
    school_still = ddb.Table(claims.BUNDLES_TABLE).get_item(
        Key={"bundleId": "bundle-school"}, ConsistentRead=True
    )["Item"]
    assert int(school_still["available"]) == 36

    # Cancelling an already RECEIVED donation returns 409
    st, _ = _call(
        f"POST /donations/{d1_id}/cancel (expect 409)",
        _ev("POST", f"/donations/{d1_id}/cancel"),
    )
    assert st == 409

    # New pledge can be cancelled cleanly
    st, don2 = _call(
        "POST /donations (pledge 5 jackets)",
        _ev(
            "POST",
            "/donations",
            {"donorId": "Ananya", "item": "jackets", "quantity": 5, "pointId": "bundle-temple-hall"},
        ),
    )
    assert st == 201
    d2_id = don2["donation"]["donationId"]
    st, canc = _call(
        f"POST /donations/{d2_id}/cancel",
        _ev("POST", f"/donations/{d2_id}/cancel"),
    )
    assert st == 200 and canc["donation"]["status"] == "CANCELLED"

    st, mine = _call("GET /donations?donorId=Ananya", _ev("GET", "/donations", query={"donorId": "Ananya"}))
    assert st == 200 and len(mine["donations"]) == 2

    print("\n[PASS] All Donor role backend tests passed.")


if __name__ == "__main__":
    run_tests()
