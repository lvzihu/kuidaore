import json
from pathlib import Path

from core.models import Place

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
TRIPS_DIR = DATA_DIR / "trips"


def _places_path(trip_id: str) -> Path:
    return TRIPS_DIR / trip_id / "places.json"


def _write(trip_id: str, places: list[Place]) -> None:
    path = _places_path(trip_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([p.model_dump(mode="json") for p in places], indent=2))


def load_places(trip_id: str) -> list[Place]:
    path = _places_path(trip_id)
    if not path.exists():
        return []
    raw = json.loads(path.read_text())
    return [Place.model_validate(p) for p in raw]


def save_places(trip_id: str, places: list[Place]) -> list[Place]:
    """Merge by id: preserve `pinned` from the existing cache for any place
    id that already exists there. Ingestion never sets pinned=True — only
    set_pinned() (the dashboard/CLI pin action) does — so a re-ingest can
    never silently unpin something the user locked in."""
    existing = {p.id: p for p in load_places(trip_id)}
    enriched_fields = ("address", "price_level", "hours", "lat", "lng")
    merged = []
    for place in places:
        previous = existing.get(place.id)
        if previous is None:
            merged.append(place)
            continue
        updates = {"pinned": previous.pinned}
        for field in enriched_fields:
            if getattr(place, field) is None and getattr(previous, field) is not None:
                updates[field] = getattr(previous, field)
        merged.append(place.model_copy(update=updates))
    _write(trip_id, merged)
    return merged


def set_pinned(trip_id: str, place_id: str, pinned: bool) -> Place:
    places = load_places(trip_id)
    for i, place in enumerate(places):
        if place.id == place_id:
            places[i] = place.model_copy(update={"pinned": pinned})
            _write(trip_id, places)
            return places[i]
    raise ValueError(f"No place with id {place_id} in trip {trip_id}'s cache")
