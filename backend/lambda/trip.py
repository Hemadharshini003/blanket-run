"""
Smart Bundle ("Suggested Trip") planner for Blanket Run (Phase 5).

Pure, read-only greedy planner using standard library math only.
Does NOT reserve stock; volunteers confirm each stop through claims.py transactions.
"""

from __future__ import annotations

import math
from typing import Any

EARTH_RADIUS_KM = 6371.0
MAX_DISTANCE_KM = 15.0
MAX_STOPS = 3


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Return great-circle distance in kilometers between two lat/lng points."""
    p1 = math.radians(float(lat1))
    p2 = math.radians(float(lat2))
    dlat = math.radians(float(lat2) - float(lat1))
    dlng = math.radians(float(lng2) - float(lng1))

    a = math.sin(dlat / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * (math.sin(dlng / 2.0) ** 2)
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def _remaining_for(req: dict[str, Any]) -> int:
    if "remaining" in req:
        return max(0, int(req["remaining"]))
    needed = int(req.get("needed", 0))
    delivered = int(req.get("delivered", 0))
    on_the_way = int(req.get("onTheWay", 0))
    return max(0, needed - delivered - on_the_way)


def suggest_trip(
    volunteer_lat: float,
    volunteer_lng: float,
    requests_scored: list[dict[str, Any]],
    bundles: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Pick the highest-urgency open request and greedily cover it from nearby bundles.

    - Only considers bundles with matching itemType, available > 0, within 15 km.
    - Picks nearest bundles first and caps at 3 stops.
    - Falls back down the urgency list if the top request has no qualifying bundle.
    """
    open_requests = [r for r in requests_scored if _remaining_for(r) > 0]
    if not open_requests:
        return {"trip": None, "reason": "No open shelter requests right now."}

    # Ensure requests are evaluated highest-urgency first even if caller passes unsorted input.
    open_requests.sort(
        key=lambda r: -float(r.get("urgency", {}).get("score", 0.0)),
    )

    for req in open_requests:
        remaining = _remaining_for(req)
        item_type = req.get("itemType")

        candidates: list[tuple[float, dict[str, Any]]] = []
        for b in bundles:
            if b.get("itemType") != item_type or int(b.get("available", 0)) <= 0:
                continue
            if b.get("lat") is None or b.get("lng") is None:
                continue
            dist = haversine_km(volunteer_lat, volunteer_lng, float(b["lat"]), float(b["lng"]))
            if dist <= MAX_DISTANCE_KM:
                candidates.append((dist, b))

        if not candidates:
            continue

        candidates.sort(key=lambda pair: pair[0])

        stops: list[dict[str, Any]] = []
        still_needed = remaining
        total_km = 0.0
        prev_lat, prev_lng = float(volunteer_lat), float(volunteer_lng)

        for dist_from_vol, b in candidates[:MAX_STOPS]:
            if still_needed <= 0:
                break
            take = min(int(b["available"]), still_needed)
            if take <= 0:
                continue
            b_lat, b_lng = float(b["lat"]), float(b["lng"])
            # Sum chained pickup route distance from volunteer through each stop in order.
            total_km += haversine_km(prev_lat, prev_lng, b_lat, b_lng)
            prev_lat, prev_lng = b_lat, b_lng

            stops.append(
                {
                    "bundleId": b["bundleId"],
                    "collectionPoint": b.get("collectionPoint", ""),
                    "qty": take,
                    "distanceKm": round(dist_from_vol, 2),
                }
            )
            still_needed -= take

        if stops:
            urgency = req.get("urgency", {})
            return {
                "trip": {
                    "request": {
                        "requestId": req["requestId"],
                        "shelterName": req.get("shelterName", ""),
                        "itemType": item_type,
                        "remaining": remaining,
                        "score": urgency.get("score", 0.0),
                        "label": urgency.get("label", "NORMAL"),
                    },
                    "stops": stops,
                    "totalQty": sum(s["qty"] for s in stops),
                    "covered": still_needed == 0,
                    "totalKm": round(total_km, 2),
                }
            }

    return {"trip": None, "reason": "No matching bundles available within 15 km."}
