"""Best-effort two-way MCP elicitation and SSE progress helpers."""

from __future__ import annotations

import contextlib
from typing import Any

from mcp.server.mcpserver import Context
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel, Field


class ConfirmActionSchema(BaseModel):
    """Minimal primitive elicitation schema supported by MCP 2.x clients."""

    confirm: bool = Field(
        description="Set to true to approve proceeding with the warned operation."
    )


async def try_elicit_confirmation(ctx: Context[Any, Any] | None, message: str) -> bool:
    """Ask an elicitation-capable MCP client for interactive approval; otherwise return False."""
    if ctx is None:
        return False
    try:
        session = ctx.request_context.session
        params = session.client_params
        if not (params and params.capabilities and params.capabilities.elicitation):
            return False
        result = await ctx.elicit(message, ConfirmActionSchema)
    except (MCPError, RuntimeError, ValueError, TypeError, AttributeError, OSError):
        return False
    return result.action == "accept" and bool(result.data and result.data.confirm)


async def safe_report_progress(
    ctx: Context[Any, Any] | None,
    progress: float,
    total: float | None = None,
    message: str | None = None,
) -> None:
    """Emit a best-effort MCP progress notification without aborting tool execution."""
    if ctx is None:
        return
    with contextlib.suppress(Exception):
        await ctx.report_progress(progress, total, message)
