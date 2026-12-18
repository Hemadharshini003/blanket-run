"""
Unit and handler tests for Cold Night Urgency Score (Phase 4).

Tests score_request with deterministic inputs (CRITICAL, NORMAL, temp=None)
and invokes GET /requests?demoTemp=4 through handler.lambda_handler against DynamoDB.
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
import urgency  # noqa: E402
from reset_demo import reset_demo  # noqa: E402


def test_score_request_cases() -> None:
    now = 1_700_000_000

    # Case 1: Cold night (2C), 90 people, 100% shortage, 18h waiting -> CRITICAL (>= 70)
    req_critical = {
        "needed": 40,
        "delivered": 0,
        "onTheWay": 0,
        "createdAt": now - (18 * 3600),
    }
    shelter_large = {"peopleCount": 90}
    res_crit = urgency.score_request(req_critical, shelter_large, temp_c=2.0, now=now)
    print(f"[CASE 1 - CRITICAL] {json.dumps(res_crit)}")
    assert res_crit["label"] == "CRITICAL" and res_crit["score"] >= 70.0
    assert res_crit["tempAvailable"] is True and res_crit["tempC"] == 2.0

    # Case 2: Warm night (25C), small shelter (15 people), small shortage (2/20), 1h waiting -> NORMAL (< 45)
    req_normal = {
        "needed": 20,
        "delivered": 18,
        "onTheWay": 0,
        "createdAt": now - 3600,
    }
    shelter_small = {"peopleCount": 15}
    res_norm = urgency.score_request(req_normal, shelter_small, temp_c=25.0, now=now)
    print(f"[CASE 2 - NORMAL]   {json.dumps(res_norm)}")
    assert res_norm["label"] == "NORMAL" and res_norm["score"] < 45.0

    # Case 3: Weather unavailable (temp_c=None) -> still returns a valid score with cold=0
    res_none = urgency.score_request(req_critical, shelter_large, temp_c=None, now=now)
    print(f"[CASE 3 - NO TEMP]  {json.dumps(res_none)}")
    assert res_none["tempAvailable"] is False and res_none["tempC"] is None
    assert res_none["breakdown"]["cold"] == 0.0 and res_none["score"] > 0.0


def test_handler_demo_temp() -> None:
    print("\n=== Re-seeding baseline data (numeric epoch createdAt) ===")
    reset_demo()

    event = {
        "version": "2.0",
        "rawPath": "/requests",
        "requestContext": {"http": {"method": "GET", "path": "/requests"}},
        "queryStringParameters": {"demoTemp": "4"},
        "body": None,
    }
    res = handler.lambda_handler(event, None)
    data = json.loads(res["body"])
    print(f"\n[{res['statusCode']}] GET /requests?demoTemp=4 -> {json.dumps(data)}")

    assert res["statusCode"] == 200
    assert data["demo"] is True
    assert len(data["requests"]) >= 3

    scores = [r["urgency"]["score"] for r in data["requests"]]
    assert scores == sorted(scores, reverse=True), f"Expected descending urgency sort, got {scores}"
    for req in data["requests"]:
        assert isinstance(req["createdAt"], (int, float))
        if req["remaining"] > 0:
            assert req["urgency"]["tempAvailable"] is True
            assert req["urgency"]["tempC"] == 4.0

    print("\n[PASS] All Phase 4 urgency tests passed.")


if __name__ == "__main__":
    test_score_request_cases()
    test_handler_demo_temp()
