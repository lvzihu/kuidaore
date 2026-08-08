from __future__ import annotations

import os
from dataclasses import dataclass

import httpx

from core.models import Place
from core.place_cache import load_places, save_places

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.postalAddress",
        "places.location",
        "places.priceLevel",
        "places.regularOpeningHours",
    ]
)
PRICE_LEVELS = {
    "PRICE_LEVEL_FREE": 0,
    "PRICE_LEVEL_INEXPENSIVE": 1,
    "PRICE_LEVEL_MODERATE": 2,
    "PRICE_LEVEL_EXPENSIVE": 3,
    "PRICE_LEVEL_VERY_EXPENSIVE": 4,
}
DAY_NAMES = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]


@dataclass
class EnrichmentResult:
    enriched: int
    unmatched: list[str]
    places: list[Place]


def _clock(point: dict, *, end: bool = False) -> str:
    hour = int(point.get("hour", 0))
    minute = int(point.get("minute", 0))
    if end and hour == 0 and minute == 0:
        return "23:59"
    return f"{hour:02d}:{minute:02d}"


def normalize_hours(opening_hours: dict | None) -> dict[str, list[str]] | None:
    if not opening_hours:
        return None
    normalized = {day: [] for day in DAY_NAMES}
    for period in opening_hours.get("periods", []):
        opened = period.get("open")
        if not opened:
            continue
        closed = period.get("close")
        open_day = int(opened.get("day", 0))
        if closed is None:  # Google's representation for 24/7.
            normalized[DAY_NAMES[open_day]].append("00:00-23:59")
            continue
        close_day = int(closed.get("day", open_day))
        start = _clock(opened)
        end = _clock(closed, end=True)
        if close_day == open_day and end > start:
            normalized[DAY_NAMES[open_day]].append(f"{start}-{end}")
        else:  # Split overnight hours across the two calendar days.
            normalized[DAY_NAMES[open_day]].append(f"{start}-23:59")
            normalized[DAY_NAMES[close_day]].append(f"00:00-{end}")
    return {day: windows for day, windows in normalized.items() if windows}


def place_from_search(original: Place, raw: dict) -> Place:
    location = raw.get("location", {})
    return original.model_copy(
        update={
            "address": raw.get("formattedAddress") or original.address,
            "price_level": PRICE_LEVELS.get(raw.get("priceLevel")),
            "hours": normalize_hours(raw.get("regularOpeningHours")),
            "lat": location.get("latitude"),
            "lng": location.get("longitude"),
        }
    )


async def search_place(place: Place, api_key: str, client: httpx.AsyncClient) -> dict | None:
    category = f" {place.category}" if place.category else ""
    query = f"{place.name}{category}, Japan"
    response = await client.post(
        SEARCH_URL,
        headers={"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": FIELD_MASK},
        json={"textQuery": query, "pageSize": 1, "languageCode": "en", "regionCode": "JP"},
    )
    response.raise_for_status()
    candidates = response.json().get("places", [])
    if not candidates:
        return None
    candidate = candidates[0]
    # Places API often omits the country from formattedAddress when regionCode
    # is JP, so use the structured ISO region instead of English text.
    if candidate.get("postalAddress", {}).get("regionCode") != "JP":
        return None
    return candidate


async def enrich_trip_places(
    trip_id: str,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> EnrichmentResult:
    key = api_key or os.getenv("GOOGLE_MAPS_API_KEY")
    if not key:
        raise ValueError("GOOGLE_MAPS_API_KEY is not configured.")
    owns_client = client is None
    active_client = client or httpx.AsyncClient(timeout=20)
    try:
        updated: list[Place] = []
        unmatched: list[str] = []
        enriched = 0
        for place in load_places(trip_id):
            if place.lat is not None and place.lng is not None and place.address:
                updated.append(place)
                continue
            raw = await search_place(place, key, active_client)
            if raw is None:
                unmatched.append(place.name)
                updated.append(place)
            else:
                updated.append(place_from_search(place, raw))
                enriched += 1
        saved = save_places(trip_id, updated)
        return EnrichmentResult(enriched, unmatched, saved)
    finally:
        if owns_client:
            await active_client.aclose()
