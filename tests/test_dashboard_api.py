import unittest
import warnings
from unittest.mock import patch

warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient`.*")
from starlette.testclient import TestClient

from dashboard.server import app


class DashboardApiContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app, raise_server_exceptions=False)

    def test_healthful_snapshot_contract(self) -> None:
        expected = {"trip": {"id": "trip"}, "agents": {}, "bookings": []}
        with patch("dashboard.server.build_dashboard_snapshot", return_value=expected):
            response = self.client.get("/api/trips/trip/snapshot")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected)

    def test_irreversible_booking_submission_requires_exact_confirmation(self) -> None:
        response = self.client.post(
            "/api/trips/trip/bookings/place/submit", json={"confirm": "yes"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("explicit confirmation", response.json()["error"])

    def test_backup_restore_requires_exact_confirmation(self) -> None:
        response = self.client.post(
            "/api/backups/restore", json={"name": "backup.zip", "confirm": "yes"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("RESTORE_LOCAL_BACKUP", response.json()["error"])

    def test_provider_state_api_never_returns_credentials(self) -> None:
        state = {
            "omakase": {
                "account_ready": True,
                "payment_ready": True,
                "checked_at": "2026-08-07T00:00:00Z",
            }
        }
        with patch("dashboard.server.load_provider_readiness", return_value=state):
            response = self.client.get("/api/providers")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("password", response.text.lower())
        self.assertNotIn("card_number", response.text.lower())
