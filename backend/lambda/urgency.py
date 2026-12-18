"""
Cold Night Urgency Score calculation and Open-Meteo weather lookup (Phase 4).

Uses Python standard library only (urllib.request) with a 3-second timeout and a
30-minute in-memory cache keyed by rounded lat/lng so Lambda warm containers
never spam Open-Meteo or fail if weather data is temporarily unreachable.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from typing import Any

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_TIMEOUT_SEC = 3
CACHE_TTL_SEC = 30 * 60

# Module-level cache: {(lat_2dp, lng_2dp): (cached_at_epoch, temp_c)}
_TEMP_CACHE: dict[tuple[float, float], tuple[float, float]] = {}


def _clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def get_min_temp(lat: Any, lng: Any) -> float | None:
    """
    Fetch today's forecast minimum temperature (C) from Open-Meteo.

    Cached for 30 minutes per (lat, lng) rounded to 2 decimal places.
    Returns None on any failure so API callers never crash.
    """
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return None

    key = (round(lat_f, 2), round(lng_f, 2))
    now = time.time()
    cached = _TEMP_CACHE.get(key)
    if cached and (now - cached[0]) < CACHE_TTL_SEC:
        return cached[1]

    query = urllib.parse.urlencode(
        {
            "latitude": key[0],
            "longitude": key[1],
            "daily": "temperature_2m_min",
            "timezone": "auto",
            "forecast_days": 1,
        }
    )
    url = f"{OPEN_METEO_URL}?{query}"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "BlanketRun/1.0"})
        with urllib.request.urlopen(req, timeout=WEATHER_TIMEOUT_SEC) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        temp_c = float(data["daily"]["temperature_2m_min"][0])
        _TEMP_CACHE[key] = (now, temp_c)
        return temp_c
    except Exception:
        return None


def score_request(
    req: dict[str, Any],
    shelter: dict[str, Any] | None,
    temp_c: float | None,
    now: float | None = None,
) -> dict[str, Any]:
    """
    Compute the Cold Night Urgency Score (0..100) for an open shelter request.

    Formula: coldFactor*40 + peopleFactor*25 + shortageFactor*25 + waitFactor*10
    Labels:  CRITICAL >= 70, HIGH >= 45, else NORMAL.
    """
    current_ts = time.time() if now is None else float(now)

    if temp_c is None:
        cold_factor = 0.0
    else:
        cold_factor = _clamp((20.0 - float(temp_c)) / 20.0, 0.0, 1.0)

    people_count = float(shelter.get("peopleCount", 0)) if shelter else 0.0
    people_factor = _clamp(people_count / 100.0, 0.0, 1.0)

    needed = float(req.get("needed", 0))
    delivered = float(req.get("delivered", 0))
    on_the_way = float(req.get("onTheWay", 0))
    missing = needed - delivered - on_the_way
    shortage_factor = _clamp(missing / needed, 0.0, 1.0) if needed > 0 else 0.0

    created_at = float(req.get("createdAt", current_ts))
    hours_waiting = max(0.0, (current_ts - created_at) / 3600.0)
    wait_factor = _clamp(hours_waiting / 24.0, 0.0, 1.0)

    cold_pts = cold_factor * 40.0
    people_pts = people_factor * 25.0
    shortage_pts = shortage_factor * 25.0
    wait_pts = wait_factor * 10.0

    score = round(cold_pts + people_pts + shortage_pts + wait_pts, 1)
    if score >= 70.0:
        label = "CRITICAL"
    elif score >= 45.0:
        label = "HIGH"
    else:
        label = "NORMAL"

    return {
        "score": score,
        "label": label,
        "tempC": round(float(temp_c), 1) if temp_c is not None else None,
        "tempAvailable": temp_c is not None,
        "breakdown": {
            "cold": round(cold_pts, 1),
            "people": round(people_pts, 1),
            "shortage": round(shortage_pts, 1),
            "wait": round(wait_pts, 1),
        },
    }
