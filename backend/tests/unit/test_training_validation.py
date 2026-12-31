"""Unit and dual-interface tests for shared training validation and service."""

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
from podling.domains.training.models import TrainingPlanRequest, TrainingValidationError
from podling.domains.training.validation import (
    extract_family_allowed_keys,
    validate_family_field_allowlist,
    validate_training_draft,
)
from podling.integrations.fizgig.client import FizgigAPI
from podling.mcp.server import create_server


class TrainingValidationTests(unittest.TestCase):
    def test_draft_checks_and_family_allowlist_including_composite_parts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            datasets = root / "datasets"
            ds = datasets / "subject"
            outputs = root / "outputs"
            ds.mkdir(parents=True)
            outputs.mkdir()

            ok_req = TrainingPlanRequest(
                family="krea2",
                values={
                    "LORA_NAME": "ok_run-1.0",
                    "STEPS": 20,
                    "LORA_OUTPUT_DIR": str(outputs / "run_1"),
                },
                image_folder=str(ds),
            )
            self.assertEqual(
                validate_training_draft(
                    ok_req,
                    datasets_root=datasets,
                    output_root=outputs,
                    secret="secret-pw",
                ),
                ds.resolve(),
            )

            for bad_req in (
                TrainingPlanRequest("krea2", {"LORA_NAME": "ok"}, str(datasets)),
                TrainingPlanRequest("krea2", {"LORA_NAME": "ok"}, str(root)),
                TrainingPlanRequest("krea2", {"LORA_NAME": ""}, str(ds)),
                TrainingPlanRequest("krea2", {"LORA_NAME": "bad name"}, str(ds)),
                TrainingPlanRequest("krea2", {"LORA_NAME": "a" * 129}, str(ds)),
                TrainingPlanRequest(
                    "krea2",
                    {"LORA_NAME": "ok", "LORA_OUTPUT_DIR": str(root / "escape")},
                    str(ds),
                ),
                TrainingPlanRequest(
                    "krea2", {"LORA_NAME": "ok", "__SAMPLE_LIVE": True}, str(ds)
                ),
                TrainingPlanRequest("krea2", {"LORA_NAME": "secret-pw"}, str(ds)),
            ):
                with (
                    self.subTest(req=bad_req),
                    self.assertRaises(TrainingValidationError),
                ):
                    validate_training_draft(
                        bad_req,
                        datasets_root=datasets,
                        output_root=outputs,
                        secret="secret-pw",
                    )

            schema = {
                "families": [
                    {
                        "key": "krea2",
                        "form": {
                            "sections": [
                                {
                                    "rows": [
                                        {"key": "LORA_NAME"},
                                        {"key": "__SAMPLE_LIVE"},
                                        {
                                            "key": "GROUP",
                                            "parts": [{"key": "STEPS"}],
                                        },
                                    ]
                                }
                            ]
                        },
                    }
                ]
            }
            allowed = extract_family_allowed_keys(schema, "krea2")
            self.assertEqual(allowed, {"LORA_NAME", "GROUP", "STEPS"})
            validate_family_field_allowlist({"LORA_NAME": "x", "STEPS": 10}, allowed)
            with self.assertRaises(TrainingValidationError):
                validate_family_field_allowlist({"__SAMPLE_LIVE": True}, allowed)
            with self.assertRaises(TrainingValidationError):
                validate_family_field_allowlist({"EXTRA": 1}, allowed)
            with self.assertRaises(TrainingValidationError):
                extract_family_allowed_keys(schema, "missing")


class DualInterfacePlanTests(unittest.IsolatedAsyncioTestCase):
    async def test_gateway_and_mcp_agree_on_normal_rejected_warned_and_malformed_plans(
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
            current_plan: dict[str, Any] = {}
            upstream_calls: list[tuple[str, str]] = []

            def upstream(request: httpx.Request) -> httpx.Response:
                upstream_calls.append((request.method, request.url.path))
                if request.url.path == "/":
                    return httpx.Response(
                        200, text='<meta name="fizgig-token" content="tok">'
                    )
                if request.url.path == "/api/login":
                    return httpx.Response(
                        200,
                        json={"ok": True},
                        headers={"set-cookie": "fizgig_session=ok; Path=/"},
                    )
                if request.url.path == "/api/run":
                    return httpx.Response(
                        200, json={"web_queue": {"held": True, "items": []}}
                    )
                if request.url.path == "/api/schema":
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
                if request.url.path == "/api/plan":
                    return httpx.Response(200, json=current_plan)
                return httpx.Response(404)

            with patch.dict(os.environ, {"FIZGIG_DATASETS_ROOT": str(root)}):
                gw_http = httpx.AsyncClient(
                    base_url="http://fixture.invalid",
                    transport=httpx.MockTransport(upstream),
                )
                gw_app = create_webui_app(gw_http, dist, catalog)
                with TestClient(gw_app) as gw_client:
                    mcp_http = httpx.AsyncClient(
                        base_url="http://127.0.0.1:8081",
                        transport=httpx.MockTransport(upstream),
                    )
                    try:
                        api = FizgigAPI(mcp_http, "pw")
                        async with Client(create_server(api)) as mcp_client:
                            args = {
                                "family": "krea2",
                                "values": {"LORA_NAME": "demo"},
                                "image_folder": str(ds),
                            }
                            for payload, expect_valid in (
                                ({"problems": [], "warnings": []}, True),
                                (
                                    {"problems": [], "warnings": ["check VRAM"]},
                                    True,
                                ),
                                (
                                    {"problems": ["missing model"], "warnings": []},
                                    True,
                                ),
                                ({}, False),
                                (
                                    {"ok": False, "problems": [], "warnings": []},
                                    False,
                                ),
                                (
                                    {"problems": [], "warnings": [123]},
                                    False,
                                ),
                            ):
                                current_plan = payload
                                upstream_calls.clear()
                                gw_res = gw_client.post(
                                    "/api/plan",
                                    json=args,
                                    headers={"X-Fizgig-Token": "tok"},
                                )
                                # Zero extra upstream HTTP round trips on /api/plan
                                self.assertEqual(
                                    upstream_calls, [("POST", "/api/plan")]
                                )
                                mcp_res = await mcp_client.call_tool(
                                    "prepare_training", args
                                )
                                if expect_valid:
                                    self.assertEqual(gw_res.status_code, 200)
                                    self.assertFalse(mcp_res.is_error)
                                    self.assertEqual(
                                        gw_res.json()["problems"],
                                        mcp_res.structured_content["problems"],
                                    )
                                    self.assertEqual(
                                        gw_res.json()["warnings"],
                                        mcp_res.structured_content["warnings"],
                                    )
                                else:
                                    self.assertEqual(gw_res.status_code, 502)
                                    self.assertTrue(mcp_res.is_error)
                    finally:
                        await mcp_http.aclose()
