"""Integration tests for incremental SSE, binary fidelity, encoding, and concurrent sessions."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx2 as httpx

from podling.api.app import create_webui_app


class _GatedSseStream(httpx.AsyncByteStream):
    def __init__(
        self,
        first_chunk: bytes,
        second_chunk: bytes,
        release_second: asyncio.Event,
        closed_event: asyncio.Event,
    ) -> None:
        self._first = first_chunk
        self._second = second_chunk
        self._release = release_second
        self._closed = closed_event

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self._first
        await self._release.wait()
        yield self._second

    async def aclose(self) -> None:
        self._closed.set()


def _make_asgi_io(
    path: str,
    query: bytes = b"",
    headers: list[tuple[bytes, bytes]] | None = None,
) -> tuple[
    dict[str, Any],
    Callable[[], Awaitable[MutableMapping[str, Any]]],
    Callable[[MutableMapping[str, Any]], Awaitable[None]],
    asyncio.Queue[MutableMapping[str, Any]],
    asyncio.Queue[MutableMapping[str, Any]],
]:
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query,
        "headers": headers or [],
    }
    receive_queue: asyncio.Queue[MutableMapping[str, Any]] = asyncio.Queue()
    receive_queue.put_nowait({"type": "http.request", "body": b"", "more_body": False})
    send_queue: asyncio.Queue[MutableMapping[str, Any]] = asyncio.Queue()

    async def receive() -> MutableMapping[str, Any]:
        return await receive_queue.get()

    async def send(message: MutableMapping[str, Any]) -> None:
        await send_queue.put(message)

    return scope, receive, send, receive_queue, send_queue


class GatewayStreamingAndSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_sse_streams_incrementally_forwards_cursor_and_closes_on_disconnect(
        self,
    ) -> None:
        seen_headers: list[dict[str, str]] = []
        seen_urls: list[str] = []
        release_second = asyncio.Event()
        closed_event = asyncio.Event()

        def handler(request: httpx.Request) -> httpx.Response:
            seen_urls.append(request.url.raw_path.decode("ascii"))
            seen_headers.append(
                {
                    "last_event_id": request.headers.get("last-event-id", ""),
                    "accept": request.headers.get("accept", ""),
                    "cookie": request.headers.get("cookie", ""),
                }
            )
            return httpx.Response(
                200,
                headers=[
                    ("Content-Type", "text/event-stream; charset=utf-8"),
                    ("Set-Cookie", "stream_a=1; Path=/"),
                    ("Set-Cookie", "stream_b=2; Path=/"),
                ],
                stream=_GatedSseStream(
                    b"id: 43\ndata: first-event\n\n",
                    b"id: 44\ndata: second-event\n\n",
                    release_second,
                    closed_event,
                ),
            )

        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "dist"
            dist.mkdir()
            (dist / "index.html").write_text(
                "<html><head></head></html>", encoding="utf-8"
            )
            catalog = Path(tmp) / "models.json"
            catalog.write_text(
                '{"version":1,"active":[],"bundles":{}}', encoding="utf-8"
            )
            async with httpx.AsyncClient(
                base_url="http://upstream.invalid",
                transport=httpx.MockTransport(handler),
            ) as upstream:
                app = create_webui_app(upstream, dist, catalog)
                scope, receive, send, receive_queue, send_queue = _make_asgi_io(
                    "/api/log",
                    query=b"since=42",
                    headers=[
                        (b"accept", b"text/event-stream"),
                        (b"last-event-id", b"evt-42"),
                        (b"cookie", b"session=alice"),
                    ],
                )
                asgi_task = asyncio.create_task(app(scope, receive, send))

                start_msg = await asyncio.wait_for(send_queue.get(), timeout=2.0)
                self.assertEqual(start_msg["type"], "http.response.start")
                self.assertEqual(start_msg["status"], 200)
                hdr_pairs = [(k.lower(), v) for k, v in start_msg["headers"]]
                hdr_map = dict(hdr_pairs)
                self.assertEqual(hdr_map[b"cache-control"], b"no-cache, no-transform")
                self.assertEqual(hdr_map[b"x-accel-buffering"], b"no")
                set_cookies = [v for k, v in hdr_pairs if k == b"set-cookie"]
                self.assertEqual(
                    set_cookies,
                    [b"stream_a=1; Path=/", b"stream_b=2; Path=/"],
                )

                # Chunk 1 must arrive while chunk 2 is still gated behind release_second.
                body1 = await asyncio.wait_for(send_queue.get(), timeout=2.0)
                self.assertEqual(body1["type"], "http.response.body")
                self.assertEqual(body1["body"], b"id: 43\ndata: first-event\n\n")
                self.assertTrue(body1.get("more_body", False))
                self.assertFalse(release_second.is_set())

                release_second.set()
                received = bytearray()
                while True:
                    msg = await asyncio.wait_for(send_queue.get(), timeout=2.0)
                    self.assertEqual(msg["type"], "http.response.body")
                    received.extend(msg.get("body", b""))
                    if not msg.get("more_body", False):
                        break
                self.assertEqual(bytes(received), b"id: 44\ndata: second-event\n\n")
                await receive_queue.put({"type": "http.disconnect"})
                await asyncio.wait_for(asgi_task, timeout=2.0)

        self.assertTrue(closed_event.is_set())
        self.assertEqual(seen_urls, ["/api/log?since=42"])
        self.assertEqual(
            seen_headers,
            [
                {
                    "last_event_id": "evt-42",
                    "accept": "text/event-stream",
                    "cookie": "session=alice",
                }
            ],
        )

    async def test_sse_closes_upstream_stream_on_early_client_disconnect(self) -> None:
        release_second = asyncio.Event()
        closed_event = asyncio.Event()

        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                stream=_GatedSseStream(
                    b"id: 1\ndata: open\n\n",
                    b"id: 2\ndata: never-read\n\n",
                    release_second,
                    closed_event,
                ),
            )

        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "dist"
            dist.mkdir()
            (dist / "index.html").write_text(
                "<html><head></head></html>", encoding="utf-8"
            )
            catalog = Path(tmp) / "models.json"
            catalog.write_text(
                '{"version":1,"active":[],"bundles":{}}', encoding="utf-8"
            )
            async with httpx.AsyncClient(
                base_url="http://upstream.invalid",
                transport=httpx.MockTransport(handler),
            ) as upstream:
                app = create_webui_app(upstream, dist, catalog)
                scope, receive, send, receive_queue, send_queue = _make_asgi_io(
                    "/api/log"
                )
                asgi_task = asyncio.create_task(app(scope, receive, send))

                start_msg = await asyncio.wait_for(send_queue.get(), timeout=2.0)
                self.assertEqual(start_msg["type"], "http.response.start")
                self.assertEqual(start_msg["status"], 200)
                body1 = await asyncio.wait_for(send_queue.get(), timeout=2.0)
                self.assertEqual(body1["body"], b"id: 1\ndata: open\n\n")

                # Simulate client navigation/disconnect before chunk 2 ever arrives.
                await receive_queue.put({"type": "http.disconnect"})
                await asyncio.wait_for(closed_event.wait(), timeout=2.0)
                await asyncio.wait_for(asgi_task, timeout=2.0)
                self.assertFalse(release_second.is_set())
                self.assertTrue(closed_event.is_set())

    async def test_binary_media_unicode_queries_and_multiple_set_cookie_headers(
        self,
    ) -> None:
        payloads = {
            "/api/media": (
                b"\x89PNG\r\n\x1a\n\x00\xff\xd8\x80\xfe",
                "image/png",
                "private, max-age=60",
                'inline; filename="sample.png"',
            ),
            "/api/thumb": (
                b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x80\xff",
                "image/jpeg",
                "private, max-age=300",
                "inline",
            ),
            "/api/download": (
                b"\x00\x01\x02\x7f\x80\xfe\xff",
                "application/octet-stream",
                "no-store",
                'attachment; filename="lora.safetensors"',
            ),
        }
        seen_raw_queries: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            raw_query = request.url.query.decode("ascii")
            seen_raw_queries.append(f"{request.url.path}?{raw_query}")
            data, ct, cc, cd = payloads[request.url.path]
            return httpx.Response(
                200,
                headers=[
                    ("Content-Type", ct),
                    ("Cache-Control", cc),
                    ("Content-Disposition", cd),
                    ("Set-Cookie", "session=abc; HttpOnly"),
                    ("Set-Cookie", "theme=dark; Path=/"),
                ],
                content=data,
            )

        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "dist"
            dist.mkdir()
            (dist / "index.html").write_text(
                "<html><head></head></html>", encoding="utf-8"
            )
            catalog = Path(tmp) / "models.json"
            catalog.write_text(
                '{"version":1,"active":[],"bundles":{}}', encoding="utf-8"
            )
            async with httpx.AsyncClient(
                base_url="http://upstream.invalid",
                transport=httpx.MockTransport(handler),
            ) as upstream:
                app = create_webui_app(upstream, dist, catalog)
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://gateway.invalid",
                ) as client:
                    encoded_q = "path=%2Fdatasets%2F%E6%B5%B7%20%26%20sky%231.png"
                    for route, (data, ct, cc, cd) in payloads.items():
                        resp = await client.get(f"{route}?{encoded_q}")
                        self.assertEqual(resp.status_code, 200)
                        self.assertEqual(resp.content, data)
                        self.assertEqual(resp.headers.get("content-type"), ct)
                        self.assertEqual(resp.headers.get("cache-control"), cc)
                        self.assertEqual(resp.headers.get("content-disposition"), cd)
                        self.assertEqual(
                            resp.headers.get_list("set-cookie"),
                            ["session=abc; HttpOnly", "theme=dark; Path=/"],
                        )

        self.assertEqual(len(seen_raw_queries), 3)
        for item in seen_raw_queries:
            parsed = parse_qs(item.split("?", 1)[1])
            self.assertEqual(parsed["path"], ["/datasets/海 & sky#1.png"])

    async def test_concurrent_authenticated_and_anonymous_sessions_never_bleed(
        self,
    ) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(0.01)
            cookie = request.headers.get("cookie", "")
            token = request.headers.get("x-fizgig-token", "")
            if request.url.path == "/":
                if "session=alice" in cookie:
                    return httpx.Response(
                        200,
                        text='<meta name="fizgig-token" content="tok-alice">',
                        headers=[("Set-Cookie", "user=alice; Path=/")],
                    )
                if "session=bob" in cookie:
                    return httpx.Response(
                        200,
                        text='<meta name="fizgig-token" content="tok-bob">',
                        headers=[("Set-Cookie", "user=bob; Path=/")],
                    )
                return httpx.Response(
                    200,
                    text='<meta name="fizgig-token" content="tok-anon">',
                )
            if request.url.path == "/api/state":
                if "session=alice" in cookie:
                    return httpx.Response(200, json={"who": "alice", "token": token})
                if "session=bob" in cookie:
                    return httpx.Response(200, json={"who": "bob", "token": token})
                return httpx.Response(401, json={"error": "unauthorized"})
            return httpx.Response(404)

        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "dist"
            dist.mkdir()
            (dist / "index.html").write_text(
                "<html><head></head></html>", encoding="utf-8"
            )
            catalog = Path(tmp) / "models.json"
            catalog.write_text(
                json.dumps({"version": 1, "active": ["local"], "bundles": {}}),
                encoding="utf-8",
            )
            async with httpx.AsyncClient(
                base_url="http://upstream.invalid",
                transport=httpx.MockTransport(handler),
            ) as upstream:
                app = create_webui_app(upstream, dist, catalog)
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://gateway.invalid",
                ) as client:
                    results = await asyncio.gather(
                        client.get("/", headers={"Cookie": "session=alice"}),
                        client.get("/", headers={"Cookie": "session=bob"}),
                        client.get("/"),
                        client.get(
                            "/api/state",
                            headers={
                                "Cookie": "session=alice",
                                "X-Fizgig-Token": "tok-alice",
                            },
                        ),
                        client.get(
                            "/api/state",
                            headers={
                                "Cookie": "session=bob",
                                "X-Fizgig-Token": "tok-bob",
                            },
                        ),
                        client.get("/api/state"),
                        client.get(
                            "/api/v1/system/bundles",
                            headers={"Cookie": "session=alice"},
                        ),
                        client.get("/api/v1/system/bundles"),
                    )

        self.assertIn("tok-alice", results[0].text)
        self.assertIn("tok-bob", results[1].text)
        self.assertIn("tok-anon", results[2].text)
        self.assertEqual(results[3].json(), {"who": "alice", "token": "tok-alice"})
        self.assertEqual(results[4].json(), {"who": "bob", "token": "tok-bob"})
        self.assertEqual(results[5].status_code, 401)
        self.assertEqual(results[6].status_code, 200)
        self.assertEqual(results[7].status_code, 401)
