from datetime import date, timedelta
import shutil
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from Backend.app.app import app
from Backend.app.core.config import TENANTS_DIR
from Backend.app.repositories.data_store import store


def _synthetic_csv(days: int = 65) -> bytes:
    lines = ["date,store_id,product_id,units_sold,price,inventory_level,discount"]
    start = date(2026, 1, 1)
    for offset in range(days):
        day = (start + timedelta(days=offset)).isoformat()
        units = 10 + (offset % 5)
        lines.append(f"{day},S1,P1,{units},20.0,50,0")
    return ("\n".join(lines) + "\n").encode("utf-8")


class HardeningApiTest(unittest.TestCase):
    USER_A = "test-isolation-user-a"
    USER_B = "test-isolation-user-b"

    def setUp(self) -> None:
        self.client_cm = TestClient(app)
        self.client = self.client_cm.__enter__()

    def tearDown(self) -> None:
        self.client_cm.__exit__(None, None, None)
        for uid in (self.USER_A, self.USER_B):
            tenant_root = TENANTS_DIR / uid
            if tenant_root.exists():
                shutil.rmtree(tenant_root)

    def _auth_patch(self, uid: str):
        claims = {"uid": uid, "email": f"{uid}@example.com", "email_verified": True}
        return patch("Backend.app.core.auth.verify_firebase_token", return_value=claims)

    def test_demo_delete_rejected_with_400(self) -> None:
        with self._auth_patch(self.USER_A):
            resp = self.client.delete("/api/datasets/demo", headers={"Authorization": "Bearer tok"})
            self.assertEqual(resp.status_code, 400)

    def test_cross_tenant_isolation_and_delete_cleanup(self) -> None:
        headers = {"Authorization": "Bearer tok"}
        with self._auth_patch(self.USER_A):
            inspect_resp = self.client.post(
                "/api/datasets/inspect-csv",
                headers=headers,
                files={"file": ("a.csv", _synthetic_csv(65), "text/csv")},
            )
            self.assertEqual(inspect_resp.status_code, 200)
            body = inspect_resp.json()
            ds_id = body["dataset_id"]

            proc_resp = self.client.post(
                f"/api/datasets/{ds_id}/process",
                headers=headers,
                json={"mapping": body["suggested_mapping"], "mode": "fast"},
            )
            self.assertEqual(proc_resp.status_code, 202)
            status_a = self.client.get(f"/api/datasets/{ds_id}/status", headers=headers)
            self.assertEqual(status_a.json()["status"], "ready")

            # Warm User A's in-memory DataStore cache
            dash_a = self.client.get("/api/analytics/dashboard", headers={**headers, "X-Dataset-Id": ds_id})
            self.assertEqual(dash_a.status_code, 200)
            self.assertTrue(any(k[0] == self.USER_A and k[1] == ds_id for k in store._cache))

        # User B must not be able to read, poll, export, process, or delete User A's dataset
        with self._auth_patch(self.USER_B):
            b_headers = {**headers, "X-Dataset-Id": ds_id}
            self.assertEqual(self.client.get(f"/api/datasets/{ds_id}/status", headers=headers).status_code, 404)
            self.assertEqual(self.client.delete(f"/api/datasets/{ds_id}", headers=headers).status_code, 404)
            self.assertEqual(
                self.client.post(
                    f"/api/datasets/{ds_id}/process",
                    headers=headers,
                    json={"mapping": body["suggested_mapping"], "mode": "fast"},
                ).status_code,
                404,
            )
            for path in (
                "/api/analytics/dashboard",
                "/api/analytics/insights",
                "/api/products",
                "/api/inventory/export-po",
            ):
                resp = self.client.get(path, headers=b_headers)
                self.assertEqual(resp.status_code, 404, f"Expected 404 for User B on {path}")

            # Ensure User B's missing lookups did NOT pollute DataStore._cache
            self.assertFalse(any(k[0] == self.USER_B and k[1] == ds_id for k in store._cache))

            # Path traversal attempt via X-Dataset-Id must be rejected
            traversal = self.client.get(
                "/api/analytics/dashboard",
                headers={**headers, "X-Dataset-Id": f"../{self.USER_A}/datasets/{ds_id}"},
            )
            self.assertEqual(traversal.status_code, 422)

        # User A deletes dataset -> disk folder removed and DataStore cache evicted
        dataset_disk_path = TENANTS_DIR / self.USER_A / "datasets" / ds_id
        self.assertTrue(dataset_disk_path.exists())
        with self._auth_patch(self.USER_A):
            del_resp = self.client.delete(f"/api/datasets/{ds_id}", headers=headers)
            self.assertEqual(del_resp.status_code, 200)
            self.assertTrue(del_resp.json()["deleted"])
            self.assertFalse(dataset_disk_path.exists())
            self.assertFalse(any(k[0] == self.USER_A and k[1] == ds_id for k in store._cache))
            self.assertEqual(self.client.get(f"/api/datasets/{ds_id}/status", headers=headers).status_code, 404)


if __name__ == "__main__":
    unittest.main()
