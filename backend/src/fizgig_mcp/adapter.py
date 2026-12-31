"""Compatibility shim re-exporting MCP adapter symbols from ``podling.mcp``."""

import os  # Retained for unittest.mock.patch("fizgig_mcp.adapter.os.replace", ...)

from podling.core.redaction import redact
from podling.mcp._client import MAX_BYTES, FizgigAPI, Json, child
from podling.mcp.server import create_server

__all__ = ["MAX_BYTES", "FizgigAPI", "Json", "child", "create_server", "os", "redact"]
