"""Unit and MCP tests for warning non-override, queue-hold consent, and concurrency."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx2 as httpx
from mcp import Client

from podling.domains.training.models import TrainingDomainError, TrainingPlanRequest
from podling.domains.training.service import TrainingDomainService
from podling.integrations.fizgig.client import FizgigAPI
from podling.mcp.server import create_server


class FakeTrainingPort:
    def __init__(
        self,
        *,
        held: bool = True,
        plan_payload: dict[str, Any] | None = None,
        release_on_plan: bool = False,
    ) -> None:
        self.held = held
        self.plan_payload = plan_payload or {"problems": [], "warnings": []}
        self.release_on_plan = release_on_plan
        self.events: list[str] = []

    async def fetch_schema(self) -> dict[str, Any]:
        self.events.append("schema")
        return {
            "families": [
                {
                    "key": "krea2",
                    "form": {
                        "sections": [
                            {"rows": [{"key": "LORA_NAME"}, {"key": "LORA_OUTPUT_DIR"}]}
                        ]
                    },
                }
            ]
        }

    async def fetch_run(self) -> dict[str, Any]:
        self.events.append(f"run:held={self.held}")
        return {"web_queue": {"held": self.held, "items": []}}

    async def request_plan(self, payload: dict[str, Any]) -> Any:
        del payload
        self.events.append("plan")
        if self.release_on_plan:
            self.held = False
        return self.plan_payload

    async def dispatch_start(self, payload: dict[str, Any]) -> dict[str, Any]:
        del payload
        self.events.append("start")
        return {"ok": True}

    async def dispatch_queue_add(self, payload: dict[str, Any]) -> dict[str, Any]:
        del payload
        self.events.append("queue/add")
        return {"ok": True, "id": "q1"}


class TrainingConsentAndQueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_warning_override_policy_and_problem_hard_stop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = root / "subject"
            out = root / "outputs"
            ds.mkdir()
            out.mkdir()
            req = TrainingPlanRequest(
                family="krea2",
                values={"LORA_NAME": "run1", "LORA_OUTPUT_DIR": str(out / "run1")},
                image_folder=str(ds),
            )

            # MCP policy (allow_warning_override=False) never dispatches with warnings.
            warn_port = FakeTrainingPort(
                held=True,
                plan_payload={"problems": [], "warnings": ["high VRAM"]},
            )
            svc = TrainingDomainService(warn_port)
            start_res = await svc.start_training(
                req, datasets_root=root, output_root=out, allow_warning_override=False
            )
            queue_res = await svc.queue_training(
                req,
                datasets_root=root,
                output_root=out,
                allow_dispatch=True,
                allow_warning_override=False,
            )
            self.assertFalse(start_res["submitted"])
            self.assertEqual(start_res["warnings"], ["high VRAM"])
            self.assertFalse(queue_res["submitted"])
            self.assertNotIn("start", warn_port.events)
            self.assertNotIn("queue/add", warn_port.events)

            # Hard problems block dispatch even when allow_warning_override=True.
            prob_port = FakeTrainingPort(
                held=True,
                plan_payload={"problems": ["missing model"], "warnings": ["note"]},
            )
            prob_svc = TrainingDomainService(prob_port)
            res = await prob_svc.start_training(
                req, datasets_root=root, output_root=out, allow_warning_override=True
            )
            self.assertFalse(res["submitted"])
            self.assertEqual(res["problems"], ["missing model"])
            self.assertNotIn("start", prob_port.events)

    async def test_mcp_schemas_expose_no_warning_override_and_carry_no_implicit_state(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = root / "subject"
            ds.mkdir()
            calls: list[tuple[str, str]] = []

            def upstream(req: httpx.Request) -> httpx.Response:
                calls.append((req.method, req.url.path))
                if req.url.path == "/":
                    return httpx.Response(
                        200, text='<meta name="fizgig-token" content="tok">'
                    )
                if req.url.path == "/api/login":
                    return httpx.Response(
                        200,
                        json={"ok": True},
                        headers={"set-cookie": "fizgig_session=ok; Path=/"},
                    )
                if req.url.path == "/api/schema":
                    return httpx.Response(
                        200,
                        json={
                            "families": [
                                {
                                    "key": "krea2",
                                    "form": {
                                        "sections": [{"rows": [{"key": "LORA_NAME"}]}]
                                    },
                                }
                            ]
                        },
                    )
                if req.url.path == "/api/plan":
                    return httpx.Response(
                        200, json={"problems": [], "warnings": ["review"]}
                    )
                return httpx.Response(404)

            with patch.dict(os.environ, {"FIZGIG_DATASETS_ROOT": str(root)}):
                async with httpx.AsyncClient(
                    base_url="http://127.0.0.1:8081",
                    transport=httpx.MockTransport(upstream),
                ) as http:
                    api = FizgigAPI(http, "pw")
                    async with Client(create_server(api)) as client:
                        tools = {t.name: t for t in (await client.list_tools()).tools}
                        for name in ("start_training", "queue_training"):
                            props = set(tools[name].input_schema.get("properties", {}))
                            for forbidden in (
                                "ignore_warnings",
                                "confirmed",
                                "allow_warnings",
                            ):
                                self.assertNotIn(forbidden, props)

                        args = {
                            "family": "krea2",
                            "values": {"LORA_NAME": "demo"},
                            "image_folder": str(ds),
                        }
                        await client.call_tool("prepare_training", args)
                        first = await client.call_tool("start_training", args)
                        second = await client.call_tool("start_training", args)
                        self.assertFalse(first.structured_content["submitted"])
                        self.assertFalse(second.structured_content["submitted"])
                        self.assertNotIn(("POST", "/api/start"), calls)

    async def test_unheld_queue_aborts_before_plan_and_release_during_plan_rechecks(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = root / "subject"
            out = root / "outputs"
            ds.mkdir()
            out.mkdir()
            req = TrainingPlanRequest(
                family="krea2",
                values={"LORA_NAME": "run1", "LORA_OUTPUT_DIR": str(out / "run1")},
                image_folder=str(ds),
            )

            unheld_port = FakeTrainingPort(held=False)
            with self.assertRaisesRegex(TrainingDomainError, "allow_dispatch"):
                await TrainingDomainService(unheld_port).queue_training(
                    req, datasets_root=root, output_root=out, allow_dispatch=False
                )
            self.assertEqual(unheld_port.events, ["run:held=False"])

            released_port = FakeTrainingPort(held=True, release_on_plan=True)
            with self.assertRaisesRegex(TrainingDomainError, "released during"):
                await TrainingDomainService(released_port).queue_training(
                    req, datasets_root=root, output_root=out, allow_dispatch=False
                )
            self.assertEqual(
                released_port.events,
                ["run:held=True", "schema", "plan", "run:held=False"],
            )

            allowed_port = FakeTrainingPort(held=True, release_on_plan=True)
            res = await TrainingDomainService(allowed_port).queue_training(
                req, datasets_root=root, output_root=out, allow_dispatch=True
            )
            self.assertEqual(res, {"ok": True, "id": "q1"})
            self.assertEqual(
                allowed_port.events,
                ["run:held=True", "schema", "plan", "queue/add"],
            )

    async def test_concurrent_queue_training_calls_are_serialized_in_process(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = root / "subject"
            ds.mkdir()
            trace: list[str] = []
            held = True
            release_after_first = False

            async def handler(req: httpx.Request) -> httpx.Response:
                nonlocal held
                path = req.url.path
                if path == "/":
                    return httpx.Response(
                        200, text='<meta name="fizgig-token" content="tok">'
                    )
                if path == "/api/login":
                    return httpx.Response(
                        200,
                        json={"ok": True},
                        headers={"set-cookie": "fizgig_session=ok; Path=/"},
                    )
                if path == "/api/run":
                    trace.append("run")
                    return httpx.Response(
                        200, json={"web_queue": {"held": held, "items": []}}
                    )
                if path == "/api/schema":
                    trace.append("schema")
                    return httpx.Response(
                        200,
                        json={
                            "families": [
                                {
                                    "key": "krea2",
                                    "form": {
                                        "sections": [{"rows": [{"key": "LORA_NAME"}]}]
                                    },
                                }
                            ]
                        },
                    )
                if path == "/api/plan":
                    trace.append("plan")
                    await asyncio.sleep(0.02)
                    return httpx.Response(200, json={"problems": [], "warnings": []})
                if path == "/api/queue/add":
                    trace.append("queue/add")
                    if release_after_first:
                        held = False
                    return httpx.Response(
                        200, content=json.dumps({"ok": True}).encode("utf-8")
                    )
                return httpx.Response(404)

            with patch.dict(os.environ, {"FIZGIG_DATASETS_ROOT": str(root)}):
                async with httpx.AsyncClient(
                    base_url="http://127.0.0.1:8081",
                    transport=httpx.MockTransport(handler),
                ) as http:
                    api = FizgigAPI(http, "pw")
                    async with Client(create_server(api)) as client:
                        args = {
                            "family": "krea2",
                            "values": {"LORA_NAME": "demo"},
                            "image_folder": str(ds),
                        }
                        # Case B: stays held -> strictly non-interleaved sequential execution
                        r1, r2 = await asyncio.gather(
                            client.call_tool("queue_training", args),
                            client.call_tool("queue_training", args),
                        )
                        self.assertFalse(r1.is_error)
                        self.assertFalse(r2.is_error)
                        self.assertEqual(
                            trace,
                            [
                                "run",
                                "schema",
                                "plan",
                                "run",
                                "queue/add",
                                "run",
                                "schema",
                                "plan",
                                "run",
                                "queue/add",
                            ],
                        )

                        # Case A: first add releases queue -> second aborts cleanly
                        trace.clear()
                        release_after_first = True
                        a1, a2 = await asyncio.gather(
                            client.call_tool("queue_training", args),
                            client.call_tool("queue_training", args),
                        )
                        self.assertFalse(a1.is_error)
                        self.assertTrue(a2.is_error)
                        self.assertEqual(trace.count("queue/add"), 1)
