"""Run ServerVista with a single-process WSGI server.

The collector belongs to this process. Run one instance per database.
"""
import os

from waitress import serve

from app import create_app


def main() -> None:
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5001"))
    if not 1 <= port <= 65535:
        raise ValueError("PORT must be between 1 and 65535")
    if host not in {"127.0.0.1", "localhost", "::1"} and not os.environ.get(
        "SERVERVISTA_ACCESS_PASSWORD"
    ):
        raise RuntimeError(
            "Refusing to listen beyond localhost without SERVERVISTA_ACCESS_PASSWORD."
        )
    app = create_app({"DEBUG": False})
    try:
        serve(app, host=host, port=port)
    finally:
        app.extensions["collector"].stop()


if __name__ == "__main__":
    main()
