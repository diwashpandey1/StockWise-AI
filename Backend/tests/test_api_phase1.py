from datetime import date, timedelta
import json
import shutil
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from Backend.app.app import app
from Backend.app.core.config import TENANTS_DIR


def _synthetic_csv(days: int = 65) -> bytes:
    lines = ["date,store_id,product_id,units_sold,price,inventory_level,discount"]
    start = date(2026, 1, 1)
    for offset in range(days):
        day = (start + timedelta(days=offset)).isoformat()
        for store_id, base in (("S1", 10), ("S2", 6)):
            units = base + (offset % 5)
            discount = 5 if offset % 7 == 0 else 0
            lines.append(f"{day},{store_id},P1,{units},20.0,50,{discount}")
    return ("\n".join(lines) + "\n").encode("utf-8")


class Phase1ApiTest(unittest.TestCase):
    TEST_UID = "test-tenant-phase1"

    def setUp(self) -> None:
        self.client_cm = TestClient(app)
        self.client = self.client_cm.__enter__()

    def tearDown(self) -> None:
        self.client_cm.__exit__(None, None, None)
        tenant_root = TENANTS_DIR / self.TEST_UID
        if tenant_root.exists():
            shutil.rmtree(tenant_root)

    def test_health_is_public(self) -> None:
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["data_loaded"])

    def test_guest_demo_reads_return_200(self) -> None:
        for method, path, kwargs in (
            ("GET", "/api/analytics/dashboard", {}),
            ("GET", "/api/analytics/abc-analysis", {}),
            ("GET", "/api/analytics/stockout-risk", {}),
            ("GET", "/api/analytics/insights", {}),
            ("GET", "/api/products", {}),
            ("GET", "/api/inventory/export-po", {}),
            ("POST", "/api/forecast/scenario", {"json": {}}),
        ):
            resp = self.client.request(method, path, **kwargs)
            self.assertEqual(resp.status_code, 200, f"Expected 200 for guest {method} {path}")

        ds_resp = self.client.get("/api/datasets")
        self.assertEqual(ds_resp.status_code, 200)
        datasets = ds_resp.json()["datasets"]
        self.assertEqual(len(datasets), 1)
        self.assertEqual(datasets[0]["dataset_id"], "demo")

    def test_missing_token_returns_401_on_protected_routes(self) -> None:
        for method, path, kwargs in (
            ("GET", "/api/auth/me", {}),
            ("POST", "/api/datasets/inspect-csv", {"files": {"file": ("x.csv", _synthetic_csv(65), "text/csv")}}),
            ("POST", "/api/datasets/ds-fake/process", {"json": {"mapping": {}, "mode": "fast"}}),
            ("DELETE", "/api/datasets/ds-fake", {}),
            ("GET", "/api/datasets/ds-fake/status", {}),
            ("GET", "/api/analytics/dashboard", {"headers": {"X-Dataset-Id": "ds-fake"}}),
        ):
            resp = self.client.request(method, path, **kwargs)
            self.assertEqual(resp.status_code, 401, f"Expected 401 for {method} {path}")

    def test_unverified_user_returns_403(self) -> None:
        claims = {"uid": self.TEST_UID, "email": "unverified@example.com", "email_verified": False}
        auth = {"Authorization": "Bearer fake-token"}
        with patch("Backend.app.core.auth.verify_firebase_token", return_value=claims):
            self.assertEqual(self.client.get("/api/auth/me", headers=auth).status_code, 403)
            self.assertEqual(
                self.client.post(
                    "/api/datasets/inspect-csv",
                    headers=auth,
                    files={"file": ("x.csv", _synthetic_csv(65), "text/csv")},
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    "/api/datasets/ds-fake/process",
                    headers=auth,
                    json={"mapping": {}, "mode": "fast"},
                ).status_code,
                403,
            )
            self.assertEqual(self.client.delete("/api/datasets/ds-fake", headers=auth).status_code, 403)
            self.assertEqual(
                self.client.get("/api/analytics/dashboard", headers={**auth, "X-Dataset-Id": "ds-fake"}).status_code,
                403,
            )

    def test_verified_user_demo_and_insights(self) -> None:
        claims = {"uid": self.TEST_UID, "email": "verified@example.com", "email_verified": True}
        headers = {"Authorization": "Bearer fake-token", "X-Dataset-Id": "demo"}
        with patch("Backend.app.core.auth.verify_firebase_token", return_value=claims):
            me = self.client.get("/api/auth/me", headers={"Authorization": "Bearer fake-token"})
            self.assertEqual(me.status_code, 200)
            me_body = me.json()
            self.assertEqual(me_body["uid"], self.TEST_UID)
            self.assertTrue(me_body["email_verified"])
            self.assertTrue(any(d["dataset_id"] == "demo" for d in me_body["available_datasets"]))

            dash = self.client.get("/api/analytics/dashboard", headers=headers)
            self.assertEqual(dash.status_code, 200)

            prods = self.client.get("/api/products?limit=5", headers=headers)
            self.assertEqual(prods.status_code, 200)

            insights = self.client.get("/api/analytics/insights?days=90", headers=headers)
            self.assertEqual(insights.status_code, 200)
            insights_body = insights.json()
            json.dumps(insights_body, allow_nan=False)
            self.assertIn("daily_trend", insights_body)
            self.assertIn("stockout_timeline", insights_body)

    def test_dataset_upload_process_status_and_delete_lifecycle(self) -> None:
        claims = {"uid": self.TEST_UID, "email": "verified@example.com", "email_verified": True}
        auth_headers = {"Authorization": "Bearer fake-token"}
        with patch("Backend.app.core.auth.verify_firebase_token", return_value=claims):
            inspect_resp = self.client.post(
                "/api/datasets/inspect-csv",
                headers=auth_headers,
                files={"file": ("synthetic.csv", _synthetic_csv(65), "text/csv")},
            )
            self.assertEqual(inspect_resp.status_code, 200)
            inspect_body = inspect_resp.json()
            dataset_id = inspect_body["dataset_id"]
            self.assertEqual(inspect_body["row_count"], 130)

            status_resp = self.client.get(f"/api/datasets/{dataset_id}/status", headers=auth_headers)
            self.assertEqual(status_resp.status_code, 200)
            self.assertEqual(status_resp.json()["status"], "uploaded")

            list_resp = self.client.get("/api/datasets", headers=auth_headers)
            self.assertEqual(list_resp.status_code, 200)
            self.assertTrue(any(d["dataset_id"] == dataset_id for d in list_resp.json()["datasets"]))

            process_resp = self.client.post(
                f"/api/datasets/{dataset_id}/process",
                headers=auth_headers,
                json={"mapping": inspect_body["suggested_mapping"], "mode": "fast"},
            )
            self.assertEqual(process_resp.status_code, 202)

            ready_resp = self.client.get(f"/api/datasets/{dataset_id}/status", headers=auth_headers)
            self.assertEqual(ready_resp.status_code, 200)
            self.assertEqual(ready_resp.json()["status"], "ready", ready_resp.json())

            tenant_insights = self.client.get(
                "/api/analytics/insights?days=30",
                headers={**auth_headers, "X-Dataset-Id": dataset_id},
            )
            self.assertEqual(tenant_insights.status_code, 200)
            json.dumps(tenant_insights.json(), allow_nan=False)

            del_resp = self.client.delete(f"/api/datasets/{dataset_id}", headers=auth_headers)
            self.assertEqual(del_resp.status_code, 200)
            self.assertTrue(del_resp.json()["deleted"])

            after_del = self.client.get(f"/api/datasets/{dataset_id}/status", headers=auth_headers)
            self.assertEqual(after_del.status_code, 404)


if __name__ == "__main__":
    unittest.main()
