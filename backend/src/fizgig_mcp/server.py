"""Compatibility shim re-exporting MCP server symbols from ``podling.mcp.server``."""

from podling.mcp.auth import BearerAuth
from podling.mcp.server import create_app, main

__all__ = ["BearerAuth", "create_app", "main"]

if __name__ == "__main__":
    main()
