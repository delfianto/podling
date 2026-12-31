"""Compatibility shim re-exporting the HTTP gateway from ``podling.api``."""

from podling.api._telemetry import TelemetryCollector
from podling.api.app import create_webui_app, main
from podling.api.middleware.session import TOKEN_META_RE

__all__ = [
    "TOKEN_META_RE",
    "TelemetryCollector",
    "create_webui_app",
    "main",
]

if __name__ == "__main__":
    main()
