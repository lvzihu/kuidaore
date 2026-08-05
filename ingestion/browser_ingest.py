import json
from typing import Any

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ToolResultBlock,
    UserMessage,
    query,
)

from core.agents_config import load_model, load_prompt
from core.models import Place
from core.place_cache import save_places
from ingestion.mcp_config import (
    chrome_devtools_mcp_server,
    cleanup_chrome_debug,
    require_chrome_debug,
)


def _tool_result_text(content: str | list[dict[str, Any]] | None) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        )
    return ""


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    """Find the first balanced [...] in `text` and parse it. The ingestion
    prompt asks the agent to return raw JSON from a single evaluate call,
    but tool output can still carry surrounding prose/logging."""
    start = text.find("[")
    if start == -1:
        raise ValueError(f"No JSON array found in tool output: {text[:200]!r}")
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "[":
            depth += 1
        elif text[i] == "]":
            depth -= 1
            if depth == 0:
                return json.loads(text[start : i + 1])
    raise ValueError(f"Unbalanced JSON array in tool output: {text[:200]!r}")


async def ingest_google_maps_list(trip_id: str, list_name: str) -> list[Place]:
    """Drive a real Chrome instance (via chrome-devtools-mcp, attached to the
    debug profile copy from scripts/launch_chrome_debug.sh) to read a Google
    Maps saved list into this trip's place-cache.

    Wrapped in try/finally: the profile copy and debug Chrome process are
    always wiped afterward (see ingestion/mcp_config.py), whether this
    succeeds or raises.
    """
    try:
        require_chrome_debug()

        options = ClaudeAgentOptions(
            model=load_model("ingestion"),
            system_prompt=load_prompt("ingestion").replace("{list_name}", list_name),
            mcp_servers={"chrome-devtools": chrome_devtools_mcp_server()},
            # Single-user, read-only task — see README "Security notes".
            # Not a precedent for the future Booker.
            permission_mode="bypassPermissions",
            max_turns=40,
        )

        raw_entries: list[dict[str, Any]] = []
        async for message in query(
            prompt=(
                f"Read every entry in the Google Maps saved list named "
                f"'{list_name}' and return the raw extracted data."
            ),
            options=options,
        ):
            if not isinstance(message, UserMessage) or not isinstance(message.content, list):
                continue
            for block in message.content:
                if isinstance(block, ToolResultBlock) and not block.is_error:
                    text = _tool_result_text(block.content)
                    if "[" in text and "]" in text:
                        try:
                            raw_entries = _extract_json_array(text)
                        except ValueError:
                            continue

        if not raw_entries:
            raise RuntimeError(
                "Ingestion agent finished without producing any place data — "
                "inspect its tool calls to see what the evaluate step "
                "actually returned (chrome-devtools-mcp tool names/shapes "
                "may need adjusting here on first run)."
            )

        places = [
            Place.from_scraped(
                name=entry["name"],
                maps_url=entry["href"],
                notes=entry.get("notes"),
            )
            for entry in raw_entries
            if entry.get("name") and entry.get("href")
        ]
        return save_places(trip_id, places)
    finally:
        cleanup_chrome_debug()
