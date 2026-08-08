from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _path(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "decision-log.jsonl"


def record_decision(
    trip_id: str,
    *,
    component: str,
    decision: str,
    rationale: str,
    reversible: bool,
    rollback: str | None = None,
    status: str = "decided",
) -> dict:
    """Record non-sensitive reasoning without prompts, page data, or PII."""
    entry = {
        "decision_id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "component": component,
        "decision": decision,
        "rationale": rationale,
        "reversible": reversible,
        "rollback": rollback,
        "status": status,
    }
    path = _path(trip_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def load_decisions(trip_id: str, limit: int = 50) -> list[dict]:
    path = _path(trip_id)
    if not path.exists():
        return []
    entries = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return entries[-limit:]
