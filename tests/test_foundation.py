import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.models import Place, derive_place_id
from ingestion.curate_japan_list import (
    Candidate,
    CandidateResult,
    CurationProgress,
    _load_progress,
    _save_progress,
)
from ingestion.filters import category_from_detail, is_food_category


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


class FilterTests(unittest.TestCase):
    def test_extracts_category_line(self) -> None:
        detail = "Unatoto Asakusa\n4.3(2,659)\n¥1,000–2,000\n· Unagi restaurant"
        self.assertEqual(category_from_detail(detail), "Unagi restaurant")
        self.assertTrue(is_food_category(category_from_detail(detail)))

    def test_rejects_non_food_category(self) -> None:
        self.assertFalse(is_food_category("Art museum"))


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


if __name__ == "__main__":
    unittest.main()
