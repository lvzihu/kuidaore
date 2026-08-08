import json
import unittest
from pathlib import Path

from core.models import BookingContactProfile


FIXTURES = Path(__file__).parent / "fixtures" / "providers"


class ProviderContractFixtureTests(unittest.TestCase):
    def test_provider_field_union_is_supported_by_private_profile(self) -> None:
        supported = set(BookingContactProfile.model_fields)
        providers = set()
        for path in FIXTURES.glob("*.json"):
            fixture = json.loads(path.read_text())
            providers.add(fixture["provider"])
            self.assertTrue(set(fixture["required_profile_fields"]) <= supported)
            self.assertNotIn("password", fixture["required_profile_fields"])
            self.assertNotIn("card_number", fixture["required_profile_fields"])
        self.assertEqual(providers, {"tabelog", "hotpepper", "omakase", "tablecheck"})

    def test_every_fixture_records_live_validation_depth(self) -> None:
        for path in FIXTURES.glob("*.json"):
            fixture = json.loads(path.read_text())
            self.assertIn(
                fixture["validated_stage"],
                {"confirmed_submission", "form_staged", "exact_availability", "adapter_contract"},
            )
