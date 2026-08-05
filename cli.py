import argparse
import asyncio
import json
from datetime import date

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, TextBlock, query

from core.agents_config import AGENTS_DIR
from core.place_cache import load_places, set_pinned
from core.settings_store import load_settings, save_settings
from core.trip_store import create_trip
from ingestion.browser_ingest import ingest_google_maps_list
from ingestion.curate_japan_list import curate_japan_list, curation_status


def cmd_new_trip(args: argparse.Namespace) -> None:
    trip = create_trip(
        start_date=date.fromisoformat(args.start),
        end_date=date.fromisoformat(args.end),
        area=args.area,
        staying_at=args.staying_at,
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

    return parser


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
