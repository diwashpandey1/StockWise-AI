import json
import shutil
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from Backend.app.app import app, cors_allow_credentials
from Backend.app.core import auth, config


class HostingConfigTest(unittest.TestCase):
    def test_allowed_origins_parsing_and_credentials_rule(self):
        self.assertEqual(config.parse_allowed_origins(None), list(config.DEFAULT_ALLOWED_ORIGINS))
        self.assertEqual(
            config.parse_allowed_origins("https://stockwise.web.app/, http://localhost:5173 "),
            [
                "https://stockwise.web.app",
                "http://localhost:5173",
                "https://ai-stockwise.web.app",
                "https://ai-stockwise.firebaseapp.com",
            ],
        )
        self.assertTrue(cors_allow_credentials(["https://stockwise.web.app"]))
        self.assertFalse(cors_allow_credentials(["*"]))
        self.assertFalse(cors_allow_credentials(["https://stockwise.web.app", "*"]))
        self.assertFalse(cors_allow_credentials(["https://*.web.app"]))
        self.assertFalse(cors_allow_credentials([]))

    def test_firebase_service_account_json_takes_precedence(self):
        fake_sa = {
            "type": "service_account",
            "project_id": "demo-proj",
            "client_email": "test@demo-proj.iam.gserviceaccount.com",
            "private_key": "fake-key-value",
        }
        fake_admin = MagicMock()
        fake_admin._apps = {}
        fake_creds = MagicMock()
        with (
            patch.object(auth, "firebase_admin", fake_admin),
            patch.object(auth, "firebase_auth", object()),
            patch.object(auth, "credentials", fake_creds),
            patch.object(config, "FIREBASE_SERVICE_ACCOUNT_JSON", json.dumps(fake_sa)),
            patch.object(config, "FIREBASE_SERVICE_ACCOUNT_PATH", config.ROOT_DIR / "does-not-exist.json"),
        ):
            auth._ensure_firebase_app()
        fake_creds.Certificate.assert_called_once_with(fake_sa)
        fake_admin.initialize_app.assert_called_once()

    def test_invalid_firebase_service_account_json_returns_503_without_leaking(self):
        fake_admin = MagicMock()
        fake_admin._apps = {}
        secret_marker = "SUPER_SECRET_MARKER_DO_NOT_LEAK"
        with (
            patch.object(auth, "firebase_admin", fake_admin),
            patch.object(auth, "firebase_auth", object()),
            patch.object(config, "FIREBASE_SERVICE_ACCOUNT_JSON", f"{{invalid {secret_marker}"),
        ):
            with self.assertRaises(Exception) as ctx:
                auth._ensure_firebase_app()
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertNotIn(secret_marker, str(ctx.exception.detail))

    def test_resolve_service_account_path_preserves_absolute_paths(self):
        self.assertIsNone(config.resolve_service_account_path(None))
        self.assertIsNone(config.resolve_service_account_path("   "))
        self.assertIsNone(config.resolve_service_account_path('""'))

        abs_posix = config.resolve_service_account_path("/etc/secrets/service-account.json")
        self.assertEqual(abs_posix.as_posix(), "/etc/secrets/service-account.json")
        self.assertNotIn("Backend", abs_posix.parts)

        quoted_abs = config.resolve_service_account_path('  "/etc/secrets/service-account.json"  ')
        self.assertEqual(quoted_abs.as_posix(), "/etc/secrets/service-account.json")

        rel = config.resolve_service_account_path("secrets/service-account.json")
        self.assertEqual(rel, (config.BACKEND_DIR / "secrets" / "service-account.json").resolve())

        missing_slash = config.resolve_service_account_path("etc/secrets/service-account.json")
        self.assertEqual(missing_slash.as_posix(), "/etc/secrets/service-account.json")
        self.assertNotIn("Backend", missing_slash.parts)

    def test_root_returns_service_status(self):
        with TestClient(app) as client:
            resp = client.get("/")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["health"], "/api/health")

    def test_auth_uses_absolute_service_account_path_as_is(self):
        fake_admin = MagicMock()
        fake_admin._apps = {}
        fake_creds = MagicMock()
        raw_path = "/etc/secrets/service-account.json"
        with (
            patch.object(auth, "firebase_admin", fake_admin),
            patch.object(auth, "firebase_auth", object()),
            patch.object(auth, "credentials", fake_creds),
            patch.object(config, "FIREBASE_SERVICE_ACCOUNT_JSON", None),
            patch.object(config, "FIREBASE_SERVICE_ACCOUNT_PATH", f'"{raw_path}"'),
            patch("pathlib.Path.exists", return_value=True),
        ):
            auth._ensure_firebase_app()
        passed = fake_creds.Certificate.call_args[0][0]
        self.assertEqual(passed.replace("\\", "/"), raw_path)
        fake_admin.initialize_app.assert_called_once()


class SyntheticEndpointTest(unittest.TestCase):
    USER_A = "test-synth-user-a"
    USER_B = "test-synth-user-b"

    def setUp(self) -> None:
        self.client_cm = TestClient(app)
        self.client = self.client_cm.__enter__()

    def tearDown(self) -> None:
        self.client_cm.__exit__(None, None, None)
        for uid in (self.USER_A, self.USER_B):
            root = config.TENANTS_DIR / uid
            if root.exists():
                shutil.rmtree(root)

    def _auth(self, uid: str, *, email_verified: bool = True):
        return patch(
            "Backend.app.core.auth.verify_firebase_token",
            return_value={"uid": uid, "email": f"{uid}@example.com", "email_verified": email_verified},
        )

    def test_requires_auth_and_verified_email(self):
        payload = {"num_days": 30, "num_stores": 2, "num_products": 3, "seed": 7}
        self.assertEqual(self.client.post("/api/datasets/generate-synthetic", json=payload).status_code, 401)
        with self._auth(self.USER_A, email_verified=False):
            self.assertEqual(
                self.client.post(
                    "/api/datasets/generate-synthetic",
                    headers={"Authorization": "Bearer tok"},
                    json=payload,
                ).status_code,
                403,
            )

    def test_dataset_mode_scoped_to_tenant_and_supports_aliases(self):
        headers = {"Authorization": "Bearer tok"}
        payload = {
            "num_days": 40,
            "num_stores": 2,
            "num_products": 3,
            "seed": 42,
            "demand_profile": "promo_spikes",
            "output_mode": "dataset",
        }
        with self._auth(self.USER_A):
            resp = self.client.post("/api/datasets/generate-synthetic", headers=headers, json=payload)
            self.assertEqual(resp.status_code, 200, resp.text)
            body = resp.json()
            ds_id = body["dataset_id"]
            self.assertEqual(body["synthetic"]["seed"], 42)
            self.assertEqual(body["synthetic"]["row_count"], 240)
            self.assertTrue((config.TENANTS_DIR / self.USER_A / "datasets" / ds_id / "raw" / "uploaded.csv").exists())

            listing_a = self.client.get("/api/datasets", headers=headers).json()["datasets"]
            self.assertTrue(any(item["dataset_id"] == ds_id for item in listing_a))

        with self._auth(self.USER_B):
            listing_b = self.client.get("/api/datasets", headers=headers).json()["datasets"]
            self.assertFalse(any(item["dataset_id"] == ds_id for item in listing_b))
            self.assertEqual(self.client.get(f"/api/datasets/{ds_id}/status", headers=headers).status_code, 404)

    def test_csv_mode_returns_attachment(self):
        headers = {"Authorization": "Bearer tok"}
        payload = {"num_days": 10, "num_stores": 1, "num_products": 2, "seed": 99, "output_mode": "csv"}
        with self._auth(self.USER_A):
            resp = self.client.post("/api/datasets/generate-synthetic", headers=headers, json=payload)
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertIn("text/csv", resp.headers["content-type"])
        self.assertEqual(resp.headers.get("X-Synthetic-Seed"), "99")
        self.assertEqual(resp.headers.get("X-Synthetic-Rows"), "20")
        self.assertTrue(resp.text.startswith("Date,Branch,"))


if __name__ == "__main__":
    unittest.main()
