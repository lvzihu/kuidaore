from pathlib import Path

from core.models import BookingContactProfile

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_PROFILE_PATH = DATA_DIR / "private" / "booking-profile.json"


def _trip_profile_path(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "booking-contact.json"


def load_default_booking_profile() -> BookingContactProfile:
    if not DEFAULT_PROFILE_PATH.exists():
        return BookingContactProfile()
    return BookingContactProfile.model_validate_json(DEFAULT_PROFILE_PATH.read_text())


def save_default_booking_profile(profile: BookingContactProfile) -> None:
    DEFAULT_PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_PROFILE_PATH.write_text(profile.model_dump_json(indent=2))
    DEFAULT_PROFILE_PATH.chmod(0o600)


def initialize_trip_booking_profile(trip_id: str) -> BookingContactProfile:
    path = _trip_profile_path(trip_id)
    if path.exists():
        return BookingContactProfile.model_validate_json(path.read_text())
    profile = load_default_booking_profile()
    save_trip_booking_profile(trip_id, profile)
    return profile


def load_trip_booking_profile(trip_id: str) -> BookingContactProfile:
    path = _trip_profile_path(trip_id)
    if not path.exists():
        return initialize_trip_booking_profile(trip_id)
    return BookingContactProfile.model_validate_json(path.read_text())


def save_trip_booking_profile(trip_id: str, profile: BookingContactProfile) -> None:
    path = _trip_profile_path(trip_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(profile.model_dump_json(indent=2))
    path.chmod(0o600)


def booking_profile_status(trip_id: str) -> dict[str, bool]:
    profile = load_trip_booking_profile(trip_id)
    return {
        "complete": profile.complete,
        "has_name": bool(profile.first_name.strip() and profile.last_name.strip()),
        "has_kana": bool(
            profile.first_name_kana.strip() and profile.last_name_kana.strip()
        ),
        "has_phone": bool(profile.phone.strip()),
        "has_japanese_phone": bool(profile.japanese_phone.strip()),
        "has_email": bool(profile.email.strip()),
        "has_latin_name": bool(
            profile.first_name_latin.strip() and profile.last_name_latin.strip()
        ),
        "has_residence": bool(profile.residence_country.strip()),
        "has_language": bool(profile.preferred_language.strip()),
        "has_address": bool(
            profile.postal_code.strip()
            and profile.city.strip()
            and profile.address_line.strip()
        ),
        "tabelog_ready": profile.complete,
        # Hot Pepper's validated guest request form requires the same reusable
        # contact set as `complete`: name, kana, phone, and email. It does not
        # require a postal address or residence country.
        "hotpepper_ready": profile.complete,
        # The current English OMAKASE signup requires real first/last name,
        # phone, email, residence area, and language. Its separate Latin-name
        # inputs are explicitly optional, and kana is not requested.
        "omakase_ready": bool(
            profile.first_name.strip()
            and profile.last_name.strip()
            and profile.phone.strip()
            and profile.email.strip()
            and profile.residence_country.strip()
            and profile.preferred_language.strip()
        ),
    }
