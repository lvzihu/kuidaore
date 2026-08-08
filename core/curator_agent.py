from __future__ import annotations

import json

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, TextBlock, query

from core.agents_config import load_model, load_prompt
from core.curation import InvalidCuratorPlan, validate_curated_plan
from core.models import CuratedPlan, Place, PriceMixTier
from core.place_cache import load_places
from core.proposal_store import save_proposal
from core.settings_store import load_settings
from core.trip_store import load_trip
from core.defaults import default_price_mix


def _json_object(text: str) -> dict:
    start = text.find("{")
    if start == -1:
        raise ValueError("Curator response did not contain JSON.")
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start : index + 1])
    raise ValueError("Curator response contained incomplete JSON.")


def curator_payload(
    places: list[Place], tiers: list[PriceMixTier], preferences: list[str], pace: str
) -> dict:
    return {
        "places": [p.model_dump(mode="json") for p in places],
        "price_mix": [tier.model_dump(mode="json") for tier in tiers],
        "taste_preferences": preferences,
        "pace": pace,
    }


async def propose_curated_plan(trip_id: str, feedback: str | None = None) -> CuratedPlan:
    trip = load_trip(trip_id)
    settings = load_settings()
    places = load_places(trip_id)
    tiers = trip.price_mix or settings.default_price_mix or default_price_mix()
    if not places:
        raise ValueError("This trip has no cached places. Run ingestion first.")
    if not tiers:
        raise ValueError("No price mix is configured for this trip or in Settings.")

    payload = curator_payload(places, tiers, settings.taste_preferences, settings.pace)
    correction = ""
    last_error: Exception | None = None
    for _ in range(3):
        prompt = (
            "Select places using the following JSON input. Return ONLY a JSON object with "
            "keys place_ids (array), rationale (string), and warnings (array of strings).\n"
            + json.dumps(payload, ensure_ascii=False)
        )
        if feedback:
            prompt += f"\nUser feedback that must be honored: {feedback}"
        if correction:
            prompt += f"\nYour prior proposal was invalid. Correct this exact problem: {correction}"
        options = ClaudeAgentOptions(
            model=load_model("curator"),
            system_prompt=load_prompt("curator"),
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
            plan = CuratedPlan.model_validate(_json_object(response))
            validate_curated_plan(plan, places, tiers)
            save_proposal(trip_id, plan)
            return plan
        except (ValueError, InvalidCuratorPlan) as error:
            last_error = error
            correction = str(error)
    raise RuntimeError(f"Curator failed validation after 3 attempts: {last_error}")
