import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from core.models import Trip

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
TRIPS_DIR = DATA_DIR / "trips"


def _trip_path(trip_id: str) -> Path:
    return TRIPS_DIR / trip_id / "trip.json"


def create_trip(
    start_date: date,
    end_date: date,
    area: str = "Tokyo",
    staying_at: str | None = None,
) -> Trip:
    trip = Trip(
        id=str(uuid.uuid4()),
        created_at=datetime.now(timezone.utc).isoformat(),
        start_date=start_date,
        end_date=end_date,
        area=area,
        staying_at=staying_at,
    )
    save_trip(trip)
    return trip


def save_trip(trip: Trip) -> None:
    path = _trip_path(trip.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(trip.model_dump_json(indent=2))


def load_trip(trip_id: str) -> Trip:
    path = _trip_path(trip_id)
    if not path.exists():
        raise FileNotFoundError(f"No trip found with id {trip_id}")
    return Trip.model_validate_json(path.read_text())


def list_trips() -> list[Trip]:
    if not TRIPS_DIR.exists():
        return []
    trips = []
    for trip_dir in sorted(TRIPS_DIR.iterdir()):
        path = trip_dir / "trip.json"
        if path.exists():
            trips.append(Trip.model_validate_json(path.read_text()))
    return trips
