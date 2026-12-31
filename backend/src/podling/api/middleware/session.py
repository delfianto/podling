"""Stateless per-request browser session forwarding helpers."""

from __future__ import annotations

import re

import httpx2 as httpx
from starlette.requests import Request
from starlette.responses import Response

TOKEN_META_RE = re.compile(r'name="fizgig-token"\s+content="([^"]+)"')


def forwarded_headers(request: Request) -> dict[str, str]:
    """Copy only allowed browser session and framing headers upstream."""
    out: dict[str, str] = {}
    for name in ("cookie", "x-fizgig-token", "content-type", "accept", "last-event-id"):
        val = request.headers.get(name)
        if val:
            out[name] = val
    return out


def append_upstream_cookies(response: Response, upstream: httpx.Response) -> None:
    """Preserve multiple Set-Cookie headers returned by upstream."""
    for cookie in upstream.headers.get_list("set-cookie"):
        response.headers.append("set-cookie", cookie)


async def send_stateless(
    upstream_http: httpx.AsyncClient,
    method: str,
    target_url: str,
    headers: dict[str, str],
    content: bytes | None = None,
    stream: bool = False,
) -> httpx.Response:
    """Send an upstream request without reading or persisting shared client cookies."""
    upstream_http.cookies.clear()
    req = httpx.Request(
        method,
        upstream_http.base_url.join(target_url),
        headers=headers,
        content=content,
    )
    res = await upstream_http.send(req, stream=stream)
    upstream_http.cookies.clear()
    return res
