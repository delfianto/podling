"""Unit tests for Fizgig loopback client limits, auth refresh, and no-replay rules."""

from __future__ import annotations

import unittest

import httpx2 as httpx

from podling.integrations.fizgig.client import FizgigAPI, FizgigClientError
from podling.integrations.fizgig.schemas import MAX_BYTES


class FizgigClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_response_exceeding_8_mib_is_rejected(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=b"x" * (MAX_BYTES + 1))

        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8081",
            transport=httpx.MockTransport(handler),
        ) as http:
            api = FizgigAPI(http, "pw")
            api.token = "tok"
            with self.assertRaisesRegex(FizgigClientError, "exceeds 8 MiB"):
                await api.request("runs")

    async def test_401_refreshes_auth_once_while_transport_errors_never_replay(
        self,
    ) -> None:
        calls: list[tuple[str, str]] = []
        refreshed = False

        def auth_handler(request: httpx.Request) -> httpx.Response:
            nonlocal refreshed
            calls.append((request.method, request.url.path))
            if request.url.path == "/":
                return httpx.Response(
                    200, text='<meta name="fizgig-token" content="fresh-tok">'
                )
            if request.url.path == "/api/login":
                refreshed = True
                return httpx.Response(200, json={"ok": True})
            if not refreshed:
                return httpx.Response(401, json={"error": "expired"})
            return httpx.Response(200, json={"state": "idle"})

        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8081",
            transport=httpx.MockTransport(auth_handler),
        ) as http:
            api = FizgigAPI(http, "pw")
            api.token = "old-tok"
            result = await api.request("run")
            self.assertEqual(result, {"state": "idle"})
            self.assertEqual(calls.count(("POST", "/api/login")), 1)
            self.assertEqual(calls.count(("GET", "/api/run")), 2)

        for exc in (
            httpx.ReadTimeout("timeout"),
            httpx.ConnectError("refused"),
            httpx.RemoteProtocolError("closed"),
        ):
            for route in ("start", "queue/add", "stop"):
                seen: list[tuple[str, str]] = []

                def fail_handler(
                    request: httpx.Request,
                    error: Exception = exc,
                    log_seen: list[tuple[str, str]] = seen,
                ) -> httpx.Response:
                    log_seen.append((request.method, request.url.path))
                    raise error

                async with httpx.AsyncClient(
                    base_url="http://127.0.0.1:8081",
                    transport=httpx.MockTransport(fail_handler),
                ) as http:
                    api = FizgigAPI(http, "pw")
                    api.token = "tok"
                    with (
                        self.subTest(exc=type(exc).__name__, route=route),
                        self.assertRaisesRegex(FizgigClientError, "uncertain"),
                    ):
                        await api.request(route, {})
                    self.assertEqual(seen, [("POST", f"/api/{route}")])
