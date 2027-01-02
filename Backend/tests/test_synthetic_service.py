import csv
import io
import unittest

from pydantic import ValidationError

from Backend.app.schemas.synthetic import SyntheticDatasetRequest
from Backend.app.services.synthetic_service import HEADERS, generate_synthetic


class SyntheticServiceTest(unittest.TestCase):
    def test_seed_reproduces_csv_and_metadata(self):
        request = SyntheticDatasetRequest(seed=42, days=60, stores=2, products=3,
                                          duplicate_rate=.2, missing_day_rate=.1,
                                          demand_profile="promo_spikes")
        first, metadata = generate_synthetic(request)
        second, repeated = generate_synthetic(request)
        self.assertEqual(first, second)
        self.assertEqual(metadata, repeated)
        rows = list(csv.reader(io.StringIO(first)))
        self.assertEqual(rows[0], list(HEADERS))
        self.assertEqual(metadata.seed, 42)
        self.assertEqual(metadata.row_count, len(rows) - 1)
        self.assertEqual(metadata.daily_grid_rows, 360)

    def test_grid_limit(self):
        with self.assertRaises(ValidationError):
            SyntheticDatasetRequest(days=730, stores=100, products=100)

    def test_all_profiles_generate(self):
        for profile in ("steady", "seasonal", "trend_up", "promo_spikes", "epidemic_shocks"):
            with self.subTest(profile=profile):
                text, metadata = generate_synthetic(SyntheticDatasetRequest(
                    seed=0, days=60, demand_profile=profile, output_mode="csv"))
                self.assertEqual(metadata.row_count, 360)
                self.assertTrue(text.startswith("Date,Branch,"))
