from datetime import datetime, timezone
from pathlib import Path

from core.models import CuratedPlan, CuratorProposal

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _path(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "curator-proposal.json"


def _versions_dir(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "curator-versions"


def save_proposal(trip_id: str, plan: CuratedPlan) -> CuratorProposal:
    proposal = CuratorProposal(
        trip_id=trip_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        plan=plan,
    )
    path = _path(trip_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(proposal.model_dump_json(indent=2))
    versions = _versions_dir(trip_id)
    versions.mkdir(parents=True, exist_ok=True)
    version = len(list(versions.glob("v*.json"))) + 1
    (versions / f"v{version:03d}.json").write_text(proposal.model_dump_json(indent=2))
    return proposal


def load_proposal(trip_id: str) -> CuratorProposal:
    path = _path(trip_id)
    if not path.exists():
        raise FileNotFoundError(f"No Curator proposal found for trip {trip_id}")
    return CuratorProposal.model_validate_json(path.read_text())


def approve_proposal(trip_id: str) -> CuratorProposal:
    proposal = load_proposal(trip_id).model_copy(update={"status": "approved"})
    _path(trip_id).write_text(proposal.model_dump_json(indent=2))
    files = sorted(_versions_dir(trip_id).glob("v*.json"))
    if files:
        files[-1].write_text(proposal.model_dump_json(indent=2))
    return proposal


def load_proposal_versions(trip_id: str) -> list[dict]:
    versions = _versions_dir(trip_id)
    files = sorted(versions.glob("v*.json")) if versions.exists() else []
    if not files and _path(trip_id).exists():
        proposal = load_proposal(trip_id)
        return [{"version": 1, **proposal.model_dump(mode="json")}]
    return [
        {"version": index, **CuratorProposal.model_validate_json(path.read_text()).model_dump(mode="json")}
        for index, path in enumerate(files, start=1)
    ]
