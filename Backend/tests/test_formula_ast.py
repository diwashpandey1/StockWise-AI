import json
import shutil
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

from Backend.app.app import app
from Backend.app.core.config import TENANTS_DIR
from Backend.app.services.custom_metrics import PRESET_NAMES, preset_metrics
from Backend.app.services.formula_ast import PRESET_FORMULAS, evaluate_formula, evaluate_presets


def _sample_frames():
    history = pd.DataFrame([
        {
            "date": "2026-01-01",
            "sku_key": "S1_P1",
            "store_id": "S1",
            "category": "Home",
            "units_sold": 10,
            "price": 20.0,
            "unit_cost": 12.0,
            "discount": 5.0,
            "competitor_pricing": 25.0,
            "promotion": 0,
            "epidemic": 0,
        },
        {
            "date": "2026-01-02",
            "sku_key": "S1_P1",
            "store_id": "S1",
            "category": "Home",
            "units_sold": 20,
            "price": 18.0,
            "unit_cost": 12.0,
            "discount": 10.0,
            "competitor_pricing": 20.0,
            "promotion": 1,
            "epidemic": 0,
        },
        {
            "date": "2026-01-03",
            "sku_key": "S1_P1",
            "store_id": "S1",
            "category": "Home",
            "units_sold": 5,
            "price": 22.0,
            "unit_cost": 12.0,
            "discount": 0.0,
            "competitor_pricing": 22.0,
            "promotion": 0,
            "epidemic": 1,
        },
    ])
    inventory = pd.DataFrame([
        {
            "sku_key": "S1_P1",
            "store_id": "S1",
            "category": "Home",
            "unit_cost": 12.0,
            "current_stock": 35,
            "stock_value": 420.0,
        }
    ])
    return history, inventory


class FormulaAstTest(unittest.TestCase):
    def test_all_allowlisted_functions(self):
        history, inventory = _sample_frames()
        self.assertEqual(evaluate_formula("SUM(units_sold)", history, inventory), 35.0)
        self.assertEqual(evaluate_formula("ROUND(AVG(price), 2)", history, inventory), 20.0)
        self.assertEqual(evaluate_formula("MIN(price)", history, inventory), 18.0)
        self.assertEqual(evaluate_formula("MAX(price)", history, inventory), 22.0)
        self.assertEqual(evaluate_formula("LAST(price)", history, inventory), 22.0)
        self.assertEqual(evaluate_formula("AVG_IF(units_sold, promotion > 0)", history, inventory), 20.0)
        self.assertIsNone(evaluate_formula("NULLIF(SUM(units_sold), 35)", history, inventory))
        self.assertEqual(evaluate_formula("NULLIF(SUM(units_sold), 0)", history, inventory), 35.0)
        self.assertEqual(evaluate_formula("ABS(MIN(units_sold) - MAX(units_sold))", history, inventory), 15.0)
        self.assertEqual(evaluate_formula("ROUND(3.14159, 2)", history, inventory), 3.14)

    def test_zero_denominator_returns_none_not_nan_or_inf(self):
        history = pd.DataFrame({
            "date": ["2026-01-01"],
            "sku_key": ["S1_P1"],
            "units_sold": [0],
            "price": [10.0],
            "unit_cost": [6.0],
            "discount": [0.0],
            "competitor_pricing": [0.0],
            "promotion": [0],
            "epidemic": [0],
        })
        inventory = pd.DataFrame({
            "sku_key": ["S1_P1"],
            "unit_cost": [6.0],
            "current_stock": [12],
            "stock_value": [72.0],
        })
        self.assertIsNone(evaluate_formula("SUM(price) / 0", history, inventory))
        self.assertIsNone(evaluate_formula("SUM(price) / NULLIF(SUM(units_sold), 0)", history, inventory))
        presets = evaluate_presets(history, inventory)
        self.assertIsNone(presets["Gross Margin %"])
        self.assertIsNone(presets["Days of Cover"])
        self.assertIsNone(presets["Price vs Competitor Gap %"])
        self.assertIsNone(presets["Promo Lift Ratio"])
        self.assertIsNone(presets["Epidemic Demand Impact %"])
        self.assertEqual(presets["Inventory Value"], 72.0)
        json.dumps(presets, allow_nan=False)

    def test_ten_presets_match_custom_metrics(self):
        history, inventory = _sample_frames()
        expected = preset_metrics(history, inventory)
        actual = evaluate_presets(history, inventory)
        self.assertEqual(set(PRESET_FORMULAS.keys()), set(PRESET_NAMES))
        self.assertEqual(len(PRESET_FORMULAS), 10)
        for name in PRESET_NAMES:
            self.assertEqual(actual[name], expected[name], f"Mismatch for preset '{name}'")
        json.dumps(actual, allow_nan=False)

    def test_mapped_column_names(self):
        history = pd.DataFrame({
            "Sale Date": ["2026-01-01", "2026-01-02"],
            "Unit Price": [10.0, 20.0],
            "Units Sold": [3, 4],
        })
        mapping = {"date": "Sale Date", "price": "Unit Price", "units_sold": "Units Sold"}
        self.assertEqual(
            evaluate_formula("SUM(units_sold * price)", history, mapping=mapping),
            110.0,
        )

    def test_rejects_unsafe_ast_constructs(self):
        history, inventory = _sample_frames()
        malicious = [
            "units_sold.__class__",
            "units_sold[0]",
            "(lambda x: x)(1)",
            "__import__('os').system('echo hi')",
            "import os",
            "eval('1+1')",
            "exec('x=1')",
            "open('/etc/passwd')",
            "len(units_sold)",
            "SUM(units_sold, axis=0)",
            "2 ** 100",
            "SUM('abc')",
            "nonexistent_column",
            "units_sold",
            "",
        ]
        for expr in malicious:
            with self.subTest(expr=expr):
                with self.assertRaises(ValueError):
                    evaluate_formula(expr, history, inventory)


class InsightsEvaluateRouteTest(unittest.TestCase):
    USER_A = "test-insights-user-a"
    USER_B = "test-insights-user-b"

    def setUp(self) -> None:
        self.client_cm = TestClient(app)
        self.client = self.client_cm.__enter__()

    def tearDown(self) -> None:
        self.client_cm.__exit__(None, None, None)
        for uid in (self.USER_A, self.USER_B):
            root = TENANTS_DIR / uid
            if root.exists():
                shutil.rmtree(root)

    def _auth(self, uid: str, *, email_verified: bool = True):
        return patch(
            "Backend.app.core.auth.verify_firebase_token",
            return_value={"uid": uid, "email": f"{uid}@example.com", "email_verified": email_verified},
        )

    def test_demo_evaluate_and_rejections(self):
        resp = self.client.post(
            "/api/datasets/demo/insights/evaluate",
            json={"formula": "ROUND(SUM(units_sold * price), 2)", "include_presets": True},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertIsNotNone(body["value"])
        self.assertEqual(set(body["presets"].keys()), set(PRESET_NAMES))
        json.dumps(body, allow_nan=False)

        preset_resp = self.client.post(
            "/api/datasets/demo/insights/evaluate",
            json={"preset": "Total Revenue"},
        )
        self.assertEqual(preset_resp.status_code, 200, preset_resp.text)
        self.assertEqual(preset_resp.json()["value"], body["presets"]["Total Revenue"])

        bad_resp = self.client.post(
            "/api/datasets/demo/insights/evaluate",
            json={"formula": "eval('1+1')"},
        )
        self.assertEqual(bad_resp.status_code, 422)

    def test_tenant_auth_guard(self):
        # Missing token -> 401
        self.assertEqual(
            self.client.post("/api/datasets/ds-fake/insights/evaluate", json={"preset": "Total Revenue"}).status_code,
            401,
        )
        # Unverified token -> 403
        with self._auth(self.USER_A, email_verified=False):
            self.assertEqual(
                self.client.post(
                    "/api/datasets/ds-fake/insights/evaluate",
                    headers={"Authorization": "Bearer tok"},
                    json={"preset": "Total Revenue"},
                ).status_code,
                403,
            )
        # Create and process User A dataset
        lines = ["date,store_id,product_id,units_sold,price,inventory_level,discount"]
        start = date(2026, 1, 1)
        for i in range(65):
            lines.append(f"{(start + timedelta(days=i)).isoformat()},S1,P1,{10 + i % 4},20.0,50,0")
        csv_bytes = ("\n".join(lines) + "\n").encode("utf-8")
        headers = {"Authorization": "Bearer tok"}
        with self._auth(self.USER_A):
            insp = self.client.post("/api/datasets/inspect-csv", headers=headers, files={"file": ("a.csv", csv_bytes, "text/csv")})
            ds_id = insp.json()["dataset_id"]
            proc = self.client.post(
                f"/api/datasets/{ds_id}/process",
                headers=headers,
                json={"mapping": insp.json()["suggested_mapping"], "mode": "fast"},
            )
            self.assertEqual(proc.status_code, 202)
            ok = self.client.post(
                f"/api/datasets/{ds_id}/insights/evaluate",
                headers=headers,
                json={"formula": "SUM(units_sold)"},
            )
            self.assertEqual(ok.status_code, 200, ok.text)
            self.assertGreater(ok.json()["value"], 0)

        # User B cannot evaluate User A's dataset -> 404
        with self._auth(self.USER_B):
            denied = self.client.post(
                f"/api/datasets/{ds_id}/insights/evaluate",
                headers=headers,
                json={"formula": "SUM(units_sold)"},
            )
            self.assertEqual(denied.status_code, 404)


if __name__ == "__main__":
    unittest.main()
