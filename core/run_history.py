from __future__ import annotations

import json
import uuid
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from core.agents_config import EDITABLE_AGENTS, load_model
from core.eval_store import prompt_fingerprint

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _path(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "run-history.jsonl"


def _append(trip_id: str, event: dict) -> None:
    path = _path(trip_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as stream:
        stream.write(json.dumps(event, ensure_ascii=False) + "\n")


@contextmanager
def observed_run(trip_id: str, component: str, action: str):
    """Persist lifecycle metadata only; never prompts, PII, or page contents."""
    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).isoformat()
    started_clock = time.monotonic()
    provenance = {}
    if component in EDITABLE_AGENTS:
        provenance = {
            "model": load_model(component),
            "prompt_fingerprint": prompt_fingerprint(component),
        }
    _append(
        trip_id,
        {
            "run_id": run_id,
            "component": component,
            "action": action,
            "status": "started",
            "timestamp": started_at,
            **provenance,
        },
    )
    try:
        yield run_id
    except Exception as error:
        _append(
            trip_id,
            {
                "run_id": run_id,
                "component": component,
                "action": action,
                "status": "failed",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "error_type": type(error).__name__,
                "duration_ms": round((time.monotonic() - started_clock) * 1000),
                **provenance,
            },
        )
        raise
    else:
        _append(
            trip_id,
            {
                "run_id": run_id,
                "component": component,
                "action": action,
                "status": "completed",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "duration_ms": round((time.monotonic() - started_clock) * 1000),
                **provenance,
            },
        )


def load_run_history(trip_id: str, limit: int = 50) -> list[dict]:
    path = _path(trip_id)
    if not path.exists():
        return []
    events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return events[-limit:]
