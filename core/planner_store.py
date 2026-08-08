from datetime import datetime, timezone
from pathlib import Path

from core.models import ItineraryPlan, PlannerProposal

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _path(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "planner-proposal.json"


def _versions_dir(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "planner-versions"


def save_planner_proposal(trip_id: str, plan: ItineraryPlan) -> PlannerProposal:
    proposal = PlannerProposal(
        trip_id=trip_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        plan=plan,
    )
    path = _path(trip_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    versions = _versions_dir(trip_id)
    versions.mkdir(parents=True, exist_ok=True)
    existing = sorted(versions.glob("v*.json"))
    if path.exists() and not existing:
        (versions / "v001.json").write_text(path.read_text())
        existing = [versions / "v001.json"]
    path.write_text(proposal.model_dump_json(indent=2))
    version = len(existing) + 1
    (versions / f"v{version:03d}.json").write_text(proposal.model_dump_json(indent=2))
    return proposal


def load_planner_proposal(trip_id: str) -> PlannerProposal:
    path = _path(trip_id)
    if not path.exists():
        raise FileNotFoundError(f"No Planner proposal found for trip {trip_id}")
    return PlannerProposal.model_validate_json(path.read_text())


def approve_planner_proposal(trip_id: str) -> PlannerProposal:
    proposal = load_planner_proposal(trip_id).model_copy(update={"status": "approved"})
    _path(trip_id).write_text(proposal.model_dump_json(indent=2))
    files = sorted(_versions_dir(trip_id).glob("v*.json"))
    if files:
        files[-1].write_text(proposal.model_dump_json(indent=2))
    return proposal


def load_planner_proposal_versions(trip_id: str) -> list[dict]:
    files = sorted(_versions_dir(trip_id).glob("v*.json"))
    if not files and _path(trip_id).exists():
        proposal = load_planner_proposal(trip_id)
        return [{"version": 1, **proposal.model_dump(mode="json")}]
    return [
        {
            "version": index,
            **PlannerProposal.model_validate_json(path.read_text()).model_dump(mode="json"),
        }
        for index, path in enumerate(files, start=1)
    ]


def restore_planner_proposal_version(trip_id: str, version: int) -> PlannerProposal:
    path = _versions_dir(trip_id) / f"v{version:03d}.json"
    if not path.exists():
        raise FileNotFoundError(f"Planner version {version} was not found.")
    prior = PlannerProposal.model_validate_json(path.read_text())
    # A restored itinerary is always proposed again. Old booking authority is
    # deliberately not restored with it.
    return save_planner_proposal(trip_id, prior.plan)
