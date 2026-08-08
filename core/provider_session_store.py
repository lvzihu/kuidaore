from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PATH = DATA_DIR / "private" / "provider-readiness.json"
PROVIDERS = ("tabelog", "hotpepper", "omakase", "tablecheck")


def load_provider_readiness() -> dict[str, dict]:
    defaults = {
        provider: {"account_ready": False, "payment_ready": False, "checked_at": None}
        for provider in PROVIDERS
    }
    if not PATH.exists():
        return defaults
    raw = json.loads(PATH.read_text())
    for provider in PROVIDERS:
        if isinstance(raw.get(provider), dict):
            defaults[provider].update(
                {
                    "account_ready": bool(raw[provider].get("account_ready", False)),
                    "payment_ready": bool(raw[provider].get("payment_ready", False)),
                    "checked_at": raw[provider].get("checked_at"),
                }
            )
    return defaults


def save_provider_readiness(provider: str, payload: dict) -> dict:
    if provider not in PROVIDERS:
        raise ValueError(f"Unknown provider: {provider}")
    state = load_provider_readiness()
    state[provider] = {
        "account_ready": bool(payload.get("account_ready", False)),
        "payment_ready": bool(payload.get("payment_ready", False)),
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(state, indent=2) + "\n")
    PATH.chmod(0o600)
    return state[provider]
