from datetime import datetime, timezone
from pathlib import Path

from core.models import BookingRun, BookingTask
from core.planner_store import load_planner_proposal
from core.trip_store import load_trip
from core.booking_profile_store import booking_profile_status

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _path(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "booking-run.json"


def _archive_dir(trip_id: str) -> Path:
    return DATA_DIR / "trips" / trip_id / "booking-run-history"


def prepare_booking_run(trip_id: str) -> BookingRun:
    party_size = load_trip(trip_id).party_size
    itinerary = load_planner_proposal(trip_id)
    if itinerary.status != "approved":
        raise ValueError("Approve the final itinerary before preparing bookings.")
    run = BookingRun(
        trip_id=trip_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        tasks=[
            BookingTask(
                place_id=visit.place_id,
                date=visit.date,
                start_time=visit.start_time,
                party_size=party_size,
            )
            for visit in itinerary.plan.visits
        ],
    )
    save_booking_run(run)
    return run


def save_booking_run(run: BookingRun) -> None:
    path = _path(run.trip_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(run.model_dump_json(indent=2))


def load_booking_run(trip_id: str) -> BookingRun:
    path = _path(trip_id)
    if not path.exists():
        raise FileNotFoundError(f"No booking run found for trip {trip_id}")
    return BookingRun.model_validate_json(path.read_text())


def archive_booking_run(trip_id: str, *, reason: str) -> Path:
    """Move the active run into recoverable local history.

    This is used when a local itinerary change makes provider tasks stale.
    The reason is stored in a sidecar file without profile or provider data.
    """
    path = _path(trip_id)
    if not path.exists():
        raise FileNotFoundError(f"No booking run found for trip {trip_id}")
    archive_dir = _archive_dir(trip_id)
    archive_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    archived = archive_dir / f"booking-run-{stamp}.json"
    path.replace(archived)
    archived.with_suffix(".reason.txt").write_text(reason.strip() + "\n")
    return archived


def restore_archived_booking_run(trip_id: str, archived: Path) -> None:
    if not archived.exists():
        raise FileNotFoundError(f"Archived booking run is missing: {archived}")
    path = _path(trip_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    archived.replace(path)
    reason_path = archived.with_suffix(".reason.txt")
    if reason_path.exists():
        reason_path.unlink()


def save_discovery_results(trip_id: str, results: list[dict]) -> BookingRun:
    run = load_booking_run(trip_id)
    by_place_id = {task.place_id: task for task in run.tasks}
    received: set[str] = set()
    updated: list[BookingTask] = []
    for result in results:
        place_id = result.get("place_id")
        if place_id not in by_place_id or place_id in received:
            raise ValueError(f"Invalid or duplicate booking discovery place_id: {place_id}")
        received.add(place_id)
        status = result.get("status")
        if status not in {"ready", "not_required", "needs_user", "failed"}:
            raise ValueError(f"Invalid booking discovery status for {place_id}: {status}")
        url = result.get("reservation_url")
        if status == "ready" and not (
            isinstance(url, str) and url.startswith(("https://", "http://"))
        ):
            raise ValueError(f"Ready booking task {place_id} has no valid reservation URL.")
        updated.append(
            by_place_id[place_id].model_copy(
                update={
                    "status": status,
                    "booking_method": result.get("booking_method"),
                    "reservation_url": url,
                    "note": result.get("note"),
                }
            )
        )
    missing = set(by_place_id) - received
    if missing:
        raise ValueError(f"Booking discovery omitted places: {sorted(missing)}")
    saved = run.model_copy(update={"status": "discovered", "tasks": updated})
    save_booking_run(saved)
    return saved


def authorize_booking_run(trip_id: str) -> BookingRun:
    run = load_booking_run(trip_id)
    if run.status != "discovered":
        raise ValueError("Booking can only be authorized after read-only discovery.")
    if not any(task.status == "ready" for task in run.tasks):
        raise ValueError("No online reservation tasks are ready to book.")
    if not booking_profile_status(trip_id)["complete"]:
        raise ValueError("Complete the trip booking-contact profile before go-book authorization.")
    authorized = run.model_copy(
        update={
            "status": "in_progress",
            "authorized_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    save_booking_run(authorized)
    return authorized


def record_booking_outcome(
    trip_id: str,
    place_id: str,
    status: str,
    *,
    confirmation_reference: str | None = None,
    note: str | None = None,
    management_url: str | None = None,
) -> BookingRun:
    run = load_booking_run(trip_id)
    if run.status not in {"in_progress", "needs_user"} or not run.authorized_at:
        raise ValueError("Booking outcomes require an authorized booking run.")
    if status not in {"booked", "needs_user", "failed"}:
        raise ValueError(f"Invalid booking outcome: {status}")
    if status == "booked" and not confirmation_reference:
        raise ValueError("A booked reservation requires a confirmation reference.")
    found = False
    tasks: list[BookingTask] = []
    for task in run.tasks:
        if task.place_id != place_id:
            tasks.append(task)
            continue
        found = True
        if task.status not in {"ready", "needs_user"}:
            raise ValueError(f"Task {place_id} is not ready for a booking outcome.")
        tasks.append(
            task.model_copy(
                update={
                    "status": status,
                    "confirmation_reference": confirmation_reference,
                    "note": note or task.note,
                    "management_url": management_url or task.management_url,
                }
            )
        )
    if not found:
        raise ValueError(f"Unknown booking place_id: {place_id}")

    actionable = [task for task in tasks if task.status not in {"not_required", "booked", "failed", "canceled"}]
    if any(task.status == "needs_user" for task in actionable):
        run_status = "needs_user"
    elif actionable:
        run_status = "in_progress"
    else:
        run_status = "completed"
    saved = run.model_copy(update={"status": run_status, "tasks": tasks})
    save_booking_run(saved)
    return saved


def record_cancellation_outcome(
    trip_id: str,
    place_id: str,
    *,
    cancellation_reference: str,
    note: str | None = None,
) -> BookingRun:
    run = load_booking_run(trip_id)
    tasks: list[BookingTask] = []
    found = False
    for task in run.tasks:
        if task.place_id != place_id:
            tasks.append(task)
            continue
        found = True
        if task.status != "booked":
            raise ValueError("Only a confirmed booking can be canceled.")
        if not cancellation_reference:
            raise ValueError("Cancellation requires confirmation evidence.")
        tasks.append(task.model_copy(update={
            "status": "canceled",
            "cancellation_reference": cancellation_reference,
            "note": note or task.note,
        }))
    if not found:
        raise ValueError(f"Unknown booking place_id: {place_id}")
    saved = run.model_copy(update={"tasks": tasks})
    save_booking_run(saved)
    return saved
