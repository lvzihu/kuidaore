from __future__ import annotations

import hashlib
import re
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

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


class Trip(BaseModel):
    id: str
    created_at: str
    start_date: date
    end_date: date
    area: str = "Tokyo"
    staying_at: str | None = None
    price_mix: list[PriceMixTier] = Field(default_factory=list)
    pinned_place_ids: list[str] = Field(default_factory=list)
    itinerary: list | None = None  # future — Planner output
    bookings: list | None = None  # future — Booker output


class Settings(BaseModel):
    list_name: str = "Food"
    default_price_mix: list[PriceMixTier] = Field(default_factory=list)
    taste_preferences: list[str] = Field(default_factory=list)
    pace: Literal["relaxed", "moderate", "packed"] = "moderate"
