from datetime import date, timedelta
import shutil
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from Backend.app.app import app
from Backend.app.core import config


def _template_csv(days: int = 40, *, include_inventory: bool = True, include_store: bool = True, blank_inventory_row: bool = False) -> bytes:
    headers = ["date"]
    if include_store:
        headers.append("store_id")
    headers.extend(["product_id", "units_sold", "price"])
    if include_inventory:
        headers.append("inventory_level")

    lines = [",".join(headers)]
    start = date(2026, 1, 1)
    for offset in range(days):
        day = (start + timedelta(days=offset)).isoformat()
        row = [day]
        if include_store:
            row.append("STORE_1")
        row.extend(["SKU_001", str(10 + (offset % 5)), "19.99"])
        if include_inventory:
            row.append("" if (blank_inventory_row and offset == 2) else str(80 - (offset % 10)))
        lines.append(",".join(row))
    return ("\n".join(lines) + "\n").encode("utf-8")


class ProcessPayloadRegressionTest(unittest.TestCase):
    UID = "test-process-payload-user"

    def setUp(self) -> None:
        self.client_cm = TestClient(app)
        self.client = self.client_cm.__enter__()

    def tearDown(self) -> None:
        self.client_cm.__exit__(None, None, None)
        tenant_root = config.TENANTS_DIR / self.UID
        if tenant_root.exists():
            shutil.rmtree(tenant_root)

    def _auth_patch(self):
        claims = {"uid": self.UID, "email": f"{self.UID}@example.com", "email_verified": True}
        return patch("Backend.app.core.auth.verify_firebase_token", return_value=claims)

    def _inspect(self, csv_bytes: bytes) -> dict:
        resp = self.client.post(
            "/api/datasets/inspect-csv",
            headers={"Authorization": "Bearer tok"},
            files={"file": ("template.csv", csv_bytes, "text/csv")},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()

    def test_inspect_suggests_all_six_required_fields_including_inventory_level(self) -> None:
        with self._auth_patch():
            inspection = self._inspect(_template_csv())
        suggested = inspection["suggested_mapping"]
        for required in ("date", "store_id", "product_id", "units_sold", "price", "inventory_level"):
            self.assertEqual(suggested.get(required), required, f"Missing suggested mapping for {required}")

    def test_process_coerces_empty_strings_and_accepts_frontend_defaults_shape(self) -> None:
        headers = {"Authorization": "Bearer tok"}
        with patch.object(config, "ADMIN_UIDS", {self.UID}), self._auth_patch():
            inspection = self._inspect(_template_csv())
            ds_id = inspection["dataset_id"]

            # Simulate empty-string optional entries across mapping, defaults, and scalar params.
            payload = {
                "mapping": {
                    **inspection["suggested_mapping"],
                    "product_name": "",
                    "store_name": "   ",
                    "unit_cost": "",
                },
                "defaults": {
                    "category": "General",
                    "region": "Default",
                    "discount": 0,
                    "promotion": 0,
                    "weather_condition": "Neutral",
                    "epidemic": 0,
                    "lead_time_days": 7,
                    "ordering_cost": 25,
                    "holding_cost_rate": 0.2,
                    "unit_cost": "",
                    "competitor_pricing": "   ",
                },
                "mode": "",
                "warmup_days": "",
                "horizon": "",
                "service_level": "",
            }
            with patch("Backend.app.routes.datasets._run_dataset_pipeline"):
                resp = self.client.post(f"/api/datasets/{ds_id}/process", headers=headers, json=payload)
            self.assertEqual(resp.status_code, 202, resp.text)
            body = resp.json()
            self.assertIn("unit_cost", body["estimated_fields"])
            self.assertIn("competitor_pricing", body["estimated_fields"])

    def test_process_accepts_single_store_default_when_store_id_unmapped(self) -> None:
        headers = {"Authorization": "Bearer tok"}
        with patch.object(config, "ADMIN_UIDS", {self.UID}), self._auth_patch():
            inspection = self._inspect(_template_csv(include_store=False))
            ds_id = inspection["dataset_id"]
            with patch("Backend.app.routes.datasets._run_dataset_pipeline"):
                resp = self.client.post(
                    f"/api/datasets/{ds_id}/process",
                    headers=headers,
                    json={
                        "mapping": inspection["suggested_mapping"],
                        "defaults": {"store_id": "STORE_1"},
                        "mode": "fast",
                        "horizon": 60,
                    },
                )
            self.assertEqual(resp.status_code, 202, resp.text)

    def test_process_phase_one_field_names_and_blank_optionals(self) -> None:
        headers = {"Authorization": "Bearer tok"}
        with patch.object(config, "ADMIN_UIDS", {self.UID}), self._auth_patch():
            inspection = self._inspect(_template_csv())
            ds_id = inspection["dataset_id"]
            payload = {
                "column_mapping": {
                    **inspection["suggested_mapping"],
                    "unit_cost": "  ",
                },
                "defaults": "  ",
                "compute_mode": "fast",
                "forecast_horizon_days": "",
                "warmup_days": "",
                "service_level": "",
            }
            with patch("Backend.app.routes.datasets._run_dataset_pipeline") as pipeline:
                resp = self.client.post(f"/api/datasets/{ds_id}/process", headers=headers, json=payload)
            self.assertEqual(resp.status_code, 202, resp.text)
            self.assertEqual(pipeline.call_args.args[2:], ("fast", 28, 60, 0.95))

    def test_process_requires_explicit_mapping_even_for_canonical_csv_headers(self) -> None:
        headers = {"Authorization": "Bearer tok"}
        with patch.object(config, "ADMIN_UIDS", {self.UID}), self._auth_patch():
            inspection = self._inspect(_template_csv())
            mapping = dict(inspection["suggested_mapping"])
            del mapping["inventory_level"]
            resp = self.client.post(
                f"/api/datasets/{inspection['dataset_id']}/process",
                headers=headers,
                json={"mapping": mapping, "mode": "fast"},
            )
            self.assertEqual(resp.status_code, 422, resp.text)
            self.assertIn("inventory_level", resp.json()["detail"])

    def test_process_preserves_whitespace_in_csv_header_names(self) -> None:
        headers = {"Authorization": "Bearer tok"}
        csv = _template_csv().replace(b"date,", b" Sales Date ,", 1)
        with patch.object(config, "ADMIN_UIDS", {self.UID}), self._auth_patch():
            inspection = self._inspect(csv)
            self.assertEqual(inspection["suggested_mapping"]["date"], " Sales Date ")
            with patch("Backend.app.routes.datasets._run_dataset_pipeline"):
                resp = self.client.post(
                    f"/api/datasets/{inspection['dataset_id']}/process",
                    headers=headers,
                    json={"mapping": inspection["suggested_mapping"], "mode": "fast"},
                )
            self.assertEqual(resp.status_code, 202, resp.text)

    def test_process_aggregates_duplicate_daily_rows(self) -> None:
        csv = _template_csv() + b"2026-01-01,STORE_1,SKU_001,5,29.99,42\n"
        headers = {"Authorization": "Bearer tok"}
        with patch.object(config, "ADMIN_UIDS", {self.UID}), self._auth_patch():
            inspection = self._inspect(csv)
            ds_id = inspection["dataset_id"]
            with patch("Backend.app.routes.datasets._run_dataset_pipeline"):
                resp = self.client.post(
                    f"/api/datasets/{ds_id}/process", headers=headers,
                    json={"mapping": inspection["suggested_mapping"], "mode": "fast"},
                )
            self.assertEqual(resp.status_code, 202, resp.text)
            summary = resp.json()["aggregation_summary"]
            self.assertEqual(summary, {"raw_rows": 41, "daily_rows": 40, "duplicate_rows_collapsed": 1,
                                       "padded_rows": 0, "final_daily_rows": 40})
            metadata = json.loads((config.TENANTS_DIR / self.UID / "datasets" / ds_id / "metadata.json").read_text())
            self.assertEqual(metadata["aggregation_summary"], summary)

    def test_process_pads_gapped_daily_series(self) -> None:
        lines = _template_csv().splitlines()
        del lines[10]
        csv = b"\n".join(lines) + b"\n"
        headers = {"Authorization": "Bearer tok"}
        with patch.object(config, "ADMIN_UIDS", {self.UID}), self._auth_patch():
            inspection = self._inspect(csv)
            ds_id = inspection["dataset_id"]
            with patch("Backend.app.routes.datasets._run_dataset_pipeline"):
                resp = self.client.post(
                    f"/api/datasets/{ds_id}/process", headers=headers,
                    json={"mapping": inspection["suggested_mapping"], "mode": "fast"},
                )
            self.assertEqual(resp.status_code, 202, resp.text)
            summary = resp.json()["aggregation_summary"]
            self.assertEqual(summary["raw_rows"], 39)
            self.assertEqual(summary["padded_rows"], 1)
            self.assertEqual(summary["final_daily_rows"], 40)
            root = config.TENANTS_DIR / self.UID / "datasets" / ds_id
            metadata = json.loads((root / "metadata.json").read_text())
            self.assertEqual(metadata["aggregation_summary"], summary)
            import pandas as pd
            daily = pd.read_csv(root / "raw" / "sales_data.csv")
            padded = daily[daily["date"] == "2026-01-10"].iloc[0]
            self.assertEqual(padded["units_sold"], 0)
            self.assertEqual(padded["inventory_level"], 72)

    def test_process_can_require_complete_days(self) -> None:
        lines = _template_csv().splitlines()
        del lines[10]
        with patch.object(config, "ADMIN_UIDS", {self.UID}), self._auth_patch():
            inspection = self._inspect(b"\n".join(lines) + b"\n")
            resp = self.client.post(
                f"/api/datasets/{inspection['dataset_id']}/process",
                headers={"Authorization": "Bearer tok"},
                json={"mapping": inspection["suggested_mapping"], "fill_missing_days": False},
            )
            self.assertEqual(resp.status_code, 422, resp.text)
            self.assertIn("fill_missing_days", resp.json()["detail"])

    def test_process_validates_all_required_fields_with_clear_422_errors(self) -> None:
        headers = {"Authorization": "Bearer tok"}
        with patch.object(config, "ADMIN_UIDS", {self.UID}), self._auth_patch():
            inspection = self._inspect(_template_csv())
            ds_id = inspection["dataset_id"]
            base_mapping = inspection["suggested_mapping"]

            for missing_field in ("date", "store_id", "product_id", "units_sold", "price", "inventory_level"):
                bad_mapping = {k: v for k, v in base_mapping.items() if k != missing_field}
                resp = self.client.post(
                    f"/api/datasets/{ds_id}/process",
                    headers=headers,
                    json={"mapping": bad_mapping, "defaults": {}, "mode": "fast"},
                )
                self.assertEqual(resp.status_code, 422, f"Expected 422 when missing {missing_field}")
                self.assertIn(missing_field, resp.json()["detail"])

            # Blank cells inside inventory_level column must return 422 naming inventory_level.
            null_inv = self._inspect(_template_csv(blank_inventory_row=True))
            resp_null = self.client.post(
                f"/api/datasets/{null_inv['dataset_id']}/process",
                headers=headers,
                json={"mapping": null_inv["suggested_mapping"], "defaults": {}, "mode": "fast"},
            )
            self.assertEqual(resp_null.status_code, 422, resp_null.text)
            self.assertIn("inventory_level", resp_null.json()["detail"])

            # Non-numeric placeholder text for unit_cost / competitor_pricing must return clear 422.
            resp_unit_cost = self.client.post(
                f"/api/datasets/{ds_id}/process",
                headers=headers,
                json={
                    "mapping": base_mapping,
                    "defaults": {"unit_cost": "65% of price (estimated)"},
                    "mode": "fast",
                },
            )
            self.assertEqual(resp_unit_cost.status_code, 422, resp_unit_cost.text)
            self.assertIn("unit_cost", resp_unit_cost.json()["detail"])

            resp_comp = self.client.post(
                f"/api/datasets/{ds_id}/process",
                headers=headers,
                json={
                    "mapping": base_mapping,
                    "defaults": {"competitor_pricing": "Same as price"},
                    "mode": "fast",
                },
            )
            self.assertEqual(resp_comp.status_code, 422, resp_comp.text)
            self.assertIn("competitor_pricing", resp_comp.json()["detail"])

            resp_inv_missing = self.client.post(
                f"/api/datasets/{ds_id}/process",
                headers=headers,
                json={"mapping": {k: v for k, v in base_mapping.items() if k != "inventory_level"}, "mode": "fast"},
            )
            self.assertEqual(resp_inv_missing.status_code, 422)
            self.assertIn("inventory_level", resp_inv_missing.json()["detail"])


if __name__ == "__main__":
    unittest.main()
