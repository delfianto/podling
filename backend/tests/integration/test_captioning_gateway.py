"""End-to-end ASGI integration tests for captioning routes with real CaptionJobs."""

from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import httpx2 as httpx
from PIL import Image
from starlette.testclient import TestClient

from podling.api.app import create_webui_app
from podling.domains.captioning.service import CaptionJobs


class CaptioningGatewayIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dataset_root = self.root / "datasets"
        self.folder = self.dataset_root / "shots"
        self.folder.mkdir(parents=True)
        Image.new("RGB", (20, 20), "purple").save(self.folder / "one.png")
        (self.root / "dist").mkdir()
        (self.root / "dist" / "index.html").write_text(
            "<html></html>", encoding="utf-8"
        )
        self.catalog = self.root / "models.json"
        self.catalog.write_text(
            json.dumps({"version": 1, "active": [], "bundles": {}}), encoding="utf-8"
        )
        self.config = self.root / "presets.yaml"
        self.config.write_text(
            "presets:\n"
            "  full:\n"
            "    label: Full\n"
            "    witnesses: [{model: vlm, prompt: Observe}]\n"
            "    format_caption: {model: vlm, prompt: Format}\n",
            encoding="utf-8",
        )
        self.jobs = CaptionJobs(
            self.config,
            self.dataset_root,
            self.root / "state",
            caption_url="http://fixture.invalid",
        )

        @asynccontextmanager
        async def mock_daemon(_job: str, _registry: Path | None, url: str):
            def respond(req: httpx.Request) -> httpx.Response:
                if req.url.path in {"/api/profiles", "/api/runtime"}:
                    return httpx.Response(404)
                if req.url.path == "/api/unload":
                    return httpx.Response(200, json={"state": "idle"})
                body = json.loads(req.content)
                prompt = body["messages"][0]["content"][0]["text"]
                text = (
                    '{"short":"purple square","taggy":"purple, square"}'
                    if prompt.startswith("Format")
                    else "A vivid purple square."
                )
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {"message": {"content": text}, "finish_reason": "stop"}
                        ]
                    },
                )

            async with httpx.AsyncClient(
                base_url=url, transport=httpx.MockTransport(respond)
            ) as client:
                yield client

        self.enterContext(patch.object(self.jobs, "daemon", mock_daemon))

        def upstream(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/api/state":
                if req.headers.get("cookie") == "auth=bad":
                    return httpx.Response(401, json={"error": "no session"})
                return httpx.Response(200, json={"family": "sdxl"})
            if req.url.path == "/":
                return httpx.Response(
                    200, text='<meta name="fizgig-token" content="csrf-ok">'
                )
            return httpx.Response(404)

        http = httpx.AsyncClient(
            base_url="http://fixture.invalid",
            transport=httpx.MockTransport(upstream),
        )
        app = create_webui_app(
            http,
            self.root / "dist",
            self.catalog,
            caption_jobs=self.jobs,
        )
        self.client = self.enterContext(TestClient(app))
        self.headers = {"X-Fizgig-Token": "csrf-ok"}

    def test_full_options_latest_start_status_apply_and_error_guards(self) -> None:
        # Options and empty latest
        opts = self.client.get("/api/dataset-captioner/options")
        self.assertEqual(opts.status_code, 200)
        self.assertEqual(
            opts.json()["presets"][0]["variants"], ["long", "short", "taggy"]
        )

        latest = self.client.get(
            "/api/dataset-captioner/latest", params={"folder": "/datasets/shots"}
        )
        self.assertEqual(latest.status_code, 200)
        self.assertIsNone(latest.json()["job"])

        # Auth, CSRF, Content-Type, 8192-byte cap, and strict 422 guards
        self.assertEqual(
            self.client.get(
                "/api/dataset-captioner/options", headers={"Cookie": "auth=bad"}
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/dataset-captioner/start",
                headers={"X-Fizgig-Token": "wrong"},
                json={"folder": "shots", "preset": "full"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/dataset-captioner/start",
                headers={**self.headers, "Content-Type": "text/plain"},
                content="{}",
            ).status_code,
            415,
        )
        exact_8192 = json.dumps({"folder": "shots", "preset": "full"}).ljust(8192)
        self.assertEqual(len(exact_8192.encode("utf-8")), 8192)
        self.assertEqual(
            self.client.post(
                "/api/dataset-captioner/start",
                headers={**self.headers, "Content-Type": "application/json"},
                content=exact_8192 + " ",
            ).status_code,
            413,
        )
        self.assertEqual(
            self.client.post(
                "/api/dataset-captioner/start",
                headers=self.headers,
                json={"folder": "shots", "preset": "full", "limit": True},
            ).status_code,
            422,
        )

        # Start with exact 8,192-byte JSON body succeeds (202) and does not create sidecars
        start = self.client.post(
            "/api/dataset-captioner/start",
            headers={**self.headers, "Content-Type": "application/json"},
            content=exact_8192,
        )
        self.assertEqual(start.status_code, 202)
        job_id = start.json()["id"]

        # Poll until complete; verify zero sidecars exist before explicit apply
        status_data = {}
        for _ in range(50):
            resp = self.client.get(f"/api/dataset-captioner/{job_id}/status")
            self.assertEqual(resp.status_code, 200)
            status_data = resp.json()
            if status_data["status"] == "complete":
                break
        self.assertEqual(status_data["status"], "complete")
        self.assertEqual(status_data["generated"], 1)
        self.assertFalse((self.folder / "one.txt").exists())

        # Cancel after completion returns 409
        self.assertEqual(
            self.client.post(
                f"/api/dataset-captioner/{job_id}/cancel",
                headers=self.headers,
                json={},
            ).status_code,
            409,
        )

        # Latest now returns this job
        self.assertEqual(
            self.client.get(
                "/api/dataset-captioner/latest", params={"folder": "shots"}
            ).json()["job"]["id"],
            job_id,
        )

        # Explicit apply creates sidecar once and skips on repeat
        applied = self.client.post(
            f"/api/dataset-captioner/{job_id}/apply",
            headers=self.headers,
            json={"variant": "short"},
        )
        self.assertEqual(applied.status_code, 200)
        self.assertEqual(applied.json(), {"written": 1, "skipped": 0})
        self.assertEqual(
            (self.folder / "one.txt").read_text(encoding="utf-8"),
            "shots, purple square\n",
        )
        repeated = self.client.post(
            f"/api/dataset-captioner/{job_id}/apply",
            headers=self.headers,
            json={"variant": "taggy"},
        )
        self.assertEqual(repeated.json(), {"written": 0, "skipped": 1})

    def test_caption_events_sse_streams_status_without_polling(self) -> None:
        self.assertEqual(
            self.client.get("/api/v1/captioning/jobs/missing/events").status_code, 404
        )
        start = self.client.post(
            "/api/v1/captioning/jobs",
            headers=self.headers,
            json={"folder": "shots", "preset": "full"},
        )
        self.assertEqual(start.status_code, 202)
        job_id = start.json()["id"]
        with self.client.stream(
            "GET", f"/api/v1/captioning/jobs/{job_id}/events"
        ) as resp:
            self.assertEqual(resp.status_code, 200)
            self.assertIn("text/event-stream", resp.headers.get("content-type", ""))
            frames = [
                json.loads(line[5:].strip())
                for line in resp.iter_lines()
                if line.startswith("data:")
            ]
        self.assertGreaterEqual(len(frames), 1)
        self.assertEqual(frames[-1]["status"], "complete")
        self.assertEqual(frames[-1]["generated"], 1)
