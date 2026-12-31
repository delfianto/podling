"""Fizgig loopback service client and gateway proxy exchange helpers."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx2 as httpx
from starlette.responses import JSONResponse, Response, StreamingResponse

from podling.core.errors import PodlingError
from podling.core.redaction import redact
from podling.domains.training.models import (
    MUTATING_TRAINING_ROUTES,
    UNCERTAIN_MUTATION_MESSAGE,
    TrainingDomainError,
    TrainingPlanRequest,
)
from podling.domains.training.service import TrainingDomainService

from .authentication import (
    FizgigServiceAuth,
    append_upstream_cookies,
    send_stateless_browser_request,
)
from .schemas import MAX_BYTES, Json


class FizgigClientError(PodlingError):
    """Error raised when communicating with or validating responses from Fizgig."""


class _FizgigTrainingPort:
    def __init__(self, api: FizgigAPI) -> None:
        self._api = api

    async def fetch_schema(self) -> dict[str, Any]:
        return await self._api.request("schema")

    async def fetch_run(self) -> dict[str, Any]:
        return await self._api.request("run")

    async def request_plan(self, payload: dict[str, Any]) -> Any:
        return await self._api.request("plan", payload)

    async def dispatch_start(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._api.request("start", payload)

    async def dispatch_queue_add(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._api.request("queue/add", payload)


class FizgigAPI:
    """Authenticated loopback client for named MCP adapter operations."""

    def __init__(self, http: httpx.AsyncClient, password: str) -> None:
        self.http = http
        self.password = password
        self.auth = FizgigServiceAuth(http, password)
        self.mutation_lock = asyncio.Lock()
        self.training = TrainingDomainService(_FizgigTrainingPort(self))

    @property
    def token(self) -> str:
        return self.auth.token

    @token.setter
    def token(self, value: str) -> None:
        self.auth.token = value

    @property
    def auth_lock(self) -> asyncio.Lock:
        return self.auth.auth_lock

    async def login(self) -> None:
        try:
            await self.auth.login()
        except RuntimeError as exc:
            raise FizgigClientError(str(exc)) from None
        except httpx.HTTPError:
            raise FizgigClientError(
                "Fizgig UI is unavailable; check its health"
            ) from None

    async def request(self, route: str, body: Json | None = None, **params: Any) -> Any:
        if not self.token:
            await self.login()
        # Only named adapter methods supply routes; there is no raw-request tool.
        for attempt in range(2):
            try:
                async with self.http.stream(
                    "GET" if body is None else "POST",
                    "/api/" + route,
                    params=params,
                    json=body,
                    headers={"X-Fizgig-Token": self.token},
                ) as response:
                    if response.status_code in (401, 403) and attempt == 0:
                        await self.login()
                        continue
                    if response.status_code != 200:
                        if (
                            body is not None
                            and route in MUTATING_TRAINING_ROUTES
                            and response.status_code in {502, 504}
                        ):
                            raise FizgigClientError(UNCERTAIN_MUTATION_MESSAGE)
                        raise FizgigClientError(
                            f"Fizgig API {route} returned HTTP {response.status_code}"
                        )
                    content = bytearray()
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > MAX_BYTES:
                            raise FizgigClientError("Fizgig response exceeds 8 MiB")
                    raw_bytes = bytes(content)
                    parsed = json.loads(raw_bytes)
                    if (
                        body is not None
                        and route in MUTATING_TRAINING_ROUTES
                        and not isinstance(parsed, dict)
                    ):
                        raise FizgigClientError(UNCERTAIN_MUTATION_MESSAGE)
                    data = redact(parsed, self.password)
            except httpx.HTTPError:
                raise FizgigClientError(UNCERTAIN_MUTATION_MESSAGE) from None
            except (ValueError, UnicodeError):
                if body is not None and route in MUTATING_TRAINING_ROUTES:
                    raise FizgigClientError(UNCERTAIN_MUTATION_MESSAGE) from None
                raise FizgigClientError("Fizgig returned invalid JSON") from None
            if isinstance(data, dict) and data.get("error"):
                raise FizgigClientError(str(data["error"]))
            if (
                body is not None
                and route in MUTATING_TRAINING_ROUTES
                and isinstance(data, dict)
                and data.get("ok") is False
            ):
                raise FizgigClientError("Training request rejected by the worker.")
            return data
        raise FizgigClientError("Fizgig authentication failed")

    async def plan(self, family: str, values: Json, image_folder: str) -> Any:
        datasets = Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets"))
        output_root = Path(
            os.environ.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")
        )
        req = TrainingPlanRequest(
            family=family, values=values, image_folder=image_folder
        )
        try:
            normalized, folder = await self.training.prepare_plan(
                req,
                datasets_root=datasets,
                output_root=output_root,
                secret=self.password,
            )
        except TrainingDomainError as exc:
            raise FizgigClientError(str(exc)) from None
        return normalized.to_mcp_dict(req, resolved_folder=str(folder), submitted=False)

    async def list_queue(self) -> dict[str, Any]:
        try:
            return await self.training.list_queue()
        except TrainingDomainError as exc:
            raise FizgigClientError(str(exc)) from None

    async def start_training(
        self, family: str, values: Json, image_folder: str
    ) -> dict[str, Any]:
        datasets = Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets"))
        output_root = Path(
            os.environ.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")
        )
        req = TrainingPlanRequest(
            family=family, values=values, image_folder=image_folder
        )
        async with self.mutation_lock:
            try:
                return await self.training.start_training(
                    req,
                    datasets_root=datasets,
                    output_root=output_root,
                    secret=self.password,
                    allow_warning_override=False,
                )
            except TrainingDomainError as exc:
                raise FizgigClientError(str(exc)) from None

    async def queue_training(
        self,
        family: str,
        values: Json,
        image_folder: str,
        allow_dispatch: bool = False,
    ) -> dict[str, Any]:
        datasets = Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets"))
        output_root = Path(
            os.environ.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")
        )
        req = TrainingPlanRequest(
            family=family, values=values, image_folder=image_folder
        )
        async with self.mutation_lock:
            try:
                return await self.training.queue_training(
                    req,
                    datasets_root=datasets,
                    output_root=output_root,
                    secret=self.password,
                    allow_dispatch=allow_dispatch,
                    allow_warning_override=False,
                )
            except TrainingDomainError as exc:
                raise FizgigClientError(str(exc)) from None


async def proxy_sse_stream(
    upstream_http: httpx.AsyncClient,
    target_url: str,
    headers: dict[str, str],
) -> Response:
    """Stream an upstream SSE response incrementally without buffering or retries."""
    try:
        upstream_stream = await send_stateless_browser_request(
            upstream_http,
            "GET",
            target_url,
            headers,
            stream=True,
        )
    except httpx.HTTPError:
        return JSONResponse({"error": "Upstream Fizgig unavailable"}, status_code=502)

    if upstream_stream.status_code != 200:
        err_body = await upstream_stream.aread()
        await upstream_stream.aclose()
        resp = Response(
            content=err_body,
            status_code=upstream_stream.status_code,
            media_type=upstream_stream.headers.get("content-type", "application/json"),
        )
        append_upstream_cookies(resp, upstream_stream)
        return resp

    async def event_generator() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream_stream.aiter_raw():
                yield chunk
        finally:
            await upstream_stream.aclose()

    stream_resp = StreamingResponse(
        event_generator(),
        status_code=200,
        headers={
            "Content-Type": upstream_stream.headers.get(
                "content-type", "text/event-stream"
            ),
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )
    append_upstream_cookies(stream_resp, upstream_stream)
    return stream_resp


async def proxy_http_exchange(
    upstream_http: httpx.AsyncClient,
    method: str,
    target_url: str,
    headers: dict[str, str],
    body: bytes,
) -> httpx.Response | None:
    """Forward one stateless browser HTTP request upstream without retrying failures."""
    try:
        return await send_stateless_browser_request(
            upstream_http,
            method,
            target_url,
            headers,
            content=body if body else None,
        )
    except httpx.HTTPError:
        return None
