"""Dataset inspection and atomic manual caption editing MCP tools (4)."""

from __future__ import annotations

import os
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from podling.core.redaction import redact
from podling.domains.datasets.captions import (
    inspect_dataset_folder,
    read_paired_caption,
    write_paired_caption,
)
from podling.domains.datasets.models import DatasetDomainError
from podling.integrations.fizgig.schemas import Json

from ..api_bridge import McpApiBridge


def register_dataset_tools(
    server: MCPServer,
    api: McpApiBridge,
    read: ToolAnnotations,
    write: ToolAnnotations,
) -> None:
    @server.tool(annotations=read)
    async def list_datasets() -> Json:
        """Read training folders tracked by the existing Fizgig UI."""
        return await api.request("datasets")

    def datasets_root() -> Path:
        return Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets"))

    @server.tool(annotations=read)
    async def get_dataset_info(dataset: str) -> Json:
        """Inspect a dataset path relative to /datasets. Returns bounded image names and caption coverage."""
        try:
            return inspect_dataset_folder(datasets_root(), dataset).to_dict()
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=read)
    async def get_caption(dataset: str, image: str) -> Json:
        """Read a paired UTF-8 TXT caption; paths are relative to /datasets and the chosen dataset."""
        try:
            result = read_paired_caption(datasets_root(), dataset, image)
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None
        return redact(result.to_dict(), api.password)

    @server.tool(annotations=write)
    async def set_caption(dataset: str, image: str, caption: str) -> Json:
        """Overwrite one paired TXT caption atomically. Changes shared Toolkit/Fizgig dataset data; never starts work."""
        try:
            write_paired_caption(datasets_root(), dataset, image, caption)
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None
        return {"ok": True, "dataset": dataset, "image": image}
