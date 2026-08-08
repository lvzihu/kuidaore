import json
from dataclasses import dataclass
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
from ingestion.filters import category_from_detail
from ingestion.mcp_config import (
    chrome_devtools_mcp_server,
    cleanup_chrome_debug,
    require_chrome_debug,
)


@dataclass
class IngestResult:
    places: list[Place]
    total_scraped: int
    kept: int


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


async def ingest_google_maps_list(trip_id: str, list_name: str) -> IngestResult:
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
            # `tools` (not `allowed_tools`!) is what actually restricts which
            # tools exist for the agent — allowed_tools only controls
            # auto-approval on top of whatever `tools` makes available, and
            # defaults to the full Claude Code built-in set (Bash, Write,
            # Edit, Task, ...) if left unset. A live run confirmed this the
            # hard way: with tools unset, this "read-only" agent actually had
            # Bash/Write/Edit access the whole time. `tools=[]` disables all
            # built-ins, leaving only what chrome-devtools-mcp (--slim)
            # exposes: navigate / evaluate / screenshot.
            tools=[],
            # Ignore project/user .mcp.json and any other ambient MCP servers
            # (a live run picked up an unrelated Gmail MCP server from this
            # machine's Claude config) — only the server passed above.
            strict_mcp_config=True,
            allowed_tools=[
                "mcp__chrome-devtools__navigate",
                "mcp__chrome-devtools__evaluate",
            ],
            disallowed_tools=["mcp__chrome-devtools__screenshot"],
            # Now genuinely scoped to two read-only browser tools (see above)
            # rather than the full built-in toolset — see README "Security
            # notes". Still not a precedent for the Booker workflow.
            permission_mode="bypassPermissions",
            # Generous: a live run against a real (large) saved list showed
            # scrolling alone can take dozens of turns before the list
            # stabilizes, on top of the turns spent locating the right
            # scrollable container and the final extraction call.
            max_turns=150,
            # Safety net on top of --slim: a legitimately large (but valid)
            # evaluate result shouldn't crash the whole run the way the
            # default 1MB cap did on the first live test.
            max_buffer_size=10 * 1024 * 1024,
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

        places: list[Place] = []
        for entry in raw_entries:
            name = entry.get("name")
            if not name:
                continue
            detail = entry.get("detail")
            places.append(
                Place.from_scraped(
                    name=name,
                    maps_url=entry.get("href") or None,
                    category=category_from_detail(detail),
                    notes=detail,
                )
            )

        saved = save_places(trip_id, places)
        return IngestResult(
            places=saved,
            total_scraped=len(raw_entries),
            kept=len(saved),
        )
    finally:
        cleanup_chrome_debug()
