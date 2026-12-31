"""StreamableHTTP MCP server composition, lifespan, and CLI entry point."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx2 as httpx
import uvicorn
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp

from podling.core.config import McpConfig
from podling.integrations.fizgig.client import FizgigAPI, FizgigClientError

from .api_bridge import McpApiBridge
from .auth import BearerAuth, build_transport_security
from .prompts import register_all_prompts
from .tools import register_all_tools

SERVER_INSTRUCTIONS = (
    "Podling + Fizgig LoRA training and dataset automation server. "
    "Standard pipeline: (1) preview_dataset_prep -> test_face_detection -> start_dataset_prep(wait=True); "
    "(2) list_caption_presets -> start_caption_job(wait=True, auto_apply_variant='long') — streams Gateway SSE progress with zero polling; "
    "(3) audit_dataset_shot_balance (and list_captions / bulk_* dry_run=True if tuning); "
    "(4) list_training_presets -> build_training_config -> prepare_training; "
    "(5) start_training / queue_training (only with explicit user authorization; pass confirm_warnings=True after reviewing warnings). "
    "Before training dispatch, Podling cooperatively yields llama.rs VRAM on the training GPU when FIZGIG_CAPTION_URL is configured."
)


def create_server(api: FizgigAPI) -> MCPServer:
    server = MCPServer("Fizgig", instructions=SERVER_INSTRUCTIONS)
    register_all_tools(server, McpApiBridge(api))
    register_all_prompts(server)
    return server


def create_app(api: FizgigAPI, token: str, allowed_hosts: list[str]) -> ASGIApp:
    server = create_server(api)
    app = server.streamable_http_app(
        stateless_http=False,
        json_response=False,
        host="0.0.0.0",
        transport_security=build_transport_security(allowed_hosts),
    )
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application: Starlette) -> AsyncGenerator[None]:
        async with api.http, original_lifespan(application):
            yield

    async def health(_request: Request) -> JSONResponse:
        try:
            await api.request("run")
        except (httpx.HTTPError, ToolError, FizgigClientError):
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ok"})

    app.router.lifespan_context = lifespan
    app.routes.append(Route("/health", health))
    return BearerAuth(app, token)


def main() -> None:
    cfg = McpConfig.from_env()
    # No inherited proxies: this connection remains within the container.
    http = httpx.AsyncClient(base_url=cfg.api_url, timeout=30, trust_env=False)
    api = FizgigAPI(http, cfg.token)
    app = create_app(api, cfg.token, cfg.allowed_hosts)
    uvicorn.run(app, host=cfg.host, port=cfg.port, access_log=False)


if __name__ == "__main__":
    main()
