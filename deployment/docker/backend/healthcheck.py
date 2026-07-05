#!/usr/bin/env python3
"""
Container HEALTHCHECK probe for backend services.

Uses only the Python standard library (no curl/wget needed in the image, which
keeps it minimal). Exits 0 when the target URL returns a 2xx/3xx status, else 1.

Usage:
    python /app/deployment/docker/backend/healthcheck.py [URL]

The URL defaults to the HEALTHCHECK_URL environment variable, then to the
liveness endpoint on the in-container port.
"""
from __future__ import annotations

import os
import sys
import urllib.request

DEFAULT_URL = os.environ.get(
    "HEALTHCHECK_URL", "http://127.0.0.1:8000/openapi.json"
)


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
            code = resp.getcode()
            return 0 if 200 <= code < 400 else 1
    except Exception as exc:  # noqa: BLE001 - any failure means "unhealthy"
        print(f"healthcheck failed for {url}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
