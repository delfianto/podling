"""Stateless browser session helpers and HTTP/SSE proxy exchange primitives."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx2 as httpx
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from podling.integrations.fizgig.authentication import ALLOWED_FORWARD_HEADERS
from podling.integrations.fizgig.authentication import (
    send_stateless_browser_request as send_stateless,
)
from podling.integrations.fizgig.schemas import TOKEN_META_RE


def forwarded_headers(request: Request) -> dict[str, str]:
    """Copy only allowed browser session and stream-resume headers upstream."""
    out: dict[str, str] = {}
    for name in ALLOWED_FORWARD_HEADERS:
        val = request.headers.get(name)
        if val:
            out[name] = val
    return out


def append_upstream_cookies(response: Response, upstream: httpx.Response) -> None:
    """Preserve multiple Set-Cookie headers returned by upstream."""
    for cookie in upstream.headers.get_list("set-cookie"):
        response.headers.append("set-cookie", cookie)


async def proxy_sse_stream(
    upstream_http: httpx.AsyncClient,
    target_url: str,
    headers: dict[str, str],
) -> Response:
    """Stream an upstream SSE response incrementally without buffering or retries."""
    try:
        upstream_stream = await send_stateless(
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
        return await send_stateless(
            upstream_http,
            method,
            target_url,
            headers,
            content=body if body else None,
        )
    except httpx.HTTPError:
        return None


__all__ = [
    "TOKEN_META_RE",
    "append_upstream_cookies",
    "forwarded_headers",
    "proxy_http_exchange",
    "proxy_sse_stream",
    "send_stateless",
]
