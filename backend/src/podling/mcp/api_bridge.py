"""Bridge translating transport-independent Fizgig errors to MCP ToolError."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from podling.core.paths import resolve_child_path
from podling.integrations.fizgig.client import FizgigAPI, FizgigClientError
from podling.integrations.fizgig.schemas import Json


def child(root: Path, name: str) -> Path:
    try:
        return resolve_child_path(root, name)
    except ValueError as exc:
        raise ToolError(str(exc)) from None


class McpApiBridge:
    """Wraps ``FizgigAPI`` so domain client errors surface as MCP ``ToolError``."""

    def __init__(self, api: FizgigAPI) -> None:
        self._api = api

    @property
    def password(self) -> str:
        return self._api.password

    @property
    def mutation_lock(self) -> Any:
        return self._api.mutation_lock

    async def request(self, route: str, body: Json | None = None, **params: Any) -> Any:
        try:
            return await self._api.request(route, body, **params)
        except FizgigClientError as exc:
            raise ToolError(str(exc)) from None

    async def stream_sse(
        self, route: str, **params: Any
    ) -> AsyncGenerator[dict[str, Any]]:
        try:
            async for event in self._api.stream_sse(route, **params):
                yield event
        except FizgigClientError as exc:
            raise ToolError(str(exc)) from None

    async def plan(self, family: str, values: Json, image_folder: str) -> Any:
        try:
            return await self._api.plan(family, values, image_folder)
        except FizgigClientError as exc:
            raise ToolError(str(exc)) from None

    async def list_queue(self) -> Any:
        try:
            return await self._api.list_queue()
        except FizgigClientError as exc:
            raise ToolError(str(exc)) from None

    async def start_training(
        self,
        family: str,
        values: Json,
        image_folder: str,
        *,
        confirm_warnings: bool = False,
        confirm_warnings_fn: Callable[[tuple[str, ...]], Awaitable[bool]] | None = None,
    ) -> Any:
        try:
            return await self._api.start_training(
                family,
                values,
                image_folder,
                confirm_warnings=confirm_warnings,
                confirm_warnings_fn=confirm_warnings_fn,
            )
        except FizgigClientError as exc:
            raise ToolError(str(exc)) from None

    async def queue_training(
        self,
        family: str,
        values: Json,
        image_folder: str,
        allow_dispatch: bool = False,
        *,
        confirm_warnings: bool = False,
        confirm_warnings_fn: Callable[[tuple[str, ...]], Awaitable[bool]] | None = None,
    ) -> Any:
        try:
            return await self._api.queue_training(
                family,
                values,
                image_folder,
                allow_dispatch=allow_dispatch,
                confirm_warnings=confirm_warnings,
                confirm_warnings_fn=confirm_warnings_fn,
            )
        except FizgigClientError as exc:
            raise ToolError(str(exc)) from None
