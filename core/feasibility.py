from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from core.models import ItineraryPlan, Place, Trip


class FeasibilityReport(BaseModel):
    passes: bool
    violations: list[str] = Field(default_factory=list)


def _minutes(start: datetime, end: datetime) -> int:
    return int((end - start).total_seconds() // 60)


def _open_for_visit(place: Place, visit) -> bool | None:
    """Hours format: {"monday": ["11:00-14:00", "17:00-22:00"]}.

    None means hours have not been enriched, so the validator reports missing
    data instead of pretending the visit is feasible.
    """
    if not place.hours:
        return None
    windows = place.hours.get(visit.date.strftime("%A").lower(), [])
    for window in windows:
        try:
            open_text, close_text = window.split("-", 1)
            open_time = datetime.strptime(open_text, "%H:%M").time()
            close_time = datetime.strptime(close_text, "%H:%M").time()
        except (ValueError, AttributeError):
            continue
        if open_time <= visit.start_time and visit.end_time <= close_time:
            return True
    return False


def check_itinerary(
    plan: ItineraryPlan,
    trip: Trip,
    selected_places: list[Place],
    travel_minutes: dict[str, int],
) -> FeasibilityReport:
    by_id = {place.id: place for place in selected_places}
    expected = set(by_id)
    actual = [visit.place_id for visit in plan.visits]
    violations: list[str] = []
    if len(actual) != len(set(actual)):
        violations.append("Itinerary contains a place more than once.")
    missing = sorted(expected - set(actual))
    added = sorted(set(actual) - expected)
    if missing:
        violations.append(f"Planner omitted selected place IDs: {missing}")
    if added:
        violations.append(f"Planner added unselected place IDs: {added}")

    valid_visits = []
    for visit in plan.visits:
        if not trip.start_date <= visit.date <= trip.end_date:
            violations.append(f"{visit.place_id} is scheduled outside the trip dates.")
        if visit.end_time <= visit.start_time:
            violations.append(f"{visit.place_id} has a non-positive visit duration.")
        place = by_id.get(visit.place_id)
        if place:
            open_state = _open_for_visit(place, visit)
            if open_state is None:
                violations.append(f"{place.name} has no opening-hours data.")
            elif not open_state:
                violations.append(f"{place.name} is closed during its scheduled visit.")
            valid_visits.append(visit)

    by_day: dict = {}
    for visit in valid_visits:
        by_day.setdefault(visit.date, []).append(visit)
    for day_visits in by_day.values():
        day_visits.sort(key=lambda visit: visit.start_time)
        for previous, current in zip(day_visits, day_visits[1:]):
            previous_end = datetime.combine(previous.date, previous.end_time)
            current_start = datetime.combine(current.date, current.start_time)
            gap = _minutes(previous_end, current_start)
            route_key = f"{previous.place_id}->{current.place_id}"
            required = travel_minutes.get(route_key)
            if required is None:
                violations.append(f"Missing travel time for {route_key}.")
            elif required < 0:
                violations.append(f"Travel time for {route_key} cannot be negative.")
            elif gap < required:
                violations.append(
                    f"Only {gap} minutes between {previous.place_id} and "
                    f"{current.place_id}; travel requires {required}."
                )
    return FeasibilityReport(passes=not violations, violations=violations)
