import unittest

import pandas as pd

from Backend.app.services.dataset_service import aggregate_daily_sales, fill_daily_gaps


class DailyAggregationTest(unittest.TestCase):
    def test_padding_stays_within_each_store_product(self):
        sales = pd.DataFrame({
            "date": pd.to_datetime(["2026-01-01", "2026-01-03", "2026-01-02"]),
            "store_id": ["S1", "S1", "S2"], "product_id": ["P"] * 3,
            "units_sold": [2, 3, 4], "inventory_level": [10, 6, 20],
            "price": [5, 7, 12], "unit_cost": [3, 4, 8],
            "discount": [2, 1, 3], "category": ["A", "A", "B"],
        })
        daily, added = fill_daily_gaps(sales)
        self.assertEqual(added, 3)
        s2 = daily[daily["store_id"] == "S2"].reset_index(drop=True)
        self.assertEqual(s2["units_sold"].tolist(), [0, 4, 0])
        self.assertEqual(s2["inventory_level"].tolist(), [0, 20, 20])
        self.assertEqual(s2["price"].tolist(), [12, 12, 12])
        self.assertEqual(s2["discount"].tolist(), [0, 3, 0])
        self.assertEqual(s2["category"].tolist(), ["B", "B", "B"])

    def test_weighted_prices_inventory_and_zero_weight_fallback(self):
        sales = pd.DataFrame({
            "date": ["2026-01-01", "2026-01-01", "2026-01-02", "2026-01-02"],
            "store_id": ["S"] * 4, "product_id": ["P"] * 4,
            "units_sold": [2, 6, 0, 0], "inventory_level": [20, 14, 12, 10],
            "price": [10, 14, 9, 11], "discount": [0, 8, 1, 3],
            "unit_cost": [5, 9, 4, 6], "category": ["A", "B", "C", "D"],
        })
        daily, summary = aggregate_daily_sales(sales)
        self.assertEqual(summary["duplicate_rows_collapsed"], 2)
        self.assertEqual(daily["units_sold"].tolist(), [8, 0])
        self.assertEqual(daily["inventory_level"].tolist(), [14, 10])
        self.assertEqual(daily["price"].tolist(), [13, 11])
        self.assertEqual(daily["discount"].tolist(), [6, 3])
        self.assertEqual(daily["unit_cost"].tolist(), [8, 6])
        self.assertEqual(daily["category"].tolist(), ["A", "C"])
