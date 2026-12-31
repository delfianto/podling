"""Unit and ASGI tests for mutation outcome classification and uncertain-dispatch guidance."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import httpx2 as httpx
from starlette.testclient import TestClient

from podling.api.app import create_webui_app
from podling.domains.training.models import MutationOutcomeKind
from podling.domains.training.validation import classify_mutation_response
from podling.integrations.fizgig.client import FizgigAPI, FizgigClientError


class MutationOutcomeTests(unittest.TestCase):
    def test_classify_success_rejection_and_uncertain_outcomes(self) -> None:
        ok = classify_mutation_response(status_code=200, raw_body=b'{"ok": true}')
        self.assertEqual(ok.kind, MutationOutcomeKind.SUCCESS)

        rej_ok_false = classify_mutation_response(
            status_code=200, raw_body=b'{"ok": false}'
        )
        self.assertEqual(rej_ok_false.kind, MutationOutcomeKind.REJECTION)

        rej_err = classify_mutation_response(
            status_code=200, raw_body=b'{"error": "busy"}'
        )
        self.assertEqual(rej_err.kind, MutationOutcomeKind.REJECTION)
        self.assertEqual(rej_err.message, "busy")

        rej_409 = classify_mutation_response(
            status_code=409, raw_body=b'{"error": "conflict"}'
        )
        self.assertEqual(rej_409.kind, MutationOutcomeKind.REJECTION)

        for status, body, failed in (
            (None, None, True),
            (502, b"{}", False),
            (504, b"", False),
            (200, b"", False),
            (200, b"{truncated", False),
            (200, b'["not-a-dict"]', False),
            (500, b"<html>oops</html>", False),
        ):
            with self.subTest(status=status, body=body, failed=failed):
                res = classify_mutation_response(
                    status_code=status, raw_body=body, transport_failed=failed
                )
                self.assertEqual(res.kind, MutationOutcomeKind.UNCERTAIN)
                self.assertIn("uncertain", (res.message or "").lower())

    def test_gateway_preserves_control_routes_and_never_replays_uncertain_mutations(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dist = root / "dist"
            dist.mkdir()
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
            catalog = root / "models.json"
            catalog.write_text(
                json.dumps({"version": 1, "active": [], "bundles": {}}),
                encoding="utf-8",
            )
            calls: list[tuple[str, str]] = []
            mode = "ok"

            def upstream(req: httpx.Request) -> httpx.Response:
                calls.append((req.method, req.url.path))
                if mode == "timeout":
                    raise httpx.ReadTimeout("timed out")
                if mode == "truncated":
                    return httpx.Response(200, content=b"{bad")
                return httpx.Response(200, json={"ok": True, "route": req.url.path})

            http = httpx.AsyncClient(
                base_url="http://fixture.invalid",
                transport=httpx.MockTransport(upstream),
            )
            with TestClient(create_webui_app(http, dist, catalog)) as client:
                for path in (
                    "/api/pause",
                    "/api/resume",
                    "/api/stop",
                    "/api/queue/hold",
                    "/api/queue/start",
                ):
                    r = client.post(path, json={})
                    self.assertEqual(r.status_code, 200)
                    self.assertEqual(r.json()["route"], path)

                for bad_mode in ("timeout", "truncated"):
                    mode = bad_mode
                    calls.clear()
                    r = client.post("/api/start", json={})
                    self.assertEqual(r.status_code, 502)
                    self.assertEqual(r.json()["outcome"], "uncertain")
                    self.assertIn("Read run and queue status", r.json()["error"])
                    self.assertEqual(calls, [("POST", "/api/start")])


class FizgigMutationOutcomeTests(unittest.IsolatedAsyncioTestCase):
    async def test_client_classifies_ambiguous_json_and_ok_false_without_replay(
        self,
    ) -> None:
        for body in (b"{truncated", b'["list"]'):
            calls = 0

            def handler(_req: httpx.Request, payload: bytes = body) -> httpx.Response:
                nonlocal calls
                calls += 1
                return httpx.Response(200, content=payload)

            async with httpx.AsyncClient(
                base_url="http://127.0.0.1:8081",
                transport=httpx.MockTransport(handler),
            ) as http:
                api = FizgigAPI(http, "pw")
                api.token = "tok"
                with self.assertRaisesRegex(FizgigClientError, "uncertain"):
                    await api.request("stop", {})
                self.assertEqual(calls, 1)

        calls = 0

        def reject(_req: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={"ok": False})

        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8081",
            transport=httpx.MockTransport(reject),
        ) as http:
            api = FizgigAPI(http, "pw")
            api.token = "tok"
            with self.assertRaisesRegex(FizgigClientError, "rejected"):
                await api.request("start", {})
            self.assertEqual(calls, 1)
