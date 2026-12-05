"""Minimal Vercel health endpoint for the Hyperion service repository.

The analytical engine remains in the ``hyperion`` package and is unchanged.
This WSGI entry point only gives Vercel a safe, read-only deployment target.
"""

import json


def app(environ, start_response):
    """Return a small health response for the deployed service."""
    payload = json.dumps(
        {
            "service": "megasus",
            "status": "ok",
            "engine": "hyperion",
        }
    ).encode("utf-8")
    start_response(
        "200 OK",
        [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(payload))),
        ],
    )
    return [payload]
