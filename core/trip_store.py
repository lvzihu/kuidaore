import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from core.models import PriceMixTier, Trip

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
TRIPS_DIR = DATA_DIR / "trips"


def _trip_path(trip_id: str) -> Path:
    return TRIPS_DIR / trip_id / "trip.json"


def create_trip(
    start_date: date,
    end_date: date,
    area: str = "Tokyo",
    staying_at: str | None = None,
    party_size: int = 2,
) -> Trip:
    trip = Trip(
        id=str(uuid.uuid4()),
        created_at=datetime.now(timezone.utc).isoformat(),
        start_date=start_date,
        end_date=end_date,
        area=area,
        staying_at=staying_at,
        party_size=party_size,
    )
    save_trip(trip)
    from core.booking_profile_store import initialize_trip_booking_profile

    initialize_trip_booking_profile(trip.id)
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


def set_price_mix(trip_id: str, tiers: list[PriceMixTier]) -> Trip:
    trip = load_trip(trip_id).model_copy(update={"price_mix": tiers})
    save_trip(trip)
    return trip


def set_party_size(trip_id: str, party_size: int) -> Trip:
    if party_size < 1:
        raise ValueError("Party size must be at least 1.")
    trip = load_trip(trip_id).model_copy(update={"party_size": party_size})
    save_trip(trip)
    return trip


def update_trip(trip_id: str, **changes) -> Trip:
    trip = load_trip(trip_id).model_copy(update=changes)
    trip = Trip.model_validate(trip.model_dump())
    if trip.end_date < trip.start_date:
        raise ValueError("Trip end date must be on or after its start date.")
    save_trip(trip)
    return trip
