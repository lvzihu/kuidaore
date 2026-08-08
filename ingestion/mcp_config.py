import subprocess
from pathlib import Path

import httpx

DEBUG_PORT = 9222
SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
LAUNCH_SCRIPT_HINT = "scripts/launch_chrome_debug.sh"


def is_chrome_debug_reachable() -> bool:
    try:
        httpx.get(f"http://127.0.0.1:{DEBUG_PORT}/json/version", timeout=1.0)
        return True
    except httpx.HTTPError:
        # Covers connect errors AND connect/read timeouts (ConnectTimeout
        # does not subclass ConnectError) — any failure here means "not
        # reachable".
        return False


def require_chrome_debug() -> None:
    if not is_chrome_debug_reachable():
        raise RuntimeError(
            f"No debug Chrome found on port {DEBUG_PORT}. "
            f"Run `{LAUNCH_SCRIPT_HINT}` first (it quits Chrome, copies your "
            f"profile, and relaunches it in debug mode), then retry."
        )
    _ensure_page_target()


def _ensure_page_target() -> None:
    """chrome-devtools-mcp attaches to whatever page targets exist at the
    moment it connects. A freshly launched debug Chrome can briefly have
    zero — a live run found only extension background pages/service
    workers (MetaMask, etc.) with no normal tab yet, and every navigate/
    evaluate call then failed with "Command failed with no output" because
    the MCP server never had a page to act on. Creating a real page target
    ourselves before the agent (and therefore chrome-devtools-mcp) ever
    connects removes that race entirely."""
    targets = httpx.get(f"http://127.0.0.1:{DEBUG_PORT}/json", timeout=2.0).json()
    if any(t.get("type") == "page" for t in targets):
        return
    httpx.put(f"http://127.0.0.1:{DEBUG_PORT}/json/new?about:blank", timeout=2.0)


def chrome_devtools_mcp_server() -> dict:
    return {
        "type": "stdio",
        "command": "npx",
        "args": [
            "chrome-devtools-mcp@latest",
            "--browserUrl",
            f"http://127.0.0.1:{DEBUG_PORT}",
            # Exposes only navigate / evaluate / screenshot (confirmed by a
            # live run's tool list — the full mode's docs name these
            # differently, e.g. navigate_page/evaluate_script, but --slim's
            # actual tool names are the short ones). Deliberately excludes
            # take_snapshot and friends — a full accessibility-tree snapshot
            # of a page like Google Maps is easily multiple MB, which blew
            # the SDK's control-protocol message buffer (a hard 1MB cap) on
            # the first live run ("JSON message exceeded maximum buffer
            # size"). Ingestion only uses navigate + evaluate (see
            # ingestion/browser_ingest.py's `tools=[]` + `allowed_tools`).
            "--slim",
        ],
    }


def chrome_devtools_inspection_mcp_server() -> dict:
    """Full DOM/snapshot tools for booking-form inspection.

    Callers must still provide a strict `tools=[]` allowlist. This server
    intentionally does not decide which interactive tools an agent receives.
    """
    return {
        "type": "stdio",
        "command": "npx",
        "args": [
            "chrome-devtools-mcp@latest",
            "--browserUrl",
            f"http://127.0.0.1:{DEBUG_PORT}",
        ],
    }


def cleanup_chrome_debug() -> None:
    """Kill the debug Chrome instance and wipe the profile copy. Always call
    this after a session that used chrome_devtools_mcp_server() — the copy
    is wipe-after-use, not a standing credential store (see README)."""
    subprocess.run([str(SCRIPTS_DIR / "cleanup_chrome_debug.sh")], check=False)
