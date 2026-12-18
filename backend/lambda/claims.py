"""
DynamoDB transaction layer for Blanket Run (Phase 1).

Every inventory and status transition uses DynamoDB TransactWriteItems so two
volunteers can never claim the same blankets/jackets and counts never drift.
"""

from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

REGION = "ap-south-1"

BUNDLES_TABLE = "Bundles"
SHELTERS_TABLE = "Shelters"
REQUESTS_TABLE = "Requests"
CLAIMS_TABLE = "Claims"
DONATIONS_TABLE = "Donations"

# Claim TTL window: 2 hours (7200 seconds) from creation.
CLAIM_TTL_SECONDS = 7200

# TypeSerializer/TypeDeserializer convert Python dicts/Decimals into DynamoDB's
# typed wire format ({"S": ...}, {"N": ...}) required by transact_write_items.
_serializer = TypeSerializer()
_deserializer = TypeDeserializer()


def get_dynamodb_client():
    """Return a new low-level DynamoDB client (one per call for thread safety)."""
    endpoint = os.environ.get("DYNAMODB_ENDPOINT")
    kwargs: dict[str, Any] = {"region_name": REGION}
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    return boto3.client("dynamodb", **kwargs)


def get_dynamodb_resource():
    """Return a new DynamoDB Table resource (one per call for thread safety)."""
    endpoint = os.environ.get("DYNAMODB_ENDPOINT")
    kwargs: dict[str, Any] = {"region_name": REGION}
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    return boto3.resource("dynamodb", **kwargs)


def to_json_safe(value: Any) -> Any:
    """Recursively convert DynamoDB Decimal values to int or float for JSON output."""
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, list):
        return [to_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {k: to_json_safe(v) for k, v in value.items()}
    return value


def _serialize_item(item: dict[str, Any]) -> dict[str, Any]:
    """Convert a Python dict into DynamoDB low-level AttributeValue format."""
    return {k: _serializer.serialize(v) for k, v in item.items()}


def _serialize_values(values: dict[str, Any]) -> dict[str, Any]:
    """Convert ExpressionAttributeValues dict into DynamoDB AttributeValue format."""
    return {k: _serializer.serialize(v) for k, v in values.items()}


def _deserialize_item(raw_item: dict[str, Any] | None) -> dict[str, Any] | None:
    """Convert a low-level DynamoDB item back to plain Python types (with Decimals)."""
    if not raw_item:
        return None
    return {k: _deserializer.deserialize(v) for k, v in raw_item.items()}


def _parse_int(value: Any, name: str) -> tuple[int | None, str | None]:
    """Validate that a quantity input is a positive integer."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None, f"{name} must be an integer"
    if isinstance(value, bool) or parsed <= 0:
        return None, f"{name} must be greater than 0"
    return parsed, None


def _get_item(client, table_name: str, key: dict[str, Any]) -> dict[str, Any] | None:
    """Fetch a single item by primary key using the low-level client."""
    resp = client.get_item(
        TableName=table_name,
        Key=_serialize_item(key),
        ConsistentRead=True,
    )
    return _deserialize_item(resp.get("Item"))


def _cancellation_codes(err: ClientError) -> list[str]:
    """Extract per-operation cancellation codes aligned with TransactItems."""
    reasons = err.response.get("CancellationReasons", [])
    return [r.get("Code", "None") for r in reasons]


def claim_bundle(
    bundle_id: str,
    request_id: str,
    volunteer: str,
    qty: int,
) -> dict[str, Any]:
    """
    Atomically claim `qty` items from a bundle for a shelter request.

    Runs a single DynamoDB transaction across Bundles, Requests, and Claims so
    available stock can never go negative and request need can never be over-claimed.
    """
    qty_int, err_msg = _parse_int(qty, "qty")
    if err_msg or qty_int is None:
        return {"ok": False, "message": err_msg or "Invalid qty"}
    if not volunteer or not str(volunteer).strip():
        return {"ok": False, "message": "volunteer name is required"}

    client = get_dynamodb_client()
    qty_dec = Decimal(qty_int)

    # Retry on TransactionConflict (simultaneous 2PC contention) or concurrent mark_delivered.
    for attempt in range(4):
        request_item = _get_item(client, REQUESTS_TABLE, {"requestId": request_id})
        if not request_item:
            return {"ok": False, "message": f"Request {request_id} not found"}

        cur_needed = int(request_item.get("needed", 0))
        cur_delivered = int(request_item.get("delivered", 0))
        max_on_the_way = cur_needed - cur_delivered - qty_int

        now = int(time.time())
        expires_at = now + CLAIM_TTL_SECONDS
        # Format expected arrival window (createdAt + 2h) in IST for the in-app shelter notice.
        ist = timezone(timedelta(hours=5, minutes=30))
        eta_str = datetime.fromtimestamp(expires_at, tz=ist).strftime("%I:%M %p").lstrip("0")
        item_type = str(request_item.get("itemType", "items"))
        volunteer_clean = str(volunteer).strip()
        notice = f"{volunteer_clean} will deliver {qty_int} {item_type} at about {eta_str}"

        claim_id = f"claim-{uuid.uuid4().hex[:12]}"
        claim_item = {
            "claimId": claim_id,
            "bundleId": bundle_id,
            "requestId": request_id,
            "volunteerName": volunteer_clean,
            "quantity": qty_dec,
            "status": "claimed",
            "createdAt": Decimal(now),
            "expiresAt": Decimal(expires_at),
            "qrToken": uuid.uuid4().hex,
            "notice": notice,
            "audit": [
                {
                    "event": "claimed",
                    "qty": qty_dec,
                    "ts": Decimal(now),
                }
            ],
        }

        try:
            # All 3 writes succeed together or roll back together as one atomic unit.
            client.transact_write_items(
                TransactItems=[
                    {
                        "Update": {
                            "TableName": BUNDLES_TABLE,
                            "Key": _serialize_item({"bundleId": bundle_id}),
                            "UpdateExpression": "SET available = available - :q",
                            # Only subtract qty if the bundle exists and still has at least qty available.
                            "ConditionExpression": "attribute_exists(bundleId) AND available >= :q",
                            "ExpressionAttributeValues": _serialize_values({":q": qty_dec}),
                        }
                    },
                    {
                        "Update": {
                            "TableName": REQUESTS_TABLE,
                            "Key": _serialize_item({"requestId": request_id}),
                            "UpdateExpression": "SET onTheWay = onTheWay + :q",
                            # DynamoDB conditions disallow math (+/-), so pin needed & delivered and cap onTheWay <= needed - delivered - qty.
                            "ConditionExpression": (
                                "attribute_exists(requestId) "
                                "AND needed = :cur_needed "
                                "AND delivered = :cur_delivered "
                                "AND onTheWay <= :max_otw"
                            ),
                            "ExpressionAttributeValues": _serialize_values(
                                {
                                    ":q": qty_dec,
                                    ":cur_needed": Decimal(cur_needed),
                                    ":cur_delivered": Decimal(cur_delivered),
                                    ":max_otw": Decimal(max_on_the_way),
                                }
                            ),
                        }
                    },
                    {
                        "Put": {
                            "TableName": CLAIMS_TABLE,
                            "Item": _serialize_item(claim_item),
                            # Only insert the claim if no claim with this claimId already exists.
                            "ConditionExpression": "attribute_not_exists(claimId)",
                        }
                    },
                ]
            )
            return {"ok": True, "claim": to_json_safe(claim_item)}

        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code != "TransactionCanceledException":
                return {"ok": False, "message": f"DynamoDB error: {exc.response['Error'].get('Message', str(exc))}"}

            codes = _cancellation_codes(exc)
            bundle_reason = codes[0] if len(codes) > 0 else "None"
            request_reason = codes[1] if len(codes) > 1 else "None"

            # If Bundles failed its ConditionExpression, tell the caller how many are actually left.
            if bundle_reason == "ConditionalCheckFailed":
                bundle_item = _get_item(client, BUNDLES_TABLE, {"bundleId": bundle_id})
                if not bundle_item:
                    return {"ok": False, "message": f"Bundle {bundle_id} not found"}
                avail = int(bundle_item.get("available", 0))
                return {"ok": False, "message": f"Only {avail} left"}

            # If Requests failed its ConditionExpression, check remaining need (or retry once on concurrent delivery).
            if request_reason == "ConditionalCheckFailed":
                fresh_req = _get_item(client, REQUESTS_TABLE, {"requestId": request_id})
                if not fresh_req:
                    return {"ok": False, "message": f"Request {request_id} not found"}
                remaining = (
                    int(fresh_req.get("needed", 0))
                    - int(fresh_req.get("delivered", 0))
                    - int(fresh_req.get("onTheWay", 0))
                )
                if remaining >= qty_int and attempt < 3:
                    continue
                return {"ok": False, "message": f"Request only needs {max(0, remaining)} more"}

            if "TransactionConflict" in codes and attempt < 3:
                time.sleep(0.05 * (attempt + 1))
                continue

            return {"ok": False, "message": f"Transaction canceled: {codes}"}

    return {"ok": False, "message": "Claim failed due to concurrent update; please retry"}


def mark_picked_up(
    claim_id: str,
    real_qty: int | None = None,
    qr_token: str | None = None,
) -> dict[str, Any]:
    """
    Transition a claim from 'claimed' to 'picked_up' in one atomic transaction.

    Requires a matching `qr_token` enforced in the DynamoDB ConditionExpression.
    If `real_qty` differs from the claimed quantity, adjusts Bundles.total/available,
    Requests.onTheWay, and Claims.quantity together, and appends an audit entry.
    """
    if not isinstance(qr_token, str) or not qr_token.strip():
        return {"ok": False, "code": 400, "message": "Invalid QR code"}
    token_clean = qr_token.strip()

    client = get_dynamodb_client()
    claim = _get_item(client, CLAIMS_TABLE, {"claimId": claim_id})
    if not claim:
        return {"ok": False, "message": f"Claim {claim_id} not found"}

    claimed_qty = int(claim["quantity"])
    if real_qty is None:
        actual_qty = claimed_qty
    else:
        parsed, err_msg = _parse_int(real_qty, "real_qty")
        if err_msg or parsed is None:
            return {"ok": False, "message": err_msg or "Invalid real_qty"}
        actual_qty = parsed

    now = int(time.time())
    audit_entry = [
        {
            "event": "picked_up",
            "qty": Decimal(actual_qty),
            "ts": Decimal(now),
        }
    ]

    transact_items: list[dict[str, Any]] = [
        {
            "Update": {
                "TableName": CLAIMS_TABLE,
                "Key": _serialize_item({"claimId": claim_id}),
                "UpdateExpression": (
                    "SET #st = :picked_up, quantity = :actual_qty, "
                    "audit = list_append(if_not_exists(audit, :empty_list), :entry)"
                ),
                # Only mark picked_up if the claim exists, is 'claimed', and qrToken matches.
                "ConditionExpression": "attribute_exists(claimId) AND #st = :claimed AND qrToken = :qr_token",
                "ExpressionAttributeNames": {"#st": "status"},
                "ExpressionAttributeValues": _serialize_values(
                    {
                        ":picked_up": "picked_up",
                        ":claimed": "claimed",
                        ":qr_token": token_clean,
                        ":actual_qty": Decimal(actual_qty),
                        ":empty_list": [],
                        ":entry": audit_entry,
                    }
                ),
            }
        }
    ]

    diff = actual_qty - claimed_qty
    if diff != 0:
        bundle_id = claim["bundleId"]
        request_id = claim["requestId"]
        bundle = _get_item(client, BUNDLES_TABLE, {"bundleId": bundle_id})
        if not bundle:
            return {"ok": False, "message": f"Bundle {bundle_id} not found"}
        cur_avail = int(bundle.get("available", 0))

        # Adjust bundle stock cleanly: pull extras from available first, overflowing into total if needed;
        # when fewer items were picked up, return the difference to available so remaining stock stays accurate.
        if diff > 0:
            if cur_avail >= diff:
                bundle_update = "SET available = available - :diff"
                bundle_cond = "attribute_exists(bundleId) AND available >= :diff"
                bundle_vals = {":diff": Decimal(diff)}
            else:
                extra_total = diff - cur_avail
                bundle_update = "SET available = :zero, #tot = #tot + :extra_total"
                bundle_cond = "attribute_exists(bundleId) AND available = :cur_avail"
                bundle_vals = {
                    ":zero": Decimal(0),
                    ":extra_total": Decimal(extra_total),
                    ":cur_avail": Decimal(cur_avail),
                }
        else:
            returned = abs(diff)
            bundle_update = "SET available = available + :returned"
            bundle_cond = "attribute_exists(bundleId)"
            bundle_vals = {":returned": Decimal(returned)}

        bundle_spec: dict[str, Any] = {
            "TableName": BUNDLES_TABLE,
            "Key": _serialize_item({"bundleId": bundle_id}),
            "UpdateExpression": bundle_update,
            # Ensure bundle exists and available matches expected bounds before adjusting stock.
            "ConditionExpression": bundle_cond,
            "ExpressionAttributeValues": _serialize_values(bundle_vals),
        }
        if "#tot" in bundle_update:
            bundle_spec["ExpressionAttributeNames"] = {"#tot": "total"}
        transact_items.append({"Update": bundle_spec})

        if diff > 0:
            req_update = "SET onTheWay = onTheWay + :diff"
            # Ensure request exists before adding the extra picked-up items to onTheWay.
            req_cond = "attribute_exists(requestId)"
            req_vals = {":diff": Decimal(diff)}
        else:
            shortfall = abs(diff)
            req_update = "SET onTheWay = onTheWay - :shortfall"
            # Only subtract shortfall if onTheWay has at least that many items in transit.
            req_cond = "attribute_exists(requestId) AND onTheWay >= :shortfall"
            req_vals = {":shortfall": Decimal(shortfall)}

        transact_items.append(
            {
                "Update": {
                    "TableName": REQUESTS_TABLE,
                    "Key": _serialize_item({"requestId": request_id}),
                    "UpdateExpression": req_update,
                    "ConditionExpression": req_cond,
                    "ExpressionAttributeValues": _serialize_values(req_vals),
                }
            }
        )

    try:
        # Claim status, bundle correction, and request onTheWay update commit atomically.
        client.transact_write_items(TransactItems=transact_items)
        return {
            "ok": True,
            "claimId": claim_id,
            "status": "picked_up",
            "quantity": actual_qty,
        }
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code != "TransactionCanceledException":
            return {"ok": False, "message": f"DynamoDB error: {exc.response['Error'].get('Message', str(exc))}"}
        codes = _cancellation_codes(exc)
        if codes and codes[0] == "ConditionalCheckFailed":
            fresh = _get_item(client, CLAIMS_TABLE, {"claimId": claim_id})
            if not fresh:
                return {"ok": False, "message": f"Claim {claim_id} not found"}
            if fresh.get("qrToken") != token_clean:
                return {"ok": False, "code": 403, "message": "Invalid QR code"}
            return {"ok": False, "message": f"Claim {claim_id} is '{fresh.get('status')}', expected 'claimed'"}
        return {"ok": False, "message": f"Pickup failed: {codes}"}


def mark_delivered(
    claim_id: str,
    received_qty: int | None = None,
    qr_token: str | None = None,
) -> dict[str, Any]:
    """
    Transition a claim from 'picked_up' to 'delivered' in one atomic transaction.

    Requires a matching `qr_token` enforced in the DynamoDB ConditionExpression.
    Moves the claim's in-transit quantity out of Requests.onTheWay and adds the
    received quantity to Requests.delivered.
    """
    if not isinstance(qr_token, str) or not qr_token.strip():
        return {"ok": False, "code": 400, "message": "Invalid QR code"}
    token_clean = qr_token.strip()

    client = get_dynamodb_client()
    claim = _get_item(client, CLAIMS_TABLE, {"claimId": claim_id})
    if not claim:
        return {"ok": False, "message": f"Claim {claim_id} not found"}

    picked_qty = int(claim["quantity"])
    if received_qty is None:
        deliv_qty = picked_qty
    else:
        parsed, err_msg = _parse_int(received_qty, "received_qty")
        if err_msg or parsed is None:
            return {"ok": False, "message": err_msg or "Invalid received_qty"}
        deliv_qty = parsed

    now = int(time.time())
    is_mismatch = deliv_qty != picked_qty
    mismatch_note = (
        f"COUNT MISMATCH: picked up {picked_qty}, delivered {deliv_qty}" if is_mismatch else ""
    )
    audit_entry = [
        {
            "event": "delivered",
            "qty": Decimal(deliv_qty),
            "ts": Decimal(now),
        }
    ]
    if is_mismatch:
        audit_entry.append(
            {
                "event": "count_mismatch",
                "qty": Decimal(deliv_qty - picked_qty),
                "ts": Decimal(now),
            }
        )

    try:
        # Atomically move quantity from onTheWay to delivered and mark claim delivered.
        client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": REQUESTS_TABLE,
                        "Key": _serialize_item({"requestId": claim["requestId"]}),
                        "UpdateExpression": "SET onTheWay = onTheWay - :picked, delivered = delivered + :deliv",
                        # Only move items out of onTheWay if the request exists and has at least picked_qty in transit.
                        "ConditionExpression": "attribute_exists(requestId) AND onTheWay >= :picked",
                        "ExpressionAttributeValues": _serialize_values(
                            {
                                ":picked": Decimal(picked_qty),
                                ":deliv": Decimal(deliv_qty),
                            }
                        ),
                    }
                },
                {
                    "Update": {
                        "TableName": CLAIMS_TABLE,
                        "Key": _serialize_item({"claimId": claim_id}),
                        "UpdateExpression": (
                            "SET #st = :delivered, quantity = :deliv, "
                            "pickedUpQty = :picked_qty, deliveredQty = :deliv, "
                            "countMismatch = :mismatch, mismatchNote = :mnote, "
                            "audit = list_append(if_not_exists(audit, :empty_list), :entry)"
                        ),
                        # Only mark delivered if the claim exists, is 'picked_up', and qrToken matches.
                        "ConditionExpression": "attribute_exists(claimId) AND #st = :picked_up AND qrToken = :qr_token",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": _serialize_values(
                            {
                                ":delivered": "delivered",
                                ":picked_up": "picked_up",
                                ":qr_token": token_clean,
                                ":picked_qty": Decimal(picked_qty),
                                ":deliv": Decimal(deliv_qty),
                                ":mismatch": is_mismatch,
                                ":mnote": mismatch_note,
                                ":empty_list": [],
                                ":entry": audit_entry,
                            }
                        ),
                    }
                },
            ]
        )
        return {
            "ok": True,
            "claimId": claim_id,
            "status": "delivered",
            "quantity": deliv_qty,
            "pickedUpQty": picked_qty,
            "deliveredQty": deliv_qty,
            "countMismatch": is_mismatch,
        }
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code != "TransactionCanceledException":
            return {"ok": False, "message": f"DynamoDB error: {exc.response['Error'].get('Message', str(exc))}"}
        codes = _cancellation_codes(exc)
        if len(codes) > 1 and codes[1] == "ConditionalCheckFailed":
            fresh = _get_item(client, CLAIMS_TABLE, {"claimId": claim_id})
            if not fresh:
                return {"ok": False, "message": f"Claim {claim_id} not found"}
            if fresh.get("qrToken") != token_clean:
                return {"ok": False, "code": 403, "message": "Invalid QR code"}
            return {"ok": False, "message": f"Claim {claim_id} is '{fresh.get('status')}', expected 'picked_up'"}
        return {"ok": False, "message": f"Delivery failed: {codes}"}


def release_claim(claim_id: str, target_status: str = "released") -> dict[str, Any]:
    """
    Release an unpicked claim back to the bundle in one atomic transaction.

    Supports target_status='released' (manual cancel) or 'expired' (EventBridge TTL).
    Only succeeds if status == 'claimed', so calling this twice can never return stock twice.
    """
    if target_status not in ("released", "expired"):
        return {"ok": False, "message": f"Invalid target_status '{target_status}'"}

    client = get_dynamodb_client()
    claim = _get_item(client, CLAIMS_TABLE, {"claimId": claim_id})
    if not claim:
        return {"ok": False, "message": f"Claim {claim_id} not found"}

    qty = int(claim["quantity"])
    now = int(time.time())
    audit_entry = [
        {
            "event": target_status,
            "qty": Decimal(qty),
            "ts": Decimal(now),
        }
    ]

    try:
        # Atomically return stock to Bundles.available, reduce Requests.onTheWay, and update claim status.
        client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": BUNDLES_TABLE,
                        "Key": _serialize_item({"bundleId": claim["bundleId"]}),
                        "UpdateExpression": "SET available = available + :q",
                        # Only return stock if the parent bundle still exists.
                        "ConditionExpression": "attribute_exists(bundleId)",
                        "ExpressionAttributeValues": _serialize_values({":q": Decimal(qty)}),
                    }
                },
                {
                    "Update": {
                        "TableName": REQUESTS_TABLE,
                        "Key": _serialize_item({"requestId": claim["requestId"]}),
                        "UpdateExpression": "SET onTheWay = onTheWay - :q",
                        # Only subtract from onTheWay if the request exists and has at least qty in transit.
                        "ConditionExpression": "attribute_exists(requestId) AND onTheWay >= :q",
                        "ExpressionAttributeValues": _serialize_values({":q": Decimal(qty)}),
                    }
                },
                {
                    "Update": {
                        "TableName": CLAIMS_TABLE,
                        "Key": _serialize_item({"claimId": claim_id}),
                        "UpdateExpression": (
                            "SET #st = :target_status, "
                            "audit = list_append(if_not_exists(audit, :empty_list), :entry)"
                        ),
                        # Only release/expire if status is still 'claimed' — prevents double-returning stock.
                        "ConditionExpression": "attribute_exists(claimId) AND #st = :claimed",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": _serialize_values(
                            {
                                ":target_status": target_status,
                                ":claimed": "claimed",
                                ":empty_list": [],
                                ":entry": audit_entry,
                            }
                        ),
                    }
                },
            ]
        )
        return {
            "ok": True,
            "claimId": claim_id,
            "status": target_status,
            "returnedQty": qty,
        }
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code != "TransactionCanceledException":
            return {"ok": False, "message": f"DynamoDB error: {exc.response['Error'].get('Message', str(exc))}"}
        codes = _cancellation_codes(exc)
        if len(codes) > 2 and codes[2] == "ConditionalCheckFailed":
            fresh = _get_item(client, CLAIMS_TABLE, {"claimId": claim_id})
            status_now = fresh.get("status") if fresh else "missing"
            return {"ok": False, "message": f"Claim {claim_id} cannot be {target_status} (status is '{status_now}')"}
        return {"ok": False, "message": f"{target_status.capitalize()} failed: {codes}"}


def expire_claims(now: int | None = None) -> dict[str, Any]:
    """
    Find all 'claimed' claims past expiresAt and expire each one atomically.

    Reuses release_claim(..., target_status='expired'), so running this concurrently
    or twice in a row can never return stock twice.
    """
    client = get_dynamodb_client()
    cutoff = int(time.time()) if now is None else int(now)

    expired_candidates: list[str] = []
    scan_kwargs: dict[str, Any] = {
        "TableName": CLAIMS_TABLE,
        "FilterExpression": "#st = :claimed AND expiresAt < :cutoff",
        "ExpressionAttributeNames": {"#st": "status"},
        "ExpressionAttributeValues": _serialize_values(
            {":claimed": "claimed", ":cutoff": Decimal(cutoff)}
        ),
        "ConsistentRead": True,
    }
    while True:
        resp = client.scan(**scan_kwargs)
        for raw in resp.get("Items", []):
            item = _deserialize_item(raw)
            if item and "claimId" in item:
                expired_candidates.append(item["claimId"])
        if "LastEvaluatedKey" not in resp:
            break
        scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]

    expired_ids: list[str] = []
    skipped: list[dict[str, str]] = []
    for claim_id in expired_candidates:
        res = release_claim(claim_id, target_status="expired")
        if res.get("ok"):
            expired_ids.append(claim_id)
        else:
            skipped.append({"claimId": claim_id, "reason": res.get("message", "unknown")})

    return {
        "ok": True,
        "expiredCount": len(expired_ids),
        "expiredIds": expired_ids,
        "skipped": skipped,
    }


def update_request_need(request_id: str, new_needed: int) -> dict[str, Any]:
    """
    Update a request's `needed` count and flag any active claims exceeding remaining need.

    Updates Requests.needed and transitions over-sized active claims ('claimed' or
    'picked_up') to 'needs_review' with an audit entry in one atomic transaction.
    """
    try:
        needed_int = int(new_needed)
    except (TypeError, ValueError):
        return {"ok": False, "message": "new_needed must be an integer"}
    if isinstance(new_needed, bool) or needed_int < 0:
        return {"ok": False, "message": "new_needed must be >= 0"}

    client = get_dynamodb_client()
    request_item = _get_item(client, REQUESTS_TABLE, {"requestId": request_id})
    if not request_item:
        return {"ok": False, "message": f"Request {request_id} not found"}

    delivered = int(request_item.get("delivered", 0))
    remaining_need = max(0, needed_int - delivered)

    # Scan Claims for active claims belonging to this requestId (small table / no GSI on requestId in Phase 1).
    active_claims: list[dict[str, Any]] = []
    scan_kwargs: dict[str, Any] = {
        "TableName": CLAIMS_TABLE,
        "FilterExpression": "requestId = :rid AND (#st = :c OR #st = :p)",
        "ExpressionAttributeNames": {"#st": "status"},
        "ExpressionAttributeValues": _serialize_values(
            {":rid": request_id, ":c": "claimed", ":p": "picked_up"}
        ),
        "ConsistentRead": True,
    }
    while True:
        resp = client.scan(**scan_kwargs)
        for raw in resp.get("Items", []):
            item = _deserialize_item(raw)
            if item:
                active_claims.append(item)
        if "LastEvaluatedKey" not in resp:
            break
        scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]

    # Sort oldest-first so earlier claims keep priority when need is reduced.
    active_claims.sort(key=lambda c: int(c.get("createdAt", 0)))

    flagged_ids: list[str] = []
    now = int(time.time())
    transact_items: list[dict[str, Any]] = [
        {
            "Update": {
                "TableName": REQUESTS_TABLE,
                "Key": _serialize_item({"requestId": request_id}),
                "UpdateExpression": "SET needed = :new_needed",
                # Only update needed if the request exists and delivered hasn't changed mid-flight.
                "ConditionExpression": "attribute_exists(requestId) AND delivered = :delivered",
                "ExpressionAttributeValues": _serialize_values(
                    {
                        ":new_needed": Decimal(needed_int),
                        ":delivered": Decimal(delivered),
                    }
                ),
            }
        }
    ]

    for claim in active_claims:
        claim_qty = int(claim["quantity"])
        if claim_qty > remaining_need:
            flagged_ids.append(claim["claimId"])
            audit_entry = [
                {
                    "event": "needs_review",
                    "qty": Decimal(claim_qty),
                    "ts": Decimal(now),
                }
            ]
            transact_items.append(
                {
                    "Update": {
                        "TableName": CLAIMS_TABLE,
                        "Key": _serialize_item({"claimId": claim["claimId"]}),
                        "UpdateExpression": (
                            "SET #st = :nr, "
                            "audit = list_append(if_not_exists(audit, :empty_list), :entry)"
                        ),
                        # Only flag the claim if it is still in the active status we observed.
                        "ConditionExpression": "attribute_exists(claimId) AND #st = :expected_st",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": _serialize_values(
                            {
                                ":nr": "needs_review",
                                ":expected_st": claim["status"],
                                ":empty_list": [],
                                ":entry": audit_entry,
                            }
                        ),
                    }
                }
            )
        else:
            remaining_need -= claim_qty

    try:
        # Request need update and all flagged claim transitions happen together atomically.
        client.transact_write_items(TransactItems=transact_items)
        return {
            "ok": True,
            "requestId": request_id,
            "needed": needed_int,
            "flaggedClaims": flagged_ids,
        }
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code != "TransactionCanceledException":
            return {"ok": False, "message": f"DynamoDB error: {exc.response['Error'].get('Message', str(exc))}"}
        return {"ok": False, "message": f"Update failed due to concurrent change: {_cancellation_codes(exc)}"}


def confirm_donation(donation_id: str, received_qty: int | None = None) -> dict[str, Any]:
    """
    Confirm a donor pledge at a collection point and increase bundle stock atomically.

    Only succeeds if donation status == 'PLEDGED', so confirming twice never double-adds stock.
    If the target bundle doesn't match the donated item type, creates a matching bundle at that
    collection point inside the same transaction.
    """
    client = get_dynamodb_client()
    donation = _get_item(client, DONATIONS_TABLE, {"donationId": donation_id})
    if not donation:
        return {"ok": False, "message": f"Donation {donation_id} not found"}

    pledged_qty = int(donation.get("quantity", 0))
    if received_qty is None:
        actual_qty = pledged_qty
    else:
        parsed, err_msg = _parse_int(received_qty, "received_qty")
        if err_msg or parsed is None:
            return {"ok": False, "message": err_msg or "Invalid received_qty"}
        actual_qty = parsed

    point_id = donation["pointId"]
    point_bundle = _get_item(client, BUNDLES_TABLE, {"bundleId": point_id})
    if not point_bundle:
        return {"ok": False, "message": f"Collection point bundle {point_id} not found"}

    donated_item = str(donation.get("item", "blankets")).strip()
    collection_point = str(donation.get("collectionPoint") or point_bundle.get("collectionPoint", ""))
    qty_dec = Decimal(actual_qty)
    now = int(time.time())

    # Prefer the referenced bundle if its itemType matches; otherwise look for another bundle
    # at the same collectionPoint with matching itemType before creating a new bundle.
    target_bundle_id = point_id if point_bundle.get("itemType") == donated_item else None
    if not target_bundle_id:
        match_resp = client.scan(
            TableName=BUNDLES_TABLE,
            FilterExpression="collectionPoint = :cp AND itemType = :it",
            ExpressionAttributeValues=_serialize_values({":cp": collection_point, ":it": donated_item}),
            ConsistentRead=True,
        )
        matched = [_deserialize_item(r) for r in match_resp.get("Items", [])]
        if matched and matched[0]:
            target_bundle_id = matched[0]["bundleId"]
    if target_bundle_id:
        bundle_tx: dict[str, Any] = {
            "Update": {
                "TableName": BUNDLES_TABLE,
                "Key": _serialize_item({"bundleId": target_bundle_id}),
                "UpdateExpression": "SET #tot = #tot + :q, available = available + :q",
                # Only increment stock if the collection point bundle still exists.
                "ConditionExpression": "attribute_exists(bundleId)",
                "ExpressionAttributeNames": {"#tot": "total"},
                "ExpressionAttributeValues": _serialize_values({":q": qty_dec}),
            }
        }
    else:
        new_bundle_id = f"bundle-{uuid.uuid4().hex[:12]}"
        target_bundle_id = new_bundle_id
        bundle_tx = {
            "Put": {
                "TableName": BUNDLES_TABLE,
                "Item": _serialize_item(
                    {
                        "bundleId": new_bundle_id,
                        "collectionPoint": collection_point,
                        "itemType": donated_item,
                        "total": qty_dec,
                        "available": qty_dec,
                        "lat": point_bundle.get("lat", Decimal("11.0168")),
                        "lng": point_bundle.get("lng", Decimal("76.9558")),
                    }
                ),
                # Only insert the new bundle if its generated bundleId does not already exist.
                "ConditionExpression": "attribute_not_exists(bundleId)",
            }
        }

    try:
        # Atomically mark donation RECEIVED and add received_qty to Bundles stock.
        client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": DONATIONS_TABLE,
                        "Key": _serialize_item({"donationId": donation_id}),
                        "UpdateExpression": "SET #st = :received, receivedQuantity = :rq, confirmedAt = :ts",
                        # Only confirm if status is still PLEDGED — prevents double-counting stock.
                        "ConditionExpression": "attribute_exists(donationId) AND #st = :pledged",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": _serialize_values(
                            {
                                ":received": "RECEIVED",
                                ":pledged": "PLEDGED",
                                ":rq": qty_dec,
                                ":ts": Decimal(now),
                            }
                        ),
                    }
                },
                bundle_tx,
            ]
        )
        return {
            "ok": True,
            "donationId": donation_id,
            "status": "RECEIVED",
            "receivedQuantity": actual_qty,
            "bundleId": target_bundle_id,
        }
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code != "TransactionCanceledException":
            return {"ok": False, "message": f"DynamoDB error: {exc.response['Error'].get('Message', str(exc))}"}
        codes = _cancellation_codes(exc)
        if codes and codes[0] == "ConditionalCheckFailed":
            fresh = _get_item(client, DONATIONS_TABLE, {"donationId": donation_id})
            status_now = fresh.get("status") if fresh else "missing"
            return {"ok": False, "message": f"Donation {donation_id} is '{status_now}', expected 'PLEDGED'"}
        return {"ok": False, "message": f"Confirm donation failed: {codes}"}
