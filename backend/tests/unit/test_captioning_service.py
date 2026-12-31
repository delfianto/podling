"""Unit tests for CaptionJobs lifecycle orchestration and daemon integration."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import httpx2 as httpx
from PIL import Image

from podling.domains.captioning.models import CaptionJobError, StartJob
from podling.domains.captioning.service import CaptionJobs


class CaptionServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "batch"
        self.folder.mkdir()
        self.config = self.root / "presets.yaml"
        self.config.write_text(
            "presets:\n"
            "  direct:\n"
            "    label: Direct\n"
            "    witnesses: [{model: vlm, prompt: Observe}]\n",
            encoding="utf-8",
        )
        self.jobs = CaptionJobs(
            self.config,
            self.root,
            self.root / "state",
            caption_url="http://fixture.invalid",
        )
        self.addAsyncCleanup(self.jobs.close)

    def _png(self, name: str, corrupt: bool = False) -> None:
        path = self.folder / name
        if corrupt:
            path.write_bytes(b"corrupt")
        else:
            Image.new("RGB", (16, 16), "blue").save(path)

    async def test_simultaneous_start_rejected_and_active_job_cleared_on_finish(
        self,
    ) -> None:
        self._png("a.png")
        gate = asyncio.Event()
        unloaded: list[str] = []

        @asynccontextmanager
        async def slow_daemon(_job: str, _registry: Path | None, url: str):
            async def respond(req: httpx.Request) -> httpx.Response:
                if req.url.path == "/api/profiles":
                    return httpx.Response(
                        200,
                        json={
                            "data": [{"id": "vlm", "capabilities": ["text", "vision"]}]
                        },
                    )
                if req.url.path == "/api/runtime":
                    return httpx.Response(
                        200, json={"state": "idle", "max_loaded_models": 1}
                    )
                if req.url.path == "/api/unload":
                    unloaded.append(json.loads(req.content)["profile"])
                    return httpx.Response(200, json={"state": "idle"})
                await gate.wait()
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {"message": {"content": "done"}, "finish_reason": "stop"}
                        ]
                    },
                )

            async with httpx.AsyncClient(
                base_url=url, transport=httpx.MockTransport(respond)
            ) as client:
                yield client

        with patch.object(self.jobs, "daemon", slow_daemon):
            first = self.jobs.start(StartJob(folder="/datasets/batch", preset="direct"))
            with self.assertRaises(CaptionJobError) as exc:
                self.jobs.start(StartJob(folder="/datasets/batch", preset="direct"))
            self.assertEqual(exc.exception.status, 409)
            gate.set()
            assert self.jobs.task is not None
            await self.jobs.task

        self.assertIsNone(self.jobs.active_job)
        self.assertEqual(self.jobs.status(first["id"])["status"], "complete")
        self.assertEqual(unloaded, ["vlm"])

    async def test_immediate_cancel_and_close_leave_no_active_job_and_unload(
        self,
    ) -> None:
        self._png("a.png")
        unloaded: list[str] = []

        @asynccontextmanager
        async def idle_daemon(_job: str, _registry: Path | None, url: str):
            gate = asyncio.Event()

            async def respond(req: httpx.Request) -> httpx.Response:
                if req.url.path in {"/api/profiles", "/api/runtime"}:
                    return httpx.Response(404)
                if req.url.path == "/api/unload":
                    unloaded.append(json.loads(req.content)["profile"])
                    return httpx.Response(200, json={"state": "idle"})
                await gate.wait()
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {"message": {"content": "ok"}, "finish_reason": "stop"}
                        ]
                    },
                )

            async with httpx.AsyncClient(
                base_url=url,
                transport=httpx.MockTransport(respond),
            ) as client:
                yield client

        with patch.object(self.jobs, "daemon", idle_daemon):
            started = self.jobs.start(
                StartJob(folder="/datasets/batch", preset="direct")
            )
            self.jobs.cancel(started["id"])
            assert self.jobs.task is not None
            with self.assertRaises(asyncio.CancelledError):
                await self.jobs.task
            self.assertEqual(self.jobs.status(started["id"])["status"], "cancelled")
            self.assertIsNone(self.jobs.active_job)
            self.assertEqual(unloaded, ["vlm"])

            second = self.jobs.start(
                StartJob(folder="/datasets/batch", preset="direct")
            )
            await self.jobs.close()
            self.assertEqual(self.jobs.status(second["id"])["status"], "cancelled")
            self.assertIsNone(self.jobs.active_job)
            self.assertEqual(unloaded, ["vlm", "vlm"])

    async def test_remote_profile_preflight_fails_job_and_unloads(self) -> None:
        self._png("a.png")
        unloaded: list[str] = []

        @asynccontextmanager
        async def bad_profile_daemon(_job: str, _registry: Path | None, url: str):
            def respond(req: httpx.Request) -> httpx.Response:
                if req.url.path == "/api/profiles":
                    return httpx.Response(
                        200,
                        json={"data": [{"id": "vlm", "capabilities": ["text"]}]},
                    )
                if req.url.path == "/api/unload":
                    unloaded.append(json.loads(req.content)["profile"])
                    return httpx.Response(200, json={"state": "idle"})
                return httpx.Response(500)

            async with httpx.AsyncClient(
                base_url=url, transport=httpx.MockTransport(respond)
            ) as client:
                yield client

        with patch.object(self.jobs, "daemon", bad_profile_daemon):
            job = self.jobs.start(StartJob(folder="/datasets/batch", preset="direct"))
            assert self.jobs.task is not None
            await self.jobs.task

        status = self.jobs.status(job["id"])
        self.assertEqual(status["status"], "failed")
        self.assertIn("vision", status["failure"])
        self.assertEqual(unloaded, ["vlm"])

    async def test_terminal_failed_vs_partial_complete_and_recover(self) -> None:
        self._png("bad.png", corrupt=True)

        @asynccontextmanager
        async def ok_daemon(_job: str, _registry: Path | None, url: str):
            def respond(req: httpx.Request) -> httpx.Response:
                if req.url.path in {"/api/profiles", "/api/runtime"}:
                    return httpx.Response(404)
                if req.url.path == "/api/unload":
                    return httpx.Response(200, json={"state": "idle"})
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {"message": {"content": "ok"}, "finish_reason": "stop"}
                        ]
                    },
                )

            async with httpx.AsyncClient(
                base_url=url,
                transport=httpx.MockTransport(respond),
            ) as client:
                yield client

        with patch.object(self.jobs, "daemon", ok_daemon):
            fail_job = self.jobs.start(
                StartJob(folder="/datasets/batch", preset="direct")
            )
            assert self.jobs.task is not None
            await self.jobs.task
            self.assertEqual(self.jobs.status(fail_job["id"])["status"], "failed")

            self._png("good.png")
            partial = self.jobs.start(
                StartJob(folder="/datasets/batch", preset="direct")
            )
            assert self.jobs.task is not None
            await self.jobs.task
            status = self.jobs.status(partial["id"])
            self.assertEqual(
                (status["status"], status["generated"], status["failed"]),
                ("complete", 1, 1),
            )

        with self.jobs.database() as db:
            db.execute(
                "INSERT INTO jobs (id, folder, status) VALUES ('stale', 'batch', 'running')"
            )
        self.jobs.recover()
        self.assertEqual(self.jobs.status("stale")["status"], "interrupted")
        self.assertEqual(self.jobs.status(partial["id"])["status"], "complete")
