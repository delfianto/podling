"""Compatibility shim re-exporting MCP adapter symbols from ``podling``."""

import os  # Retained for unittest.mock.patch("fizgig_mcp.adapter.os.replace", ...)

from podling.core.redaction import redact
from podling.integrations.fizgig.client import FizgigAPI
from podling.integrations.fizgig.schemas import MAX_BYTES, Json
from podling.mcp.api_bridge import child
from podling.mcp.server import create_server

__all__ = ["MAX_BYTES", "FizgigAPI", "Json", "child", "create_server", "os", "redact"]
