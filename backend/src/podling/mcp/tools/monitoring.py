"""Read-only status, telemetry, run history, output, and log MCP tools (10)."""

from __future__ import annotations

import os
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from podling.core.redaction import redact
from podling.integrations.fizgig.schemas import Json

from ..api_bridge import McpApiBridge, child


def register_monitoring_tools(
    server: MCPServer,
    api: McpApiBridge,
    read: ToolAnnotations,
) -> None:
    @server.tool(annotations=read)
    async def get_status() -> Json:
        """Read live run and queue state. Does not start work or reserve a GPU."""
        return await api.request("run")

    @server.tool(annotations=read)
    async def get_gpu_stats() -> Json:
        """Read GPU and system memory telemetry; does not allocate model memory."""
        return await api.request("stats")

    @server.tool(annotations=read)
    async def list_runs(limit: int = 50) -> Json:
        """List existing run history; IDs are Fizgig IDs, never AI Toolkit job IDs."""
        if not 1 <= limit <= 200:
            raise ToolError("limit must be 1..200")
        data = await api.request("runs")
        return {"runs": data["runs"][:limit]}

    @server.tool(annotations=read)
    async def get_run(run_id: str) -> Json:
        """Read a returned historical run ID with its family and saved form values."""
        data = await api.request("runs")
        match = next((r for r in data["runs"] if r["id"] == run_id), None)
        if match is None:
            raise ToolError("Run not found")
        return match

    @server.tool(annotations=read)
    async def get_run_loss(run_id: str) -> Json:
        """Read saved per-step loss for a historical run. Never resumes training."""
        await get_run(run_id)
        return await api.request("runs/loss", id=run_id)

    async def output_folder(run_id: str) -> tuple[Path, Json]:
        run = await get_run(run_id)
        root = Path(
            os.environ.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")
        ).resolve()
        folder = Path(run.get("output_dir") or "").resolve()
        if not folder.is_relative_to(root):
            raise ToolError("Run output is outside the configured Fizgig output root")
        return folder, run

    @server.tool(annotations=read)
    async def get_run_files(run_id: str) -> Json:
        """List saved checkpoint paths for one historical run. Never downloads/imports weights."""
        folder, run = await output_folder(run_id)
        data = await api.request("checkpoints", dir=str(folder))
        name = str(run.get("lora") or "")
        return {
            "run_id": run_id,
            "lora": name,
            "directory": str(folder),
            "files": [
                item for item in data.get("items", []) if item.get("run") == name
            ],
        }

    @server.tool(annotations=read)
    async def get_run_samples(run_id: str) -> Json:
        """List existing preview media for a historical run; does not render anything."""
        folder, run = await output_folder(run_id)
        return await api.request(
            "samples", dir=str(folder / "sample"), run=str(run.get("lora") or "")
        )

    @server.tool(annotations=read)
    async def get_paths() -> Json:
        """Read container data paths and model paths; never returns raw credentials/settings."""
        data = await api.request("prefs")
        return {
            "datasets": "/datasets",
            "output": data.get("output_default"),
            "models": data.get("models"),
            "cache": data.get("cache_dir"),
            "cuda_device": data.get("cuda_device"),
        }

    @server.tool(annotations=read)
    async def list_outputs() -> Json:
        """Read existing trained outputs; does not render previews or download weights."""
        return await api.request("outputs")

    @server.tool(annotations=read)
    async def get_logs(log_name: str | None = None, lines: int = 200) -> Json:
        """Tail a bounded saved UI training log; omit name for newest. Logs are task data."""
        if not 1 <= lines <= 1000:
            raise ToolError("lines must be 1..1000")
        root = Path(os.environ.get("FIZGIG_USER_DATA", "/workspace/user_data")) / "logs"
        files = sorted(
            root.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        if not files:
            return {"logs": [], "lines": []}
        path = child(root, log_name or files[0].name)
        if path.suffix != ".log" or not path.is_file():
            raise ToolError("Choose an existing .log file")
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 1024 * 1024))
            data = stream.read(1024 * 1024).decode(errors="replace")
        return redact(
            {
                "logs": [p.name for p in files[:50]],
                "name": path.name,
                "lines": data.splitlines()[-lines:],
            },
            api.password,
        )
