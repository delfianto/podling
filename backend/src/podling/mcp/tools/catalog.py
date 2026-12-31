"""Read-only local model catalog MCP tools (2)."""

from __future__ import annotations

import os
from pathlib import Path

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from podling.integrations.fizgig.schemas import Json


def register_catalog_tools(server: MCPServer, read: ToolAnnotations) -> None:
    @server.tool(annotations=read)
    async def list_model_bundles() -> Json:
        """Read explicit local manifest bundles; no downloads or preference changes."""
        from podling.domains.catalog.catalog import Catalog

        catalog = Catalog(
            Path(os.environ.get("FIZGIG_MODEL_CATALOG", "/etc/fizgig/models.json"))
        )
        return {"active": catalog.config.get("active", []), "bundles": catalog.bundles}

    @server.tool(annotations=read)
    async def validate_model_bundle(bundle_id: str) -> Json:
        """Preflight an existing bundle's files, sizes and headers without loading tensors."""
        from podling.domains.catalog.catalog import Catalog

        catalog = Catalog(
            Path(os.environ.get("FIZGIG_MODEL_CATALOG", "/etc/fizgig/models.json"))
        )
        return {
            "bundle_id": bundle_id,
            "preferences": catalog.resolve_bundle(bundle_id),
        }
