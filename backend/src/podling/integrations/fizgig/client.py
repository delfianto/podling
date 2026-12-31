"""Fizgig loopback service client and gateway proxy exchange helpers."""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx2 as httpx
from starlette.responses import JSONResponse, Response, StreamingResponse

from podling.core.errors import PodlingError
from podling.core.redaction import redact

from .authentication import (
    FizgigServiceAuth,
    append_upstream_cookies,
    send_stateless_browser_request,
)
from .schemas import MAX_BYTES, Json, validate_upstream_plan_response


class FizgigClientError(PodlingError):
    """Error raised when communicating with or validating responses from Fizgig."""


class FizgigAPI:
    """Authenticated loopback client for named MCP adapter operations."""

    def __init__(self, http: httpx.AsyncClient, password: str) -> None:
        self.http = http
        self.password = password
        self.auth = FizgigServiceAuth(http, password)
        self.mutation_lock = asyncio.Lock()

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
                        raise FizgigClientError(
                            f"Fizgig API {route} returned HTTP {response.status_code}"
                        )
                    content = bytearray()
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > MAX_BYTES:
                            raise FizgigClientError("Fizgig response exceeds 8 MiB")
                    data = redact(json.loads(content), self.password)
            except httpx.HTTPError:
                raise FizgigClientError(
                    "Fizgig request failed or timed out; mutation outcome may be uncertain. Read status before retrying."
                ) from None
            except (ValueError, UnicodeError):
                raise FizgigClientError("Fizgig returned invalid JSON") from None
            if isinstance(data, dict) and data.get("error"):
                raise FizgigClientError(str(data["error"]))
            return data
        raise FizgigClientError("Fizgig authentication failed")

    async def plan(self, family: str, values: Json, image_folder: str) -> Any:
        datasets = Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets")).resolve()
        folder = Path(image_folder).resolve()
        if (
            not folder.is_relative_to(datasets)
            or folder == datasets
            or not folder.is_dir()
        ):
            raise FizgigClientError(
                "Training images must be an existing folder below /datasets"
            )
        if not values.get("LORA_NAME") or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", str(values["LORA_NAME"])
        ):
            raise FizgigClientError(
                "Supply a LoRA name starting with a letter/digit and containing only letters, digits, _, . or -"
            )
        out = Path(
            str(values.get("LORA_OUTPUT_DIR") or "/workspace/output_loras")
        ).resolve()
        output_root = Path(
            os.environ.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")
        ).resolve()
        if not out.is_relative_to(output_root):
            raise FizgigClientError(
                "Training outputs must stay within the Fizgig output root"
            )
        if any(str(k).startswith("__") for k in values):
            raise FizgigClientError("Internal run-control fields cannot be supplied")
        if self.password in json.dumps(values):
            raise FizgigClientError("Configuration must not contain credentials")
        schema = await self.request("schema")
        desc = next((f for f in schema["families"] if f["key"] == family), None)
        if desc is None:
            raise FizgigClientError("Unknown Fizgig family; read get_family first")
        allowed = {
            r["key"]
            for s in desc["form"]["sections"]
            for r in s["rows"]
            if r and "key" in r
        }
        if set(values) - allowed:
            raise FizgigClientError(
                "Configuration contains fields outside the selected family's form"
            )
        result = await self.request(
            "plan", {"family": family, "values": values, "image_folder": str(folder)}
        )
        try:
            validated = validate_upstream_plan_response(result)
        except ValueError as exc:
            raise FizgigClientError(str(exc)) from None
        return {
            **validated,
            "family": family,
            "values": values,
            "image_folder": str(folder),
            "submitted": False,
        }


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
