"""Strict separation between stateless browser sessions and MCP service login."""

from __future__ import annotations

import asyncio

import httpx2 as httpx
from starlette.requests import Request
from starlette.responses import Response

from .schemas import extract_csrf_token

ALLOWED_FORWARD_HEADERS = (
    "cookie",
    "x-fizgig-token",
    "content-type",
    "accept",
    "last-event-id",
)


def forwarded_browser_headers(request: Request) -> dict[str, str]:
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


async def send_stateless_browser_request(
    upstream_http: httpx.AsyncClient,
    method: str,
    target_url: str,
    headers: dict[str, str],
    content: bytes | None = None,
    stream: bool = False,
) -> httpx.Response:
    """Send a browser request without reading or persisting shared client cookies."""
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


class FizgigServiceAuth:
    """Loopback service authentication exclusively for the MCP companion."""

    def __init__(self, http: httpx.AsyncClient, password: str) -> None:
        self.http = http
        self.password = password
        self.token = ""
        self.auth_lock = asyncio.Lock()

    async def login(self) -> None:
        async with self.auth_lock:
            response = await self.http.get("/")
            response.raise_for_status()
            token = extract_csrf_token(response.text)
            if token is None:
                raise RuntimeError("Fizgig login page is incompatible")
            self.token = token
            response = await self.http.post(
                "/api/login",
                json={"password": self.password},
                headers={"X-Fizgig-Token": self.token},
            )
            if response.status_code != 200:
                raise RuntimeError("Fizgig login failed")
