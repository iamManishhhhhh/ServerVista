import os
import sys
import types
import unittest
import urllib.request
from unittest.mock import patch

from app import app
from cloud import calculate_availability


class AvailabilitySummaryTests(unittest.TestCase):
    def test_availability_caps_online_time_at_the_offline_threshold(self):
        from datetime import datetime, timedelta, timezone

        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        now = start + timedelta(seconds=120)
        samples = [start, start + timedelta(seconds=15),
                   start + timedelta(seconds=30), start + timedelta(seconds=100)]

        summary = calculate_availability(samples, start, now)

        self.assertEqual(summary, {
            "uptime_percent": 79.17,
            "online_seconds": 95,
            "window_seconds": 120,
        })

    def test_availability_window_does_not_precede_device_creation(self):
        from datetime import datetime, timedelta, timezone

        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        summary = calculate_availability([], now - timedelta(days=3), now)

        self.assertEqual(summary["window_seconds"], 86400)
        self.assertEqual(summary["uptime_percent"], 0)


class AuthVerifierTests(unittest.TestCase):
    def test_agent_snapshot_persists_network_fields_before_uptime_and_response(self):
        inserted = {}
        fake_jwt = types.ModuleType("jwt")
        fake_jwt.get_unverified_header = lambda token: {"alg": "HS256"}
        fake_jwt.decode = lambda *_args, **_kwargs: {
            "sub": "44d7212f-a080-4c5e-a9ac-24937b78fd13"
        }

        class Cursor:
            rowcount = 1

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def execute(self, query, params=None):
                if "INSERT INTO servervista_device_readings" in query:
                    inserted["query"] = query
                    inserted["params"] = params

            def fetchone(self):
                return ("device-id", None, True)

            def fetchall(self):
                return []

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def cursor(self):
                return Cursor()

            def commit(self):
                pass

        fake_psycopg = types.ModuleType("psycopg")
        fake_psycopg.connect = lambda *_args, **_kwargs: Connection()
        env = {
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_ANON_KEY": "public-anon-key",
            "SUPABASE_JWT_SECRET": "test-secret",
            "DATABASE_URL": "postgres://unused",
        }
        body = {
            "hostname": "test-host", "os": "Darwin", "cpu_percent": 1,
            "ram_percent": 2, "ram_used_bytes": 3, "ram_available_bytes": 4,
            "ram_total_bytes": 5, "disk_percent": 6, "disk_used_bytes": 7,
            "disk_total_bytes": 8, "network_download_mbps": 9.5,
            "network_upload_mbps": 10.5, "network_bytes_received": 11,
            "network_bytes_sent": 12, "uptime_seconds": 13,
            "response_time_ms": 14.5,
        }
        with (
            patch.dict(os.environ, env),
            patch.dict(sys.modules, {"jwt": fake_jwt, "psycopg": fake_psycopg}),
        ):
            response = app.test_client().post(
                "/api/agent/snapshot", json=body,
                headers={"Authorization": "Bearer device-token"},
            )

        self.assertEqual(response.status_code, 200)
        params = inserted["params"]
        self.assertEqual(params[12:18], (9.5, 10.5, 11, 12, 13, 14.5))

    def test_asymmetric_jwt_uses_jwks_even_when_legacy_secret_is_set(self):
        calls = {}

        class FakeJwksClient:
            def __init__(self, url, **kwargs):
                calls["jwks_url"] = url

            def get_signing_key_from_jwt(self, token):
                return types.SimpleNamespace(key="jwks-public-key")

        fake_jwt = types.ModuleType("jwt")
        fake_jwt.PyJWKClient = FakeJwksClient
        fake_jwt.get_unverified_header = lambda token: {"alg": "ES256"}

        def decode(token, key, **kwargs):
            calls["decode"] = (key, kwargs)
            return {"sub": "44d7212f-a080-4c5e-a9ac-24937b78fd13"}

        fake_jwt.decode = decode
        fake_psycopg = types.ModuleType("psycopg")

        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def execute(self, *_):
                pass

            def fetchall(self):
                return []

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def cursor(self):
                return Cursor()

            def commit(self):
                pass

        fake_psycopg.connect = lambda *_args, **_kwargs: Connection()

        env = {
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_ANON_KEY": "public-anon-key",
            "SUPABASE_JWT_SECRET": "old-legacy-secret",
            "DATABASE_URL": "postgres://unused",
        }
        with (
            patch.dict(os.environ, env),
            patch.dict(sys.modules, {"jwt": fake_jwt, "psycopg": fake_psycopg}),
        ):
            response = app.test_client().get(
                "/api/account/devices",
                headers={"Authorization": "Bearer valid-asymmetric-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["devices"], [])
        self.assertEqual(calls["decode"][0], "jwks-public-key")
        self.assertEqual(calls["decode"][1]["algorithms"], ["ES256"])

    def test_supabase_auth_endpoint_fallback_accepts_valid_session(self):
        fake_jwt = types.ModuleType("jwt")
        fake_jwt.get_unverified_header = lambda token: {"alg": "HS256"}
        fake_jwt.decode = lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("stale secret"))
        fake_psycopg = types.ModuleType("psycopg")
        calls = {}

        class AuthResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return b'{"id":"44d7212f-a080-4c5e-a9ac-24937b78fd13"}'

        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def execute(self, *_):
                pass

            def fetchall(self):
                return []

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def cursor(self):
                return Cursor()

            def commit(self):
                pass

        fake_psycopg.connect = lambda *_args, **_kwargs: Connection()

        def open_auth(request, timeout):
            calls["url"] = request.full_url
            calls["headers"] = request.headers
            calls["timeout"] = timeout
            return AuthResponse()

        env = {
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_ANON_KEY": "public-anon-key",
            "SUPABASE_JWT_SECRET": "stale-secret",
            "DATABASE_URL": "postgres://unused",
        }
        with (
            patch.dict(os.environ, env),
            patch.dict(sys.modules, {"jwt": fake_jwt, "psycopg": fake_psycopg}),
            patch.object(urllib.request, "urlopen", side_effect=open_auth),
        ):
            response = app.test_client().get(
                "/api/account/devices",
                headers={"Authorization": "Bearer valid-session-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["devices"], [])
        self.assertEqual(calls["url"], "https://project.supabase.co/auth/v1/user")
        self.assertEqual(calls["headers"]["Authorization"], "Bearer valid-session-token")
        self.assertEqual(calls["timeout"], 5)


if __name__ == "__main__":
    unittest.main()
