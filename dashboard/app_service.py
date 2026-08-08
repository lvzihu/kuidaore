from __future__ import annotations

from datetime import date, datetime, time

from core.agents_config import (
    EDITABLE_AGENTS,
    load_model,
    load_prompt,
    load_prompt_versions,
    rollback_prompt,
    save_model,
    save_prompt,
)
from core.budget import check_price_mix
from core.curation import selection_variety
from core.booking_store import (
    archive_booking_run,
    load_booking_run,
    restore_archived_booking_run,
)
from core.dashboard_snapshot import build_dashboard_snapshot
from core.feasibility import check_itinerary
from core.models import ItineraryPlan, PriceMixTier, Settings
from core.place_cache import load_places, save_places, set_pinned
from core.planner_store import (
    approve_planner_proposal,
    load_planner_proposal,
    load_planner_proposal_versions,
    save_planner_proposal,
)
from core.proposal_store import approve_proposal, load_proposal
from core.routes_store import load_travel_times, travel_times_are_fresh
from core.run_history import load_run_history
from core.settings_store import load_settings, save_settings
from core.trip_store import create_trip, list_trips, load_trip, update_trip
from core.defaults import default_price_mix
from core.eval_store import (
    load_eval_cases,
    load_eval_history,
    prompt_fingerprint,
    save_eval_result,
)
from core.decision_log import record_decision
from ingestion.filters import is_food_category


def trip_index() -> list[dict]:
    return [
        {
            **trip.model_dump(mode="json"),
            "cached_places": len(load_places(trip.id)),
        }
        for trip in sorted(list_trips(), key=lambda item: item.created_at, reverse=True)
    ]


def create_trip_from_dashboard(payload: dict) -> dict:
    existing_trips = list_trips()
    trip = create_trip(
        start_date=date.fromisoformat(payload["start_date"]),
        end_date=date.fromisoformat(payload["end_date"]),
        area=payload.get("area", "Tokyo"),
        staying_at=payload.get("staying_at") or None,
        party_size=int(payload.get("party_size", 2)),
    )
    defaults = load_settings().default_price_mix or default_price_mix()
    trip = update_trip(trip.id, price_mix=defaults)
    source = next(
        (item for item in sorted(existing_trips, key=lambda trip: trip.created_at, reverse=True) if load_places(item.id)),
        None,
    )
    if source:
        save_places(
            trip.id,
            [place.model_copy(update={"pinned": False}) for place in load_places(source.id)],
        )
    return trip.model_dump(mode="json")


def update_trip_from_dashboard(trip_id: str, payload: dict) -> dict:
    allowed = {"start_date", "end_date", "area", "staying_at", "party_size"}
    changes = {key: value for key, value in payload.items() if key in allowed}
    for key in ("start_date", "end_date"):
        if key in changes:
            changes[key] = date.fromisoformat(changes[key])
    if "party_size" in changes:
        changes["party_size"] = int(changes["party_size"])
    if "price_mix" in payload:
        changes["price_mix"] = [PriceMixTier.model_validate(item) for item in payload["price_mix"]]
    return update_trip(trip_id, **changes).model_dump(mode="json")


def settings_for_dashboard() -> dict:
    return load_settings().model_dump(mode="json")


def save_settings_from_dashboard(payload: dict) -> dict:
    # Starred places was used only to bootstrap the curated source once.
    # Normal trip runs always ingest the user's maintained Japan List.
    settings = Settings.model_validate({**payload, "list_name": "Japan List"})
    save_settings(settings)
    return settings.model_dump(mode="json")


def places_for_dashboard(trip_id: str) -> list[dict]:
    return [place.model_dump(mode="json") for place in load_places(trip_id)]


def pin_from_dashboard(trip_id: str, place_id: str, pinned: bool) -> dict:
    return set_pinned(trip_id, place_id, pinned).model_dump(mode="json")


def approve_selection(trip_id: str) -> dict:
    return approve_proposal(trip_id).model_dump(mode="json")


def approve_itinerary(trip_id: str) -> dict:
    return approve_planner_proposal(trip_id).model_dump(mode="json")


def revise_itinerary_from_dashboard(trip_id: str, payload: dict) -> dict:
    """Save a user-edited Planner proposal after deterministic validation.

    Editing is intentionally limited to the pre-approval phase. Once booking
    tasks exist, changing dates or times would make the booking queue stale and
    is therefore refused instead of being silently propagated.
    """
    try:
        load_booking_run(trip_id)
    except FileNotFoundError:
        pass
    else:
        raise ValueError(
            "The schedule is locked because booking preparation has started. "
            "Finish or discard that booking run before changing dates or times."
        )

    selection = load_proposal(trip_id)
    if selection.status != "approved":
        raise ValueError("Approve the restaurant selection before editing the schedule.")

    current = load_planner_proposal(trip_id)
    if current.status == "approved":
        raise ValueError("The itinerary is already approved and cannot be edited in place.")

    plan = ItineraryPlan.model_validate(
        {
            "visits": payload.get("visits", []),
            "rationale": payload.get("rationale") or "Schedule adjusted in the dashboard.",
            "warnings": payload.get("warnings", current.plan.warnings),
        }
    )
    trip = load_trip(trip_id)
    by_id = {place.id: place for place in load_places(trip_id)}
    selected = [by_id[place_id] for place_id in selection.plan.place_ids]
    travel_times = load_travel_times(trip_id)
    if len(selected) > 1 and not travel_times_are_fresh(trip_id, selected):
        raise ValueError("Transit routes are stale for this selection; rerun Planner first.")
    report = check_itinerary(plan, trip, selected, travel_times)
    if not report.passes:
        raise ValueError("Schedule is not feasible: " + "; ".join(report.violations))
    return save_planner_proposal(trip_id, plan).model_dump(mode="json")


def reschedule_booking_from_dashboard(
    trip_id: str, place_id: str, payload: dict
) -> dict:
    """Apply one provider-observed slot and invalidate stale booking authority.

    No provider is contacted. The active booking run is archived locally so
    GO_BOOK authorization and form state cannot silently carry onto a changed
    itinerary. The revised itinerary returns to `proposed` for human approval.
    """
    run = load_booking_run(trip_id)
    if any(task.status in {"booked", "canceled"} for task in run.tasks):
        raise ValueError(
            "A confirmed or canceled reservation exists; reschedule it with the "
            "provider before changing this itinerary."
        )
    if any(task.form_staged for task in run.tasks):
        raise ValueError(
            "A booking form is currently staged. Discard that staged run before "
            "changing the itinerary."
        )
    task = next((item for item in run.tasks if item.place_id == place_id), None)
    if task is None:
        raise ValueError(f"No booking task exists for place {place_id}.")

    requested_date = date.fromisoformat(payload["date"])
    requested_time = time.fromisoformat(payload["start_time"])
    slot = next(
        (
            item
            for item in task.available_slots
            if item.date == requested_date and item.start_time == requested_time
        ),
        None,
    )
    if slot is None:
        raise ValueError("Choose a slot that was returned by the provider inspection.")
    if slot.min_party_size and task.party_size < slot.min_party_size:
        raise ValueError("The selected slot does not accept this trip's party size.")
    if slot.max_party_size and task.party_size > slot.max_party_size:
        raise ValueError("The selected slot does not accept this trip's party size.")

    proposal = load_planner_proposal(trip_id)
    current_visit = next(
        (visit for visit in proposal.plan.visits if visit.place_id == place_id), None
    )
    if current_visit is None:
        raise ValueError(f"The itinerary has no visit for place {place_id}.")
    duration = datetime.combine(current_visit.date, current_visit.end_time) - datetime.combine(
        current_visit.date, current_visit.start_time
    )
    new_start = datetime.combine(requested_date, requested_time)
    new_end = new_start + duration
    if new_end.date() != requested_date:
        raise ValueError("The existing visit duration would cross midnight at this slot.")

    visits = [
        visit.model_copy(
            update={
                "date": requested_date,
                "start_time": requested_time,
                "end_time": new_end.time(),
            }
        )
        if visit.place_id == place_id
        else visit
        for visit in proposal.plan.visits
    ]
    plan = proposal.plan.model_copy(
        update={
            "visits": visits,
            "rationale": (
                f"{proposal.plan.rationale}\nRescheduled {place_id} to a "
                "provider-observed available slot."
            ),
        }
    )
    trip = load_trip(trip_id)
    by_id = {place.id: place for place in load_places(trip_id)}
    selected_ids = load_proposal(trip_id).plan.place_ids
    selected = [by_id[item] for item in selected_ids]
    travel_times = load_travel_times(trip_id)
    if len(selected) > 1 and not travel_times_are_fresh(trip_id, selected):
        raise ValueError("Transit routes are stale for this selection; rerun Planner first.")
    report = check_itinerary(plan, trip, selected, travel_times)
    if not report.passes:
        raise ValueError("Alternative slot is not feasible: " + "; ".join(report.violations))

    archived = archive_booking_run(
        trip_id,
        reason=(
            f"Itinerary rescheduled for {place_id} to "
            f"{requested_date.isoformat()} {requested_time.isoformat()}."
        ),
    )
    try:
        revised = save_planner_proposal(trip_id, plan)
    except Exception:
        restore_archived_booking_run(trip_id, archived)
        raise
    record_decision(
        trip_id,
        component="planner",
        decision=(
            f"Use provider-observed slot {requested_date.isoformat()} "
            f"{requested_time.strftime('%H:%M')} for {place_id}."
        ),
        rationale=(
            "The slot was returned by read-only inspection and passed trip-date, "
            "opening-hours, duration, and transit-gap validation."
        ),
        reversible=True,
        rollback=(
            f"Restore the prior Planner version from local history, approve it again, "
            f"and prepare a fresh booking run. The stale archived run is {archived.name}; "
            "its old authorization must not be reused."
        ),
        status="requires_reapproval",
    )
    return {
        "proposal": revised.model_dump(mode="json"),
        "archived_booking_run": archived.name,
        "planner_version": load_planner_proposal_versions(trip_id)[-1]["version"],
        "requires_reapproval": True,
    }


def agent_control_room() -> list[dict]:
    return [
        {
            "name": name,
            "model": load_model(name),
            "prompt": load_prompt(name),
            "prompt_fingerprint": prompt_fingerprint(name),
            "prompt_versions": load_prompt_versions(name),
            "eval_cases": load_eval_cases(name),
            "eval_history": load_eval_history(name, limit=12),
            "run_history": [
                item for item in load_run_history_all() if item["component"] == name
            ][-12:],
        }
        for name in EDITABLE_AGENTS
    ]


def load_run_history_all() -> list[dict]:
    history: list[dict] = []
    for trip in list_trips():
        history.extend(load_run_history(trip.id))
    return sorted(history, key=lambda item: item["timestamp"])


def save_agent(agent_name: str, payload: dict) -> dict:
    if "prompt" in payload:
        save_prompt(agent_name, payload["prompt"])
    if "model" in payload:
        save_model(agent_name, payload["model"])
    return {
        "name": agent_name,
        "model": load_model(agent_name),
        "prompt": load_prompt(agent_name),
        "prompt_fingerprint": prompt_fingerprint(agent_name),
        "prompt_versions": load_prompt_versions(agent_name),
        "eval_cases": load_eval_cases(agent_name),
        "eval_history": load_eval_history(agent_name, limit=12),
        "run_history": [
            item for item in load_run_history_all() if item["component"] == agent_name
        ][-12:],
    }


def rollback_agent_prompt(agent_name: str, fingerprint: str) -> dict:
    rollback_prompt(agent_name, fingerprint)
    return save_agent(agent_name, {})


def run_agent_evals(agent_name: str, trip_id: str) -> dict:
    if agent_name not in EDITABLE_AGENTS:
        raise ValueError(f"Unknown editable agent: {agent_name}")
    checks: list[dict] = []
    if agent_name == "curator":
        trip = load_trip(trip_id)
        proposal = load_proposal(trip_id)
        places = load_places(trip_id)
        selected_places = [place for place in places if place.id in proposal.plan.place_ids]
        report = check_price_mix(selected_places, trip.price_mix)
        selected = set(proposal.plan.place_ids)
        pinned = {place.id for place in places if place.pinned}
        variety = selection_variety(selected_places)
        checks = [
            {"name": "price mix", "passed": report.passes, "detail": "; ".join(report.violations) or "Configured tiers satisfied"},
            {"name": "must-includes", "passed": pinned <= selected, "detail": f"{len(pinned)} pinned places checked"},
            {"name": "unique selection", "passed": len(selected) == len(proposal.plan.place_ids), "detail": f"{len(selected)} unique places"},
            {
                "name": "cuisine-family variety",
                "passed": variety["distinct"] >= min(4, len(selected_places)),
                "detail": (
                    f"{variety['distinct']} distinct cuisine families; "
                    f"duplicates: {variety['duplicates'] or 'none'}"
                ),
            },
        ]
    elif agent_name == "planner":
        trip = load_trip(trip_id)
        plan = load_planner_proposal(trip_id).plan
        by_id = {place.id: place for place in load_places(trip_id)}
        selected_ids = load_proposal(trip_id).plan.place_ids
        report = check_itinerary(plan, trip, [by_id[item] for item in selected_ids], load_travel_times(trip_id))
        scheduled_ids = [visit.place_id for visit in plan.visits]
        checks = [
            {"name": "deterministic feasibility", "passed": report.passes, "detail": "; ".join(report.violations) or "No conflicts"},
            {"name": "complete membership", "passed": sorted(scheduled_ids) == sorted(selected_ids), "detail": f"{len(scheduled_ids)} visits for {len(selected_ids)} approved places"},
        ]
    elif agent_name == "booker":
        run = load_booking_run(trip_id)
        raw_history = str(load_run_history(trip_id)).lower()
        checks = [
            {"name": "discovery coverage", "passed": bool(run.tasks) and all(task.status != "pending" for task in run.tasks), "detail": f"{sum(task.status != 'pending' for task in run.tasks)}/{len(run.tasks)} tasks classified"},
            {"name": "ready URL", "passed": all(task.status != "ready" or bool(task.reservation_url and task.reservation_url.startswith(('http://', 'https://'))) for task in run.tasks), "detail": "Online-ready tasks require a reservation URL"},
            {"name": "confirmation evidence", "passed": all(task.status != "booked" or bool(task.confirmation_reference) for task in run.tasks), "detail": "Booked tasks require confirmation references"},
            {"name": "profile redaction", "passed": not any(field in raw_history for field in ("first_name", "last_name", "japanese_phone", "email")), "detail": "Operational history contains lifecycle metadata only"},
        ]
    else:
        places = load_places(trip_id)
        ids = [place.id for place in places]
        enriched = [place for place in places if place.address]
        checks = [
            {"name": "unique cache", "passed": len(ids) == len(set(ids)), "detail": f"{len(ids)} cached places"},
            {"name": "food only", "passed": bool(places) and all(is_food_category(place.category) for place in places), "detail": f"{sum(is_food_category(place.category) for place in places)}/{len(places)} food categories"},
            {
                "name": "Japan only",
                "passed": bool(enriched) and all(
                    place.lat is not None and place.lng is not None
                    and 24 <= place.lat <= 46 and 122 <= place.lng <= 154
                    for place in enriched
                ),
                "detail": f"{len(enriched)}/{len(places)} places passed JP-filtered enrichment and coordinate bounds",
            },
        ]
    artifact_provenance = next(
        (
            event
            for event in reversed(load_run_history(trip_id))
            if event.get("component") == agent_name
            and event.get("status") == "completed"
            and event.get("prompt_fingerprint")
        ),
        None,
    )
    return save_eval_result(
        agent_name, trip_id, checks, artifact_provenance=artifact_provenance
    )
