import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class LocalApiGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        from app import app
        from modules.security import LOCAL_API_TOKEN, LOCAL_TOKEN_HEADER

        cls.client = TestClient(app)
        cls.token_header = {LOCAL_TOKEN_HEADER: LOCAL_API_TOKEN}

    def test_api_requires_token(self):
        response = self.client.get("/api/config")
        self.assertEqual(response.status_code, 403)

    def test_api_accepts_token(self):
        response = self.client.get("/api/config", headers=self.token_header)
        self.assertEqual(response.status_code, 200)

    def test_rejects_cross_site_origin(self):
        response = self.client.post(
            "/api/generate-copy",
            json={},
            headers={**self.token_header, "Origin": "https://evil.example"},
        )
        self.assertEqual(response.status_code, 403)

    def test_rejects_rebinding_host(self):
        response = self.client.get(
            "/api/config",
            headers={**self.token_header, "Host": "evil.example"},
        )
        self.assertEqual(response.status_code, 403)

    def test_index_injects_token(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('name="cw-local-token"', response.text)
        self.assertNotIn("<!--CW_LOCAL_TOKEN-->", response.text)

    def test_pydantic_validation_returns_400(self):
        response = self.client.post(
            "/api/fetch-url",
            json={"url": "https://example.com", "timeout": 9999},
            headers=self.token_header,
        )
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
