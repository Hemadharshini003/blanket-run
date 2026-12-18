"""
Single AWS Lambda HTTP API + EventBridge handler for Blanket Run (Phase 2).

Designed for API Gateway HTTP API ($default proxy integration, payload v2.0)
and EventBridge scheduled expiry rules (source == 'aws.events').
All stock/claim mutations delegate directly to claims.py transactions.
"""

from __future__ import annotations

import base64
import json
import logging
import math
import os
import time
import urllib.parse
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any

from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key

import claims
import trip
import urgency

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "GET,POST,PATCH,OPTIONS",
}


class DecimalEncoder(json.JSONEncoder):
    """Encode DynamoDB Decimal values as int (when whole) or float in JSON."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return int(obj) if obj % 1 == 0 else float(obj)
        return super().default(obj)


def _response(status_code: int, payload: Any) -> dict[str, Any]:
    """Build an API Gateway HTTP API response with standard CORS headers."""
    return {
        "statusCode": status_code,
        "headers": CORS_HEADERS,
        "body": json.dumps(payload, cls=DecimalEncoder),
    }


def _parse_body(event: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Parse JSON request body safely, supporting optional base64 encoding."""
    raw = event.get("body")
    if raw is None or raw == "":
        return {}, None
    if isinstance(raw, dict):
        return raw, None
    if event.get("isBase64Encoded"):
        try:
            raw = base64.b64decode(raw).decode("utf-8")
        except Exception:
            return {}, "Invalid base64 request body"
    try:
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {}, "Invalid JSON request body"
    if not isinstance(parsed, dict):
        return {}, "Request body must be a JSON object"
    return parsed, None


def _require_str(body: dict[str, Any], field: str) -> tuple[str | None, str | None]:
    val = body.get(field)
    if not isinstance(val, str) or not val.strip():
        return None, f"{field} is required and must be a non-empty string"
    return val.strip(), None


def _parse_int(value: Any, field: str, minimum: int = 1) -> tuple[int | None, str | None]:
    if isinstance(value, bool) or value is None:
        return None, f"{field} must be an integer >= {minimum}"
    if isinstance(value, float) and not value.is_integer():
        return None, f"{field} must be a whole integer"
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None, f"{field} must be an integer >= {minimum}"
    if parsed < minimum:
        return None, f"{field} must be >= {minimum}"
    return parsed, None


def _parse_coord(value: Any, field: str) -> tuple[Decimal | None, str | None]:
    if isinstance(value, bool) or value is None or value == "":
        return None, f"{field} is required and must be a number"
    try:
        num = float(value)
        if not math.isfinite(num):
            return None, f"{field} must be a finite number"
        return Decimal(str(value)), None
    except (TypeError, ValueError, InvalidOperation):
        return None, f"{field} must be a valid number"


def _scan_all(table_name: str, **scan_kwargs: Any) -> list[dict[str, Any]]:
    """Scan an entire DynamoDB table cleanly across paginated responses."""
    table = claims.get_dynamodb_resource().Table(table_name)
    items: list[dict[str, Any]] = []
    kwargs = {"ConsistentRead": True, **scan_kwargs}
    while True:
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return items


def _claim_error_status(res: dict[str, Any]) -> int:
    """Map claims.py error dicts to HTTP status codes (respecting explicit code overrides)."""
    if isinstance(res.get("code"), int):
        return res["code"]
    message = res.get("message", "")
    lower = message.lower()
    if "not found" in lower:
        return 404
    if any(k in lower for k in ("only ", "only needs", "expected", "cannot be", "conflict", "canceled")):
        return 409
    return 400


# --- Route Handlers ---


def _handle_get_bundles() -> dict[str, Any]:
    bundles = _scan_all(claims.BUNDLES_TABLE)
    # Show bundles with available stock first, sorted by highest availability.
    bundles.sort(
        key=lambda b: (
            0 if int(b.get("available", 0)) > 0 else 1,
            -int(b.get("available", 0)),
            str(b.get("collectionPoint", "")),
        )
    )
    return _response(200, {"bundles": bundles})


def _handle_post_bundles(body: dict[str, Any]) -> dict[str, Any]:
    collection_point, err = _require_str(body, "collectionPoint")
    if err:
        return _response(400, {"message": err})
    item_type, err = _require_str(body, "itemType")
    if err:
        return _response(400, {"message": err})
    total, err = _parse_int(body.get("total"), "total", minimum=1)
    if err or total is None:
        return _response(400, {"message": err})
    lat, err = _parse_coord(body.get("lat"), "lat")
    if err or lat is None:
        return _response(400, {"message": err})
    lng, err = _parse_coord(body.get("lng"), "lng")
    if err or lng is None:
        return _response(400, {"message": err})

    bundle = {
        "bundleId": f"bundle-{uuid.uuid4().hex[:12]}",
        "collectionPoint": collection_point,
        "itemType": item_type,
        "total": Decimal(total),
        "available": Decimal(total),
        "lat": lat,
        "lng": lng,
    }
    claims.get_dynamodb_resource().Table(claims.BUNDLES_TABLE).put_item(Item=bundle)
    return _response(201, {"bundle": bundle})


def _parse_demo_temp(query: dict[str, Any]) -> tuple[float | None, str | None]:
    """Read optional demoTemp query param or DEMO_TEMP_C env var."""
    raw_query = query.get("demoTemp")
    raw_val = raw_query if raw_query not in (None, "") else os.environ.get("DEMO_TEMP_C")
    if raw_val in (None, ""):
        return None, None
    try:
        temp = float(raw_val)
        if not math.isfinite(temp):
            return None, "demoTemp must be a finite number"
        return temp, None
    except (TypeError, ValueError):
        return None, "demoTemp must be a valid number"


def _score_all_requests(query: dict[str, Any]) -> tuple[list[dict[str, Any]], float | None, str | None]:
    """Load Requests, score open ones with Shelters + weather/demoTemp, and sort descending."""
    demo_temp, err = _parse_demo_temp(query)
    if err:
        return [], None, err

    requests = _scan_all(claims.REQUESTS_TABLE)
    open_requests = []
    for req in requests:
        needed = int(req.get("needed", 0))
        delivered = int(req.get("delivered", 0))
        on_the_way = int(req.get("onTheWay", 0))
        remaining = max(0, needed - delivered - on_the_way)
        req["remaining"] = remaining
        if remaining > 0:
            open_requests.append(req)

    shelter_by_id: dict[str, dict[str, Any]] = {}
    if open_requests:
        shelters = _scan_all(claims.SHELTERS_TABLE)
        shelter_by_id = {s["shelterId"]: s for s in shelters if "shelterId" in s}

    now = time.time()
    # Fetch weather at most once per unique rounded shelter location in this request.
    temp_by_loc: dict[tuple[float, float], float | None] = {}

    for req in requests:
        if req["remaining"] <= 0:
            req["urgency"] = {
                "score": 0.0,
                "label": "NORMAL",
                "tempC": None,
                "tempAvailable": False,
                "breakdown": {"cold": 0.0, "people": 0.0, "shortage": 0.0, "wait": 0.0},
            }
            continue

        shelter = shelter_by_id.get(req.get("shelterId", ""))
        if demo_temp is not None:
            temp_c: float | None = demo_temp
        elif shelter and shelter.get("lat") is not None and shelter.get("lng") is not None:
            loc_key = (round(float(shelter["lat"]), 2), round(float(shelter["lng"]), 2))
            if loc_key not in temp_by_loc:
                temp_by_loc[loc_key] = urgency.get_min_temp(shelter["lat"], shelter["lng"])
            temp_c = temp_by_loc[loc_key]
        else:
            temp_c = None

        req["urgency"] = urgency.score_request(req, shelter, temp_c, now=now)

    # Open requests sorted highest urgency first; fulfilled requests sorted last.
    requests.sort(
        key=lambda r: (
            0 if r["remaining"] > 0 else 1,
            -float(r["urgency"]["score"]),
            float(r.get("createdAt", 0)),
        )
    )
    return requests, demo_temp, None


def _handle_get_requests(query: dict[str, Any]) -> dict[str, Any]:
    requests, demo_temp, err = _score_all_requests(query)
    if err:
        return _response(400, {"message": err})

    payload: dict[str, Any] = {"requests": requests, "demo": demo_temp is not None}
    if demo_temp is not None:
        payload["demoTemp"] = demo_temp
    return _response(200, payload)


def _handle_get_trip(query: dict[str, Any]) -> dict[str, Any]:
    lat_val, err = _parse_coord(query.get("lat"), "lat")
    if err or lat_val is None:
        return _response(400, {"message": err})
    lng_val, err = _parse_coord(query.get("lng"), "lng")
    if err or lng_val is None:
        return _response(400, {"message": err})

    lat_f, lng_f = float(lat_val), float(lng_val)
    if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lng_f <= 180.0):
        return _response(400, {"message": "lat must be -90..90 and lng must be -180..180"})

    requests, demo_temp, err = _score_all_requests(query)
    if err:
        return _response(400, {"message": err})

    bundles = _scan_all(claims.BUNDLES_TABLE)
    suggestion = trip.suggest_trip(lat_f, lng_f, requests, bundles)
    suggestion["demo"] = demo_temp is not None
    if demo_temp is not None:
        suggestion["demoTemp"] = demo_temp
    return _response(200, suggestion)


def _handle_post_shelters(body: dict[str, Any]) -> dict[str, Any]:
    name, err = _require_str(body, "name")
    if err:
        return _response(400, {"message": err})
    phone, err = _require_str(body, "phone")
    if err:
        return _response(400, {"message": err})
    people_count, err = _parse_int(body.get("peopleCount"), "peopleCount", minimum=1)
    if err or people_count is None:
        return _response(400, {"message": err})
    lat, err = _parse_coord(body.get("lat"), "lat")
    if err or lat is None:
        return _response(400, {"message": err})
    lng, err = _parse_coord(body.get("lng"), "lng")
    if err or lng is None:
        return _response(400, {"message": err})

    shelter = {
        "shelterId": f"shelter-{uuid.uuid4().hex[:12]}",
        "name": name,
        "lat": lat,
        "lng": lng,
        "phone": phone,
        "peopleCount": Decimal(people_count),
        "status": "PENDING",
    }
    claims.get_dynamodb_resource().Table(claims.SHELTERS_TABLE).put_item(Item=shelter)
    return _response(201, {"shelter": shelter})


def _handle_get_shelters(query: dict[str, Any]) -> dict[str, Any]:
    status_filter = query.get("status")
    if status_filter:
        shelters = _scan_all(
            claims.SHELTERS_TABLE,
            FilterExpression="#st = :st",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":st": str(status_filter).strip().upper()},
        )
    else:
        shelters = _scan_all(claims.SHELTERS_TABLE)
    return _response(200, {"shelters": shelters})


def _set_shelter_status(shelter_id: str, new_status: str) -> dict[str, Any]:
    """Set shelter status (APPROVED or REJECTED) only if the shelter exists."""
    table = claims.get_dynamodb_resource().Table(claims.SHELTERS_TABLE)
    try:
        resp = table.update_item(
            Key={"shelterId": shelter_id},
            UpdateExpression="SET #st = :st",
            # Only update status if the shelter actually exists in the Shelters table.
            ConditionExpression="attribute_exists(shelterId)",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":st": new_status},
            ReturnValues="ALL_NEW",
        )
        return _response(200, {"shelter": resp["Attributes"]})
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return _response(404, {"message": f"Shelter {shelter_id} not found"})
        raise


def _handle_organiser_summary() -> dict[str, Any]:
    """Return summary stats tiles and count-mismatch claims for the Organiser dashboard."""
    bundles = _scan_all(claims.BUNDLES_TABLE)
    requests = _scan_all(claims.REQUESTS_TABLE)
    claims_list = _scan_all(claims.CLAIMS_TABLE)

    total_donated = sum(int(b.get("total", 0)) for b in bundles)
    total_delivered = sum(int(r.get("delivered", 0)) for r in requests)
    open_requests = sum(
        1
        for r in requests
        if max(0, int(r.get("needed", 0)) - int(r.get("delivered", 0)) - int(r.get("onTheWay", 0))) > 0
    )
    active_claims = sum(
        1 for c in claims_list if c.get("status") in ("claimed", "picked_up")
    )

    bundle_names = {b["bundleId"]: b.get("collectionPoint", b["bundleId"]) for b in bundles if "bundleId" in b}
    request_names = {r["requestId"]: r.get("shelterName", r["requestId"]) for r in requests if "requestId" in r}

    mismatches: list[dict[str, Any]] = []
    for c in claims_list:
        if c.get("countMismatch") is True:
            picked_qty = int(c.get("pickedUpQty", c.get("quantity", 0)))
            delivered_qty = int(c.get("deliveredQty", c.get("quantity", 0)))
            mismatches.append(
                {
                    "claimId": c["claimId"],
                    "volunteerName": c.get("volunteerName", ""),
                    "collectionPoint": bundle_names.get(c.get("bundleId", ""), c.get("bundleId", "")),
                    "shelterName": request_names.get(c.get("requestId", ""), c.get("requestId", "")),
                    "pickedUpQty": picked_qty,
                    "deliveredQty": delivered_qty,
                    "mismatchNote": c.get("mismatchNote")
                    or f"COUNT MISMATCH: picked up {picked_qty}, delivered {delivered_qty}",
                    "createdAt": int(c.get("createdAt", 0)),
                }
            )
    mismatches.sort(key=lambda m: -m["createdAt"])

    return _response(
        200,
        {
            "stats": {
                "totalDonated": total_donated,
                "totalDelivered": total_delivered,
                "openRequests": open_requests,
                "activeClaims": active_claims,
            },
            "mismatches": mismatches,
        },
    )


def _handle_post_requests(body: dict[str, Any]) -> dict[str, Any]:
    shelter_id, err = _require_str(body, "shelterId")
    if err or not shelter_id:
        return _response(400, {"message": err})
    item_type, err = _require_str(body, "itemType")
    if err:
        return _response(400, {"message": err})
    needed, err = _parse_int(body.get("needed"), "needed", minimum=1)
    if err or needed is None:
        return _response(400, {"message": err})

    ddb = claims.get_dynamodb_resource()
    shelter_resp = ddb.Table(claims.SHELTERS_TABLE).get_item(
        Key={"shelterId": shelter_id},
        ConsistentRead=True,
    )
    shelter = shelter_resp.get("Item")
    if not shelter:
        return _response(404, {"message": f"Shelter {shelter_id} not found"})
    if shelter.get("status") != "APPROVED":
        return _response(
            403,
            {"message": f"Shelter {shelter_id} is not approved (status: {shelter.get('status')})"},
        )

    req_item = {
        "requestId": f"req-{uuid.uuid4().hex[:12]}",
        "shelterId": shelter_id,
        "shelterName": shelter.get("name", ""),
        "itemType": item_type,
        "needed": Decimal(needed),
        "delivered": Decimal(0),
        "onTheWay": Decimal(0),
        "createdAt": Decimal(int(time.time())),
    }
    ddb.Table(claims.REQUESTS_TABLE).put_item(Item=req_item)
    return _response(201, {"request": req_item})


def _handle_patch_request(request_id: str, body: dict[str, Any]) -> dict[str, Any]:
    raw_needed = body["needed"] if "needed" in body else body.get("new_needed")
    new_needed, err = _parse_int(raw_needed, "needed", minimum=0)
    if err or new_needed is None:
        return _response(400, {"message": err})

    res = claims.update_request_need(request_id, new_needed)
    if res.get("ok"):
        return _response(200, res)
    return _response(_claim_error_status(res), res)


def _handle_post_claims(body: dict[str, Any]) -> dict[str, Any]:
    bundle_id, err = _require_str(body, "bundleId")
    if err or not bundle_id:
        return _response(400, {"message": err})
    request_id, err = _require_str(body, "requestId")
    if err or not request_id:
        return _response(400, {"message": err})

    volunteer = body.get("volunteerName") if "volunteerName" in body else body.get("volunteer")
    if not isinstance(volunteer, str) or not volunteer.strip():
        return _response(400, {"message": "volunteerName is required and must be a non-empty string"})

    raw_qty = body["quantity"] if "quantity" in body else body.get("qty")
    qty, err = _parse_int(raw_qty, "quantity", minimum=1)
    if err or qty is None:
        return _response(400, {"message": err})

    res = claims.claim_bundle(bundle_id, request_id, volunteer.strip(), qty)
    if res.get("ok"):
        return _response(201, res)
    return _response(_claim_error_status(res), res)


def _handle_pickup(claim_id: str, body: dict[str, Any]) -> dict[str, Any]:
    qr_token = body.get("qrToken")
    if not isinstance(qr_token, str) or not qr_token.strip():
        return _response(400, {"ok": False, "message": "Invalid QR code"})

    raw_real = body["real_qty"] if "real_qty" in body else body.get("realQty")
    real_qty: int | None = None
    if raw_real is not None:
        real_qty, err = _parse_int(raw_real, "real_qty", minimum=1)
        if err:
            return _response(400, {"message": err})

    res = claims.mark_picked_up(claim_id, real_qty=real_qty, qr_token=qr_token)
    if res.get("ok"):
        return _response(200, res)
    return _response(_claim_error_status(res), res)


def _handle_deliver(claim_id: str, body: dict[str, Any]) -> dict[str, Any]:
    qr_token = body.get("qrToken")
    if not isinstance(qr_token, str) or not qr_token.strip():
        return _response(400, {"ok": False, "message": "Invalid QR code"})

    raw_rec = body["received_qty"] if "received_qty" in body else body.get("receivedQty")
    received_qty: int | None = None
    if raw_rec is not None:
        received_qty, err = _parse_int(raw_rec, "received_qty", minimum=1)
        if err:
            return _response(400, {"message": err})

    res = claims.mark_delivered(claim_id, received_qty=received_qty, qr_token=qr_token)
    if res.get("ok"):
        return _response(200, res)
    return _response(_claim_error_status(res), res)


def _handle_release(claim_id: str) -> dict[str, Any]:
    res = claims.release_claim(claim_id)
    if res.get("ok"):
        return _response(200, res)
    return _response(_claim_error_status(res), res)


def _strip_qr_token(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove qrToken from list items that should not expose handoff codes."""
    return [{k: v for k, v in item.items() if k != "qrToken"} for item in items]


def _handle_get_claims(query: dict[str, Any]) -> dict[str, Any]:
    volunteer = query.get("volunteer")
    bundle_id = query.get("bundleId")
    request_id = query.get("requestId")

    # Collection point view: query the byBundle GSI and keep qrToken for QR display.
    if isinstance(bundle_id, str) and bundle_id.strip():
        table = claims.get_dynamodb_resource().Table(claims.CLAIMS_TABLE)
        items: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {
            "IndexName": "byBundle",
            "KeyConditionExpression": Key("bundleId").eq(bundle_id.strip()),
        }
        while True:
            resp = table.query(**kwargs)
            items.extend(resp.get("Items", []))
            if "LastEvaluatedKey" not in resp:
                break
            kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
        return _response(200, {"claims": items})

    # Volunteer's own view: keep qrToken on their own claims for delivery handoff.
    if isinstance(volunteer, str) and volunteer.strip():
        items = _scan_all(
            claims.CLAIMS_TABLE,
            FilterExpression="volunteerName = :v",
            ExpressionAttributeValues={":v": volunteer.strip()},
        )
        return _response(200, {"claims": items})

    # Shelter/public request view: strip qrToken so shelter must scan the volunteer's QR.
    if isinstance(request_id, str) and request_id.strip():
        items = _scan_all(
            claims.CLAIMS_TABLE,
            FilterExpression="requestId = :r",
            ExpressionAttributeValues={":r": request_id.strip()},
        )
        return _response(200, {"claims": _strip_qr_token(items)})

    return _response(400, {"message": "volunteer, bundleId, or requestId query parameter is required"})


def _handle_get_claim_qr(claim_id: str, query: dict[str, Any]) -> dict[str, Any]:
    volunteer = query.get("volunteer")
    if not isinstance(volunteer, str) or not volunteer.strip():
        return _response(400, {"message": "volunteer query parameter is required"})

    resp = claims.get_dynamodb_resource().Table(claims.CLAIMS_TABLE).get_item(
        Key={"claimId": claim_id},
        ConsistentRead=True,
    )
    claim = resp.get("Item")
    if not claim:
        return _response(404, {"message": f"Claim {claim_id} not found"})
    if claim.get("volunteerName") != volunteer.strip():
        return _response(403, {"message": "Forbidden: claim belongs to another volunteer"})
    return _response(200, {"claimId": claim_id, "qrToken": claim.get("qrToken")})


def _handle_get_nearby_points(query: dict[str, Any]) -> dict[str, Any]:
    lat_val, err = _parse_coord(query.get("lat"), "lat")
    if err or lat_val is None:
        return _response(400, {"message": err})
    lng_val, err = _parse_coord(query.get("lng"), "lng")
    if err or lng_val is None:
        return _response(400, {"message": err})

    lat_f, lng_f = float(lat_val), float(lng_val)
    if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lng_f <= 180.0):
        return _response(400, {"message": "lat must be -90..90 and lng must be -180..180"})

    bundles = _scan_all(claims.BUNDLES_TABLE)
    grouped: dict[str, dict[str, Any]] = {}
    for b in bundles:
        cp = str(b.get("collectionPoint", "")).strip()
        if not cp or b.get("lat") is None or b.get("lng") is None:
            continue
        if cp not in grouped:
            dist = trip.haversine_km(lat_f, lng_f, float(b["lat"]), float(b["lng"]))
            grouped[cp] = {
                "pointId": b["bundleId"],
                "collectionPoint": cp,
                "lat": b["lat"],
                "lng": b["lng"],
                "distanceKm": round(dist, 2),
                "totalAvailable": 0,
                "itemTypes": [],
            }
        grouped[cp]["totalAvailable"] += int(b.get("available", 0))
        it = b.get("itemType")
        if it and it not in grouped[cp]["itemTypes"]:
            grouped[cp]["itemTypes"].append(it)

    points = sorted(grouped.values(), key=lambda p: p["distanceKm"])
    return _response(200, {"points": points})


def _handle_post_donations(body: dict[str, Any]) -> dict[str, Any]:
    donor_id, err = _require_str(body, "donorId")
    if err or not donor_id:
        return _response(400, {"message": err})

    raw_item = body.get("item") if "item" in body else body.get("itemType")
    if not isinstance(raw_item, str) or not raw_item.strip():
        return _response(400, {"message": "item is required and must be a non-empty string"})
    item = raw_item.strip().lower()

    qty, err = _parse_int(body.get("quantity"), "quantity", minimum=1)
    if err or qty is None:
        return _response(400, {"message": err})

    point_id, err = _require_str(body, "pointId")
    if err or not point_id:
        return _response(400, {"message": err})

    ddb = claims.get_dynamodb_resource()
    point_bundle = ddb.Table(claims.BUNDLES_TABLE).get_item(
        Key={"bundleId": point_id},
        ConsistentRead=True,
    ).get("Item")
    if not point_bundle:
        return _response(404, {"message": f"Collection point {point_id} not found"})

    donation = {
        "donationId": f"don-{uuid.uuid4().hex[:12]}",
        "donorId": donor_id,
        "item": item,
        "quantity": Decimal(qty),
        "pointId": point_id,
        "collectionPoint": point_bundle.get("collectionPoint", ""),
        "status": "PLEDGED",
        "createdAt": Decimal(int(time.time())),
    }
    # Pledge records donor intent only; Bundles stock never changes until Collection Point confirms.
    ddb.Table(claims.DONATIONS_TABLE).put_item(Item=donation)
    return _response(201, {"donation": donation})


def _handle_get_donations(query: dict[str, Any]) -> dict[str, Any]:
    donor_id = query.get("donorId")
    point_id = query.get("pointId")
    collection_point = query.get("collectionPoint")

    if isinstance(donor_id, str) and donor_id.strip():
        items = _scan_all(
            claims.DONATIONS_TABLE,
            FilterExpression="donorId = :d",
            ExpressionAttributeValues={":d": donor_id.strip()},
        )
    elif isinstance(collection_point, str) and collection_point.strip():
        items = _scan_all(
            claims.DONATIONS_TABLE,
            FilterExpression="collectionPoint = :cp",
            ExpressionAttributeValues={":cp": collection_point.strip()},
        )
    elif isinstance(point_id, str) and point_id.strip():
        items = _scan_all(
            claims.DONATIONS_TABLE,
            FilterExpression="pointId = :p",
            ExpressionAttributeValues={":p": point_id.strip()},
        )
    else:
        return _response(
            400,
            {"message": "donorId, collectionPoint, or pointId query parameter is required"},
        )

    items.sort(key=lambda d: -int(d.get("createdAt", 0)))
    return _response(200, {"donations": items})


def _handle_confirm_donation(donation_id: str, body: dict[str, Any]) -> dict[str, Any]:
    raw_rec = body["received_qty"] if "received_qty" in body else body.get("receivedQty")
    received_qty: int | None = None
    if raw_rec is not None:
        received_qty, err = _parse_int(raw_rec, "received_qty", minimum=1)
        if err:
            return _response(400, {"message": err})

    res = claims.confirm_donation(donation_id, received_qty=received_qty)
    if res.get("ok"):
        return _response(200, res)
    return _response(_claim_error_status(res), res)


def _handle_cancel_donation(donation_id: str) -> dict[str, Any]:
    table = claims.get_dynamodb_resource().Table(claims.DONATIONS_TABLE)
    try:
        resp = table.update_item(
            Key={"donationId": donation_id},
            UpdateExpression="SET #st = :cancelled",
            # Only cancel a pledge that has not already been received or cancelled.
            ConditionExpression="attribute_exists(donationId) AND #st = :pledged",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":cancelled": "CANCELLED", ":pledged": "PLEDGED"},
            ReturnValues="ALL_NEW",
        )
        return _response(200, {"ok": True, "donation": resp["Attributes"]})
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            existing = table.get_item(Key={"donationId": donation_id}, ConsistentRead=True).get("Item")
            if not existing:
                return _response(404, {"message": f"Donation {donation_id} not found"})
            return _response(
                409,
                {"message": f"Donation {donation_id} cannot be cancelled (status is '{existing.get('status')}')"},
            )
        raise


# --- Main Lambda Entrypoint ---


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Route EventBridge expiry events and API Gateway HTTP API v2 requests."""
    try:
        # Scheduled EventBridge rule invokes this Lambda with source == "aws.events".
        if event.get("source") == "aws.events" or event.get("action") == "expire":
            res = claims.expire_claims()
            return _response(200, res)

        method = (
            event.get("requestContext", {}).get("http", {}).get("method")
            or event.get("httpMethod")
            or ""
        ).upper()
        if method == "OPTIONS":
            return _response(200, {"ok": True})

        raw_path = event.get("rawPath") or event.get("path") or "/"
        segments = [urllib.parse.unquote(s) for s in raw_path.split("/") if s]
        query = event.get("queryStringParameters") or {}

        body: dict[str, Any] = {}
        if method in ("POST", "PATCH", "PUT"):
            body, body_err = _parse_body(event)
            if body_err:
                return _response(400, {"message": body_err})

        if segments == ["bundles"]:
            if method == "GET":
                return _handle_get_bundles()
            if method == "POST":
                return _handle_post_bundles(body)

        if segments == ["requests"]:
            if method == "GET":
                return _handle_get_requests(query)
            if method == "POST":
                return _handle_post_requests(body)

        if segments == ["trip"] and method == "GET":
            return _handle_get_trip(query)

        if segments == ["points", "nearby"] and method == "GET":
            return _handle_get_nearby_points(query)

        if segments == ["donations"]:
            if method == "GET":
                return _handle_get_donations(query)
            if method == "POST":
                return _handle_post_donations(body)

        if len(segments) == 3 and segments[0] == "donations" and method == "POST":
            donation_id, action = segments[1], segments[2]
            if action == "confirm":
                return _handle_confirm_donation(donation_id, body)
            if action == "cancel":
                return _handle_cancel_donation(donation_id)

        if len(segments) == 2 and segments[0] == "requests" and method == "PATCH":
            return _handle_patch_request(segments[1], body)

        if segments == ["shelters"]:
            if method == "GET":
                return _handle_get_shelters(query)
            if method == "POST":
                return _handle_post_shelters(body)

        if len(segments) == 3 and segments[0] == "shelters" and method == "POST":
            if segments[2] == "approve":
                return _set_shelter_status(segments[1], "APPROVED")
            if segments[2] == "reject":
                return _set_shelter_status(segments[1], "REJECTED")

        if segments == ["organiser", "summary"] and method == "GET":
            return _handle_organiser_summary()

        if segments == ["claims"]:
            if method == "GET":
                return _handle_get_claims(query)
            if method == "POST":
                return _handle_post_claims(body)

        if len(segments) == 3 and segments[0] == "claims" and segments[2] == "qr" and method == "GET":
            return _handle_get_claim_qr(segments[1], query)

        if len(segments) == 3 and segments[0] == "claims" and method == "POST":
            claim_id, action = segments[1], segments[2]
            if action == "pickup":
                return _handle_pickup(claim_id, body)
            if action == "deliver":
                return _handle_deliver(claim_id, body)
            if action == "release":
                return _handle_release(claim_id)

        return _response(404, {"message": f"Route not found: {method} {raw_path}"})

    except Exception:
        logger.exception("Unhandled error in blanketrun-api")
        return _response(500, {"message": "Internal server error"})
