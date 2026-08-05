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


def chrome_devtools_mcp_server() -> dict:
    return {
        "type": "stdio",
        "command": "npx",
        "args": ["chrome-devtools-mcp@latest", "--browserUrl", f"http://127.0.0.1:{DEBUG_PORT}"],
    }


def cleanup_chrome_debug() -> None:
    """Kill the debug Chrome instance and wipe the profile copy. Always call
    this after a session that used chrome_devtools_mcp_server() — the copy
    is wipe-after-use, not a standing credential store (see README)."""
    subprocess.run([str(SCRIPTS_DIR / "cleanup_chrome_debug.sh")], check=False)
