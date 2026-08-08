import json
import hashlib
from datetime import datetime, timezone
from pathlib import Path

AGENTS_DIR = Path(__file__).resolve().parent.parent / "agents"
PROMPT_HISTORY_DIR = Path(__file__).resolve().parent.parent / "data" / "prompt-history"
EDITABLE_AGENTS = ("curator", "planner", "booker", "ingestion")


def load_prompt(agent_name: str) -> str:
    """Agent instructions live as data (agents/<name>.md), not in code."""
    return (AGENTS_DIR / f"{agent_name}.md").read_text()


def load_model(agent_name: str) -> str:
    """Per-agent model selection lives as data (agents/models.json), not hardcoded."""
    models = json.loads((AGENTS_DIR / "models.json").read_text())
    return models[agent_name]


def save_prompt(agent_name: str, prompt: str) -> None:
    if agent_name not in EDITABLE_AGENTS:
        raise ValueError(f"Unknown editable agent: {agent_name}")
    prompt = prompt.strip()
    if not prompt:
        raise ValueError("Agent instructions cannot be empty.")
    current = load_prompt(agent_name)
    _archive_prompt(agent_name, current, reason="superseded")
    (AGENTS_DIR / f"{agent_name}.md").write_text(prompt + "\n")
    _archive_prompt(agent_name, prompt + "\n", reason="saved")


def _prompt_fingerprint(prompt: str) -> str:
    return hashlib.sha256(prompt.encode()).hexdigest()[:12]


def _archive_prompt(agent_name: str, prompt: str, *, reason: str) -> dict:
    directory = PROMPT_HISTORY_DIR / agent_name
    directory.mkdir(parents=True, exist_ok=True)
    fingerprint = _prompt_fingerprint(prompt)
    prompt_path = directory / f"{fingerprint}.md"
    metadata_path = directory / f"{fingerprint}.json"
    if not prompt_path.exists():
        prompt_path.write_text(prompt)
        metadata_path.write_text(
            json.dumps(
                {
                    "fingerprint": fingerprint,
                    "saved_at": datetime.now(timezone.utc).isoformat(),
                    "reason": reason,
                },
                indent=2,
            )
            + "\n"
        )
    return json.loads(metadata_path.read_text())


def load_prompt_versions(agent_name: str) -> list[dict]:
    if agent_name not in EDITABLE_AGENTS:
        raise ValueError(f"Unknown editable agent: {agent_name}")
    current_prompt = load_prompt(agent_name)
    current_fingerprint = _prompt_fingerprint(current_prompt)
    _archive_prompt(agent_name, current_prompt, reason="current")
    versions = []
    for metadata_path in (PROMPT_HISTORY_DIR / agent_name).glob("*.json"):
        metadata = json.loads(metadata_path.read_text())
        prompt_path = metadata_path.with_suffix(".md")
        if not prompt_path.exists():
            continue
        versions.append(
            {
                **metadata,
                "is_current": metadata["fingerprint"] == current_fingerprint,
            }
        )
    return sorted(versions, key=lambda item: item["saved_at"], reverse=True)


def rollback_prompt(agent_name: str, fingerprint: str) -> None:
    if agent_name not in EDITABLE_AGENTS:
        raise ValueError(f"Unknown editable agent: {agent_name}")
    if not fingerprint or any(char not in "0123456789abcdef" for char in fingerprint):
        raise ValueError("Invalid prompt fingerprint.")
    path = PROMPT_HISTORY_DIR / agent_name / f"{fingerprint}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt version {fingerprint} was not found.")
    save_prompt(agent_name, path.read_text())


def save_model(agent_name: str, model_id: str) -> None:
    if agent_name not in EDITABLE_AGENTS:
        raise ValueError(f"Unknown editable agent: {agent_name}")
    model_id = model_id.strip()
    if not model_id.startswith("claude-"):
        raise ValueError("v1 supports Claude model identifiers only.")
    path = AGENTS_DIR / "models.json"
    models = json.loads(path.read_text())
    models[agent_name] = model_id
    path.write_text(json.dumps(models, indent=2) + "\n")
