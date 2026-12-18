"""
Unit and handler tests for Smart Bundle Suggested Trip (Phase 5).

Covers:
(a) greedy picks nearest first and stops once request is covered
(b) 15 km distance cap
(c) 3-stop cap
(d) fallback to next most urgent request when top request has no qualifying bundle
(e) returns trip=None with a reason when nothing qualifies
Plus GET /trip handler checks against live DynamoDB.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

LAMBDA_DIR = Path(__file__).resolve().parent
BACKEND_DIR = LAMBDA_DIR.parent
sys.path.insert(0, str(LAMBDA_DIR))
sys.path.insert(0, str(BACKEND_DIR))

import handler  # noqa: E402
import trip  # noqa: E402
from seed_data import seed  # noqa: E402

VOL_LAT, VOL_LNG = 11.0168, 76.9558


def _make_req(req_id: str, item_type: str, remaining: int, score: float, label: str = "HIGH"):
    return {
        "requestId": req_id,
        "shelterName": f"Shelter-{req_id}",
        "itemType": item_type,
        "remaining": remaining,
        "urgency": {"score": score, "label": label},
    }


def _make_bundle(bid: str, item_type: str, available: int, lat: float, lng: float):
    return {
        "bundleId": bid,
        "collectionPoint": f"Point-{bid}",
        "itemType": item_type,
        "available": available,
        "lat": lat,
        "lng": lng,
    }


def test_a_greedy_nearest_and_stops_when_covered() -> None:
    reqs = [_make_req("r1", "blankets", 25, 80.0, "CRITICAL")]
    bundles = [
        _make_bundle("far", "blankets", 30, 11.045, 76.9558),    # ~3.1 km
        _make_bundle("near", "blankets", 15, 11.020, 76.9558),   # ~0.36 km
        _make_bundle("mid", "blankets", 20, 11.030, 76.9558),    # ~1.47 km
        _make_bundle("extra", "blankets", 50, 11.060, 76.9558),  # ~4.8 km (not needed)
    ]
    res = trip.suggest_trip(VOL_LAT, VOL_LNG, reqs, bundles)
    print(f"[TEST A - GREEDY] {json.dumps(res)}")
    t = res["trip"]
    assert t is not None
    assert [s["bundleId"] for s in t["stops"]] == ["near", "mid"]
    assert [s["qty"] for s in t["stops"]] == [15, 10]
    assert t["totalQty"] == 25 and t["covered"] is True


def test_b_respects_15km_limit() -> None:
    reqs = [_make_req("r1", "blankets", 10, 80.0, "CRITICAL")]
    # ~22 km north of volunteer
    bundles = [_make_bundle("too-far", "blankets", 50, 11.2168, 76.9558)]
    dist = trip.haversine_km(VOL_LAT, VOL_LNG, 11.2168, 76.9558)
    assert dist > 15.0
    res = trip.suggest_trip(VOL_LAT, VOL_LNG, reqs, bundles)
    print(f"[TEST B - 15KM]   {json.dumps(res)} (dist={dist:.1f} km)")
    assert res["trip"] is None and "15 km" in res["reason"]


def test_c_caps_at_3_stops() -> None:
    reqs = [_make_req("r1", "blankets", 50, 80.0, "CRITICAL")]
    bundles = [
        _make_bundle("b1", "blankets", 10, 11.017, 76.9558),
        _make_bundle("b2", "blankets", 10, 11.018, 76.9558),
        _make_bundle("b3", "blankets", 10, 11.019, 76.9558),
        _make_bundle("b4", "blankets", 30, 11.020, 76.9558),
    ]
    res = trip.suggest_trip(VOL_LAT, VOL_LNG, reqs, bundles)
    print(f"[TEST C - 3STOPS] {json.dumps(res)}")
    t = res["trip"]
    assert t is not None
    assert len(t["stops"]) == 3
    assert t["totalQty"] == 30 and t["covered"] is False


def test_d_fallback_to_next_request() -> None:
    reqs = [
        _make_req("top-jackets", "jackets", 20, 90.0, "CRITICAL"),
        _make_req("next-blankets", "blankets", 15, 60.0, "HIGH"),
    ]
    bundles = [_make_bundle("b1", "blankets", 20, 11.018, 76.9558)]
    res = trip.suggest_trip(VOL_LAT, VOL_LNG, reqs, bundles)
    print(f"[TEST D - FALLBACK] {json.dumps(res)}")
    t = res["trip"]
    assert t is not None and t["request"]["requestId"] == "next-blankets"


def test_e_none_when_nothing_qualifies() -> None:
    res_empty = trip.suggest_trip(VOL_LAT, VOL_LNG, [], [])
    print(f"[TEST E1 - EMPTY]  {json.dumps(res_empty)}")
    assert res_empty["trip"] is None and res_empty["reason"]

    reqs = [_make_req("r1", "jackets", 10, 80.0, "CRITICAL")]
    bundles = [_make_bundle("b1", "blankets", 10, 11.018, 76.9558)]
    res_mismatch = trip.suggest_trip(VOL_LAT, VOL_LNG, reqs, bundles)
    print(f"[TEST E2 - NO MATCH] {json.dumps(res_mismatch)}")
    assert res_mismatch["trip"] is None and res_mismatch["reason"]


def test_handler_get_trip() -> None:
    print("\n=== Re-seeding and testing GET /trip ===")
    seed()

    bad = handler.lambda_handler(
        {
            "version": "2.0",
            "rawPath": "/trip",
            "requestContext": {"http": {"method": "GET", "path": "/trip"}},
            "queryStringParameters": {},
        },
        None,
    )
    assert bad["statusCode"] == 400

    res = handler.lambda_handler(
        {
            "version": "2.0",
            "rawPath": "/trip",
            "requestContext": {"http": {"method": "GET", "path": "/trip"}},
            "queryStringParameters": {
                "lat": "11.0168",
                "lng": "76.9558",
                "demoTemp": "4",
            },
        },
        None,
    )
    data = json.loads(res["body"])
    print(f"[{res['statusCode']}] GET /trip?lat=11.0168&lng=76.9558&demoTemp=4 -> {json.dumps(data)}")
    assert res["statusCode"] == 200 and data["demo"] is True and data["trip"] is not None
    assert data["trip"]["request"]["requestId"] == "req-shelter-c"
    assert [s["bundleId"] for s in data["trip"]["stops"]] == ["bundle-school", "bundle-shop"]
    assert data["trip"]["totalQty"] == 40 and data["trip"]["covered"] is True
    print("\n[PASS] All Phase 5 trip tests passed.")


if __name__ == "__main__":
    test_a_greedy_nearest_and_stops_when_covered()
    test_b_respects_15km_limit()
    test_c_caps_at_3_stops()
    test_d_fallback_to_next_request()
    test_e_none_when_nothing_qualifies()
    test_handler_get_trip()
