import argparse
import asyncio
import json
from datetime import date

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, TextBlock, query

from core.agents_config import AGENTS_DIR
from core.place_cache import load_places, set_pinned
from core.curator_agent import propose_curated_plan
from core.proposal_store import approve_proposal, load_proposal
from core.planner_agent import propose_itinerary
from core.planner_store import approve_planner_proposal, load_planner_proposal
from core.booking_store import (
    authorize_booking_run,
    load_booking_run,
    prepare_booking_run,
    record_booking_outcome,
)
from core.booker_discovery import discover_booking_paths
from core.dashboard_snapshot import build_dashboard_snapshot
from core.booker_inspection import inspect_booking_form
from core.booker_staging import stage_booking_form
from core.run_history import observed_run
from core.booker_submit import submit_staged_booking
from core.settings_store import load_settings, save_settings
from core.models import PriceMixTier
from core.trip_store import create_trip, set_party_size, set_price_mix
from core.backup_store import create_backup, list_backups, restore_backup
from core.demo_seed import seed_demo_trip
from ingestion.browser_ingest import ingest_google_maps_list
from ingestion.curate_japan_list import curate_japan_list, curation_status
from enrichment.google_places import enrich_trip_places
from enrichment.google_routes import enrich_selected_routes
from enrichment.google_maps_browser_routes import enrich_selected_routes_from_browser


def cmd_new_trip(args: argparse.Namespace) -> None:
    trip = create_trip(
        start_date=date.fromisoformat(args.start),
        end_date=date.fromisoformat(args.end),
        area=args.area,
        staying_at=args.staying_at,
        party_size=args.party_size,
    )
    print(f"Created trip {trip.id} ({trip.start_date} to {trip.end_date}, {trip.area})")


def cmd_settings_show(args: argparse.Namespace) -> None:
    print(load_settings().model_dump_json(indent=2))


def cmd_settings_set_list_name(args: argparse.Namespace) -> None:
    settings = load_settings()
    settings.list_name = args.name
    save_settings(settings)
    print(f"Saved list name set to {args.name!r}")


def cmd_ingest(args: argparse.Namespace) -> None:
    list_name = args.list_name or load_settings().list_name
    result = asyncio.run(ingest_google_maps_list(args.trip_id, list_name))
    print(
        f"Scraped {result.total_scraped} entries from '{list_name}' — "
        f"saved {result.kept} places into trip {args.trip_id}."
    )
    for place in result.places:
        print(f"  - {place.name} ({place.id})")


def cmd_curate_japan_list(args: argparse.Namespace) -> None:
    if args.status:
        print(curation_status(args.source_list, args.destination_list).summary())
        return
    result = asyncio.run(
        curate_japan_list(
            source_list=args.source_list,
            destination_list=args.destination_list,
            apply=args.apply,
            batch_size=args.batch_size,
            max_batches=args.max_batches,
        )
    )
    print(result.summary())


def cmd_places(args: argparse.Namespace) -> None:
    if args.pin:
        place = set_pinned(args.trip_id, args.pin, True)
        print(f"Pinned {place.name}")
        return
    if args.unpin:
        place = set_pinned(args.trip_id, args.unpin, False)
        print(f"Unpinned {place.name}")
        return
    for place in load_places(args.trip_id):
        marker = "*" if place.pinned else " "
        print(f"[{marker}] {place.name}  ({place.id})  {place.maps_url}")


def cmd_curate(args: argparse.Namespace) -> None:
    with observed_run(args.trip_id, "curator", "propose"):
        plan = asyncio.run(propose_curated_plan(args.trip_id, args.feedback))
    print(plan.model_dump_json(indent=2))
    print("Proposal saved. Review it, then run approve-plan to pass human gate #1.")


def cmd_show_proposal(args: argparse.Namespace) -> None:
    print(load_proposal(args.trip_id).model_dump_json(indent=2))


def cmd_approve_plan(args: argparse.Namespace) -> None:
    proposal = approve_proposal(args.trip_id)
    print(f"Approved Curator proposal for trip {proposal.trip_id}.")


def cmd_plan(args: argparse.Namespace) -> None:
    with observed_run(args.trip_id, "planner", "sequence"):
        plan = asyncio.run(propose_itinerary(args.trip_id))
    print(plan.model_dump_json(indent=2))


def cmd_show_itinerary(args: argparse.Namespace) -> None:
    print(load_planner_proposal(args.trip_id).model_dump_json(indent=2))


def cmd_approve_itinerary(args: argparse.Namespace) -> None:
    proposal = approve_planner_proposal(args.trip_id)
    print(f"Approved final itinerary for trip {proposal.trip_id}.")


def cmd_prepare_bookings(args: argparse.Namespace) -> None:
    run = prepare_booking_run(args.trip_id)
    print(run.model_dump_json(indent=2))
    print("Booking tasks prepared. No reservation sites were opened or submitted.")


def cmd_show_bookings(args: argparse.Namespace) -> None:
    print(load_booking_run(args.trip_id).model_dump_json(indent=2))


def cmd_discover_bookings(args: argparse.Namespace) -> None:
    with observed_run(args.trip_id, "booker", "discover"):
        run = asyncio.run(discover_booking_paths(args.trip_id))
    print(run.model_dump_json(indent=2))
    print("Reservation paths discovered. No forms were filled or submitted.")


def cmd_authorize_bookings(args: argparse.Namespace) -> None:
    if args.confirm != "GO_BOOK":
        raise ValueError("Booking authorization requires --confirm GO_BOOK.")
    run = authorize_booking_run(args.trip_id)
    print(f"Booking execution authorized at {run.authorized_at}.")


def cmd_record_booking(args: argparse.Namespace) -> None:
    run = record_booking_outcome(
        args.trip_id,
        args.place_id,
        args.status,
        confirmation_reference=args.confirmation_reference,
        note=args.note,
    )
    print(run.model_dump_json(indent=2))


def cmd_inspect_booking(args: argparse.Namespace) -> None:
    with observed_run(args.trip_id, "booker", "inspect_form"):
        result = asyncio.run(inspect_booking_form(args.trip_id, args.place_id))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print("Inspection complete. The agent had no typing or form-fill capability.")


def cmd_stage_booking(args: argparse.Namespace) -> None:
    with observed_run(args.trip_id, "booker", "stage_form"):
        result = stage_booking_form(args.trip_id, args.place_id)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print("Form staged locally. No submit operation exists in this command.")


def cmd_submit_booking(args: argparse.Namespace) -> None:
    if args.confirm != "GO_BOOK":
        raise ValueError("Submission requires --confirm GO_BOOK.")
    with observed_run(args.trip_id, "booker", "submit_booking"):
        result = submit_staged_booking(args.trip_id, args.place_id)
    print(json.dumps(result, indent=2, ensure_ascii=False))


def cmd_set_party_size(args: argparse.Namespace) -> None:
    trip = set_party_size(args.trip_id, args.party_size)
    print(f"Party size for trip {trip.id} set to {trip.party_size}.")


def cmd_dashboard_snapshot(args: argparse.Namespace) -> None:
    print(json.dumps(build_dashboard_snapshot(args.trip_id), indent=2, ensure_ascii=False))


def cmd_dashboard_server(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run(
        "dashboard.server:app",
        host="127.0.0.1",
        port=args.port,
        access_log=False,
    )


def cmd_enrich(args: argparse.Namespace) -> None:
    result = asyncio.run(enrich_trip_places(args.trip_id))
    print(f"Enriched {result.enriched} places; {len(result.unmatched)} unmatched.")
    for name in result.unmatched:
        print(f"  unmatched: {name}")


def cmd_backup_create(args: argparse.Namespace) -> None:
    result = create_backup(label=args.label)
    print(json.dumps(result, indent=2))


def cmd_backup_list(args: argparse.Namespace) -> None:
    print(json.dumps(list_backups(), indent=2))


def cmd_backup_restore(args: argparse.Namespace) -> None:
    result = restore_backup(args.name, confirm=args.confirm)
    print(json.dumps(result, indent=2))


def cmd_demo_seed(args: argparse.Namespace) -> None:
    trip = seed_demo_trip()
    print(f"Demo trip {trip.id} is ready ({trip.start_date} to {trip.end_date}).")


def cmd_set_test_price_mix(args: argparse.Namespace) -> None:
    trip = set_price_mix(
        args.trip_id,
        [
            PriceMixTier(label="cheap", count=1, max_price_level=1),
            PriceMixTier(label="splurge", count=1, min_price_level=4),
            PriceMixTier(label="flexible", count=3),
        ],
    )
    print(f"Configured a five-place test price mix for trip {trip.id}.")


def cmd_routes(args: argparse.Namespace) -> None:
    with observed_run(args.trip_id, "router", "routes_api"):
        matrix = asyncio.run(enrich_selected_routes(args.trip_id))
    print(f"Saved {len(matrix)} directed travel-time pairs.")


def cmd_routes_browser(args: argparse.Namespace) -> None:
    with observed_run(args.trip_id, "router", "google_maps_browser"):
        matrix = asyncio.run(enrich_selected_routes_from_browser(args.trip_id))
    print(f"Saved {len(matrix)} Google Maps transit-time pairs.")


async def _verify_model(agent_name: str, model_id: str) -> None:
    options = ClaudeAgentOptions(model=model_id, max_turns=1)
    async for message in query(prompt="Reply with the single word: ok", options=options):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    print(f"  {agent_name} ({model_id}): {block.text.strip()!r}")
                    return
    print(f"  {agent_name} ({model_id}): no text response received")


def cmd_verify_models(args: argparse.Namespace) -> None:
    models = json.loads((AGENTS_DIR / "models.json").read_text())
    for agent_name, model_id in models.items():
        asyncio.run(_verify_model(agent_name, model_id))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cli.py")
    sub = parser.add_subparsers(dest="command", required=True)

    p_new_trip = sub.add_parser("new-trip")
    p_new_trip.add_argument("--start", required=True, help="YYYY-MM-DD")
    p_new_trip.add_argument("--end", required=True, help="YYYY-MM-DD")
    p_new_trip.add_argument("--area", default="Tokyo")
    p_new_trip.add_argument("--staying-at", default=None)
    p_new_trip.add_argument("--party-size", type=int, default=2)
    p_new_trip.set_defaults(func=cmd_new_trip)

    p_settings = sub.add_parser("settings")
    settings_sub = p_settings.add_subparsers(dest="settings_command", required=True)
    p_settings_show = settings_sub.add_parser("show")
    p_settings_show.set_defaults(func=cmd_settings_show)
    p_settings_set_list = settings_sub.add_parser("set-list-name")
    p_settings_set_list.add_argument("name")
    p_settings_set_list.set_defaults(func=cmd_settings_set_list_name)

    p_ingest = sub.add_parser("ingest")
    p_ingest.add_argument("--trip-id", required=True)
    p_ingest.add_argument("--list-name", default=None, help="defaults to settings.list_name")
    p_ingest.set_defaults(func=cmd_ingest)

    p_curate = sub.add_parser(
        "curate-japan-list",
        help="one-time, resumable migration of Japan food places from Starred places",
    )
    p_curate.add_argument("--source-list", default="Starred places")
    p_curate.add_argument("--destination-list", default="Japan List")
    p_curate.add_argument("--batch-size", type=int, default=10)
    p_curate.add_argument(
        "--max-batches",
        type=int,
        default=1,
        help="batches to run before stopping (default 1; use 0 for all)",
    )
    p_curate.add_argument(
        "--status", action="store_true", help="show checkpoint status without Chrome"
    )
    p_curate.add_argument(
        "--apply",
        action="store_true",
        help="allow writes to Google Maps; without this flag only scans candidates",
    )
    p_curate.set_defaults(func=cmd_curate_japan_list)

    p_places = sub.add_parser("places")
    p_places.add_argument("--trip-id", required=True)
    p_places.add_argument("--pin", default=None, metavar="PLACE_ID")
    p_places.add_argument("--unpin", default=None, metavar="PLACE_ID")
    p_places.set_defaults(func=cmd_places)

    p_verify = sub.add_parser("verify-models")
    p_verify.set_defaults(func=cmd_verify_models)

    p_run_curator = sub.add_parser("curate", help="generate and validate a Curator proposal")
    p_run_curator.add_argument("--trip-id", required=True)
    p_run_curator.add_argument("--feedback", default=None)
    p_run_curator.set_defaults(func=cmd_curate)

    p_show_proposal = sub.add_parser("show-proposal")
    p_show_proposal.add_argument("--trip-id", required=True)
    p_show_proposal.set_defaults(func=cmd_show_proposal)

    p_approve = sub.add_parser("approve-plan", help="human approval gate #1")
    p_approve.add_argument("--trip-id", required=True)
    p_approve.set_defaults(func=cmd_approve_plan)

    p_plan = sub.add_parser("plan", help="sequence an approved selection")
    p_plan.add_argument("--trip-id", required=True)
    p_plan.set_defaults(func=cmd_plan)

    p_show_itinerary = sub.add_parser("show-itinerary")
    p_show_itinerary.add_argument("--trip-id", required=True)
    p_show_itinerary.set_defaults(func=cmd_show_itinerary)

    p_approve_itinerary = sub.add_parser(
        "approve-itinerary", help="approve the final schedule before booking"
    )
    p_approve_itinerary.add_argument("--trip-id", required=True)
    p_approve_itinerary.set_defaults(func=cmd_approve_itinerary)

    p_prepare_bookings = sub.add_parser(
        "prepare-bookings", help="create booking tasks without opening reservation sites"
    )
    p_prepare_bookings.add_argument("--trip-id", required=True)
    p_prepare_bookings.set_defaults(func=cmd_prepare_bookings)

    p_show_bookings = sub.add_parser("show-bookings")
    p_show_bookings.add_argument("--trip-id", required=True)
    p_show_bookings.set_defaults(func=cmd_show_bookings)

    p_discover_bookings = sub.add_parser(
        "discover-bookings", help="read-only reservation-path discovery"
    )
    p_discover_bookings.add_argument("--trip-id", required=True)
    p_discover_bookings.set_defaults(func=cmd_discover_bookings)

    p_authorize_bookings = sub.add_parser(
        "authorize-bookings", help="human gate #2; persists explicit go-book authority"
    )
    p_authorize_bookings.add_argument("--trip-id", required=True)
    p_authorize_bookings.add_argument("--confirm", required=True)
    p_authorize_bookings.set_defaults(func=cmd_authorize_bookings)

    p_record_booking = sub.add_parser("record-booking")
    p_record_booking.add_argument("--trip-id", required=True)
    p_record_booking.add_argument("--place-id", required=True)
    p_record_booking.add_argument(
        "--status", choices=["booked", "needs_user", "failed"], required=True
    )
    p_record_booking.add_argument("--confirmation-reference", default=None)
    p_record_booking.add_argument("--note", default=None)
    p_record_booking.set_defaults(func=cmd_record_booking)

    p_inspect_booking = sub.add_parser(
        "inspect-booking", help="inspect availability/form fields with no input capability"
    )
    p_inspect_booking.add_argument("--trip-id", required=True)
    p_inspect_booking.add_argument("--place-id", required=True)
    p_inspect_booking.set_defaults(func=cmd_inspect_booking)

    p_stage_booking = sub.add_parser(
        "stage-booking", help="locally fill an inspected form without submission"
    )
    p_stage_booking.add_argument("--trip-id", required=True)
    p_stage_booking.add_argument("--place-id", required=True)
    p_stage_booking.set_defaults(func=cmd_stage_booking)

    p_submit_booking = sub.add_parser(
        "submit-booking", help="irreversible final submission after GO_BOOK authorization"
    )
    p_submit_booking.add_argument("--trip-id", required=True)
    p_submit_booking.add_argument("--place-id", required=True)
    p_submit_booking.add_argument("--confirm", required=True)
    p_submit_booking.set_defaults(func=cmd_submit_booking)

    p_party_size = sub.add_parser("set-party-size")
    p_party_size.add_argument("--trip-id", required=True)
    p_party_size.add_argument("--party-size", required=True, type=int)
    p_party_size.set_defaults(func=cmd_set_party_size)

    p_dashboard_snapshot = sub.add_parser(
        "dashboard-snapshot", help="emit resolved trip and agent state for the dashboard"
    )
    p_dashboard_snapshot.add_argument("--trip-id", required=True)
    p_dashboard_snapshot.set_defaults(func=cmd_dashboard_snapshot)

    p_dashboard_server = sub.add_parser("dashboard-server")
    p_dashboard_server.add_argument("--port", type=int, default=8787)
    p_dashboard_server.set_defaults(func=cmd_dashboard_server)

    p_enrich = sub.add_parser("enrich", help="fetch Places data for the cached list")
    p_enrich.add_argument("--trip-id", required=True)
    p_enrich.set_defaults(func=cmd_enrich)

    p_backup = sub.add_parser("backup", help="create, list, or restore local data backups")
    backup_sub = p_backup.add_subparsers(dest="backup_command", required=True)
    p_backup_create = backup_sub.add_parser("create")
    p_backup_create.add_argument("--label", default="manual")
    p_backup_create.set_defaults(func=cmd_backup_create)
    p_backup_list = backup_sub.add_parser("list")
    p_backup_list.set_defaults(func=cmd_backup_list)
    p_backup_restore = backup_sub.add_parser("restore")
    p_backup_restore.add_argument("name")
    p_backup_restore.add_argument("--confirm", required=True)
    p_backup_restore.set_defaults(func=cmd_backup_restore)

    p_demo = sub.add_parser(
        "demo-seed", help="create the fictional, read-only V1 dashboard walkthrough"
    )
    p_demo.set_defaults(func=cmd_demo_seed)

    p_price_mix = sub.add_parser(
        "set-test-price-mix", help="configure 1 cheap, 1 splurge, and 3 flexible places"
    )
    p_price_mix.add_argument("--trip-id", required=True)
    p_price_mix.set_defaults(func=cmd_set_test_price_mix)

    p_routes = sub.add_parser("routes", help="calculate transit times for approved places")
    p_routes.add_argument("--trip-id", required=True)
    p_routes.set_defaults(func=cmd_routes)

    p_routes_browser = sub.add_parser(
        "routes-browser",
        help="read Tokyo transit times from Google Maps when Routes API has no coverage",
    )
    p_routes_browser.add_argument("--trip-id", required=True)
    p_routes_browser.set_defaults(func=cmd_routes_browser)

    return parser


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
