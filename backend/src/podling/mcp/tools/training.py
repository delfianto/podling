"""Training, family schema, preflight, and shared queue MCP tools (12)."""

from __future__ import annotations

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from podling.integrations.fizgig.schemas import Json

from ..api_bridge import McpApiBridge


def register_training_tools(
    server: MCPServer,
    api: McpApiBridge,
    read: ToolAnnotations,
    write: ToolAnnotations,
) -> None:
    @server.tool(annotations=read)
    async def list_queue() -> Json:
        """Read pending jobs and whether the shared queue is held."""
        return (await api.request("run"))["web_queue"]

    @server.tool(annotations=read)
    async def get_queue_item(item_id: str) -> Json:
        """Read full family/form values of one returned queue ID."""
        return await api.request("queue/item", id=item_id)

    @server.tool(annotations=read)
    async def list_families() -> Json:
        """List supported training families. Use get_family for form fields and presets."""
        data = await api.request("schema")
        return {
            "families": [
                {k: f.get(k) for k in ("key", "display_name", "media", "experimental")}
                for f in data["families"]
            ]
        }

    @server.tool(annotations=read)
    async def get_family(family: str) -> Json:
        """Read the complete upstream form, presets and model requirements for one family."""
        data = await api.request("schema")
        for desc in data["families"]:
            if desc["key"] == family:
                return desc
        raise ToolError("Unknown family")

    @server.tool(annotations=read)
    async def prepare_training(family: str, values: Json, image_folder: str) -> Json:
        """Validate a complete family form and dataset through the UI planner. Never queues/starts. Read get_family first; retain returned warnings."""
        return await api.plan(family, values, image_folder)

    @server.tool(annotations=write)
    async def start_training(family: str, values: Json, image_folder: str) -> Json:
        """START training now. Requires explicit user authorization. Runs preflight and returns upstream warnings without bypassing them. Never retry a timeout without reading status."""
        async with api.mutation_lock:
            plan = await api.plan(family, values, image_folder)
            if plan.get("problems") or plan.get("warnings"):
                return plan
            return await api.request(
                "start",
                {"family": family, "values": values, "image_folder": image_folder},
            )

    @server.tool(annotations=write)
    async def queue_training(
        family: str, values: Json, image_folder: str, allow_dispatch: bool = False
    ) -> Json:
        """Add a checked run to the shared queue. If unheld, it MAY START immediately; allow_dispatch must explicitly authorize that. An empty queue cannot be held upstream. Never retries uncertain submissions."""
        async with api.mutation_lock:
            queue = await list_queue()
            if queue.get("held") is not True and not allow_dispatch:
                raise ToolError(
                    "Queue dispatch is enabled; adding could start training. Explicit allow_dispatch is required."
                )
            plan = await api.plan(family, values, image_folder)
            if plan.get("problems") or plan.get("warnings"):
                return plan
            # The shared queue can be released by another client during preflight.
            if not allow_dispatch and (await list_queue()).get("held") is not True:
                raise ToolError(
                    "Queue was released during validation. Explicit allow_dispatch is required."
                )
            return await api.request(
                "queue/add",
                {"family": family, "values": values, "image_folder": image_folder},
            )

    @server.tool(annotations=write)
    async def start_queue() -> Json:
        """Release the shared queue: ALL pending jobs may train. Requires explicit execution authorization."""
        async with api.mutation_lock:
            return await api.request("queue/start", {})

    @server.tool(annotations=write)
    async def hold_queue() -> Json:
        """Hold pending dispatch. Does not stop the current run; an empty queue cannot stay held."""
        return await api.request("queue/hold", {})

    @server.tool(annotations=write)
    async def pause_training() -> Json:
        """Request a clean pause at the current run's epoch boundary. Does not instantly stop it."""
        return await api.request("pause", {})

    @server.tool(annotations=write)
    async def resume_training() -> Json:
        """RESUME the current paused run using its saved UI state; may consume GPU immediately."""
        return await api.request("resume", {})

    @server.tool(annotations=write)
    async def stop_training() -> Json:
        """STOP the active run through the UI. Unsaved progress may be lost; read status first."""
        return await api.request("stop", {})
