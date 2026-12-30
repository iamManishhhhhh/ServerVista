import unittest
from datetime import datetime, timezone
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
        with (
            patch("app.psutil.Process") as process,
            patch("app.database_url", return_value="configured"),
            patch("app.save_reading", return_value=True),
        ):
            process.return_value.cpu_percent.return_value = 12.5
            process.return_value.memory_info.return_value.rss = 1048576
            process.return_value.create_time.return_value = 0
            response = self.client.post("/api/snapshot", json={"consent": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["memory_mb"], 1)
        self.assertTrue(response.json["persisted"])
        self.assertTrue(response.json["storage_configured"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_history_rejects_unknown_range(self):
        response = self.client.get("/api/history?range=7d")
        self.assertEqual(response.status_code, 400)

    def test_history_requires_database_configuration(self):
        with patch("app.database_url", return_value=""):
            response = self.client.get("/api/history?range=15m")
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json["storage_configured"])

    def test_history_returns_selected_persisted_range(self):
        rows = [{"timestamp": 1, "cpu_percent": 12.5, "memory_mb": 32.0,
                 "uptime_seconds": 60, "sample_ms": 2.0}]
        with (
            patch("app.database_url", return_value="configured"),
            patch("app.range_readings", return_value=rows) as read_range,
        ):
            response = self.client.get("/api/history?range=1h")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["range"], "1h")
        self.assertEqual(response.json["readings"], rows)
        read_range.assert_called_once_with("1h")

    def test_history_export_returns_csv_for_selected_range(self):
        rows = [(datetime(2026, 12, 30, tzinfo=timezone.utc), 12.5, 32.0, 60, 2.0)]
        with (
            patch("app.database_url", return_value="configured"),
            patch("app.export_readings", return_value=rows) as export_range,
        ):
            response = self.client.get("/api/history/export?range=24h")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)
        self.assertIn("attachment; filename=servervista-24h.csv",
                      response.headers["Content-Disposition"])
        self.assertIn(b"timestamp_utc,cpu_percent,memory_mib", response.data)
        export_range.assert_called_once_with("24h")


if __name__ == "__main__":
    unittest.main()
