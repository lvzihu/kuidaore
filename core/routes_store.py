import json
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.models import Place

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _path(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "travel-times.json"


def _metadata_path(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "travel-times-metadata.json"


def route_source_fingerprint(places: list[Place]) -> str:
    source = [
        {"id": place.id, "lat": place.lat, "lng": place.lng}
        for place in sorted(places, key=lambda item: item.id)
    ]
    return hashlib.sha256(
        json.dumps(source, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:16]


def route_matrix_violations(
    places: list[Place], travel_times: dict[str, int]
) -> list[str]:
    expected = {
        f"{origin.id}->{destination.id}"
        for origin in places
        for destination in places
        if origin.id != destination.id
    }
    actual = set(travel_times)
    violations = []
    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    invalid = sorted(
        key for key, value in travel_times.items()
        if not isinstance(value, int) or value < 0
    )
    if missing:
        violations.append(f"Missing route pairs: {missing}")
    if unexpected:
        violations.append(f"Unexpected route pairs: {unexpected}")
    if invalid:
        violations.append(f"Invalid route durations: {invalid}")
    return violations


def load_travel_times(trip_id: str) -> dict[str, int]:
    path = _path(trip_id)
    if not path.exists():
        return {}
    return {str(key): int(value) for key, value in json.loads(path.read_text()).items()}


def save_travel_times(
    trip_id: str,
    travel_times: dict[str, int],
    *,
    source_places: list[Place] | None = None,
) -> None:
    path = _path(trip_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(travel_times, indent=2, sort_keys=True))
    if source_places is not None:
        _metadata_path(trip_id).write_text(
            json.dumps(
                {
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "source_fingerprint": route_source_fingerprint(source_places),
                },
                indent=2,
            )
        )


def travel_times_are_fresh(
    trip_id: str,
    source_places: list[Place],
    *,
    max_age: timedelta = timedelta(days=7),
) -> bool:
    path = _metadata_path(trip_id)
    if not path.exists() or not load_travel_times(trip_id):
        return False
    try:
        metadata = json.loads(path.read_text())
        created_at = datetime.fromisoformat(metadata["created_at"])
        fingerprint = metadata["source_fingerprint"]
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return False
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return (
        fingerprint == route_source_fingerprint(source_places)
        and datetime.now(timezone.utc) - created_at <= max_age
    )
