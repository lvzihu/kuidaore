import asyncio
import tempfile
import unittest
import json
from datetime import date, time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core.budget import check_price_mix
from core.curation import (
    InvalidCuratorPlan,
    category_family,
    selection_variety,
    validate_curated_plan,
)
from core.curator_agent import _json_object
from core.feasibility import check_itinerary
from core.models import (
    BookingRun,
    BookingTask,
    BookingContactProfile,
    CuratedPlan,
    CuratorProposal,
    ItineraryPlan,
    ItineraryVisit,
    Place,
    PriceMixTier,
    PlannerProposal,
    Settings,
    Trip,
    derive_place_id,
)
from core.booking_store import (
    archive_booking_run,
    authorize_booking_run,
    load_booking_run,
    record_booking_outcome,
    save_booking_run,
    save_discovery_results,
    restore_archived_booking_run,
)
from core.booking_profile_store import (
    initialize_trip_booking_profile,
    load_trip_booking_profile,
    save_default_booking_profile,
    save_trip_booking_profile,
)
from dashboard.profile_service import save_profile_from_dashboard
from dashboard.jobs import LocalJobStore
from core.dashboard_snapshot import (
    _availability_display,
    _selection_versions_with_changes,
)
from core.local_chrome_form import fill_contact_and_cheapest_course
from core.place_cache import load_places, save_places
from core.run_history import load_run_history, observed_run
from core.routes_store import (
    route_matrix_violations,
    route_source_fingerprint,
    save_travel_times,
    travel_times_are_fresh,
)
from core.decision_log import load_decisions, record_decision
from core.eval_store import load_eval_cases, load_eval_history, save_eval_result
from dashboard.app_service import (
    revise_itinerary_from_dashboard,
    reschedule_booking_from_dashboard,
    save_agent,
    save_settings_from_dashboard,
    update_trip_from_dashboard,
)
from core.booker_staging import _staging_url, stage_booking_form
from core.booker_submit import submit_staged_booking
from core.booker_cancel import cancel_confirmed_booking
from core.booker_inspection import _availability_slots, inspect_booking_form
from core.local_chrome_form import FormFillResult
from core.provider_policy import manual_only_reason
from core.backup_store import create_backup, list_backups, restore_backup
from core.provider_session_store import load_provider_readiness, save_provider_readiness
from core.agents_config import load_prompt_versions, rollback_prompt, save_prompt
from core.planner_store import (
    approve_planner_proposal,
    load_planner_proposal_versions,
    restore_planner_proposal_version,
    save_planner_proposal,
)
from core.demo_seed import DEMO_TRIP_ID, seed_demo_trip
from dashboard.server import _require_live_trip, _require_writable_trip
from ingestion.curate_japan_list import (
    Candidate,
    CandidateResult,
    CurationProgress,
    _load_progress,
    _save_progress,
)
from ingestion.filters import category_from_detail, is_food_category
from enrichment.google_places import enrich_trip_places, normalize_hours, place_from_search, search_place
from enrichment.google_routes import compute_travel_matrix
import httpx


class DemoModeTests(unittest.TestCase):
    def test_demo_seed_is_fictional_idempotent_and_has_no_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "data"
            patches = (
                patch("core.trip_store.DATA_DIR", root),
                patch("core.trip_store.TRIPS_DIR", root / "trips"),
                patch("core.booking_profile_store.DATA_DIR", root),
                patch("core.booking_profile_store.DEFAULT_PROFILE_PATH", root / "private" / "booking-profile.json"),
                patch("core.place_cache.DATA_DIR", root),
                patch("core.place_cache.TRIPS_DIR", root / "trips"),
                patch("core.proposal_store.DATA_DIR", root),
                patch("core.planner_store.DATA_DIR", root),
                patch("core.routes_store.DATA_DIR", root),
                patch("core.booking_store.DATA_DIR", root),
                patch("core.run_history.DATA_DIR", root),
                patch("core.decision_log.DATA_DIR", root),
            )
            with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9], patches[10], patches[11]:
                first = seed_demo_trip()
                second = seed_demo_trip()
                self.assertEqual(first.id, DEMO_TRIP_ID)
                self.assertEqual(second.created_at, first.created_at)
                serialized = "\n".join(path.read_text() for path in root.rglob("*") if path.is_file())
                self.assertNotIn("@gmail.com", serialized)
                self.assertNotIn("GOOGLE_MAPS_API_KEY", serialized)
                self.assertIn("Sanitized V1 demonstration", serialized)

    def test_demo_external_actions_fail_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "read-only"):
            _require_live_trip(DEMO_TRIP_ID)
        with self.assertRaisesRegex(ValueError, "read-only"):
            _require_writable_trip(DEMO_TRIP_ID)
        _require_live_trip("personal-trip")
        _require_writable_trip("personal-trip")


class LocalRecoveryTests(unittest.TestCase):
    def test_backup_integrity_and_restore_with_safety_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "data"
            backup_dir = root / "backups"
            profile = root / "private" / "booking-profile.json"
            profile.parent.mkdir(parents=True)
            profile.write_text('{"first_name":"original"}')
            with (
                patch("core.backup_store.DATA_DIR", root),
                patch("core.backup_store.BACKUP_DIR", backup_dir),
            ):
                created = create_backup(label="test")
                self.assertTrue(created["contains_private_profile"])
                self.assertEqual((backup_dir / created["name"]).stat().st_mode & 0o777, 0o600)
                profile.write_text('{"first_name":"changed"}')
                restored = restore_backup(
                    created["name"], confirm="RESTORE_LOCAL_BACKUP"
                )
                self.assertEqual(json.loads(profile.read_text())["first_name"], "original")
                self.assertIn("before-restore", restored["safety_backup"])
                self.assertGreaterEqual(len(list_backups()), 2)

    def test_restore_rejects_missing_confirmation(self) -> None:
        with self.assertRaisesRegex(ValueError, "confirmation"):
            restore_backup("anything.zip", confirm="")


class ProviderReadinessTests(unittest.TestCase):
    def test_readiness_store_contains_no_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "provider-readiness.json"
            with (
                patch("core.provider_session_store.DATA_DIR", Path(temp_dir)),
                patch("core.provider_session_store.PATH", path),
            ):
                saved = save_provider_readiness(
                    "omakase", {"account_ready": True, "payment_ready": True}
                )
                self.assertTrue(saved["payment_ready"])
                raw = path.read_text().lower()
                self.assertNotIn("password", raw)
                self.assertNotIn("card_number", raw)
                self.assertTrue(load_provider_readiness()["omakase"]["account_ready"])


class PromptVersionTests(unittest.TestCase):
    def test_prompt_changes_are_versioned_and_reversible(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            agents = root / "agents"
            history = root / "history"
            agents.mkdir()
            (agents / "curator.md").write_text("first\n")
            with (
                patch("core.agents_config.AGENTS_DIR", agents),
                patch("core.agents_config.PROMPT_HISTORY_DIR", history),
            ):
                save_prompt("curator", "second")
                versions = load_prompt_versions("curator")
                old = next(item for item in versions if not item["is_current"])
                rollback_prompt("curator", old["fingerprint"])
                self.assertEqual((agents / "curator.md").read_text(), "first\n")


class PlaceIdTests(unittest.TestCase):
    def test_cid_is_preferred(self) -> None:
        url = "https://www.google.com/maps/place/X/data=!4m2!3m1!1s0xabc:0xdef"
        self.assertEqual(derive_place_id(url, "X"), "0xabc:0xdef")

    def test_missing_url_uses_normalized_name(self) -> None:
        self.assertEqual(derive_place_id(None, " Sushi Meino "), derive_place_id(None, "sushi meino"))

    def test_place_accepts_missing_url(self) -> None:
        place = Place.from_scraped("Sushi Meino", category="Sushi")
        self.assertIsNone(place.maps_url)
        self.assertEqual(place.category, "Sushi")

    def test_reingestion_preserves_enrichment_and_pins(self) -> None:
        enriched = Place.from_scraped("Sushi", "https://maps.example/sushi").model_copy(
            update={"address": "Tokyo", "price_level": 3, "lat": 35.6, "lng": 139.7, "pinned": True}
        )
        refreshed = Place.from_scraped("Sushi", "https://maps.example/sushi", category="Sushi")
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.place_cache.TRIPS_DIR", Path(temp_dir)):
                save_places("trip", [enriched])
                saved = save_places("trip", [refreshed])[0]
                self.assertTrue(saved.pinned)
                self.assertEqual(saved.address, "Tokyo")
                self.assertEqual(saved.price_level, 3)
                self.assertEqual(load_places("trip")[0].lat, 35.6)


class TripInputTests(unittest.TestCase):
    def test_party_size_defaults_to_two(self) -> None:
        trip = Trip(
            id="trip",
            created_at="now",
            start_date=date(2026, 9, 10),
            end_date=date(2026, 9, 17),
        )
        self.assertEqual(trip.party_size, 2)

    def test_booking_course_policy_defaults_to_cheapest(self) -> None:
        self.assertEqual(Settings().booking_course_policy, "cheapest")

    def test_saved_list_source_defaults_to_japan_list(self) -> None:
        self.assertEqual(Settings().list_name, "Japan List")


class DashboardServiceTests(unittest.TestCase):
    def test_dashboard_keeps_japan_list_as_recurring_source(self) -> None:
        with patch("dashboard.app_service.save_settings") as save:
            result = save_settings_from_dashboard({"list_name": "Starred places"})
        self.assertEqual(result["list_name"], "Japan List")
        self.assertEqual(save.call_args.args[0].list_name, "Japan List")

    def test_trip_update_validates_date_order(self) -> None:
        from core.trip_store import save_trip

        trip = Trip(
            id="trip",
            created_at="now",
            start_date=date(2026, 9, 10),
            end_date=date(2026, 9, 17),
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.trip_store.TRIPS_DIR", Path(temp_dir)):
                save_trip(trip)
                updated = update_trip_from_dashboard("trip", {"party_size": 3})
                self.assertEqual(updated["party_size"], 3)
                with self.assertRaisesRegex(ValueError, "end date"):
                    update_trip_from_dashboard("trip", {"start_date": "2026-09-20"})

    def test_schedule_edit_is_validated_before_it_replaces_proposal(self) -> None:
        trip = Trip(
            id="trip",
            created_at="now",
            start_date=date(2026, 9, 10),
            end_date=date(2026, 9, 17),
        )
        place = Place.from_scraped("Sushi", category="Sushi")
        visit = ItineraryVisit(
            place_id=place.id,
            date=date(2026, 9, 10),
            start_time=time(12),
            end_time=time(13),
        )
        selection = CuratorProposal(
            trip_id="trip",
            created_at="now",
            status="approved",
            plan=CuratedPlan(place_ids=[place.id], rationale="test"),
        )
        planner = PlannerProposal(
            trip_id="trip",
            created_at="now",
            plan=ItineraryPlan(visits=[visit], rationale="test"),
        )
        with (
            patch("dashboard.app_service.load_booking_run", side_effect=FileNotFoundError),
            patch("dashboard.app_service.load_proposal", return_value=selection),
            patch("dashboard.app_service.load_planner_proposal", return_value=planner),
            patch("dashboard.app_service.load_trip", return_value=trip),
            patch("dashboard.app_service.load_places", return_value=[place]),
            patch("dashboard.app_service.load_travel_times", return_value={}),
            patch("dashboard.app_service.travel_times_are_fresh", return_value=True),
            patch(
                "dashboard.app_service.check_itinerary",
                return_value=SimpleNamespace(passes=True, violations=[]),
            ) as validate,
            patch("dashboard.app_service.save_planner_proposal", return_value=planner) as save,
        ):
            result = revise_itinerary_from_dashboard(
                "trip", {"visits": [visit.model_dump(mode="json")]}
            )
        self.assertEqual(result["status"], "proposed")
        validate.assert_called_once()
        save.assert_called_once()

    def test_schedule_edit_is_locked_after_booking_preparation(self) -> None:
        with patch("dashboard.app_service.load_booking_run", return_value=object()):
            with self.assertRaisesRegex(ValueError, "booking preparation has started"):
                revise_itinerary_from_dashboard("trip", {"visits": []})

    def test_provider_slot_reschedule_archives_authority_and_requires_reapproval(self) -> None:
        place = Place.from_scraped("Kaneko", category="Sushi").model_copy(
            update={"hours": {"thursday": ["17:00-23:00"]}}
        )
        trip = Trip(
            id="trip", created_at="now", start_date=date(2026, 10, 14),
            end_date=date(2026, 10, 16), party_size=2,
        )
        visit = ItineraryVisit(
            place_id=place.id, date=date(2026, 10, 14),
            start_time=time(18), end_time=time(20),
        )
        planner = PlannerProposal(
            trip_id="trip", created_at="now", status="approved",
            plan=ItineraryPlan(visits=[visit], rationale="Original"),
        )
        selection = CuratorProposal(
            trip_id="trip", created_at="now", status="approved",
            plan=CuratedPlan(place_ids=[place.id], rationale="Selected"),
        )
        task = BookingTask(
            place_id=place.id, date=visit.date, start_time=visit.start_time,
            party_size=2, status="ready",
            available_slots=[{
                "date": "2026-10-15", "start_time": "18:30",
                "min_party_size": 2, "max_party_size": 3,
            }],
        )
        run = BookingRun(
            trip_id="trip", created_at="now", status="in_progress",
            authorized_at="now", tasks=[task],
        )

        def save_revised(trip_id, plan):
            return PlannerProposal(trip_id=trip_id, created_at="later", plan=plan)

        with (
            patch("dashboard.app_service.load_booking_run", return_value=run),
            patch("dashboard.app_service.load_planner_proposal", return_value=planner),
            patch("dashboard.app_service.load_trip", return_value=trip),
            patch("dashboard.app_service.load_places", return_value=[place]),
            patch("dashboard.app_service.load_proposal", return_value=selection),
            patch("dashboard.app_service.load_travel_times", return_value={}),
            patch("dashboard.app_service.travel_times_are_fresh", return_value=True),
            patch(
                "dashboard.app_service.check_itinerary",
                return_value=SimpleNamespace(passes=True, violations=[]),
            ),
            patch(
                "dashboard.app_service.archive_booking_run",
                return_value=Path("/tmp/booking-run-test.json"),
            ) as archive,
            patch("dashboard.app_service.save_planner_proposal", side_effect=save_revised) as save,
            patch(
                "dashboard.app_service.load_planner_proposal_versions",
                return_value=[{"version": 1}, {"version": 2}],
            ),
            patch("dashboard.app_service.record_decision") as decision,
        ):
            result = reschedule_booking_from_dashboard(
                "trip", place.id,
                {"date": "2026-10-15", "start_time": "18:30"},
            )
        revised = save.call_args.args[1]
        self.assertEqual(revised.visits[0].date, date(2026, 10, 15))
        self.assertEqual(revised.visits[0].start_time, time(18, 30))
        self.assertEqual(revised.visits[0].end_time, time(20, 30))
        self.assertTrue(result["requires_reapproval"])
        self.assertEqual(result["planner_version"], 2)
        archive.assert_called_once()
        decision.assert_called_once()

    def test_agent_editor_rejects_unknown_agent_and_non_claude_model(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "curator.md").write_text("Original\n")
            (root / "models.json").write_text(json.dumps({"curator": "claude-sonnet-5"}))
            with patch("core.agents_config.AGENTS_DIR", root):
                with self.assertRaisesRegex(ValueError, "Unknown"):
                    save_agent("intruder", {"prompt": "Nope"})
                with self.assertRaisesRegex(ValueError, "Claude"):
                    save_agent("curator", {"model": "gpt-example"})


class PlannerVersionTests(unittest.TestCase):
    def test_planner_versions_preserve_and_restore_prior_schedule_as_proposed(self) -> None:
        first = ItineraryPlan(
            visits=[{
                "place_id": "one", "date": "2026-09-10",
                "start_time": "12:00", "end_time": "13:00",
            }],
            rationale="first",
        )
        second = first.model_copy(
            update={"visits": [first.visits[0].model_copy(update={"start_time": time(18), "end_time": time(19)})], "rationale": "second"}
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.planner_store.DATA_DIR", Path(temp_dir)):
                save_planner_proposal("trip", first)
                approve_planner_proposal("trip")
                save_planner_proposal("trip", second)
                versions = load_planner_proposal_versions("trip")
                self.assertEqual([item["version"] for item in versions], [1, 2])
                self.assertEqual(versions[0]["status"], "approved")
                restored = restore_planner_proposal_version("trip", 1)
                self.assertEqual(restored.status, "proposed")
                self.assertEqual(restored.plan.rationale, "first")
                self.assertEqual(len(load_planner_proposal_versions("trip")), 3)


class RouteFreshnessTests(unittest.TestCase):
    def test_route_cache_is_bound_to_place_coordinates(self) -> None:
        place = Place.from_scraped("Sushi", category="Sushi").model_copy(
            update={"lat": 35.68, "lng": 139.76}
        )
        moved = place.model_copy(update={"lng": 139.80})
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.routes_store.DATA_DIR", Path(temp_dir)):
                save_travel_times("trip", {"a->b": 12}, source_places=[place])
                self.assertTrue(travel_times_are_fresh("trip", [place]))
                self.assertFalse(travel_times_are_fresh("trip", [moved]))

    def test_route_matrix_validates_exact_directed_pairs(self) -> None:
        one = Place.from_scraped("One")
        two = Place.from_scraped("Two")
        complete = {f"{one.id}->{two.id}": 10, f"{two.id}->{one.id}": 12}
        self.assertEqual(route_matrix_violations([one, two], complete), [])
        violations = route_matrix_violations(
            [one, two], {f"{one.id}->{two.id}": -1, "wrong->pair": 3}
        )
        self.assertTrue(any("Missing" in item for item in violations))
        self.assertTrue(any("Unexpected" in item for item in violations))
        self.assertTrue(any("Invalid" in item for item in violations))
        self.assertEqual(
            route_source_fingerprint([one, two]),
            route_source_fingerprint([two, one]),
        )


class BookingDiscoveryTests(unittest.TestCase):
    def test_provider_terms_can_force_manual_booking(self) -> None:
        reason = manual_only_reason("https://reserve.pokemon-cafe.jp/reservations")
        self.assertIn("user must complete", reason)
        self.assertIsNone(manual_only_reason("https://yoyaku.tabelog.com/yoyaku/"))

    def test_requires_complete_validated_results(self) -> None:
        task = BookingTask(
            place_id="place",
            date=date(2026, 9, 10),
            start_time=time(18),
            party_size=2,
        )
        run = BookingRun(trip_id="trip", created_at="now", tasks=[task])
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.booking_store.DATA_DIR", Path(temp_dir)):
                save_booking_run(run)
                saved = save_discovery_results(
                    "trip",
                    [{
                        "place_id": "place",
                        "status": "ready",
                        "booking_method": "official site",
                        "reservation_url": "https://example.com/reserve",
                        "note": "reservation page",
                    }],
                )
                self.assertEqual(saved.status, "discovered")
                self.assertEqual(load_booking_run("trip").tasks[0].status, "ready")

    def test_booking_run_archive_is_recoverable(self) -> None:
        task = BookingTask(
            place_id="place", date=date(2026, 9, 10),
            start_time=time(18), party_size=2,
        )
        run = BookingRun(trip_id="trip", created_at="now", tasks=[task])
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.booking_store.DATA_DIR", Path(temp_dir)):
                save_booking_run(run)
                archived = archive_booking_run("trip", reason="Rescheduled")
                with self.assertRaises(FileNotFoundError):
                    load_booking_run("trip")
                self.assertEqual(archived.with_suffix(".reason.txt").read_text(), "Rescheduled\n")
                restore_archived_booking_run("trip", archived)
                self.assertEqual(load_booking_run("trip").trip_id, "trip")

    def test_rejects_ready_result_without_url(self) -> None:
        task = BookingTask(
            place_id="place",
            date=date(2026, 9, 10),
            start_time=time(18),
            party_size=2,
        )
        run = BookingRun(trip_id="trip", created_at="now", tasks=[task])
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.booking_store.DATA_DIR", Path(temp_dir)):
                save_booking_run(run)
                with self.assertRaises(ValueError):
                    save_discovery_results(
                        "trip", [{"place_id": "place", "status": "ready"}]
                    )

    def test_needs_user_result_preserves_provider_handoff_url(self) -> None:
        task = BookingTask(
            place_id="place",
            date=date(2026, 9, 10),
            start_time=time(18),
            party_size=2,
        )
        run = BookingRun(trip_id="trip", created_at="now", tasks=[task])
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.booking_store.DATA_DIR", Path(temp_dir)):
                save_booking_run(run)
                saved = save_discovery_results(
                    "trip",
                    [{
                        "place_id": "place",
                        "status": "needs_user",
                        "booking_method": "OMAKASE account handoff",
                        "reservation_url": "https://omakase.in/en/r/example",
                        "note": "Account setup is required before exact inventory is visible.",
                    }],
                )
                self.assertEqual(saved.tasks[0].status, "needs_user")
                self.assertEqual(
                    saved.tasks[0].reservation_url,
                    "https://omakase.in/en/r/example",
                )

    def test_omakase_availability_slots_are_structured_and_bounded(self) -> None:
        slots = _availability_slots({
            "available_slots": [{
                "date": "2026-10-15",
                "start_time": "18:30",
                "min_party_size": 2,
                "max_party_size": 3,
            }]
        })
        self.assertEqual(slots[0].date, date(2026, 10, 15))
        self.assertEqual(slots[0].start_time, time(18, 30))
        self.assertEqual(slots[0].max_party_size, 3)
        with self.assertRaisesRegex(ValueError, "more than 20"):
            _availability_slots({"available_slots": [{}] * 21})

        task = BookingTask(
            place_id="place",
            date=date(2026, 10, 15),
            start_time=time(18, 30),
            party_size=2,
            available_slots=slots,
            booking_window_end=date(2026, 10, 31),
            next_release="TBD",
        )
        display = _availability_display(task)
        self.assertIn("2026-10-15 at 18:30 · 2-3 guests", display[0])
        self.assertEqual(display[-1], "Current booking window ends 2026-10-31")

    def test_authorization_and_confirmation_evidence_gate(self) -> None:
        task = BookingTask(
            place_id="place",
            date=date(2026, 9, 10),
            start_time=time(18),
            party_size=2,
            status="ready",
            reservation_url="https://example.com/reserve",
        )
        run = BookingRun(
            trip_id="trip", created_at="now", status="discovered", tasks=[task]
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                patch("core.booking_store.DATA_DIR", Path(temp_dir)),
                patch(
                    "core.booking_store.booking_profile_status",
                    return_value={"complete": True},
                ),
            ):
                save_booking_run(run)
                authorized = authorize_booking_run("trip")
                self.assertIsNotNone(authorized.authorized_at)
                with self.assertRaises(ValueError):
                    record_booking_outcome("trip", "place", "booked")
                completed = record_booking_outcome(
                    "trip", "place", "booked", confirmation_reference="ABC123"
                )
                self.assertEqual(completed.status, "completed")

    def test_derives_tabelog_staging_url_from_approved_task(self) -> None:
        task = BookingTask(
            place_id="place",
            date=date(2026, 9, 14),
            start_time=time(18),
            party_size=2,
            status="ready",
            reservation_url=(
                "https://yoyaku.tabelog.com/yoyaku/net_booking_form/index?rcd=13191933"
            ),
        )
        url = _staging_url(task)
        self.assertIn("member=2", url)
        self.assertIn("visit_date=20260914", url)
        self.assertIn("visit_time=1800", url)

    def test_submit_requires_authorized_staged_task_and_confirmation(self) -> None:
        task = BookingTask(
            place_id="place",
            date=date(2026, 9, 14),
            start_time=time(18),
            party_size=2,
            status="ready",
            reservation_url="https://example.com",
            form_staged=True,
        )
        run = BookingRun(
            trip_id="trip",
            created_at="now",
            status="in_progress",
            authorized_at="now",
            tasks=[task],
        )

        class FakePage:
            def __init__(self):
                self.calls = 0

            def evaluate(self, expression):
                self.calls += 1
                if self.calls == 1:
                    return {"ready": True, "submit_label": "Reserve", "terms_checked": True}
                if self.calls == 2:
                    return True
                return {"confirmed": True, "reference": "ABC123", "url": "https://done"}

        with (
            patch("core.booker_submit.load_booking_run", return_value=run),
            patch("core.booker_submit.record_booking_outcome") as record,
            patch("core.booker_submit.time.sleep"),
        ):
            result = submit_staged_booking("trip", "place", FakePage())
        self.assertEqual(result["status"], "booked")
        record.assert_called_once_with(
            "trip",
            "place",
            "booked",
            confirmation_reference="ABC123",
            note="Reservation confirmation detected after authorized submission.",
            management_url="https://done",
        )

    def test_staging_allows_an_a_la_carte_form_without_priced_course(self) -> None:
        task = BookingTask(
            place_id="place",
            date=date(2026, 9, 14),
            start_time=time(18),
            party_size=2,
            status="ready",
            availability="available",
            staging_url="https://example.com/reserve",
        )
        run = BookingRun(trip_id="trip", created_at="now", status="discovered", tasks=[task])
        profile = BookingContactProfile(
            first_name="A", last_name="B", first_name_kana="エー",
            last_name_kana="ビー", phone="1234567", email="a@example.com",
        )

        class FakePage:
            def navigate(self, url):
                self.url = url

        with (
            patch("core.booker_staging.load_booking_run", return_value=run),
            patch("core.booker_staging.load_trip_booking_profile", return_value=profile),
            patch(
                "core.booker_staging.fill_contact_and_cheapest_course",
                return_value=FormFillResult(populated={}, missing=[], cheapest_course=None),
            ),
            patch("core.booker_staging.save_booking_run") as save,
        ):
            result = stage_booking_form("trip", "place", FakePage())
        self.assertTrue(result["contact_fields_populated"])
        self.assertIsNone(result["selected_course"])
        self.assertTrue(save.call_args.args[0].tasks[0].form_staged)

    def test_cancellation_requires_confirmation_evidence(self) -> None:
        task = BookingTask(
            place_id="place",
            date=date(2026, 9, 14),
            start_time=time(18),
            party_size=2,
            status="booked",
            confirmation_reference="BOOK123",
            management_url="https://example.com/manage",
        )
        run = BookingRun(
            trip_id="trip", created_at="now", status="completed",
            authorized_at="now", tasks=[task],
        )

        class FakePage:
            def navigate(self, url):
                self.url = url

            def evaluate(self, expression):
                if "const canceled" in expression:
                    return {"canceled": True, "reference": "CANCEL123", "url": self.url}
                return True

        with (
            patch("core.booker_cancel.load_booking_run", return_value=run),
            patch("core.booker_cancel.record_cancellation_outcome") as record,
            patch("core.booker_cancel.time.sleep"),
        ):
            result = cancel_confirmed_booking("trip", "place", FakePage())
        self.assertEqual(result["status"], "canceled")
        record.assert_called_once_with(
            "trip", "place", cancellation_reference="CANCEL123",
            note="Cancellation confirmation detected after explicit user-authorized cancellation.",
        )


class BookingInspectionRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_only_inspection_retries_one_invalid_model_response(self) -> None:
        task = BookingTask(
            place_id="place",
            date=date(2026, 9, 14),
            start_time=time(18),
            party_size=2,
            status="ready",
            reservation_url="https://example.com/reserve",
        )
        run = BookingRun(trip_id="trip", created_at="now", tasks=[task])
        valid = {
            "availability": "available",
            "available_slots": [],
            "required_fields": [],
            "blockers": [],
            "evidence": "slot visible",
        }
        with (
            patch("core.booker_inspection.load_booking_run", return_value=run),
            patch("core.booker_inspection.save_booking_run") as save,
            patch("core.booker_inspection.require_chrome_debug"),
            patch("core.booker_inspection.cleanup_chrome_debug"),
            patch("core.booker_inspection.load_model", return_value="claude-sonnet-5"),
            patch("core.booker_inspection.load_prompt", return_value="inspect"),
            patch(
                "core.booker_inspection._inspection_response",
                side_effect=[{"availability": "bad"}, valid],
            ) as response,
        ):
            result = await inspect_booking_form("trip", "place")
        self.assertEqual(result["availability"], "available")
        self.assertEqual(response.await_count, 2)
        save.assert_called_once()


class BookingProfileTests(unittest.TestCase):
    def test_trip_copies_default_and_can_override_independently(self) -> None:
        default = BookingContactProfile(
            first_name="A",
            last_name="B",
            first_name_kana="エー",
            last_name_kana="ビー",
            phone="1234567",
            email="a@example.com",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            with (
                patch("core.booking_profile_store.DATA_DIR", root),
                patch(
                    "core.booking_profile_store.DEFAULT_PROFILE_PATH",
                    root / "private" / "booking-profile.json",
                ),
            ):
                save_default_booking_profile(default)
                copied = initialize_trip_booking_profile("trip")
                self.assertEqual(copied, default)
                save_trip_booking_profile(
                    "trip", copied.model_copy(update={"phone": "7654321"})
                )
                self.assertEqual(load_trip_booking_profile("trip").phone, "7654321")
                self.assertEqual(initialize_trip_booking_profile("other").phone, "1234567")

    def test_dashboard_save_can_remember_default_without_returning_pii(self) -> None:
        payload = {
            "first_name": "A",
            "last_name": "B",
            "first_name_kana": "エー",
            "last_name_kana": "ビー",
            "phone": "+1 555 555 0100",
            "email": "a@example.com",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            with (
                patch("core.booking_profile_store.DATA_DIR", root),
                patch(
                    "core.booking_profile_store.DEFAULT_PROFILE_PATH",
                    root / "private" / "booking-profile.json",
                ),
            ):
                status = save_profile_from_dashboard(
                    "trip", payload, remember_as_default=True
                )
                self.assertTrue(status["complete"])
                self.assertTrue(status["tabelog_ready"])
                self.assertFalse(status["omakase_ready"])
                self.assertFalse(status["has_japanese_phone"])
                self.assertNotIn("email", status)

    def test_provider_readiness_uses_only_reusable_noncredential_fields(self) -> None:
        profile = BookingContactProfile(
            first_name="A", last_name="B", first_name_kana="エー",
            last_name_kana="ビー", phone="+1 555 555 0100",
            email="a@example.com", first_name_latin="A", last_name_latin="B",
            residence_country="United States", preferred_language="English",
            postal_code="98101", city="Seattle", address_line="1 Main St",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.booking_profile_store.DATA_DIR", Path(temp_dir)):
                save_trip_booking_profile("trip", profile)
                from core.booking_profile_store import booking_profile_status
                status = booking_profile_status("trip")
                self.assertTrue(status["tabelog_ready"])
                self.assertTrue(status["hotpepper_ready"])
                self.assertTrue(status["omakase_ready"])

    def test_hotpepper_readiness_does_not_require_postal_address(self) -> None:
        profile = BookingContactProfile(
            first_name="A",
            last_name="B",
            first_name_kana="エー",
            last_name_kana="ビー",
            phone="1234567",
            email="a@example.com",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.booking_profile_store.DATA_DIR", Path(temp_dir)):
                save_trip_booking_profile("trip", profile)
                from core.booking_profile_store import booking_profile_status
                status = booking_profile_status("trip")
                self.assertTrue(status["complete"])
                self.assertTrue(status["hotpepper_ready"])
                self.assertFalse(status["has_address"])

    def test_omakase_readiness_uses_required_signup_fields_only(self) -> None:
        profile = BookingContactProfile(
            first_name="A",
            last_name="B",
            phone="1234567",
            email="a@example.com",
            residence_country="United States",
            preferred_language="English",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.booking_profile_store.DATA_DIR", Path(temp_dir)):
                save_trip_booking_profile("trip", profile)
                from core.booking_profile_store import booking_profile_status
                status = booking_profile_status("trip")
                self.assertFalse(status["complete"])
                self.assertFalse(status["has_latin_name"])
                self.assertTrue(status["omakase_ready"])

    def test_local_form_adapter_returns_only_redacted_status(self) -> None:
        profile = BookingContactProfile(
            first_name="A",
            last_name="B",
            first_name_kana="エー",
            last_name_kana="ビー",
            phone="1234567",
            email="private@example.com",
        )

        class FakePage:
            def evaluate(self, expression):
                self.expression = expression
                return {
                    "populated": {"email": True, "phone": True},
                    "missing": [],
                    "cheapest_course": {"name": "Course", "price_per_person": 2250},
                }

        page = FakePage()
        result = fill_contact_and_cheapest_course(profile, page)
        self.assertEqual(result.cheapest_course["price_per_person"], 2250)
        self.assertNotIn("private@example.com", repr(result))
        self.assertIn("person_name1", page.expression)
        self.assertIn("person_name2", page.expression)
        self.assertIn("kana_name1", page.expression)
        self.assertIn("kana_name2", page.expression)
        self.assertIn("mailMagazineFlg", page.expression)
        self.assertIn("requiresKana", page.expression)
        self.assertIn("full_name", page.expression)
        self.assertIn("orders_attributes", page.expression)
        self.assertIn("reservation_customer_allow_marketing", page.expression)


class RunHistoryTests(unittest.TestCase):
    def test_records_lifecycle_without_error_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.run_history.DATA_DIR", Path(temp_dir)):
                with self.assertRaisesRegex(ValueError, "secret detail"):
                    with observed_run("trip", "booker", "stage_form"):
                        raise ValueError("secret detail")
                events = load_run_history("trip")
                self.assertEqual([item["status"] for item in events], ["started", "failed"])
                self.assertEqual(events[-1]["error_type"], "ValueError")
                self.assertNotIn("secret detail", json.dumps(events))


class DashboardJobTests(unittest.IsolatedAsyncioTestCase):
    async def test_job_completes_and_exposes_result(self) -> None:
        store = LocalJobStore()

        async def operation():
            return {"count": 5}

        started = store.start(key="trip:planner", label="Planning", operation=operation)
        await asyncio.sleep(0)
        job = store.public(started["job_id"])
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["result"], {"count": 5})
        self.assertNotIn("key", job)

    async def test_duplicate_active_job_is_not_started_twice(self) -> None:
        store = LocalJobStore()
        release = asyncio.Event()
        calls = 0

        async def operation():
            nonlocal calls
            calls += 1
            await release.wait()

        first = store.start(key="trip:curator", label="Curating", operation=operation)
        await asyncio.sleep(0)
        second = store.start(key="trip:curator", label="Curating", operation=operation)
        self.assertEqual(first["job_id"], second["job_id"])
        self.assertEqual(calls, 1)
        release.set()
        await asyncio.sleep(0)


class EvalInfrastructureTests(unittest.TestCase):
    def test_eval_run_persists_prompt_and_model_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            agents = root / "agents"
            agents.mkdir()
            (agents / "curator.md").write_text("Choose varied places.\n")
            (agents / "models.json").write_text(json.dumps({"curator": "claude-sonnet-5"}))
            with (
                patch("core.agents_config.AGENTS_DIR", agents),
                patch("core.eval_store.DATA_DIR", root / "data"),
            ):
                result = save_eval_result(
                    "curator", "trip", [{"name": "pins", "passed": True, "detail": "ok"}]
                )
                history = load_eval_history("curator")
                self.assertTrue(result["passed"])
                self.assertEqual(result["model"], "claude-sonnet-5")
                self.assertEqual(result["prompt_fingerprint"], "legacy-unknown")
                self.assertEqual(len(result["current_prompt_fingerprint"]), 12)
                self.assertEqual(history[-1]["eval_run_id"], result["eval_run_id"])

    def test_eval_cases_are_data_not_dashboard_code(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "planner.json").write_text(json.dumps([
                {"id": "feasible", "type": "deterministic", "property": "No conflicts"}
            ]))
            with patch("core.eval_store.EVALS_DIR", root):
                self.assertEqual(load_eval_cases("planner")[0]["id"], "feasible")


class DecisionLogTests(unittest.TestCase):
    def test_records_reversible_decision_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("core.decision_log.DATA_DIR", Path(temp_dir)):
                record_decision(
                    "trip",
                    component="booker",
                    decision="Pause before transmitting a new contact field",
                    rationale="The new field needs destination-specific authorization.",
                    reversible=True,
                    rollback="Resume after explicit authorization.",
                    status="awaiting_authorization",
                )
                decisions = load_decisions("trip")
                self.assertEqual(len(decisions), 1)
                self.assertTrue(decisions[0]["reversible"])
                self.assertEqual(decisions[0]["status"], "awaiting_authorization")


class FilterTests(unittest.TestCase):
    def test_extracts_category_line(self) -> None:
        detail = "Unatoto Asakusa\n4.3(2,659)\n¥1,000–2,000\n· Unagi restaurant"
        self.assertEqual(category_from_detail(detail), "Unagi restaurant")
        self.assertTrue(is_food_category(category_from_detail(detail)))

    def test_rejects_non_food_category(self) -> None:
        self.assertFalse(is_food_category("Art museum"))

    def test_accepts_cuisine_only_and_shop_categories(self) -> None:
        for category in ("Cake shop", "Chinese", "Thai", "Pizza", "Hawaiian"):
            with self.subTest(category=category):
                self.assertTrue(is_food_category(category))


class ProgressTests(unittest.TestCase):
    def test_progress_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("ingestion.curate_japan_list.DATA_DIR", Path(temp_dir)):
                progress = CurationProgress(
                    source_list="Starred places",
                    destination_list="Japan List",
                    candidates=[Candidate("key", "Sushi Meino", "Sushi")],
                    results={"key": CandidateResult("Sushi Meino", "saved", "Tokyo, Japan")},
                )
                _save_progress(progress)
                loaded = _load_progress("Starred places", "Japan List")
                self.assertEqual(loaded, progress)


class BudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tiers = [
            PriceMixTier(label="cheap", count=2, max_price_level=1),
            PriceMixTier(label="splurge", count=1, min_price_level=4),
            PriceMixTier(label="flexible", count=1),
        ]

    def test_allocates_overlapping_flexible_tier(self) -> None:
        places = [
            Place.from_scraped("Cheap one").model_copy(update={"price_level": 1}),
            Place.from_scraped("Cheap two").model_copy(update={"price_level": 1}),
            Place.from_scraped("Splurge").model_copy(update={"price_level": 4}),
            Place.from_scraped("Unknown"),
        ]
        report = check_price_mix(places, self.tiers)
        self.assertTrue(report.passes)
        self.assertEqual(report.allocations[-1].place_ids, [places[-1].id])

    def test_rejects_unallocatable_mix(self) -> None:
        places = [
            Place.from_scraped(str(i)).model_copy(update={"price_level": 1}) for i in range(4)
        ]
        self.assertFalse(check_price_mix(places, self.tiers).passes)

    def test_curator_must_include_pin(self) -> None:
        pinned = Place.from_scraped("Pinned").model_copy(update={"pinned": True, "price_level": 1})
        others = [
            Place.from_scraped("Cheap").model_copy(update={"price_level": 1}),
            Place.from_scraped("Splurge").model_copy(update={"price_level": 4}),
            Place.from_scraped("Flex"),
        ]
        plan = CuratedPlan(place_ids=[p.id for p in others], rationale="test")
        with self.assertRaises(InvalidCuratorPlan):
            validate_curated_plan(plan, [pinned, *others], self.tiers)

    def test_variety_groups_related_categories_into_cuisine_families(self) -> None:
        places = [
            Place.from_scraped("A", category="Unagi restaurant"),
            Place.from_scraped("B", category="Eel restaurant"),
            Place.from_scraped("C", category="Cake shop"),
        ]
        report = selection_variety(places)
        self.assertEqual(category_family("Unagi restaurant"), "eel")
        self.assertEqual(report["distinct"], 2)
        self.assertEqual(report["duplicates"], {"eel": 2})

    def test_selection_version_diff_reports_added_and_removed_names(self) -> None:
        one = Place.from_scraped("One")
        two = Place.from_scraped("Two")
        versions = [
            {"version": 1, "plan": {"place_ids": [one.id]}},
            {"version": 2, "plan": {"place_ids": [two.id]}},
        ]
        with patch("core.dashboard_snapshot.load_proposal_versions", return_value=versions):
            enriched = _selection_versions_with_changes(
                "trip", {one.id: one, two.id: two}
            )
        self.assertEqual(enriched[1]["changes"]["added"][0]["name"], "Two")
        self.assertEqual(enriched[1]["changes"]["removed"][0]["name"], "One")


class CuratorResponseTests(unittest.TestCase):
    def test_extracts_json_with_braces_inside_string(self) -> None:
        parsed = _json_object('prefix {"place_ids": [], "rationale": "try {this}", "warnings": []}')
        self.assertEqual(parsed["rationale"], "try {this}")


class FeasibilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.one = Place.from_scraped("One").model_copy(
            update={"hours": {"monday": ["11:00-14:00"]}}
        )
        self.two = Place.from_scraped("Two").model_copy(
            update={"hours": {"monday": ["12:00-18:00"]}}
        )
        self.trip = Trip(
            id="trip",
            created_at="now",
            start_date=date(2026, 9, 14),
            end_date=date(2026, 9, 15),
        )

    def test_accepts_open_visits_with_travel_gap(self) -> None:
        plan = ItineraryPlan(
            rationale="test",
            visits=[
                ItineraryVisit(place_id=self.one.id, date=date(2026, 9, 14), start_time=time(11), end_time=time(12)),
                ItineraryVisit(place_id=self.two.id, date=date(2026, 9, 14), start_time=time(13), end_time=time(14)),
            ],
        )
        report = check_itinerary(plan, self.trip, [self.one, self.two], {f"{self.one.id}->{self.two.id}": 45})
        self.assertTrue(report.passes)

    def test_rejects_membership_hours_and_travel_conflicts(self) -> None:
        plan = ItineraryPlan(
            rationale="test",
            visits=[ItineraryVisit(place_id=self.one.id, date=date(2026, 9, 14), start_time=time(15), end_time=time(16))],
        )
        report = check_itinerary(plan, self.trip, [self.one, self.two], {})
        self.assertFalse(report.passes)
        self.assertTrue(any("omitted" in item for item in report.violations))
        self.assertTrue(any("closed" in item for item in report.violations))


class GooglePlacesTests(unittest.IsolatedAsyncioTestCase):
    def test_normalizes_overnight_hours(self) -> None:
        hours = normalize_hours(
            {"periods": [{"open": {"day": 1, "hour": 18}, "close": {"day": 2, "hour": 2}}]}
        )
        self.assertEqual(hours["monday"], ["18:00-23:59"])
        self.assertEqual(hours["tuesday"], ["00:00-02:00"])

    async def test_search_uses_restricted_fields_and_parses_place(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers["x-goog-api-key"], "test-key")
            self.assertIn("places.regularOpeningHours", request.headers["x-goog-fieldmask"])
            body = json.loads(request.content)
            self.assertEqual(body["textQuery"], "Neel, Japan")
            return httpx.Response(
                200,
                json={"places": [{
                    "formattedAddress": "Tokyo, Japan",
                    "postalAddress": {"regionCode": "JP"},
                    "priceLevel": "PRICE_LEVEL_MODERATE",
                    "location": {"latitude": 35.1, "longitude": 139.1},
                    "regularOpeningHours": {"periods": [{
                        "open": {"day": 1, "hour": 11}, "close": {"day": 1, "hour": 20}
                    }]},
                }]},
            )

        original = Place.from_scraped("Neel")
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            raw = await search_place(original, "test-key", client)
        enriched = place_from_search(original, raw)
        self.assertEqual(enriched.price_level, 2)
        self.assertEqual(enriched.lat, 35.1)
        self.assertEqual(enriched.hours["monday"], ["11:00-20:00"])

    async def test_enrichment_count_excludes_already_cached_places(self) -> None:
        cached = Place.from_scraped("Cached").model_copy(
            update={"address": "Tokyo", "lat": 35.1, "lng": 139.1}
        )
        missing = Place.from_scraped("Missing")
        candidate = {
            "formattedAddress": "Tokyo, Japan",
            "postalAddress": {"regionCode": "JP"},
            "location": {"latitude": 35.2, "longitude": 139.2},
        }
        with (
            patch("enrichment.google_places.load_places", return_value=[cached, missing]),
            patch("enrichment.google_places.save_places", side_effect=lambda _, items: items),
            patch("enrichment.google_places.search_place", return_value=candidate),
        ):
            result = await enrich_trip_places("trip", api_key="key")
        self.assertEqual(result.enriched, 1)


class GoogleRoutesTests(unittest.IsolatedAsyncioTestCase):
    async def test_builds_directed_transit_matrix(self) -> None:
        one = Place.from_scraped("One").model_copy(update={"lat": 35.0, "lng": 139.0})
        two = Place.from_scraped("Two").model_copy(update={"lat": 35.1, "lng": 139.1})

        async def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            self.assertEqual(body["travelMode"], "TRANSIT")
            self.assertEqual(len(body["origins"]), 2)
            return httpx.Response(200, json=[
                {"originIndex": 0, "destinationIndex": 0, "duration": "0s", "condition": "ROUTE_EXISTS", "status": {}},
                {"originIndex": 0, "destinationIndex": 1, "duration": "601s", "condition": "ROUTE_EXISTS", "status": {}},
                {"originIndex": 1, "destinationIndex": 0, "duration": "720s", "condition": "ROUTE_EXISTS", "status": {}},
                {"originIndex": 1, "destinationIndex": 1, "duration": "0s", "condition": "ROUTE_EXISTS", "status": {}},
            ])

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            matrix = await compute_travel_matrix([one, two], "test-key", client)
        self.assertEqual(matrix[f"{one.id}->{two.id}"], 11)
        self.assertEqual(matrix[f"{two.id}->{one.id}"], 12)


if __name__ == "__main__":
    unittest.main()
