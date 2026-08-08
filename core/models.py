from __future__ import annotations

import hashlib
import re
from datetime import date, time
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

_CID_RE = re.compile(r"!1s(0x[0-9a-f]+:0x[0-9a-f]+)")


def derive_place_id(maps_url: str | None, name: str) -> str:
    """Stable across re-ingestion: same physical place -> same id, so pins survive.

    Prefers the Google Maps CID embedded in an expanded place URL
    (`!1s0x...:0x...`), which is globally stable per place. Falls back to a
    hash of the URL's scheme+host+path (query/viewport stripped) when no CID
    is present. When there's no URL at all — Google's built-in system lists
    (e.g. "Starred places") render entries as buttons with no `<a href>`,
    confirmed on a live run — falls back further to hashing the normalized
    name, since that's the only stable-ish signal available.
    """
    if maps_url:
        cid_match = _CID_RE.search(maps_url)
        if cid_match:
            return cid_match.group(1)
        parts = urlsplit(maps_url)
        normalized = f"{parts.scheme}://{parts.netloc}{parts.path}".lower()
        return hashlib.sha1(normalized.encode()).hexdigest()
    return hashlib.sha1(f"name:{name.strip().lower()}".encode()).hexdigest()


class Place(BaseModel):
    id: str
    name: str
    maps_url: str | None = None  # None for system lists with no per-entry link (see derive_place_id)
    address: str | None = None
    price_level: int | None = None  # Google-style 1-4; filled by future enrichment
    category: str | None = None
    notes: str | None = None
    hours: dict | None = None  # filled by future enrichment
    lat: float | None = None  # filled by future enrichment
    lng: float | None = None  # filled by future enrichment
    pinned: bool = False
    source: Literal["google_maps_saved_list"] = "google_maps_saved_list"

    @classmethod
    def from_scraped(
        cls,
        name: str,
        maps_url: str | None = None,
        category: str | None = None,
        notes: str | None = None,
    ) -> "Place":
        return cls(
            id=derive_place_id(maps_url, name),
            name=name,
            maps_url=maps_url,
            category=category,
            notes=notes,
        )


class PriceMixTier(BaseModel):
    label: str  # e.g. "splurge", "cheap", "flexible"
    count: int
    min_price_level: int | None = None
    max_price_level: int | None = None


class CuratedPlan(BaseModel):
    place_ids: list[str]
    rationale: str
    warnings: list[str] = Field(default_factory=list)


class CuratorProposal(BaseModel):
    trip_id: str
    created_at: str
    status: Literal["proposed", "approved"] = "proposed"
    plan: CuratedPlan


class ItineraryVisit(BaseModel):
    place_id: str
    date: date
    start_time: time
    end_time: time


class ItineraryPlan(BaseModel):
    visits: list[ItineraryVisit]
    rationale: str
    warnings: list[str] = Field(default_factory=list)


class PlannerProposal(BaseModel):
    trip_id: str
    created_at: str
    status: Literal["proposed", "approved"] = "proposed"
    plan: ItineraryPlan


class BookingAvailabilitySlot(BaseModel):
    date: date
    start_time: time
    min_party_size: int | None = Field(default=None, ge=1)
    max_party_size: int | None = Field(default=None, ge=1)


class BookingTask(BaseModel):
    place_id: str
    date: date
    start_time: time
    party_size: int = Field(ge=1)
    status: Literal[
        "pending", "ready", "not_required", "needs_user", "booked", "failed", "canceled"
    ] = "pending"
    booking_method: str | None = None
    reservation_url: str | None = None
    staging_url: str | None = None
    confirmation_reference: str | None = None
    note: str | None = None
    availability: Literal["unknown", "available", "unavailable", "not_open"] = "unknown"
    required_fields: list[str] = Field(default_factory=list)
    selected_course_name: str | None = None
    selected_course_price_per_person: int | None = None
    form_staged: bool = False
    requires_login: bool = False
    requires_payment: bool = False
    blockers: list[str] = Field(default_factory=list)
    available_slots: list[BookingAvailabilitySlot] = Field(default_factory=list)
    booking_window_end: date | None = None
    next_release: str | None = None
    management_url: str | None = None
    cancellation_reference: str | None = None


class BookingRun(BaseModel):
    trip_id: str
    created_at: str
    status: Literal[
        "prepared", "discovered", "in_progress", "needs_user", "completed", "failed"
    ] = "prepared"
    authorized_at: str | None = None
    tasks: list[BookingTask]


class BookingContactProfile(BaseModel):
    first_name: str = ""
    last_name: str = ""
    first_name_kana: str = ""
    last_name_kana: str = ""
    phone: str = ""
    japanese_phone: str = ""
    email: str = ""
    first_name_latin: str = ""
    last_name_latin: str = ""
    residence_country: str = ""
    preferred_language: str = "English"
    postal_code: str = ""
    prefecture: str = ""
    city: str = ""
    address_line: str = ""

    @field_validator(
        "first_name", "last_name", "first_name_kana", "last_name_kana",
        "first_name_latin", "last_name_latin", "residence_country",
        "preferred_language", "postal_code", "prefecture", "city", "address_line",
    )
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("phone", "japanese_phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        value = value.strip()
        if value and not re.fullmatch(r"[+0-9() .-]{7,25}", value):
            raise ValueError("Phone number contains unsupported characters.")
        return value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip()
        if value and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid email address.")
        return value

    @property
    def complete(self) -> bool:
        return all(
            value.strip()
            for value in (
                self.first_name,
                self.last_name,
                self.first_name_kana,
                self.last_name_kana,
                self.phone,
                self.email,
            )
        )


class Trip(BaseModel):
    id: str
    created_at: str
    start_date: date
    end_date: date
    area: str = "Tokyo"
    staying_at: str | None = None
    party_size: int = Field(default=2, ge=1)
    price_mix: list[PriceMixTier] = Field(default_factory=list)
    pinned_place_ids: list[str] = Field(default_factory=list)
    itinerary: list | None = None  # future — Planner output
    bookings: list | None = None  # future — Booker output


class Settings(BaseModel):
    list_name: str = "Japan List"
    default_price_mix: list[PriceMixTier] = Field(default_factory=list)
    taste_preferences: list[str] = Field(default_factory=list)
    pace: Literal["relaxed", "moderate", "packed"] = "moderate"
    booking_course_policy: Literal["cheapest"] = "cheapest"
