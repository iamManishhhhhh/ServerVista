import unittest
from unittest.mock import patch

from app import app


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_home(self):
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_snapshot_requires_consent(self):
        self.assertEqual(self.client.post("/api/snapshot", json={}).status_code, 400)
        self.assertEqual(self.client.post("/api/snapshot", json={"consent": False}).status_code, 400)

    def test_snapshot_returns_measurements(self):
        with patch("app.psutil.Process") as process:
            process.return_value.cpu_percent.return_value = 12.5
            process.return_value.memory_info.return_value.rss = 1048576
            process.return_value.create_time.return_value = 0
            response = self.client.post("/api/snapshot", json={"consent": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["memory_mb"], 1)
        self.assertEqual(response.headers["Cache-Control"], "no-store")


if __name__ == "__main__":
    unittest.main()
