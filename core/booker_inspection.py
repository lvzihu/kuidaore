from __future__ import annotations

import json
from datetime import date

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, TextBlock, query

from core.agents_config import load_model, load_prompt
from core.booking_store import load_booking_run, save_booking_run
from core.models import BookingAvailabilitySlot
from ingestion.mcp_config import (
    chrome_devtools_inspection_mcp_server,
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
    raise ValueError("Booker inspection response did not contain JSON.")


def _availability_slots(result: dict) -> list[BookingAvailabilitySlot]:
    raw = result.get("available_slots", [])
    if not isinstance(raw, list):
        raise ValueError("Booker inspection available_slots must be a list.")
    if len(raw) > 20:
        raise ValueError("Booker inspection returned more than 20 availability slots.")
    return [BookingAvailabilitySlot.model_validate(item) for item in raw]


async def _inspection_response(prompt: str, options: ClaudeAgentOptions) -> dict:
    response_text = ""
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    response_text += block.text
    return _json_object(response_text)


async def inspect_booking_form(trip_id: str, place_id: str):
    run = load_booking_run(trip_id)
    task = next((item for item in run.tasks if item.place_id == place_id), None)
    if task is None or task.status != "ready" or not task.reservation_url:
        raise ValueError("Booking inspection requires an online-ready task.")
    try:
        require_chrome_debug()
        options = ClaudeAgentOptions(
            model=load_model("booker"),
            system_prompt=load_prompt("booker-inspection"),
            mcp_servers={"chrome-devtools": chrome_devtools_inspection_mcp_server()},
            tools=[],
            strict_mcp_config=True,
            allowed_tools=[
                "mcp__chrome-devtools__navigate_page",
                "mcp__chrome-devtools__take_snapshot",
                "mcp__chrome-devtools__click",
                "mcp__chrome-devtools__wait_for",
            ],
            disallowed_tools=[
                "mcp__chrome-devtools__fill",
                "mcp__chrome-devtools__fill_form",
                "mcp__chrome-devtools__type_text",
                "mcp__chrome-devtools__press_key",
                "mcp__chrome-devtools__handle_dialog",
            ],
            permission_mode="bypassPermissions",
            max_turns=40,
            max_buffer_size=10 * 1024 * 1024,
        )
        prompt = (
            f"Inspect {task.reservation_url} for {task.date.isoformat()} at "
            f"{task.start_time.isoformat()} for {task.party_size} people. "
            "Do not type, fill, sign in, or submit anything."
        )
        result = None
        first_error = None
        for attempt in range(2):
            try:
                candidate = await _inspection_response(prompt, options)
                availability = candidate.get("availability")
                if availability not in {"available", "unavailable", "not_open", "unknown"}:
                    raise ValueError(f"Invalid booking availability: {availability}")
                _availability_slots(candidate)
                result = candidate
                break
            except (ValueError, RuntimeError) as error:
                first_error = first_error or error
                if attempt == 1:
                    raise ValueError(
                        "Booking inspection failed twice; no form data was changed."
                    ) from first_error
        assert result is not None
        availability = result.get("availability")
        available_slots = _availability_slots(result)
        booking_window_end = result.get("booking_window_end")
        if booking_window_end is not None:
            booking_window_end = date.fromisoformat(booking_window_end)
        updated_task = task.model_copy(
            update={
                "availability": availability,
                "required_fields": result.get("required_fields", []),
                "staging_url": result.get("detail_url"),
                "requires_login": bool(result.get("requires_login", False)),
                "requires_payment": bool(result.get("requires_payment", False)),
                "blockers": result.get("blockers", []),
                "available_slots": available_slots,
                "booking_window_end": booking_window_end,
                "next_release": result.get("next_release"),
                "selected_course_name": (result.get("cheapest_course") or {}).get("name"),
                "selected_course_price_per_person": (result.get("cheapest_course") or {}).get("price_per_person"),
                "note": f"{task.note or ''}\nInspection: {result.get('evidence', '')}".strip(),
            }
        )
        tasks = [updated_task if item.place_id == place_id else item for item in run.tasks]
        save_booking_run(run.model_copy(update={"tasks": tasks}))
        return result
    finally:
        cleanup_chrome_debug()
