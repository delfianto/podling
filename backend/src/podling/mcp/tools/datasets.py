"""Dataset inspection and atomic manual caption editing MCP tools (4)."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from podling.core.redaction import redact
from podling.integrations.fizgig.schemas import Json

from ..api_bridge import McpApiBridge, child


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

    def dataset_image(dataset: str, image: str) -> Path:
        root = Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets"))
        folder = child(root, dataset)
        path = child(folder, image)
        if not path.is_file() or path.suffix.lower() not in {
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
        }:
            raise ToolError(
                "Choose an existing training image below its dataset folder"
            )
        return path

    @server.tool(annotations=read)
    async def get_dataset_info(dataset: str) -> Json:
        """Inspect a dataset path relative to /datasets. Returns bounded image names and caption coverage."""
        root = Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets"))
        folder = child(root, dataset)
        if not folder.is_dir():
            raise ToolError("Dataset directory does not exist")
        images = []
        for path in folder.iterdir():
            if (
                path.is_file()
                and not path.is_symlink()
                and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            ):
                images.append(path.name)
                if len(images) > 10000:
                    raise ToolError("Dataset exceeds the 10000 image inspection limit")
        images.sort()
        return {
            "dataset": dataset,
            "path": str(folder),
            "images": images,
            "captioned": sum(
                (folder / p).with_suffix(".txt").is_file() for p in images
            ),
        }

    @server.tool(annotations=read)
    async def get_caption(dataset: str, image: str) -> Json:
        """Read a paired UTF-8 TXT caption; paths are relative to /datasets and the chosen dataset."""
        path = dataset_image(dataset, image).with_suffix(".txt")
        folder = child(
            Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets")), dataset
        )
        path = child(folder, str(path.relative_to(folder)))
        if not path.exists():
            return {"caption": "", "exists": False}
        if path.stat().st_size > 65536:
            raise ToolError("Caption exceeds 64 KiB")
        return redact(
            {"caption": path.read_text(encoding="utf-8"), "exists": True}, api.password
        )

    @server.tool(annotations=write)
    async def set_caption(dataset: str, image: str, caption: str) -> Json:
        """Overwrite one paired TXT caption atomically. Changes shared Toolkit/Fizgig dataset data; never starts work."""
        if len(caption.encode()) > 65536:
            raise ToolError("Caption exceeds 64 KiB")
        path = dataset_image(dataset, image).with_suffix(".txt")
        if path.is_symlink():
            raise ToolError("Caption symlinks are not writable")
        fd, temp = tempfile.mkstemp(prefix=".caption-", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(caption)
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
        return {"ok": True, "dataset": dataset, "image": image}
