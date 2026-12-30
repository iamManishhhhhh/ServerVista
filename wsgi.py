"""
WSGI entry point for production servers such as Waitress.

Usage:
    waitress-serve --host=127.0.0.1 --port=5001 --threads=4 wsgi:app
"""

from app import create_app

app = create_app({"REQUIRE_ACCESS_AUTH": True})
