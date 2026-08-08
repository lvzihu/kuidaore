from __future__ import annotations

from core.booking_profile_store import (
    booking_profile_status,
    load_default_booking_profile,
    load_trip_booking_profile,
    save_default_booking_profile,
    save_trip_booking_profile,
)
from core.models import BookingContactProfile


def profile_for_editor(trip_id: str) -> dict:
    """Local-dashboard-only payload. Never include this in agent/run logs."""
    profile = load_trip_booking_profile(trip_id)
    return profile.model_dump()


def save_profile_from_dashboard(
    trip_id: str,
    payload: dict,
    *,
    remember_as_default: bool,
) -> dict[str, bool]:
    profile = BookingContactProfile.model_validate(payload)
    save_trip_booking_profile(trip_id, profile)
    if remember_as_default:
        save_default_booking_profile(profile)
    return booking_profile_status(trip_id)


def default_profile_exists() -> bool:
    return load_default_booking_profile().complete
