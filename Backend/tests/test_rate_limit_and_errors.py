from datetime import date, timedelta
import importlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from Backend.app.app import app
from Backend.app.core import config
from Backend.app.core.rate_limit import check_and_record_compute, is_admin_uid


def _synthetic_csv(days: int = 40) -> bytes:
    lines = ["date,store_id,product_id,units_sold,price,inventory_level,discount"]
    start = date(2026, 1, 1)
    for offset in range(days):
        day = (start + timedelta(days=offset)).isoformat()
        units = 10 + (offset % 5)
        lines.append(f"{day},S1,P1,{units},20.0,50,0")
    return ("\n".join(lines) + "\n").encode("utf-8")


class RateLimitAndErrorsTest(unittest.TestCase):
    NEW_UID = "test-new-profile-user"
    REGULAR_UID = "test-regular-ratelimit-user"
    ADMIN_UID = "test-admin-bypass-user"

    def setUp(self) -> None:
        self.client_cm = TestClient(app)
        self.client = self.client_cm.__enter__()

    def tearDown(self) -> None:
        self.client_cm.__exit__(None, None, None)
        for uid in (self.NEW_UID, self.REGULAR_UID, self.ADMIN_UID):
            tenant_root = config.TENANTS_DIR / uid
            if tenant_root.exists():
                shutil.rmtree(tenant_root)

    def _auth_patch(self, uid: str, *, email_verified: bool = True, email: str | None = None):
        claims = {
            "uid": uid,
            "email": email or f"{uid}@example.com",
            "email_verified": email_verified,
        }
        return patch("Backend.app.core.auth.verify_firebase_token", return_value=claims)

    def _upload_dataset(self, headers: dict) -> tuple[str, dict]:
        resp = self.client.post(
            "/api/datasets/inspect-csv",
            headers=headers,
            files={"file": ("sample.csv", _synthetic_csv(40), "text/csv")},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        return body["dataset_id"], body["suggested_mapping"]

    def test_admin_uids_env_parsing_and_cooldown_default(self) -> None:
        self.assertEqual(config.COMPUTE_COOLDOWN_SECONDS, 3600)
        with patch.dict(os.environ, {"ADMIN_UIDS": " uid-1 , , uid-2,uid-3 "}, clear=False):
            reloaded = importlib.reload(config)
            self.assertEqual(reloaded.ADMIN_UIDS, {"uid-1", "uid-2", "uid-3"})
            self.assertEqual(reloaded.COMPUTE_COOLDOWN_SECONDS, 3600)
        importlib.reload(config)

    def test_new_user_profile_creation_flow(self) -> None:
        headers = {"Authorization": "Bearer new-user-token"}

        # Before email verification: backend rejects protected profile route with 403.
        with self._auth_patch(self.NEW_UID, email_verified=False, email="newuser@example.com"):
            unverified_resp = self.client.get("/api/auth/me", headers=headers)
            self.assertEqual(unverified_resp.status_code, 403)
            self.assertIn("verification", unverified_resp.json()["detail"].lower())

        # Once verified: new user starts cleanly with only demo dataset and no rate limit file.
        with self._auth_patch(self.NEW_UID, email_verified=True, email="newuser@example.com"):
            me_resp = self.client.get("/api/auth/me", headers=headers)
            self.assertEqual(me_resp.status_code, 200)
            me = me_resp.json()
            self.assertEqual(me["uid"], self.NEW_UID)
            self.assertEqual(me["email"], "newuser@example.com")
            self.assertTrue(me["email_verified"])
            self.assertEqual([d["dataset_id"] for d in me["available_datasets"]], ["demo"])
            self.assertFalse((config.TENANTS_DIR / self.NEW_UID / "rate_limit.json").exists())

            # First upload + compute provisions tenant dataset storage and persists rate_limit.json.
            ds_id, mapping = self._upload_dataset(headers)
            with patch("Backend.app.routes.datasets._run_dataset_pipeline"):
                proc_resp = self.client.post(
                    f"/api/datasets/{ds_id}/process",
                    headers=headers,
                    json={"mapping": mapping, "mode": "fast"},
                )
            self.assertEqual(proc_resp.status_code, 202, proc_resp.text)
            rl_path = config.TENANTS_DIR / self.NEW_UID / "rate_limit.json"
            self.assertTrue(rl_path.exists())
            rl_doc = json.loads(rl_path.read_text(encoding="utf-8"))
            self.assertEqual(rl_doc["uid"], self.NEW_UID)
            self.assertIn("last_compute_at", rl_doc)
            self.assertIn("last_compute_epoch", rl_doc)

    def test_non_admin_second_compute_within_hour_returns_429(self) -> None:
        headers = {"Authorization": "Bearer user-token"}
        with patch.object(config, "ADMIN_UIDS", set()), self._auth_patch(self.REGULAR_UID):
            ds_id_1, mapping_1 = self._upload_dataset(headers)
            ds_id_2, mapping_2 = self._upload_dataset(headers)

            # Invalid mapping (422) must NOT consume compute quota.
            bad_resp = self.client.post(
                f"/api/datasets/{ds_id_1}/process",
                headers=headers,
                json={"mapping": {"date": "missing_column"}, "mode": "fast"},
            )
            self.assertEqual(bad_resp.status_code, 422)
            self.assertFalse((config.TENANTS_DIR / self.REGULAR_UID / "rate_limit.json").exists())

            with patch("Backend.app.routes.datasets._run_dataset_pipeline"):
                first = self.client.post(
                    f"/api/datasets/{ds_id_1}/process",
                    headers=headers,
                    json={"mapping": mapping_1, "mode": "fast"},
                )
                self.assertEqual(first.status_code, 202, first.text)

                second = self.client.post(
                    f"/api/datasets/{ds_id_2}/process",
                    headers=headers,
                    json={"mapping": mapping_2, "mode": "fast"},
                )
                self.assertEqual(second.status_code, 429, second.text)
                body = second.json()
                self.assertIn("detail", body)
                self.assertIn("retry_after_seconds", body)
                self.assertGreater(body["retry_after_seconds"], 0)
                self.assertLessEqual(body["retry_after_seconds"], 3600)
                self.assertEqual(second.headers.get("Retry-After"), str(body["retry_after_seconds"]))

            # Inspecting CSV still works during cooldown so users can map files.
            inspect_during_cooldown = self.client.post(
                "/api/datasets/inspect-csv",
                headers=headers,
                files={"file": ("third.csv", _synthetic_csv(40), "text/csv")},
            )
            self.assertEqual(inspect_during_cooldown.status_code, 200)

    def test_rate_limit_allows_after_cooldown_expires(self) -> None:
        with patch.object(config, "ADMIN_UIDS", set()), patch.object(config, "COMPUTE_COOLDOWN_SECONDS", 3600):
            self.assertIsNone(check_and_record_compute(self.REGULAR_UID, now_epoch=1000.0))
            blocked = check_and_record_compute(self.REGULAR_UID, now_epoch=1600.0)
            self.assertEqual(blocked, 3000)
            self.assertIsNone(check_and_record_compute(self.REGULAR_UID, now_epoch=4600.0))

    def test_admin_uid_bypasses_cooldown_back_to_back(self) -> None:
        headers = {"Authorization": "Bearer admin-token"}
        with patch.object(config, "ADMIN_UIDS", {self.ADMIN_UID}), self._auth_patch(self.ADMIN_UID):
            self.assertTrue(is_admin_uid(self.ADMIN_UID))
            ds_id_1, mapping_1 = self._upload_dataset(headers)
            ds_id_2, mapping_2 = self._upload_dataset(headers)

            with patch("Backend.app.routes.datasets._run_dataset_pipeline"):
                first = self.client.post(
                    f"/api/datasets/{ds_id_1}/process",
                    headers=headers,
                    json={"mapping": mapping_1, "mode": "fast"},
                )
                second = self.client.post(
                    f"/api/datasets/{ds_id_2}/process",
                    headers=headers,
                    json={"mapping": mapping_2, "mode": "fast"},
                )
            self.assertEqual(first.status_code, 202, first.text)
            self.assertEqual(second.status_code, 202, second.text)

    def test_upload_error_distinction_401_vs_403_vs_503(self) -> None:
        csv_file = {"file": ("upload.csv", _synthetic_csv(40), "text/csv")}

        # 401: missing Authorization header
        resp_401_missing = self.client.post("/api/datasets/inspect-csv", files=csv_file)
        self.assertEqual(resp_401_missing.status_code, 401)

        # 401: malformed Authorization header
        resp_401_format = self.client.post(
            "/api/datasets/inspect-csv",
            headers={"Authorization": "Basic abc"},
            files=csv_file,
        )
        self.assertEqual(resp_401_format.status_code, 401)

        # 403: authenticated token, unverified email
        with self._auth_patch(self.NEW_UID, email_verified=False):
            resp_403 = self.client.post(
                "/api/datasets/inspect-csv",
                headers={"Authorization": "Bearer unverified-tok"},
                files=csv_file,
            )
            self.assertEqual(resp_403.status_code, 403)
            self.assertIn("verification", resp_403.json()["detail"].lower())

        # 503: firebase_admin SDK missing
        with patch("Backend.app.core.auth.firebase_admin", None):
            resp_503_sdk = self.client.post(
                "/api/datasets/inspect-csv",
                headers={"Authorization": "Bearer valid-tok"},
                files=csv_file,
            )
            self.assertEqual(resp_503_sdk.status_code, 503)
            self.assertIn("firebase-admin", resp_503_sdk.json()["detail"].lower())

        # 503: configured FIREBASE_SERVICE_ACCOUNT_PATH does not exist
        class _FakeFirebaseAdmin:
            _apps = {}

        missing_sa = Path(tempfile.gettempdir()) / "nonexistent-stockwise-sa.json"
        with (
            patch("Backend.app.core.auth.firebase_admin", _FakeFirebaseAdmin),
            patch("Backend.app.core.auth.firebase_auth", object()),
            patch.object(config, "FIREBASE_SERVICE_ACCOUNT_PATH", missing_sa),
        ):
            resp_503_sa = self.client.post(
                "/api/datasets/inspect-csv",
                headers={"Authorization": "Bearer valid-tok"},
                files=csv_file,
            )
            self.assertEqual(resp_503_sa.status_code, 503)
            self.assertIn("service_account", resp_503_sa.json()["detail"].lower())

        # 503: initialize_app succeeds without creds, verify_id_token throws config error
        class _InitializedFakeApp:
            _apps = {"default": object()}

        class _BrokenAuth:
            @staticmethod
            def verify_id_token(_token: str):
                raise ValueError("A project ID is required to access the auth service.")

        with (
            patch("Backend.app.core.auth.firebase_admin", _InitializedFakeApp),
            patch("Backend.app.core.auth.firebase_auth", _BrokenAuth),
        ):
            resp_503_creds = self.client.post(
                "/api/datasets/inspect-csv",
                headers={"Authorization": "Bearer valid-tok"},
                files=csv_file,
            )
            self.assertEqual(resp_503_creds.status_code, 503)
            self.assertIn("credentials", resp_503_creds.json()["detail"].lower())

        # 401: invalid/expired token when Firebase Admin is configured
        class _TokenRejectingAuth:
            @staticmethod
            def verify_id_token(_token: str):
                raise ValueError("Invalid token signature")

        with (
            patch("Backend.app.core.auth.firebase_admin", _InitializedFakeApp),
            patch("Backend.app.core.auth.firebase_auth", _TokenRejectingAuth),
        ):
            resp_401_bad_tok = self.client.post(
                "/api/datasets/inspect-csv",
                headers={"Authorization": "Bearer expired-tok"},
                files=csv_file,
            )
            self.assertEqual(resp_401_bad_tok.status_code, 401)


if __name__ == "__main__":
    unittest.main()
