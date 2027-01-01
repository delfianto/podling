"""Dataset inspection, shot-balance audit, bulk captioning, and manual caption MCP tools (9)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from podling.core.redaction import redact
from podling.core.settings import load_backend_config
from podling.domains.datasets.captions import (
    inspect_dataset_folder,
    read_paired_caption,
    write_paired_caption,
)
from podling.domains.datasets.models import DatasetDomainError
from podling.domains.datasets.paths import container_dataset_path
from podling.domains.datasets.shot_balance import (
    audit_dataset_captions,
    list_dataset_captions,
)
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
        return Path(load_backend_config().paths.datasets_root)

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

    @server.tool(annotations=read)
    async def list_captions(
        dataset: str,
        filter_mode: Literal["all", "captioned", "uncaptioned", "face_crops"] = "all",
        query: str = "",
        bucket: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> Json:
        """List bounded paginated caption previews with framing/angle tags (keeps small LLM context compact)."""
        try:
            return list_dataset_captions(
                datasets_root(),
                dataset,
                filter_mode=filter_mode,
                query=query,
                bucket=bucket,
                limit=limit,
                offset=offset,
            )
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=read)
    async def audit_dataset_shot_balance(
        dataset: str,
        include_matching_bucket: str = "",
    ) -> Json:
        """Audit Character-LoRA shot framing, angle diversity, face-crop count, and empty/missing captions."""
        try:
            return audit_dataset_captions(
                datasets_root(),
                dataset,
                include_bucket=include_matching_bucket,
            )
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=read)
    async def check_trigger_tokens(
        dataset: str,
        trigger_word: str,
        family: str = "krea2",
    ) -> Json:
        """Check how a trigger token tokenizes and whether dataset captions already contain it."""
        word = trigger_word.strip()
        if not word:
            raise ToolError("trigger_word must not be empty")
        try:
            folder = container_dataset_path(datasets_root(), dataset)
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None
        return await api.request(
            "captions/trigger_check",
            {"word": word, "trigger": word, "family": family, "folder": folder},
        )

    @server.tool(annotations=write)
    async def bulk_affix_captions(
        dataset: str,
        prefix: str = "",
        suffix: str = "",
        dry_run: bool = True,
    ) -> Json:
        """Prepend/append text across dataset captions. Defaults to dry_run=True to preview before applying."""
        if not prefix.strip() and not suffix.strip():
            raise ToolError("Provide prefix and/or suffix text")
        try:
            folder = container_dataset_path(datasets_root(), dataset)
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None
        return await api.request(
            "captions/add",
            {
                "folder": folder,
                "start": prefix,
                "end": suffix,
                "apply": not dry_run,
            },
        )

    @server.tool(annotations=write)
    async def bulk_replace_captions(
        dataset: str,
        find: str,
        replace: str,
        dry_run: bool = True,
    ) -> Json:
        """Find/replace text across dataset captions. Defaults to dry_run=True to preview before applying."""
        if not find:
            raise ToolError("find must not be empty")
        try:
            folder = container_dataset_path(datasets_root(), dataset)
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None
        return await api.request(
            "captions/replace",
            {
                "folder": folder,
                "find": find,
                "replace": replace,
                "dry_run": dry_run,
            },
        )
