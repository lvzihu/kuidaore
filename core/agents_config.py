import json
from pathlib import Path

AGENTS_DIR = Path(__file__).resolve().parent.parent / "agents"


def load_prompt(agent_name: str) -> str:
    """Agent instructions live as data (agents/<name>.md), not in code."""
    return (AGENTS_DIR / f"{agent_name}.md").read_text()


def load_model(agent_name: str) -> str:
    """Per-agent model selection lives as data (agents/models.json), not hardcoded."""
    models = json.loads((AGENTS_DIR / "models.json").read_text())
    return models[agent_name]
