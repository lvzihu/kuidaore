from __future__ import annotations

from dataclasses import asdict

from core.booking_store import load_booking_run
from core.place_cache import load_places
from core.planner_store import load_planner_proposal
from core.proposal_store import load_proposal
from core.proposal_store import load_proposal_versions
from core.routes_store import load_travel_times
from core.trip_store import load_trip
from core.booking_profile_store import booking_profile_status
from core.run_history import load_run_history
from core.decision_log import load_decisions
from core.settings_store import load_settings
from ingestion.curate_japan_list import curation_status
from core.demo_seed import is_demo_trip


def _optional(loader, trip_id: str):
    try:
        return loader(trip_id)
    except FileNotFoundError:
        return None


def _availability_display(task) -> list[str]:
    display = []
    for slot in task.available_slots[:6]:
        party_range = ""
        if slot.min_party_size and slot.max_party_size:
            party_range = f" · {slot.min_party_size}-{slot.max_party_size} guests"
        display.append(
            f"Available: {slot.date.isoformat()} at "
            f"{slot.start_time.strftime('%H:%M')}{party_range}"
        )
    if task.next_release:
        display.append(f"Next release: {task.next_release}")
    if task.booking_window_end:
        display.append(f"Current booking window ends {task.booking_window_end.isoformat()}")
    return display


def _selection_versions_with_changes(trip_id: str, by_id: dict) -> list[dict]:
    versions = load_proposal_versions(trip_id)
    prior: set[str] = set()
    enriched = []
    for version in versions:
        current = set(version["plan"]["place_ids"])
        added = sorted(current - prior)
        removed = sorted(prior - current)
        enriched.append(
            {
                **version,
                "changes": {
                    "added": [
                        {"place_id": item, "name": by_id[item].name}
                        for item in added if item in by_id
                    ],
                    "removed": [
                        {"place_id": item, "name": by_id[item].name}
                        for item in removed if item in by_id
                    ],
                },
            }
        )
        prior = current
    return enriched


def build_dashboard_snapshot(trip_id: str) -> dict:
    trip = load_trip(trip_id)
    places = load_places(trip_id)
    by_id = {place.id: place for place in places}
    curator = _optional(load_proposal, trip_id)
    planner = _optional(load_planner_proposal, trip_id)
    booking = _optional(load_booking_run, trip_id)
    routes = load_travel_times(trip_id)
    list_curation = curation_status(destination_list=load_settings().list_name)

    selection = []
    if curator:
        selection = [
            {
                "place_id": place_id,
                "name": by_id[place_id].name,
                "category": by_id[place_id].category,
                "price_level": by_id[place_id].price_level,
            }
            for place_id in curator.plan.place_ids
        ]

    itinerary = []
    if planner:
        itinerary = [
            {
                **visit.model_dump(mode="json"),
                "name": by_id[visit.place_id].name,
                "category": by_id[visit.place_id].category,
                "lat": by_id[visit.place_id].lat,
                "lng": by_id[visit.place_id].lng,
                "maps_url": by_id[visit.place_id].maps_url,
            }
            for visit in planner.plan.visits
        ]

    bookings = []
    if booking:
        for task in booking.tasks:
            availability_display = _availability_display(task)
            bookings.append(
                {
                    **task.model_dump(mode="json"),
                    "name": by_id[task.place_id].name,
                    # The current dashboard already renders this field below
                    # each booking action. Keep hard blockers first and append
                    # read-only availability evidence for immediate visibility.
                    "blockers": [*task.blockers, *availability_display],
                }
            )

    return {
        "trip": trip.model_dump(mode="json"),
        "summary": {
            "demo_mode": is_demo_trip(trip_id),
            "cached_places": len(places),
            "selected_places": len(selection),
            "scheduled_visits": len(itinerary),
            "route_pairs": len(routes),
            "booking_tasks": len(bookings),
            "booking_profile": booking_profile_status(trip_id),
            "list_curation": asdict(list_curation),
        },
        "agents": {
            "ingestion": "complete" if places else "not_started",
            "curator": curator.status if curator else "not_started",
            "planner": planner.status if planner else "not_started",
            "booker": booking.status if booking else "not_started",
        },
        "selection": selection,
        "selection_versions": _selection_versions_with_changes(trip_id, by_id),
        "itinerary": itinerary,
        "bookings": bookings,
        "warnings": {
            "curator": curator.plan.warnings if curator else [],
            "planner": planner.plan.warnings if planner else [],
        },
        "run_history": load_run_history(trip_id),
        "decisions": load_decisions(trip_id),
    }
