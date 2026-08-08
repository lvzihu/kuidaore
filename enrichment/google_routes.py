from __future__ import annotations

import math
import os

import httpx

from core.models import Place
from core.place_cache import load_places
from core.proposal_store import load_proposal
from core.routes_store import route_matrix_violations, save_travel_times

MATRIX_URL = "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"
FIELD_MASK = "originIndex,destinationIndex,duration,status,condition"


def _duration_minutes(value: str) -> int:
    if not value.endswith("s"):
        raise ValueError(f"Unexpected Routes duration: {value!r}")
    return max(1, math.ceil(float(value[:-1]) / 60))


def _waypoint(place: Place) -> dict:
    if place.lat is None or place.lng is None:
        raise ValueError(f"{place.name} has no coordinates.")
    return {
        "waypoint": {
            "location": {"latLng": {"latitude": place.lat, "longitude": place.lng}}
        }
    }


async def compute_travel_matrix(
    places: list[Place],
    api_key: str,
    client: httpx.AsyncClient,
    travel_mode: str = "TRANSIT",
) -> dict[str, int]:
    response = await client.post(
        MATRIX_URL,
        headers={"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": FIELD_MASK},
        json={
            "origins": [_waypoint(place) for place in places],
            "destinations": [_waypoint(place) for place in places],
            "travelMode": travel_mode,
        },
    )
    response.raise_for_status()
    matrix: dict[str, int] = {}
    for element in response.json():
        origin_index = element.get("originIndex")
        destination_index = element.get("destinationIndex")
        if origin_index == destination_index:
            continue
        status = element.get("status", {})
        if status and status.get("code", 0) != 0:
            continue
        if element.get("condition") not in (None, "ROUTE_EXISTS"):
            continue
        duration = element.get("duration")
        if duration:
            key = f"{places[origin_index].id}->{places[destination_index].id}"
            matrix[key] = _duration_minutes(duration)
    return matrix


async def enrich_selected_routes(
    trip_id: str,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict[str, int]:
    key = api_key or os.getenv("GOOGLE_MAPS_API_KEY")
    if not key:
        raise ValueError("GOOGLE_MAPS_API_KEY is not configured.")
    proposal = load_proposal(trip_id)
    if proposal.status != "approved":
        raise ValueError("Approve the Curator proposal before calculating routes.")
    by_id = {place.id: place for place in load_places(trip_id)}
    selected = [by_id[place_id] for place_id in proposal.plan.place_ids]
    owns_client = client is None
    active_client = client or httpx.AsyncClient(timeout=30)
    try:
        matrix = await compute_travel_matrix(selected, key, active_client)
        violations = route_matrix_violations(selected, matrix)
        if violations:
            raise RuntimeError(
                f"Routes returned an incomplete or invalid transit matrix: "
                f"{' '.join(violations)} Run `scripts/launch_chrome_debug.sh`, then "
                f"`python cli.py routes-browser --trip-id {trip_id}` to use "
                "the validated Google Maps transit fallback."
            )
        save_travel_times(trip_id, matrix, source_places=selected)
        return matrix
    finally:
        if owns_client:
            await active_client.aclose()
