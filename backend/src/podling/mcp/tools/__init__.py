"""Grouped MCP tool registration for all 57 named Podling tools."""

from __future__ import annotations

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from ..api_bridge import McpApiBridge
from .captioning import register_captioning_tools
from .catalog import register_catalog_tools
from .datasets import register_dataset_tools
from .monitoring import register_monitoring_tools
from .prep import register_prep_tools
from .training import register_training_tools
from .workbench import register_workbench_tools

READ_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, open_world_hint=False
)
WRITE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, open_world_hint=False
)


def register_all_tools(server: MCPServer, api: McpApiBridge) -> None:
    register_monitoring_tools(server, api, READ_ANNOTATIONS)
    register_training_tools(server, api, READ_ANNOTATIONS, WRITE_ANNOTATIONS)
    register_dataset_tools(server, api, READ_ANNOTATIONS, WRITE_ANNOTATIONS)
    register_catalog_tools(server, READ_ANNOTATIONS)
    register_prep_tools(server, api, READ_ANNOTATIONS, WRITE_ANNOTATIONS)
    register_captioning_tools(server, api, READ_ANNOTATIONS, WRITE_ANNOTATIONS)
    register_workbench_tools(server, api, READ_ANNOTATIONS, WRITE_ANNOTATIONS)
