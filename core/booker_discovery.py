from __future__ import annotations

import json

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, TextBlock, query

from core.agents_config import load_model, load_prompt
from core.booking_store import load_booking_run, save_discovery_results
from core.place_cache import load_places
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
    raise ValueError("Booker discovery response did not contain JSON.")


async def _discovery_response(prompt: str, options: ClaudeAgentOptions) -> dict:
    response_text = ""
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    response_text += block.text
    return _json_object(response_text)


async def discover_booking_paths(trip_id: str):
    run = load_booking_run(trip_id)
    if run.status != "prepared":
        raise ValueError("Booking discovery requires a freshly prepared booking run.")
    by_id = {place.id: place for place in load_places(trip_id)}
    tasks = []
    for task in run.tasks:
        place = by_id[task.place_id]
        tasks.append(
            {
                "place_id": task.place_id,
                "name": place.name,
                "category": place.category,
                "address": place.address,
                "google_maps_url": place.maps_url,
                "date": task.date.isoformat(),
                "time": task.start_time.isoformat(),
                "party_size": task.party_size,
            }
        )

    try:
        require_chrome_debug()
        options = ClaudeAgentOptions(
            model=load_model("booker"),
            system_prompt=load_prompt("booker-discovery"),
            mcp_servers={"chrome-devtools": chrome_devtools_mcp_server()},
            tools=[],
            strict_mcp_config=True,
            allowed_tools=[
                "mcp__chrome-devtools__navigate",
                "mcp__chrome-devtools__evaluate",
            ],
            disallowed_tools=["mcp__chrome-devtools__screenshot"],
            permission_mode="bypassPermissions",
            max_turns=80,
            max_buffer_size=10 * 1024 * 1024,
        )
        prompt = (
            "Discover the reservation path for every supplied task. Do not "
            "fill or submit anything. Tasks:\n" + json.dumps(tasks, ensure_ascii=False)
        )
        first_error = None
        for attempt in range(2):
            try:
                payload = await _discovery_response(prompt, options)
                results = payload.get("results")
                if not isinstance(results, list):
                    raise ValueError("Booker discovery response has no results list.")
                return save_discovery_results(trip_id, results)
            except (ValueError, RuntimeError) as error:
                first_error = first_error or error
                if attempt == 1:
                    raise ValueError(
                        "Booking discovery failed twice; the prepared queue was preserved."
                    ) from first_error
        raise AssertionError("unreachable")
    finally:
        cleanup_chrome_debug()
