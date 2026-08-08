from __future__ import annotations

import json

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, TextBlock, query

from core.agents_config import load_model, load_prompt
from core.curator_agent import _json_object
from core.feasibility import check_itinerary
from core.models import ItineraryPlan
from core.place_cache import load_places
from core.planner_store import save_planner_proposal
from core.proposal_store import load_proposal
from core.routes_store import (
    load_travel_times,
    route_matrix_violations,
    travel_times_are_fresh,
)
from core.settings_store import load_settings
from core.trip_store import load_trip


async def propose_itinerary(trip_id: str) -> ItineraryPlan:
    trip = load_trip(trip_id)
    proposal = load_proposal(trip_id)
    if proposal.status != "approved":
        raise ValueError("The Curator proposal must be approved before planning.")
    places_by_id = {place.id: place for place in load_places(trip_id)}
    selected = [places_by_id[place_id] for place_id in proposal.plan.place_ids]
    missing_hours = [place.name for place in selected if not place.hours]
    if missing_hours:
        raise ValueError(f"Opening-hours enrichment is missing for: {missing_hours}")
    travel_times = load_travel_times(trip_id)
    if len(selected) > 1 and not travel_times:
        raise ValueError("Travel-time enrichment is missing for this trip.")
    if len(selected) > 1 and not travel_times_are_fresh(trip_id, selected):
        raise ValueError("Travel-time enrichment is stale for this selection; recalculate routes.")
    route_violations = route_matrix_violations(selected, travel_times)
    if route_violations:
        raise ValueError("Travel-time enrichment is invalid: " + "; ".join(route_violations))

    settings = load_settings()
    payload = {
        "trip": trip.model_dump(mode="json"),
        "pace": settings.pace,
        "selected_places": [place.model_dump(mode="json") for place in selected],
        "travel_minutes": travel_times,
    }
    correction = ""
    last_violations: list[str] = []
    for _ in range(3):
        prompt = (
            "Sequence the fixed selection in this JSON. Return ONLY a JSON object with "
            "visits, rationale, and warnings. Every visit needs place_id, date, "
            "start_time, and end_time.\n"
            + json.dumps(payload, ensure_ascii=False)
        )
        if correction:
            prompt += f"\nFix every deterministic feasibility error: {correction}"
        options = ClaudeAgentOptions(
            model=load_model("planner"),
            system_prompt=load_prompt("planner"),
            tools=[],
            max_turns=1,
        )
        response = ""
        async for message in query(prompt=prompt, options=options):
            if isinstance(message, AssistantMessage):
                response += "".join(
                    block.text for block in message.content if isinstance(block, TextBlock)
                )
        try:
            plan = ItineraryPlan.model_validate(_json_object(response))
        except ValueError as error:
            correction = str(error)
            continue
        report = check_itinerary(plan, trip, selected, travel_times)
        if report.passes:
            save_planner_proposal(trip_id, plan)
            return plan
        last_violations = report.violations
        correction = " ".join(report.violations)
    raise RuntimeError(f"Planner failed feasibility after 3 attempts: {last_violations}")
