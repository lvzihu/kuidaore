from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from core.agents_config import EDITABLE_AGENTS, load_model, load_prompt

ROOT = Path(__file__).resolve().parent.parent
EVALS_DIR = ROOT / "evals"
DATA_DIR = ROOT / "data"


def prompt_fingerprint(agent_name: str) -> str:
    return hashlib.sha256(load_prompt(agent_name).encode()).hexdigest()[:12]


def load_eval_cases(agent_name: str) -> list[dict]:
    if agent_name not in EDITABLE_AGENTS:
        raise ValueError(f"Unknown editable agent: {agent_name}")
    path = EVALS_DIR / f"{agent_name}.json"
    if not path.exists():
        return []
    cases = json.loads(path.read_text())
    if not isinstance(cases, list):
        raise ValueError(f"Eval suite must be a list: {path}")
    return cases


def save_eval_result(
    agent_name: str,
    trip_id: str,
    checks: list[dict],
    *,
    artifact_provenance: dict | None = None,
) -> dict:
    current_fingerprint = prompt_fingerprint(agent_name)
    artifact_fingerprint = (artifact_provenance or {}).get("prompt_fingerprint")
    result = {
        "eval_run_id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "agent": agent_name,
        "trip_id": trip_id,
        "model": (artifact_provenance or {}).get("model") or load_model(agent_name),
        "prompt_fingerprint": artifact_fingerprint or "legacy-unknown",
        "current_prompt_fingerprint": current_fingerprint,
        "provenance_status": (
            "matched" if artifact_fingerprint == current_fingerprint
            else "prompt_changed" if artifact_fingerprint
            else "legacy_unknown"
        ),
        "passed": all(check["passed"] for check in checks),
        "checks": checks,
    }
    path = DATA_DIR / "eval-results" / f"{agent_name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as stream:
        stream.write(json.dumps(result, ensure_ascii=False) + "\n")
    return result


def load_eval_history(agent_name: str, limit: int = 20) -> list[dict]:
    path = DATA_DIR / "eval-results" / f"{agent_name}.jsonl"
    if not path.exists():
        return []
    return [
        json.loads(line) for line in path.read_text().splitlines() if line.strip()
    ][-limit:]
