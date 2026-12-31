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
from .tools import register_all_tools


def create_server(api: FizgigAPI) -> MCPServer:
    server = MCPServer("Fizgig")
    register_all_tools(server, McpApiBridge(api))
    return server


def create_app(api: FizgigAPI, token: str, allowed_hosts: list[str]) -> ASGIApp:
    server = create_server(api)
    app = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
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
