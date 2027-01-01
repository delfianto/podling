"""Hermetic end-to-end tests for two-way SSE MCP workflows, prep, captioning, audit, and workbench."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx2 as httpx
import uvicorn
from mcp import Client, ClientSession, types
from mcp.client.streamable_http import streamable_http_client

from podling.integrations.fizgig.client import FizgigAPI
from podling.mcp.server import create_app, create_server


class McpWorkflowsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.datasets = self.root / "datasets"
        self.output = self.root / "output"
        self.models = self.root / "models"
        self.ds = self.datasets / "alice"
        self.ds.mkdir(parents=True)
        self.output.mkdir(parents=True)
        self.models.mkdir(parents=True)
        (self.ds / "001.png").write_bytes(b"img")
        (self.ds / "001.txt").write_text(
            "close-up portrait, front view, smiling", encoding="utf-8"
        )
        (self.ds / "002_face.png").write_bytes(b"img")
        (self.ds / "002_face.txt").write_text(
            "close-up headshot, three-quarter view", encoding="utf-8"
        )
        (self.ds / "003.png").write_bytes(b"img")
        (self.ds / "003.txt").write_text(
            "full-body shot, back view, walking", encoding="utf-8"
        )
        (self.output / "alice_v1.safetensors").write_bytes(b"weights")

        self.env = patch.dict(
            os.environ,
            {
                "FIZGIG_DATASETS_ROOT": str(self.datasets),
                "FIZGIG_OUTPUT_ROOT": str(self.output),
                "FIZGIG_MODELS_ROOT": str(self.models),
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)

        self.calls: list[tuple[str, str, Any]] = []
        self.prep_polls = 0
        self.warnings: list[str] = []
        self.face_settings: dict[str, Any] = {
            "detector": "insightface",
            "identity": "adaface",
            "yolo_model": "",
            "finder": "InsightFace + AdaFace",
            "has_gender": True,
            "detectors": [
                ["insightface", "InsightFace"],
                ["yolo", "YOLO"],
                ["auto", "Auto"],
            ],
            "identities": [
                ["adaface", "AdaFace"],
                ["dinov2", "DINOv2"],
                ["auto", "Auto"],
            ],
        }
        self.http = httpx.AsyncClient(
            base_url="http://127.0.0.1:8081",
            transport=httpx.MockTransport(self._handler),
        )
        self.api = FizgigAPI(self.http, "pw")

    async def asyncTearDown(self) -> None:
        await self.http.aclose()

    def _handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, path, body))
        if path == "/":
            return httpx.Response(200, text='<meta name="fizgig-token" content="tok">')
        if path == "/api/login":
            return httpx.Response(
                200,
                json={"ok": True},
                headers={"set-cookie": "fizgig_session=s; Path=/"},
            )
        if path == "/api/prep/options":
            return httpx.Response(
                200,
                json={
                    "modes": ["Auto Prep (Face Crops)"],
                    "megapixels": ["1.0"],
                    "faces": ["Largest Face"],
                    "face_tools": True,
                    "face_settings": self.face_settings,
                },
            )
        if path == "/api/prep/summary":
            return httpx.Response(200, json={"count": 3, "lines": ["3 images -> 1 MP"]})
        if path == "/api/prep/face_settings":
            patch_body = body if isinstance(body, dict) else {}
            self.face_settings = {
                **self.face_settings,
                **patch_body,
                "finder": f"{patch_body.get('detector', self.face_settings['detector'])}+{patch_body.get('identity', self.face_settings['identity'])}",
            }
            return httpx.Response(200, json=self.face_settings)
        if path == "/api/prep/test":
            return httpx.Response(
                200,
                json={
                    "image": "data:image/jpeg;base64," + ("A" * 2000),
                    "finder": "YOLO+DINOv2",
                    "faces": [
                        {
                            "gender": "unknown",
                            "area": 420000,
                            "selected": True,
                            "source": "yolo",
                        }
                    ],
                },
            )
        if path == "/api/prep/run":
            return httpx.Response(200, json={"ok": True})
        if path == "/api/prep/status":
            self.prep_polls += 1
            if self.prep_polls == 1:
                return httpx.Response(
                    200,
                    json={
                        "state": "running",
                        "done": 1,
                        "total": 3,
                        "log": "Resizing 001.png\n",
                        "size": 17,
                    },
                )
            return httpx.Response(
                200,
                json={
                    "state": "idle",
                    "done": 3,
                    "total": 3,
                    "log": "Done\n",
                    "size": 22,
                },
            )
        if path == "/api/v1/captioning/options":
            return httpx.Response(
                200,
                json={
                    "presets": [
                        {
                            "name": "character_lora_dual",
                            "label": "Dual",
                            "variants": ["long", "short", "taggy"],
                        }
                    ]
                },
            )
        if path == "/api/v1/captioning/jobs" and request.method == "POST":
            return httpx.Response(
                202,
                json={
                    "id": "abc123",
                    "folder": "alice",
                    "preset": body["preset"] if isinstance(body, dict) else "",
                    "status": "running",
                    "stage": "Starting",
                    "total": 2,
                    "generated": 0,
                    "failed": 0,
                    "preview": [],
                },
            )
        if path == "/api/v1/captioning/jobs/abc123/events":
            sse_body = (
                b'event: status\ndata: {"id":"abc123","folder":"alice","status":"running","stage":"Witnesses 1-2","total":2,"generated":1,"failed":0}\n\n'
                b'event: status\ndata: {"id":"abc123","folder":"alice","status":"complete","stage":"Witnesses 1-2","total":2,"generated":2,"failed":0}\n\n'
            )
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=httpx.ByteStream(sse_body),
            )
        if path == "/api/v1/captioning/jobs/abc123/apply":
            return httpx.Response(200, json={"written": 2, "skipped": 0})
        if path == "/api/captions/trigger_check":
            return httpx.Response(200, json={"tokens": 1, "hits": 3})
        if path == "/api/captions/add":
            return httpx.Response(200, json={"changed": 3, "note": "dry run"})
        if path == "/api/captions/replace":
            return httpx.Response(200, json={"changed": 1, "note": "dry run"})
        if path == "/api/schema":
            return httpx.Response(
                200,
                json={
                    "families": [
                        {
                            "key": "krea2",
                            "form": {
                                "presets": [{"name": "fast_char", "label": "Fast"}],
                                "sections": [
                                    {
                                        "rows": [
                                            {
                                                "key": "LORA_NAME",
                                                "default": "my_lora_x",
                                            },
                                            {
                                                "key": "LORA_OUTPUT_DIR",
                                                "default": str(self.output),
                                            },
                                            {"key": "EPOCHS", "default": 10},
                                        ]
                                    }
                                ],
                            },
                        }
                    ]
                },
            )
        if path == "/api/presets":
            return httpx.Response(
                200, json={"builtin": ["fast_char"], "user": ["mine"]}
            )
        if path == "/api/preset":
            return httpx.Response(200, json={"values": {"EPOCHS": 16, "__internal": 1}})
        if path == "/api/plan":
            return httpx.Response(200, json={"problems": [], "warnings": self.warnings})
        if path == "/api/prefs":
            return httpx.Response(200, json={"cuda_device": "0"})
        if path == "/api/start":
            return httpx.Response(200, json={"ok": True})
        if path == "/api/run":
            return httpx.Response(
                200, json={"state": "idle", "web_queue": {"held": True, "items": []}}
            )
        if path == "/api/metadata":
            return httpx.Response(200, json={"size": 1024, "meta": {"ss_rank": "16"}})
        if path == "/api/studio/lorafamily":
            return httpx.Response(200, json={"key": "krea2", "name": "Krea 2"})
        if path == "/api/studio/layout":
            return httpx.Response(
                200,
                json={
                    "name": "Krea 2",
                    "blocks": [{"id": "b1"}, {"id": "b2"}],
                    "categories": [
                        {"name": "Identity", "blockIds": ["b1"]},
                        {"name": "Style", "blockIds": ["b2"]},
                    ],
                },
            )
        if path == "/api/studio/save":
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404)

    async def test_prep_caption_sse_audit_and_workbench_flow(self) -> None:
        progress_log: list[tuple[float, float | None, str | None]] = []

        async def on_progress(
            progress: float, total: float | None, message: str | None
        ) -> None:
            progress_log.append((progress, total, message))

        async with Client(create_server(self.api)) as client:
            # 1. Prep + YOLO->DINOv2 auto-pair + base64 stripped on test_face_detection
            preview = await client.call_tool(
                "preview_dataset_prep", {"dataset": "/datasets/alice"}
            )
            self.assertFalse(preview.is_error)
            self.assertEqual(preview.structured_content["count"], 3)

            cfg = await client.call_tool(
                "configure_face_detector", {"detector": "yolo"}
            )
            self.assertEqual(cfg.structured_content["identity"], "dinov2")
            self.assertIn("DINOv2", cfg.structured_content["notice"])

            tested = await client.call_tool(
                "test_face_detection", {"dataset": "alice", "image": "001.png"}
            )
            self.assertTrue(tested.structured_content["has_preview_image"])
            self.assertNotIn("data:image/jpeg;base64", str(tested.structured_content))
            self.assertEqual(tested.structured_content["face_count"], 1)

            prepped = await client.call_tool(
                "start_dataset_prep",
                {"dataset": "alice", "wait": True},
                progress_callback=on_progress,
            )
            self.assertFalse(prepped.is_error)
            self.assertFalse(prepped.structured_content["running"])
            self.assertTrue(any(p == 1.0 and t == 3.0 for p, t, _ in progress_log))

            # 2. Batch captioning HTTP 202 + Gateway SSE -> MCP progress + auto_apply
            progress_log.clear()
            cap = await client.call_tool(
                "start_caption_job",
                {
                    "dataset": "/datasets/alice",
                    "preset": "character_lora_dual",
                    "wait": True,
                    "auto_apply_variant": "long",
                },
                progress_callback=on_progress,
            )
            self.assertFalse(cap.is_error)
            self.assertEqual(cap.structured_content["status"], "complete")
            self.assertEqual(cap.structured_content["applied"]["written"], 2)
            self.assertTrue(any(p == 2.0 and t == 2.0 for p, t, _ in progress_log))

            # 3. Shot balance audit + paginated captions + bulk dry-run tools
            audit = await client.call_tool(
                "audit_dataset_shot_balance",
                {"dataset": "alice", "include_matching_bucket": "close-up"},
            )
            self.assertEqual(audit.structured_content["total_images"], 3)
            self.assertEqual(audit.structured_content["face_crop_images"], 1)
            self.assertEqual(audit.structured_content["framing"]["close_up"], 2)
            self.assertEqual(
                audit.structured_content["matching_images"], ["001.png", "002_face.png"]
            )

            listed = await client.call_tool(
                "list_captions", {"dataset": "alice", "filter_mode": "face_crops"}
            )
            self.assertEqual(listed.structured_content["matched_count"], 1)
            self.assertEqual(
                listed.structured_content["items"][0]["image"], "002_face.png"
            )

            trig = await client.call_tool(
                "check_trigger_tokens", {"dataset": "alice", "trigger_word": "alx"}
            )
            self.assertEqual(trig.structured_content["hits"], 3)
            affix = await client.call_tool(
                "bulk_affix_captions", {"dataset": "alice", "prefix": "alx, "}
            )
            self.assertEqual(affix.structured_content["changed"], 3)
            rep = await client.call_tool(
                "bulk_replace_captions",
                {"dataset": "alice", "find": "smiling", "replace": "grinning"},
            )
            self.assertEqual(rep.structured_content["changed"], 1)

            # 4. Workbench metadata + block studio
            src_path = str(self.output / "alice_v1.safetensors")
            meta = await client.call_tool(
                "inspect_checkpoint_metadata", {"path": src_path}
            )
            self.assertEqual(meta.structured_content["meta"]["ss_rank"], "16")
            layout = await client.call_tool("get_lora_block_layout", {"path": src_path})
            self.assertEqual(layout.structured_content["family"], "krea2")
            saved = await client.call_tool(
                "save_block_weighted_lora",
                {"source_path": src_path, "preset_curve": "identity"},
            )
            self.assertTrue(saved.structured_content["ok"])
            studio_save = next(b for _m, p, b in self.calls if p == "/api/studio/save")
            self.assertEqual(studio_save["state"]["blocks"], {"b1": 1.25, "b2": 0.55})

            # 5. Built-in prompts
            prompts = await client.list_prompts()
            prompt_names = {p.name for p in prompts.prompts}
            self.assertEqual(
                prompt_names,
                {
                    "character_lora_end_to_end",
                    "caption_and_audit_dataset",
                    "inspect_and_tune_lora_blocks",
                },
            )

    async def test_preset_hydration_warning_elicitation_and_vram_yield(self) -> None:
        self.warnings = ["Check VRAM headroom"]
        yield_calls: list[dict[str, Any]] = []

        async def mock_yield(_client: Any, **kwargs: Any) -> dict[str, Any]:
            yield_calls.append(kwargs)
            return {"state": "idle", "unloaded": ["assistant"]}

        async def accept_elicit(context: Any, params: Any) -> types.ElicitResult:
            del context, params
            return types.ElicitResult(action="accept", content={"confirm": True})

        async def decline_elicit(context: Any, params: Any) -> types.ElicitResult:
            del context, params
            return types.ElicitResult(action="decline")

        with (
            tempfile.NamedTemporaryFile(
                suffix=".toml", mode="w", encoding="utf-8"
            ) as empty_cfg,
            patch.dict(
                os.environ,
                {
                    "PODLING_CONFIG": empty_cfg.name,
                    "FIZGIG_CAPTION_URL": "http://llama.invalid",
                    "FIZGIG_DATASETS_ROOT": str(self.datasets),
                    "FIZGIG_OUTPUT_ROOT": str(self.output),
                    "FIZGIG_MODELS_ROOT": str(self.models),
                },
            ),
            patch(
                "podling.integrations.fizgig.client.yield_daemon_vram",
                side_effect=mock_yield,
            ),
        ):
            # Build config from presets
            async with Client(create_server(self.api)) as basic_client:
                presets = await basic_client.call_tool(
                    "list_training_presets", {"family": "krea2"}
                )
                self.assertEqual(presets.structured_content["user"], ["mine"])
                built = await basic_client.call_tool(
                    "build_training_config",
                    {"family": "krea2", "dataset": "/datasets/alice"},
                )
                values = built.structured_content["values"]
                self.assertEqual(values["EPOCHS"], 16)
                self.assertEqual(values["LORA_NAME"], "krea2_alice")
                self.assertNotIn("__internal", values)

                # Without elicitation or confirm_warnings: stays unsubmitted, no VRAM yield
                blocked = await basic_client.call_tool(
                    "start_training",
                    {
                        "family": "krea2",
                        "values": values,
                        "image_folder": "/datasets/alice",
                    },
                )
                self.assertFalse(blocked.structured_content["submitted"])
                self.assertEqual(yield_calls, [])

                # With confirm_warnings=True: yields GPU0 VRAM and dispatches /api/start
                ok = await basic_client.call_tool(
                    "start_training",
                    {
                        "family": "krea2",
                        "values": values,
                        "image_folder": "/datasets/alice",
                        "confirm_warnings": True,
                    },
                )
                self.assertTrue(ok.structured_content["ok"])
                self.assertEqual(len(yield_calls), 1)
                self.assertEqual(yield_calls[0]["device"], "CUDA0")

            # Two-way elicitation decline & accept over real loopback TCP StreamableHTTP SSE
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            sock.close()
            elicit_http = httpx.AsyncClient(
                base_url="http://127.0.0.1:8081",
                transport=httpx.MockTransport(self._handler),
            )
            app = create_app(
                FizgigAPI(elicit_http, "pw"), "bearer-secret", ["127.0.0.1:*"]
            )
            server = uvicorn.Server(
                uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
            )
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            while not server.started and thread.is_alive():
                await asyncio.sleep(0.02)
            self.assertTrue(
                server.started, "MCP elicitation test server failed to start"
            )
            try:
                async with (
                    httpx.AsyncClient(
                        base_url=f"http://127.0.0.1:{port}",
                        headers={"Authorization": "Bearer bearer-secret"},
                        timeout=10.0,
                    ) as http,
                    streamable_http_client(
                        f"http://127.0.0.1:{port}/mcp", http_client=http
                    ) as (read, write),
                    ClientSession(
                        read, write, elicitation_callback=decline_elicit
                    ) as declining_session,
                ):
                    await declining_session.initialize()
                    declined = await asyncio.wait_for(
                        declining_session.call_tool(
                            "start_training",
                            {
                                "family": "krea2",
                                "values": values,
                                "image_folder": "alice",
                            },
                        ),
                        timeout=5.0,
                    )
                    self.assertFalse(declined.structured_content["submitted"])
                    self.assertEqual(len(yield_calls), 1)

                async with (
                    httpx.AsyncClient(
                        base_url=f"http://127.0.0.1:{port}",
                        headers={"Authorization": "Bearer bearer-secret"},
                        timeout=10.0,
                    ) as http,
                    streamable_http_client(
                        f"http://127.0.0.1:{port}/mcp", http_client=http
                    ) as (read, write),
                    ClientSession(
                        read, write, elicitation_callback=accept_elicit
                    ) as accepting_session,
                ):
                    await accepting_session.initialize()
                    accepted = await asyncio.wait_for(
                        accepting_session.call_tool(
                            "start_training",
                            {
                                "family": "krea2",
                                "values": values,
                                "image_folder": "alice",
                            },
                        ),
                        timeout=5.0,
                    )
                    self.assertTrue(accepted.structured_content["ok"])
                    self.assertEqual(len(yield_calls), 2)
            finally:
                server.should_exit = True
                thread.join(timeout=3)

    async def test_streamable_http_stateful_sse_progress(self) -> None:
        sse_http = httpx.AsyncClient(
            base_url="http://127.0.0.1:8081",
            transport=httpx.MockTransport(self._handler),
        )
        app = create_app(FizgigAPI(sse_http, "pw"), "bearer-secret", ["127.0.0.1:*"])
        seen: list[tuple[float, float | None, str | None]] = []

        async def on_progress(
            progress: float, total: float | None, message: str | None
        ) -> None:
            seen.append((progress, total, message))

        async with app.app.router.lifespan_context(app.app):  # type: ignore[attr-defined]
            transport = httpx.ASGITransport(app=app)
            async with (
                httpx.AsyncClient(
                    transport=transport,
                    base_url="http://127.0.0.1:8083",
                    headers={"Authorization": "Bearer bearer-secret"},
                ) as http,
                streamable_http_client(
                    "http://127.0.0.1:8083/mcp", http_client=http
                ) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                res = await session.call_tool(
                    "start_caption_job",
                    {
                        "dataset": "alice",
                        "preset": "character_lora_dual",
                        "wait": True,
                    },
                    progress_callback=on_progress,
                )
                self.assertFalse(res.is_error)
                self.assertEqual(res.structured_content["status"], "complete")
                self.assertTrue(any(p == 2.0 and t == 2.0 for p, t, _ in seen))


if __name__ == "__main__":
    unittest.main()
