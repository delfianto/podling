"""Stateless /api/* proxy route with SSE streaming and telemetry enrichment."""

from __future__ import annotations

import contextlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable

import httpx2 as httpx
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from podling.domains.telemetry.collector import extract_accepted_cuda_device

from ..dependencies import GatewayDependencies
from ..middleware.session import (
    append_upstream_cookies,
    forwarded_headers,
    send_stateless,
)


def build_proxy_api_handler(
    deps: GatewayDependencies,
) -> Callable[[Request], Awaitable[Response]]:
    async def proxy_api(request: Request) -> Response:
        subpath = request.path_params.get("rest", "")
        target_path = f"/api/{subpath}"
        if request.url.query:
            target_url = f"{target_path}?{request.url.query}"
        else:
            target_url = target_path

        method = request.method
        body = await request.body() if method not in {"GET", "HEAD"} else b""

        is_sse_request = (
            target_path == "/api/log"
            or "text/event-stream" in request.headers.get("accept", "")
        )
        if is_sse_request and method == "GET":
            try:
                upstream_stream = await send_stateless(
                    deps.upstream_http,
                    "GET",
                    target_url,
                    forwarded_headers(request),
                    stream=True,
                )
            except httpx.HTTPError:
                return JSONResponse(
                    {"error": "Upstream Fizgig unavailable"}, status_code=502
                )

            if upstream_stream.status_code != 200:
                err_body = await upstream_stream.aread()
                await upstream_stream.aclose()
                resp = Response(
                    content=err_body,
                    status_code=upstream_stream.status_code,
                    media_type=upstream_stream.headers.get(
                        "content-type", "application/json"
                    ),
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

        try:
            upstream_res = await send_stateless(
                deps.upstream_http,
                method,
                target_url,
                forwarded_headers(request),
                content=body if body else None,
            )
        except httpx.HTTPError:
            return JSONResponse(
                {"error": "Upstream Fizgig unavailable"}, status_code=502
            )

        content_bytes = upstream_res.content
        res_headers: dict[str, str] = {}
        for h_name in ("content-type", "content-disposition", "cache-control"):
            h_val = upstream_res.headers.get(h_name)
            if h_val:
                res_headers[h_name] = h_val

        if target_path == "/api/prefs" and upstream_res.status_code == 200:
            saved_cuda = extract_accepted_cuda_device(content_bytes, body, method)
            if saved_cuda is not None:
                deps.telemetry.active_cuda_device = saved_cuda

        if target_path == "/api/stats" and upstream_res.status_code == 200:
            with contextlib.suppress(ValueError, TypeError):
                stats_data = json.loads(content_bytes)
                if isinstance(stats_data, dict):
                    gpus = await deps.telemetry.get_gpus()
                    cpu = deps.telemetry.get_cpu()
                    deps.telemetry.enrich_stats(stats_data, gpus, cpu)
                    content_bytes = json.dumps(stats_data).encode("utf-8")
                    res_headers["content-type"] = "application/json"

        resp = Response(
            content=content_bytes,
            status_code=upstream_res.status_code,
            headers=res_headers,
        )
        append_upstream_cookies(resp, upstream_res)
        return resp

    return proxy_api
