from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from core.dashboard_snapshot import build_dashboard_snapshot
from dashboard.profile_service import profile_for_editor, save_profile_from_dashboard
from dashboard.jobs import jobs
from core.curator_agent import propose_curated_plan
from core.planner_agent import propose_itinerary
from core.run_history import observed_run
from core.booking_store import authorize_booking_run, prepare_booking_run
from core.booker_inspection import inspect_booking_form
from core.booker_staging import stage_booking_form
from core.booker_submit import submit_staged_booking
from core.booker_cancel import cancel_confirmed_booking
from core.booker_discovery import discover_booking_paths
from enrichment.google_routes import enrich_selected_routes
from enrichment.google_maps_browser_routes import enrich_selected_routes_from_browser
from core.proposal_store import load_proposal
from core.place_cache import load_places
from core.routes_store import (
    load_travel_times,
    route_matrix_violations,
    travel_times_are_fresh,
)
from ingestion.mcp_config import cleanup_chrome_debug, require_chrome_debug
from ingestion.browser_ingest import ingest_google_maps_list
from core.settings_store import load_settings
from core.backup_store import create_backup, list_backups, restore_backup
from core.provider_session_store import load_provider_readiness, save_provider_readiness
from core.demo_seed import is_demo_trip
from dashboard.app_service import (
    agent_control_room,
    approve_itinerary,
    approve_selection,
    create_trip_from_dashboard,
    pin_from_dashboard,
    places_for_dashboard,
    run_agent_evals,
    save_agent,
    save_settings_from_dashboard,
    settings_for_dashboard,
    trip_index,
    revise_itinerary_from_dashboard,
    reschedule_booking_from_dashboard,
    rollback_agent_prompt,
    update_trip_from_dashboard,
)


def _trip_id(request: Request) -> str:
    return request.path_params["trip_id"]


def _require_live_trip(trip_id: str) -> None:
    if is_demo_trip(trip_id):
        raise ValueError(
            "The public demo is read-only and never contacts models, Google, or "
            "reservation providers. Create a personal trip to run this action."
        )


def _require_writable_trip(trip_id: str) -> None:
    if is_demo_trip(trip_id):
        raise ValueError(
            "The public demo is read-only. Create a personal trip to save changes."
        )


async def snapshot(request: Request) -> JSONResponse:
    return JSONResponse(build_dashboard_snapshot(_trip_id(request)))


async def get_profile(request: Request) -> JSONResponse:
    return JSONResponse(profile_for_editor(_trip_id(request)))


async def put_profile(request: Request) -> JSONResponse:
    _require_writable_trip(_trip_id(request))
    body = await request.json()
    remember = bool(body.pop("remember_as_default", False))
    status = save_profile_from_dashboard(
        _trip_id(request), body, remember_as_default=remember
    )
    return JSONResponse(status)


async def trips(request: Request) -> JSONResponse:
    if request.method == "POST":
        return JSONResponse(create_trip_from_dashboard(await request.json()), status_code=201)
    return JSONResponse(trip_index())


async def put_trip(request: Request) -> JSONResponse:
    _require_writable_trip(_trip_id(request))
    return JSONResponse(update_trip_from_dashboard(_trip_id(request), await request.json()))


async def settings(request: Request) -> JSONResponse:
    if request.method == "PUT":
        return JSONResponse(save_settings_from_dashboard(await request.json()))
    return JSONResponse(settings_for_dashboard())


async def places(request: Request) -> JSONResponse:
    return JSONResponse(places_for_dashboard(_trip_id(request)))


async def pin_place(request: Request) -> JSONResponse:
    _require_writable_trip(_trip_id(request))
    body = await request.json()
    return JSONResponse(
        pin_from_dashboard(_trip_id(request), request.path_params["place_id"], bool(body["pinned"]))
    )


async def approve_selection_route(request: Request) -> JSONResponse:
    _require_writable_trip(_trip_id(request))
    return JSONResponse(approve_selection(_trip_id(request)))


async def approve_itinerary_route(request: Request) -> JSONResponse:
    _require_writable_trip(_trip_id(request))
    return JSONResponse(approve_itinerary(_trip_id(request)))


async def revise_itinerary_route(request: Request) -> JSONResponse:
    _require_writable_trip(_trip_id(request))
    return JSONResponse(
        revise_itinerary_from_dashboard(_trip_id(request), await request.json())
    )


async def reschedule_booking(request: Request) -> JSONResponse:
    _require_writable_trip(_trip_id(request))
    return JSONResponse(
        reschedule_booking_from_dashboard(
            _trip_id(request), request.path_params["place_id"], await request.json()
        )
    )


async def generate_selection(request: Request) -> JSONResponse:
    body = await request.json()
    trip_id = _trip_id(request)
    _require_live_trip(trip_id)
    with observed_run(trip_id, "curator", "propose"):
        plan = await propose_curated_plan(trip_id, body.get("feedback") or None)
    return JSONResponse(plan.model_dump(mode="json"))


async def generate_itinerary(request: Request) -> JSONResponse:
    plan = await _generate_itinerary(_trip_id(request))
    return JSONResponse(plan)


async def _generate_itinerary(trip_id: str) -> dict:
    _require_live_trip(trip_id)
    proposal = load_proposal(trip_id)
    by_id = {place.id: place for place in load_places(trip_id)}
    selected = [by_id[place_id] for place_id in proposal.plan.place_ids]
    current_routes = load_travel_times(trip_id)
    if (
        route_matrix_violations(selected, current_routes)
        or not travel_times_are_fresh(trip_id, selected)
    ):
        with observed_run(trip_id, "router", "routes_api"):
            await enrich_selected_routes(trip_id)
    with observed_run(trip_id, "planner", "sequence"):
        plan = await propose_itinerary(trip_id)
    return plan.model_dump(mode="json")


async def browser_routes(request: Request) -> JSONResponse:
    body = await request.json()
    if body.get("confirm") != "GOOGLE_MAPS_FALLBACK":
        raise ValueError("Google Maps fallback requires explicit confirmation.")
    trip_id = _trip_id(request)
    _require_live_trip(trip_id)
    matrix = await _browser_routes(trip_id)
    return JSONResponse({"route_pairs": len(matrix)})


async def _browser_routes(trip_id: str) -> dict[str, int]:
    root = Path(__file__).resolve().parent.parent
    launcher = subprocess.Popen(
        [str(root / "scripts" / "launch_chrome_debug.sh"), "--yes", "--keep-alive"],
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(40):
            try:
                require_chrome_debug()
                break
            except RuntimeError:
                await asyncio.sleep(0.25)
        else:
            raise RuntimeError("Controlled Chrome did not become ready for Google Maps routing.")
        with observed_run(trip_id, "router", "google_maps_browser"):
            matrix = await enrich_selected_routes_from_browser(trip_id)
        return matrix
    finally:
        if launcher.poll() is None:
            launcher.terminate()


async def get_job(request: Request) -> JSONResponse:
    return JSONResponse(jobs.public(request.path_params["job_id"]))


async def selection_job(request: Request) -> JSONResponse:
    body = await request.json()
    trip_id = _trip_id(request)
    _require_live_trip(trip_id)

    async def operation() -> dict:
        with observed_run(trip_id, "curator", "propose"):
            plan = await propose_curated_plan(trip_id, body.get("feedback") or None)
        return plan.model_dump(mode="json")

    return JSONResponse(
        jobs.start(key=f"{trip_id}:curator", label="Curating selection", operation=operation),
        status_code=202,
    )


async def itinerary_job(request: Request) -> JSONResponse:
    trip_id = _trip_id(request)

    async def operation() -> dict:
        return await _generate_itinerary(trip_id)

    return JSONResponse(
        jobs.start(key=f"{trip_id}:planner", label="Routing and planning", operation=operation),
        status_code=202,
    )


async def browser_routes_job(request: Request) -> JSONResponse:
    body = await request.json()
    if body.get("confirm") != "GOOGLE_MAPS_FALLBACK":
        raise ValueError("Google Maps fallback requires explicit confirmation.")
    trip_id = _trip_id(request)
    _require_live_trip(trip_id)

    async def operation() -> dict:
        matrix = await _browser_routes(trip_id)
        return {"route_pairs": len(matrix)}

    return JSONResponse(
        jobs.start(key=f"{trip_id}:maps-routes", label="Reading Google Maps routes", operation=operation),
        status_code=202,
    )


async def prepare_bookings(request: Request) -> JSONResponse:
    _require_writable_trip(_trip_id(request))
    return JSONResponse(prepare_booking_run(_trip_id(request)).model_dump(mode="json"))


async def discover_bookings(request: Request) -> JSONResponse:
    trip_id = _trip_id(request)
    _require_live_trip(trip_id)
    with observed_run(trip_id, "booker", "discover"):
        run = await discover_booking_paths(trip_id)
    return JSONResponse(run.model_dump(mode="json"))


async def authorize_bookings(request: Request) -> JSONResponse:
    _require_writable_trip(_trip_id(request))
    body = await request.json()
    if body.get("confirm") != "GO_BOOK":
        raise ValueError("Booking authorization requires GO_BOOK confirmation.")
    return JSONResponse(authorize_booking_run(_trip_id(request)).model_dump(mode="json"))


_booking_launchers: dict[str, subprocess.Popen] = {}


async def _launch_controlled_chrome() -> subprocess.Popen:
    root = Path(__file__).resolve().parent.parent
    launcher = subprocess.Popen(
        [str(root / "scripts" / "launch_chrome_debug.sh"), "--yes", "--keep-alive"],
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(80):
        try:
            require_chrome_debug()
            return launcher
        except RuntimeError:
            await asyncio.sleep(0.25)
    if launcher.poll() is None:
        launcher.terminate()
    raise RuntimeError("Controlled Chrome did not become ready for booking work.")


async def inspect_booking(request: Request) -> JSONResponse:
    body = await request.json()
    if body.get("confirm") != "INSPECT_BOOKING":
        raise ValueError("Booking inspection requires explicit confirmation.")
    trip_id = _trip_id(request)
    _require_live_trip(trip_id)
    place_id = request.path_params["place_id"]

    async def operation() -> dict:
        launcher = await _launch_controlled_chrome()
        try:
            with observed_run(trip_id, "booker", "inspect_form"):
                return await inspect_booking_form(trip_id, place_id)
        finally:
            if launcher.poll() is None:
                launcher.terminate()

    return JSONResponse(
        jobs.start(key=f"{trip_id}:inspect:{place_id}", label="Inspecting availability and fields", operation=operation),
        status_code=202,
    )


async def stage_booking(request: Request) -> JSONResponse:
    body = await request.json()
    if body.get("confirm") != "STAGE_BOOKING":
        raise ValueError("Form staging requires explicit profile-sharing confirmation.")
    trip_id = _trip_id(request)
    _require_live_trip(trip_id)
    place_id = request.path_params["place_id"]

    async def operation() -> dict:
        old = _booking_launchers.pop(trip_id, None)
        if old and old.poll() is None:
            old.terminate()
        launcher = await _launch_controlled_chrome()
        _booking_launchers[trip_id] = launcher
        try:
            with observed_run(trip_id, "booker", "stage_form"):
                return stage_booking_form(trip_id, place_id)
        except Exception:
            cleanup_chrome_debug()
            _booking_launchers.pop(trip_id, None)
            raise

    return JSONResponse(
        jobs.start(key=f"{trip_id}:stage:{place_id}", label="Staging booking form", operation=operation),
        status_code=202,
    )


async def submit_booking(request: Request) -> JSONResponse:
    body = await request.json()
    if body.get("confirm") != "SUBMIT_BOOKING":
        raise ValueError("Final reservation submission requires explicit confirmation.")
    trip_id = _trip_id(request)
    _require_live_trip(trip_id)
    place_id = request.path_params["place_id"]
    try:
        require_chrome_debug()
        with observed_run(trip_id, "booker", "submit_booking"):
            result = submit_staged_booking(trip_id, place_id)
        return JSONResponse(result)
    finally:
        cleanup_chrome_debug()
        launcher = _booking_launchers.pop(trip_id, None)
        if launcher and launcher.poll() is None:
            launcher.terminate()


async def cancel_booking(request: Request) -> JSONResponse:
    body = await request.json()
    if body.get("confirm") != "CANCEL_BOOKING":
        raise ValueError("Cancellation requires explicit destructive-action confirmation.")
    trip_id = _trip_id(request)
    _require_live_trip(trip_id)
    place_id = request.path_params["place_id"]
    launcher = await _launch_controlled_chrome()
    try:
        with observed_run(trip_id, "booker", "cancel_booking"):
            return JSONResponse(cancel_confirmed_booking(trip_id, place_id))
    finally:
        cleanup_chrome_debug()
        if launcher.poll() is None:
            launcher.terminate()


async def ingest_list_job(request: Request) -> JSONResponse:
    body = await request.json()
    if body.get("confirm") != "READ_GOOGLE_MAPS_LIST":
        raise ValueError("Saved-list refresh requires explicit Google Maps access confirmation.")
    trip_id = _trip_id(request)
    _require_live_trip(trip_id)
    list_name = load_settings().list_name

    async def operation() -> dict:
        launcher = await _launch_controlled_chrome()
        try:
            with observed_run(trip_id, "ingestion", "refresh_saved_list"):
                result = await ingest_google_maps_list(trip_id, list_name)
            return {"list_name": list_name, "total_scraped": result.total_scraped, "kept": result.kept}
        finally:
            if launcher.poll() is None:
                launcher.terminate()

    return JSONResponse(
        jobs.start(key=f"{trip_id}:ingestion", label=f"Reading Google Maps list: {list_name}", operation=operation),
        status_code=202,
    )


async def agents(request: Request) -> JSONResponse:
    return JSONResponse(agent_control_room())


async def put_agent(request: Request) -> JSONResponse:
    return JSONResponse(save_agent(request.path_params["agent_name"], await request.json()))


async def eval_agent(request: Request) -> JSONResponse:
    body = await request.json()
    return JSONResponse(run_agent_evals(request.path_params["agent_name"], body["trip_id"]))


async def rollback_agent(request: Request) -> JSONResponse:
    body = await request.json()
    return JSONResponse(
        rollback_agent_prompt(request.path_params["agent_name"], body["fingerprint"])
    )


async def backups(request: Request) -> JSONResponse:
    if request.method == "POST":
        return JSONResponse(create_backup(label="dashboard"), status_code=201)
    return JSONResponse(list_backups())


async def restore_local_backup(request: Request) -> JSONResponse:
    body = await request.json()
    return JSONResponse(
        restore_backup(body["name"], confirm=body.get("confirm", ""))
    )


async def provider_readiness(request: Request) -> JSONResponse:
    if request.method == "PUT":
        return JSONResponse(
            save_provider_readiness(
                request.path_params["provider"], await request.json()
            )
        )
    return JSONResponse(load_provider_readiness())


async def local_error(request: Request, error: Exception) -> JSONResponse:
    headers = {}
    origin = request.headers.get("origin")
    if origin in {"http://127.0.0.1:3000", "http://localhost:3000"}:
        headers["Access-Control-Allow-Origin"] = origin
    if isinstance(error, (ValueError, KeyError, FileNotFoundError, RuntimeError)):
        return JSONResponse({"error": str(error)}, status_code=400, headers=headers)
    return JSONResponse({"error": "The local dashboard action failed."}, status_code=500, headers=headers)


app = Starlette(
    routes=[
        Route("/api/trips", trips, methods=["GET", "POST"]),
        Route("/api/trips/{trip_id}", put_trip, methods=["PUT"]),
        Route("/api/trips/{trip_id}/snapshot", snapshot, methods=["GET"]),
        Route("/api/trips/{trip_id}/places", places, methods=["GET"]),
        Route("/api/trips/{trip_id}/places/refresh/jobs", ingest_list_job, methods=["POST"]),
        Route("/api/trips/{trip_id}/places/{place_id}/pin", pin_place, methods=["PUT"]),
        Route("/api/trips/{trip_id}/selection/approve", approve_selection_route, methods=["POST"]),
        Route("/api/trips/{trip_id}/selection/generate", generate_selection, methods=["POST"]),
        Route("/api/trips/{trip_id}/selection/jobs", selection_job, methods=["POST"]),
        Route("/api/trips/{trip_id}/itinerary/approve", approve_itinerary_route, methods=["POST"]),
        Route("/api/trips/{trip_id}/itinerary", revise_itinerary_route, methods=["PUT"]),
        Route("/api/trips/{trip_id}/itinerary/generate", generate_itinerary, methods=["POST"]),
        Route("/api/trips/{trip_id}/itinerary/jobs", itinerary_job, methods=["POST"]),
        Route("/api/trips/{trip_id}/routes/google-maps", browser_routes, methods=["POST"]),
        Route("/api/trips/{trip_id}/routes/google-maps/jobs", browser_routes_job, methods=["POST"]),
        Route("/api/jobs/{job_id}", get_job, methods=["GET"]),
        Route("/api/trips/{trip_id}/bookings/prepare", prepare_bookings, methods=["POST"]),
        Route("/api/trips/{trip_id}/bookings/discover", discover_bookings, methods=["POST"]),
        Route("/api/trips/{trip_id}/bookings/authorize", authorize_bookings, methods=["POST"]),
        Route("/api/trips/{trip_id}/bookings/{place_id}/inspect/jobs", inspect_booking, methods=["POST"]),
        Route("/api/trips/{trip_id}/bookings/{place_id}/reschedule", reschedule_booking, methods=["POST"]),
        Route("/api/trips/{trip_id}/bookings/{place_id}/stage/jobs", stage_booking, methods=["POST"]),
        Route("/api/trips/{trip_id}/bookings/{place_id}/submit", submit_booking, methods=["POST"]),
        Route("/api/trips/{trip_id}/bookings/{place_id}/cancel", cancel_booking, methods=["POST"]),
        Route("/api/trips/{trip_id}/booking-profile", get_profile, methods=["GET"]),
        Route("/api/trips/{trip_id}/booking-profile", put_profile, methods=["PUT"]),
        Route("/api/settings", settings, methods=["GET", "PUT"]),
        Route("/api/agents", agents, methods=["GET"]),
        Route("/api/agents/{agent_name}", put_agent, methods=["PUT"]),
        Route("/api/agents/{agent_name}/evals/run", eval_agent, methods=["POST"]),
        Route("/api/agents/{agent_name}/rollback", rollback_agent, methods=["POST"]),
        Route("/api/backups", backups, methods=["GET", "POST"]),
        Route("/api/backups/restore", restore_local_backup, methods=["POST"]),
        Route("/api/providers", provider_readiness, methods=["GET"]),
        Route("/api/providers/{provider}", provider_readiness, methods=["PUT"]),
    ],
    exception_handlers={Exception: local_error},
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:3000", "http://localhost:3000"],
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["content-type"],
)
