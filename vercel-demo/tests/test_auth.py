import os
import sys
import types
import unittest
import urllib.request
from unittest.mock import patch

from app import app


class AuthVerifierTests(unittest.TestCase):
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
