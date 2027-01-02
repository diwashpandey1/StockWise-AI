import json
import unittest

import pandas as pd

from Backend.app.services.insights_service import build_insights


class InsightsServiceTest(unittest.TestCase):
    def test_filters_and_json_safety(self):
        history = pd.DataFrame([
            {"date": "2026-01-01", "store_id": "S1", "category": "Home", "units_sold": 2, "price": 5, "discount": 0},
            {"date": "2026-01-02", "store_id": "S2", "category": "Home", "units_sold": 3, "price": 5, "discount": 0},
        ])
        skus = pd.DataFrame([{"sku_key": "A", "product_name": "Item", "store_id": "S1", "store_name": "Store",
                              "category": "Home", "abc_class": "A", "health_status": "Stockout Risk",
                              "inventory_turnover": float("nan"), "stock_value": 20, "idle_capital": 0,
                              "total_revenue": 10, "recent_60d_units_sold": 2, "days_to_stockout": 4,
                              "lead_time_days": 7}])
        result = build_insights({"featured_sales": history, "inventory_recommendations": skus}, 14, "S1")
        self.assertEqual(result["daily_trend"][0]["revenue"], 10)
        self.assertEqual(result["store_category_matrix"][0]["stockout_pct"], 100)
        self.assertIsNone(result["turnover_scatter"][0]["inventory_turnover"])
        json.dumps(result, allow_nan=False)
        with self.assertRaises(ValueError):
            build_insights({}, 13)

        selected = build_insights({"featured_sales": history, "inventory_recommendations": skus},
                                  start_date="2026-01-02", end_date="2026-01-02")
        self.assertEqual(selected["custom_metrics"]["Total Revenue"], 15)
        with self.assertRaisesRegex(ValueError, "start_date"):
            build_insights({"featured_sales": history, "inventory_recommendations": skus},
                           start_date="2026-01-03", end_date="2026-01-02")


if __name__ == "__main__":
    unittest.main()
