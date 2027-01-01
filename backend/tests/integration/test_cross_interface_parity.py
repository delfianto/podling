"""End-to-end HTTP gateway + MCP parity tests with upstream spy call counts."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx2 as httpx
from mcp import Client
from starlette.testclient import TestClient

from podling.api.app import create_webui_app
from podling.integrations.fizgig.client import FizgigAPI
from podling.mcp.server import create_app, create_server


class CrossInterfaceParityTests(unittest.IsolatedAsyncioTestCase):
    async def test_shared_gateway_auth_isolation_spy_counts_and_output_parity(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = root / "subject"
            ds.mkdir()
            dist = root / "dist"
            dist.mkdir()
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
            catalog = root / "models.json"
            catalog.write_text(
                json.dumps({"version": 1, "active": [], "bundles": {}}),
                encoding="utf-8",
            )

            spy: list[tuple[str, str]] = []
            plan_payload: dict[str, Any] = {
                "ok": True,
                "problems": [],
                "warnings": [],
                "summary": {"steps": 120},
            }
            start_mode = "ok"
            schema_fixture = {
                "families": [
                    {
                        "key": "krea2",
                        "display_name": "Krea 2",
                        "media": "image",
                        "experimental": False,
                        "form": {"sections": [{"rows": [{"key": "LORA_NAME"}]}]},
                    }
                ]
            }
            run_fixture = {
                "status": "idle",
                "web_queue": {"held": True, "items": [{"id": "q1"}]},
            }
            datasets_fixture = {
                "datasets": [{"name": "subject", "path": str(ds), "count": 1}]
            }

            def upstream(req: httpx.Request) -> httpx.Response:
                path = req.url.path
                spy.append((req.method, path))
                if path == "/":
                    return httpx.Response(
                        200, text='<meta name="fizgig-token" content="csrf-1">'
                    )
                if path == "/api/login":
                    body = json.loads(req.content)
                    if body.get("password") == "secret-pw":
                        return httpx.Response(
                            200,
                            json={"ok": True},
                            headers={
                                "set-cookie": "fizgig_session=valid; HttpOnly; Path=/"
                            },
                        )
                    return httpx.Response(401, json={"error": "bad pw"})

                if (
                    "fizgig_session=valid" not in req.headers.get("cookie", "")
                    or req.headers.get("x-fizgig-token") != "csrf-1"
                ):
                    return httpx.Response(401, json={"error": "unauthorized"})

                if path == "/api/schema":
                    return httpx.Response(200, json=schema_fixture)
                if path == "/api/run":
                    return httpx.Response(200, json=run_fixture)
                if path == "/api/datasets":
                    return httpx.Response(200, json=datasets_fixture)
                if path == "/api/plan":
                    return httpx.Response(200, json=plan_payload)
                if path == "/api/start":
                    if start_mode == "timeout":
                        raise httpx.ReadTimeout("upstream slow")
                    return httpx.Response(200, json={"ok": True, "job": "s1"})
                if path == "/api/queue/add":
                    return httpx.Response(200, json={"ok": True, "id": "q2"})
                return httpx.Response(404)

            gw_http = httpx.AsyncClient(
                base_url="http://fixture.invalid",
                transport=httpx.MockTransport(upstream),
            )
            webui_app = create_webui_app(gw_http, dist, catalog)

            empty_cfg = root / "empty.toml"
            empty_cfg.write_text("", encoding="utf-8")
            with patch.dict(
                os.environ,
                {
                    "PODLING_CONFIG": str(empty_cfg),
                    "FIZGIG_DATASETS_ROOT": str(root),
                },
            ):
                mcp_http = httpx.AsyncClient(
                    base_url="http://127.0.0.1:8081",
                    transport=httpx.ASGITransport(app=webui_app),
                )
                try:
                    api = FizgigAPI(mcp_http, "secret-pw")
                    args = {
                        "family": "krea2",
                        "values": {"LORA_NAME": "parity_run"},
                        "image_folder": str(ds),
                    }

                    # Anonymous MCP /mcp returns 401 (use separate client so api.http stays open).
                    anon_http = httpx.AsyncClient(
                        base_url="http://127.0.0.1:8081",
                        transport=httpx.MockTransport(upstream),
                    )
                    with TestClient(
                        create_app(
                            FizgigAPI(anon_http, "secret-pw"),
                            "secret-pw",
                            ["testserver"],
                        )
                    ) as anon_mcp:
                        self.assertEqual(
                            anon_mcp.post("/mcp", json={}).status_code, 401
                        )

                    with TestClient(webui_app) as browser:
                        # Anonymous browser requests fail with 401.
                        self.assertEqual(
                            browser.post("/api/plan", json=args).status_code, 401
                        )
                        self.assertEqual(
                            browser.post("/api/start", json=args).status_code, 401
                        )

                        # MCP service login via loopback gateway never authenticates browser.
                        async with Client(create_server(api)) as mcp:
                            spy.clear()
                            prep = await mcp.call_tool("prepare_training", args)
                            self.assertFalse(prep.is_error)
                            self.assertEqual(
                                [p for p in spy if p[0] != "GET" or p[1] not in {"/"}],
                                [
                                    ("POST", "/api/login"),
                                    ("GET", "/api/schema"),
                                    ("POST", "/api/plan"),
                                ],
                            )

                            # Anonymous browser is STILL rejected after MCP authenticated.
                            browser.cookies.clear()
                            self.assertEqual(
                                browser.post("/api/start", json=args).status_code, 401
                            )

                            # Authenticate browser session separately.
                            self.assertEqual(
                                browser.post(
                                    "/api/login",
                                    json={"password": "secret-pw"},
                                    headers={"X-Fizgig-Token": "csrf-1"},
                                ).status_code,
                                200,
                            )
                            bh = {"X-Fizgig-Token": "csrf-1"}

                            # Shared fixture parity across reads and plan.
                            br_run = browser.get("/api/run", headers=bh).json()
                            br_schema = browser.get("/api/schema", headers=bh).json()
                            br_ds = browser.get("/api/datasets", headers=bh).json()
                            mcp_status = (
                                await mcp.call_tool("get_status", {})
                            ).structured_content
                            mcp_queue = (
                                await mcp.call_tool("list_queue", {})
                            ).structured_content
                            mcp_fams = (
                                await mcp.call_tool("list_families", {})
                            ).structured_content
                            mcp_ds = (
                                await mcp.call_tool("list_datasets", {})
                            ).structured_content
                            self.assertEqual(mcp_status, br_run)
                            self.assertEqual(mcp_queue, br_run["web_queue"])
                            self.assertEqual(
                                [f["key"] for f in mcp_fams["families"]],
                                [f["key"] for f in br_schema["families"]],
                            )
                            self.assertEqual(mcp_ds, br_ds)

                            # Exact spy counts: browser plan (1), browser start (1), MCP start (1 schema + 1 plan + 1 start).
                            spy.clear()
                            br_plan = browser.post("/api/plan", json=args, headers=bh)
                            self.assertEqual(br_plan.status_code, 200)
                            self.assertEqual(spy, [("POST", "/api/plan")])
                            self.assertEqual(
                                br_plan.json()["summary"],
                                prep.structured_content["summary"],
                            )

                            spy.clear()
                            br_start = browser.post("/api/start", json=args, headers=bh)
                            self.assertEqual(br_start.status_code, 200)
                            self.assertEqual(spy, [("POST", "/api/start")])

                            spy.clear()
                            mcp_start = await mcp.call_tool("start_training", args)
                            self.assertFalse(mcp_start.is_error)
                            self.assertEqual(
                                spy,
                                [
                                    ("GET", "/api/schema"),
                                    ("POST", "/api/plan"),
                                    ("POST", "/api/start"),
                                ],
                            )

                            # MCP queue_training on held queue: pre-run, schema, plan, post-run, queue/add.
                            spy.clear()
                            mcp_q = await mcp.call_tool("queue_training", args)
                            self.assertFalse(mcp_q.is_error)
                            self.assertEqual(
                                spy,
                                [
                                    ("GET", "/api/run"),
                                    ("GET", "/api/schema"),
                                    ("POST", "/api/plan"),
                                    ("GET", "/api/run"),
                                    ("POST", "/api/queue/add"),
                                ],
                            )

                            # Rejected, warned, and malformed plans cause 0 writes.
                            for bad in (
                                {"problems": ["bad"], "warnings": []},
                                {"problems": [], "warnings": ["review"]},
                                {"ok": False, "problems": [], "warnings": []},
                            ):
                                plan_payload = bad
                                spy.clear()
                                await mcp.call_tool("start_training", args)
                                await mcp.call_tool("queue_training", args)
                                self.assertNotIn(("POST", "/api/start"), spy)
                                self.assertNotIn(("POST", "/api/queue/add"), spy)

                            # Upstream timeout causes exactly 1 POST /api/start (zero replay) on both interfaces.
                            plan_payload = {"ok": True, "problems": [], "warnings": []}
                            start_mode = "timeout"
                            spy.clear()
                            br_timeout = browser.post(
                                "/api/start", json=args, headers=bh
                            )
                            self.assertEqual(br_timeout.status_code, 502)
                            self.assertIn("uncertain", br_timeout.json()["error"])
                            self.assertEqual(spy, [("POST", "/api/start")])

                            spy.clear()
                            mcp_timeout = await mcp.call_tool("start_training", args)
                            self.assertTrue(mcp_timeout.is_error)
                            self.assertIn("uncertain", str(mcp_timeout).lower())
                            self.assertEqual(spy.count(("POST", "/api/start")), 1)
                finally:
                    await mcp_http.aclose()
