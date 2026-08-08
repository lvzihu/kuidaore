from __future__ import annotations

import json
from urllib.parse import urlencode

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, TextBlock, query

from core.agents_config import load_model, load_prompt
from core.place_cache import load_places
from core.proposal_store import load_proposal
from core.routes_store import load_travel_times, save_travel_times, travel_times_are_fresh
from ingestion.mcp_config import (
    chrome_devtools_mcp_server,
    cleanup_chrome_debug,
    require_chrome_debug,
)


def _json_object(text: str) -> dict:
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("Browser router response did not contain JSON.")


def _directions_url(origin, destination) -> str:
    query = urlencode(
        {
            "api": "1",
            "origin": f"{origin.lat},{origin.lng}",
            "destination": f"{destination.lat},{destination.lng}",
            "travelmode": "transit",
        }
    )
    return f"https://www.google.com/maps/dir/?{query}"


async def enrich_selected_routes_from_browser(trip_id: str) -> dict[str, int]:
    proposal = load_proposal(trip_id)
    if proposal.status != "approved":
        raise ValueError("Approve the Curator proposal before calculating routes.")
    by_id = {place.id: place for place in load_places(trip_id)}
    selected = [by_id[place_id] for place_id in proposal.plan.place_ids]
    for place in selected:
        if place.lat is None or place.lng is None:
            raise ValueError(f"{place.name} has no coordinates.")

    existing = load_travel_times(trip_id) if travel_times_are_fresh(trip_id, selected) else {}
    requests = []
    for origin in selected:
        for destination in selected:
            if origin.id == destination.id:
                continue
            key = f"{origin.id}->{destination.id}"
            if key in existing:
                continue
            requests.append(
                {
                    "key": key,
                    "origin": origin.name,
                    "destination": destination.name,
                    "url": _directions_url(origin, destination),
                }
            )

    try:
        require_chrome_debug()
        options = ClaudeAgentOptions(
            model=load_model("ingestion"),
            system_prompt=load_prompt("routes-browser"),
            mcp_servers={"chrome-devtools": chrome_devtools_mcp_server()},
            tools=[],
            strict_mcp_config=True,
            allowed_tools=[
                "mcp__chrome-devtools__navigate",
                "mcp__chrome-devtools__evaluate",
            ],
            disallowed_tools=["mcp__chrome-devtools__screenshot"],
            permission_mode="bypassPermissions",
            max_turns=120,
            max_buffer_size=10 * 1024 * 1024,
        )
        response_text = ""
        async for message in query(
            prompt=(
                "Collect every requested transit duration. Process all pairs "
                "and return the required JSON. Requests:\n"
                + json.dumps(requests, ensure_ascii=False)
            ),
            options=options,
        ):
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        response_text += block.text

        payload = _json_object(response_text)
        minutes = payload.get("minutes", {})
        expected = {request["key"] for request in requests}
        valid = {
            key: value
            for key, value in minutes.items()
            if key in expected and isinstance(value, int) and value > 0
        }
        combined = {**existing, **valid}
        save_travel_times(trip_id, combined, source_places=selected)
        missing = expected - valid.keys()
        if missing:
            failures = payload.get("failures", {})
            detail = {key: failures.get(key, "missing result") for key in sorted(missing)}
            raise RuntimeError(f"Google Maps browser routing missed pairs: {detail}")
        return combined
    finally:
        cleanup_chrome_debug()
