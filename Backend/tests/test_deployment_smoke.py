import unittest

from fastapi.testclient import TestClient

from Backend.app.main import app
from Backend.app.schemas.synthetic import SyntheticDatasetRequest


class DeploymentSmokeTest(unittest.TestCase):
    def test_health(self):
        with TestClient(app) as client:
            response = client.get("/api/health")
        self.assertEqual(response.status_code, 200)

    def test_synthetic_count_aliases(self):
        request = SyntheticDatasetRequest(num_days=40, num_stores=2, num_products=3, seed=42)
        self.assertEqual((request.days, request.stores, request.products), (40, 2, 3))
