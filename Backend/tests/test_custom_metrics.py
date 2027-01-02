import json
import unittest

import pandas as pd

from Backend.app.services.custom_metrics import PRESET_NAMES, preset_metrics, resolve_column


class CustomMetricsTest(unittest.TestCase):
    def test_zero_sales_ratios_are_null(self):
        history = pd.DataFrame({"date": ["2026-01-01"], "sku_key": ["S_P"],
                                "units_sold": [0], "price": [10], "discount": [0]})
        inventory = pd.DataFrame({"sku_key": ["S_P"], "unit_cost": [6],
                                  "current_stock": [12], "stock_value": [72]})
        metrics = preset_metrics(history, inventory)
        self.assertEqual(set(metrics), set(PRESET_NAMES))
        self.assertIsNone(metrics["Days of Cover"])
        self.assertIsNone(metrics["Gross Margin %"])
        self.assertEqual(metrics["Inventory Value"], 72)
        json.dumps(metrics, allow_nan=False)

    def test_resolves_mapped_names_with_spaces_and_case(self):
        columns = ["Sale Date", "Unit Price", "Units Sold"]
        mapping = {"date": "Sale Date", "price": "Unit Price", "units_sold": "Units Sold"}
        self.assertEqual(resolve_column("UNIT PRICE", columns, mapping), "Unit Price")
        self.assertEqual(resolve_column("units_sold", columns, mapping), "Units Sold")
        self.assertEqual(resolve_column("DATE", columns, mapping), "Sale Date")
        history = pd.DataFrame({"Sale Date": ["2026-01-01"], "Unit Price": [10], "Units Sold": [2]})
        metrics = preset_metrics(history, pd.DataFrame(), mapping)
        self.assertEqual(metrics["Total Revenue"], 20)

    def test_profit_and_cover(self):
        history = pd.DataFrame({"date": ["2026-01-01", "2026-01-02"], "sku_key": ["S_P"] * 2,
                                "units_sold": [2, 4], "price": [10, 10]})
        inventory = pd.DataFrame({"sku_key": ["S_P"], "unit_cost": [6],
                                  "current_stock": [9], "stock_value": [54]})
        metrics = preset_metrics(history, inventory)
        self.assertEqual(metrics["Total Revenue"], 60)
        self.assertEqual(metrics["Gross Profit"], 24)
        self.assertEqual(metrics["Gross Margin %"], 40)
        self.assertEqual(metrics["Days of Cover"], 3)
