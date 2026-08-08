from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from core.booking_profile_store import save_trip_booking_profile
from core.booking_store import save_booking_run
from core.decision_log import record_decision
from core.models import (
    BookingContactProfile,
    BookingRun,
    BookingTask,
    CuratedPlan,
    ItineraryPlan,
    ItineraryVisit,
    Place,
    PriceMixTier,
    Trip,
)
from core.place_cache import save_places
from core.planner_store import approve_planner_proposal, save_planner_proposal
from core.proposal_store import approve_proposal, save_proposal
from core.routes_store import save_travel_times
from core.run_history import observed_run
from core.trip_store import load_trip, save_trip


DEMO_TRIP_ID = "demo-v1"


def is_demo_trip(trip_id: str) -> bool:
    return trip_id == DEMO_TRIP_ID


def _next_monday(start: date) -> date:
    candidate = start + timedelta(days=14)
    return candidate + timedelta(days=(7 - candidate.weekday()) % 7)


def _place(
    key: str,
    name: str,
    category: str,
    price_level: int,
    lat: float,
    lng: float,
    *,
    pinned: bool = False,
) -> Place:
    return Place(
        id=f"demo-{key}",
        name=name,
        category=category,
        address="Sample address, Tokyo, Japan",
        price_level=price_level,
        hours={
            day: ["09:00-23:00"]
            for day in (
                "monday", "tuesday", "wednesday", "thursday",
                "friday", "saturday", "sunday",
            )
        },
        lat=lat,
        lng=lng,
        pinned=pinned,
        notes="Sanitized V1 demonstration place; not a real reservation target.",
    )


def seed_demo_trip() -> Trip:
    """Create an idempotent, entirely fictional dashboard walkthrough."""
    try:
        return load_trip(DEMO_TRIP_ID)
    except FileNotFoundError:
        pass

    start = _next_monday(date.today())
    trip = Trip(
        id=DEMO_TRIP_ID,
        created_at=datetime.now(timezone.utc).isoformat(),
        start_date=start,
        end_date=start + timedelta(days=3),
        area="Tokyo · Demo",
        staying_at="Shinjuku (sample)",
        party_size=2,
        price_mix=[
            PriceMixTier(label="cheap", count=1, max_price_level=1),
            PriceMixTier(label="splurge", count=1, min_price_level=4),
            PriceMixTier(label="flexible", count=3),
        ],
    )
    save_trip(trip)
    save_trip_booking_profile(DEMO_TRIP_ID, BookingContactProfile())

    places = [
        _place("ramen", "Kumo Ramen Lab", "Ramen restaurant", 1, 35.6902, 139.7004, pinned=True),
        _place("sushi", "Aoi Sushi Counter", "Sushi restaurant", 4, 35.6762, 139.7633),
        _place("kissaten", "Mori Kissaten", "Coffee shop", 2, 35.7123, 139.7772),
        _place("yakitori", "Lantern Yakitori", "Yakitori restaurant", 3, 35.6582, 139.7016),
        _place("wagashi", "Tsuki Wagashi Studio", "Japanese sweets restaurant", 2, 35.7147, 139.7967),
        _place("udon", "Riverstone Udon", "Udon noodle restaurant", 1, 35.6810, 139.7670),
        _place("tempura", "Hana Tempura", "Tempura restaurant", 3, 35.6654, 139.7707),
        _place("curry", "Komorebi Curry", "Japanese curry restaurant", 2, 35.7035, 139.5795),
    ]
    save_places(DEMO_TRIP_ID, places)

    selected = places[:5]
    with observed_run(DEMO_TRIP_ID, "curator", "demo_proposal"):
        save_proposal(
            DEMO_TRIP_ID,
            CuratedPlan(
                place_ids=[place.id for place in selected],
                rationale="A fictional five-stop sample spanning noodles, sushi, café, yakitori, and sweets.",
            ),
        )
    approve_proposal(DEMO_TRIP_ID)

    routes = {
        f"{origin.id}->{destination.id}": 18
        for origin in selected
        for destination in selected
        if origin.id != destination.id
    }
    save_travel_times(DEMO_TRIP_ID, routes, source_places=selected)

    visits = [
        ItineraryVisit(place_id=selected[0].id, date=start, start_time=time(11), end_time=time(12)),
        ItineraryVisit(place_id=selected[1].id, date=start, start_time=time(13), end_time=time(14, 30)),
        ItineraryVisit(place_id=selected[2].id, date=start + timedelta(days=1), start_time=time(11), end_time=time(12)),
        ItineraryVisit(place_id=selected[3].id, date=start + timedelta(days=1), start_time=time(18), end_time=time(19, 30)),
        ItineraryVisit(place_id=selected[4].id, date=start + timedelta(days=2), start_time=time(15), end_time=time(16)),
    ]
    with observed_run(DEMO_TRIP_ID, "planner", "demo_sequence"):
        save_planner_proposal(
            DEMO_TRIP_ID,
            ItineraryPlan(
                visits=visits,
                rationale="A sample schedule with comfortable transit buffers and varied meal moments.",
            ),
        )
    approve_planner_proposal(DEMO_TRIP_ID)

    tasks = [
        BookingTask(
            place_id=selected[0].id, date=visits[0].date, start_time=visits[0].start_time,
            party_size=2, status="not_required", booking_method="Walk-in (demo)",
            note="No reservation required in this fictional scenario.",
        ),
        BookingTask(
            place_id=selected[1].id, date=visits[1].date, start_time=visits[1].start_time,
            party_size=2, status="ready", booking_method="Online reservation (demo)",
            reservation_url="https://example.com/kuidaore-demo", availability="available",
            required_fields=["name", "phone", "email"],
            selected_course_name="Sample seasonal course",
            selected_course_price_per_person=12000,
            available_slots=[
                {"date": visits[1].date, "start_time": visits[1].start_time, "min_party_size": 2, "max_party_size": 4},
                {"date": start + timedelta(days=2), "start_time": "18:30", "min_party_size": 2, "max_party_size": 2},
            ],
            blockers=["Demo evidence only; external actions are disabled."],
        ),
        BookingTask(
            place_id=selected[2].id, date=visits[2].date, start_time=visits[2].start_time,
            party_size=2, status="not_required", booking_method="Walk-in café (demo)",
        ),
        BookingTask(
            place_id=selected[3].id, date=visits[3].date, start_time=visits[3].start_time,
            party_size=2, status="needs_user", booking_method="Phone reservation (demo)",
            note="Illustrates a user handoff without exposing a real phone number.",
        ),
        BookingTask(
            place_id=selected[4].id, date=visits[4].date, start_time=visits[4].start_time,
            party_size=2, status="not_required", booking_method="Retail visit (demo)",
        ),
    ]
    with observed_run(DEMO_TRIP_ID, "booker", "demo_discovery"):
        save_booking_run(
            BookingRun(
                trip_id=DEMO_TRIP_ID,
                created_at=datetime.now(timezone.utc).isoformat(),
                status="discovered",
                tasks=tasks,
            )
        )

    record_decision(
        DEMO_TRIP_ID,
        component="demo",
        decision="Keep the public walkthrough fictional and read-only.",
        rationale="A clone should demonstrate the full product structure without keys, PII, provider access, or external side effects.",
        reversible=True,
        rollback="Create a personal trip and connect the user's own services.",
        status="demo_only",
    )
    return trip
