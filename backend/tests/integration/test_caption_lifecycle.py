"""Exercise the real job database, images, model protocol and publish step offline."""

import asyncio
import base64
import io
import json
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import httpx2 as httpx
from PIL import Image

from fizgig_mcp.caption_jobs import CaptionJobError, CaptionJobs, StartJob


class CaptionLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "images"
        self.folder.mkdir()
        self.config = self.root / "config.yml"
        self.config.write_text("""presets:
  simple:
    label: Direct
    witnesses: [{model: eye, prompt: Describe}]
  full:
    label: Multi-stage
    max_image_side: 224
    witnesses: [{model: a, prompt: Observe}, {model: b, prompt: Inspect}]
    distill: {model: c, prompt: Combine}
    validate_image: {model: d, prompt: Check}
    format_caption: {model: e, prompt: Format}
""")
        self.jobs = CaptionJobs(
            self.config,
            self.root,
            self.root / "state",
            caption_url="http://fixture.invalid",
        )
        self.addAsyncCleanup(self.jobs.close)
        self.messages = []
        self.answers = []

        def respond(request: httpx.Request):
            if request.url.path in {"/api/profiles", "/api/runtime"}:
                return httpx.Response(404)
            if request.url.path == "/api/unload":
                return httpx.Response(200, json={"state": "idle"})
            self.assertEqual(request.url.path, "/v1/chat/completions")
            self.messages.append(json.loads(request.content))
            answer = self.answers.pop(0)
            if isinstance(answer, str):
                answer = {"message": {"content": answer}, "finish_reason": "stop"}
            return httpx.Response(200, json={"choices": [answer]})

        @asynccontextmanager
        async def daemon(job, registry, url):
            async with httpx.AsyncClient(
                base_url=url, transport=httpx.MockTransport(respond)
            ) as client:
                yield client

        self.enterContext(patch.object(self.jobs, "daemon", daemon))
        self.picture("a.png")

    def picture(self, name):
        Image.new("RGB", (640, 320), "blue").save(self.folder / name)

    def start(self, preset="simple", limit=0):
        return self.jobs.start(
            StartJob(
                folder="/datasets/images", preset=preset, trigger="  sky  ", limit=limit
            )
        )["id"]

    async def finish(self):
        task = self.jobs.task
        assert task is not None
        await task

    async def test_witnesses_see_original_and_only_validated_text_reaches_formatter(
        self,
    ):
        self.answers = [
            "blue",
            "café",
            "draft",
            "checked",
            '{"short":"sky, blue","taggy":"day, blue"}',
        ]
        job = self.start("full")
        await self.finish()
        self.assertEqual([m["model"] for m in self.messages], list("abcde"))
        content = [m["messages"][0]["content"] for m in self.messages]
        self.assertEqual([len(parts) for parts in content], [2, 2, 1, 2, 1])
        for i in (0, 1, 3):
            data = content[i][1]["image_url"]["url"].split(",")[1]
            with Image.open(io.BytesIO(base64.b64decode(data))) as image:
                self.assertEqual((image.format, image.size), ("JPEG", (224, 112)))
        contexts = [json.loads(c[0]["text"].split("\n\n")[1]) for c in content[2:]]
        self.assertEqual(
            contexts,
            [
                {"observations": ["blue", "café"]},
                {"observations": ["blue", "café"], "draft": "draft"},
                {"caption": "checked"},
            ],
        )
        self.assertEqual(self.jobs.latest("images"), self.jobs.status(job))
        self.assertEqual(self.jobs.apply(job, "short"), {"written": 1, "skipped": 0})
        self.assertEqual((self.folder / "a.txt").read_text(), "sky, blue\n")

    async def test_failed_formatter_never_publishes_intermediate_draft(self):
        self.picture("b.png")
        self.answers = ["a", "b"] * 4 + [
            '{"short":"  ","taggy":"a"}',
            '{"short":"B","taggy":"b"}',
        ]
        job = self.start("full")
        await self.finish()
        result = self.jobs.status(job)
        self.assertEqual(
            (result["generated"], result["failed"], result["status"]),
            (1, 1, "complete"),
        )
        self.assertEqual(self.jobs.apply(job, "long"), {"written": 1, "skipped": 0})
        self.assertFalse((self.folder / "a.txt").exists())
        self.assertEqual((self.folder / "b.txt").read_text(), "sky, b\n")

    async def test_malformed_and_truncated_results_are_isolated_per_image(self):
        self.picture("b.png")
        self.picture("c.png")
        self.answers = [
            {"message": None},
            {"finish_reason": "length", "message": {"content": "partial"}},
            "ok",
        ]
        job = self.start()
        await self.finish()
        result = self.jobs.status(job)
        self.assertEqual((result["failed"], result["generated"]), (2, 1))
        self.jobs.apply(job, "long")
        self.assertEqual([p.name for p in self.folder.glob("*.txt")], ["c.txt"])

    async def test_all_failed_job_is_terminal_and_cannot_apply(self):
        (self.folder / "a.png").write_bytes(b"bad image")
        job = self.start()
        await self.finish()
        self.assertEqual(self.jobs.status(job)["status"], "failed")
        self.assertFalse(self.messages)
        with self.assertRaises(CaptionJobError) as exc:
            self.jobs.apply(job, "long")
        self.assertEqual(exc.exception.status, 409)

    async def test_apply_rechecks_manual_edits_collisions_and_deletions(self):
        for name in ["b.png", "c.jpg", "d.png", "e.jpg", ".hidden.png"]:
            self.picture(name)
        self.answers = ["one", "two", "three", "four"]
        job = self.start(limit=4)
        await self.finish()
        self.picture("A.jpg")
        (self.folder / "b.txt").write_text("manual")
        (self.folder / "c.jpg").unlink()
        self.assertEqual(self.jobs.apply(job, "short"), {"written": 0, "skipped": 4})
        self.assertEqual(self.jobs.apply(job, "long"), {"written": 1, "skipped": 3})
        self.assertEqual(
            {p.name: p.read_text() for p in self.folder.glob("*.txt")},
            {"b.txt": "manual", "d.txt": "sky, four\n"},
        )

    async def test_close_immediately_after_start_leaves_no_phantom_running_job(self):
        job = self.start()
        await self.jobs.close()
        self.assertEqual(self.jobs.status(job)["status"], "cancelled")
        self.assertIsNone(self.jobs.active_job)

    async def test_cancel_then_restart_only_recovers_unfinished_jobs(self):
        job = self.start()
        self.jobs.cancel(job)
        with self.assertRaises(asyncio.CancelledError):
            await self.finish()
        with self.assertRaises(CaptionJobError):
            self.jobs.cancel(job)
        self.assertEqual(self.jobs.status(job)["status"], "cancelled")
        with self.jobs.database() as db:
            db.execute(
                "INSERT INTO jobs (id,folder,status) VALUES ('unfinished','images','running')"
            )
        self.jobs.recover()
        self.assertEqual(self.jobs.status(job)["status"], "cancelled")
        self.assertEqual(self.jobs.status("unfinished")["status"], "interrupted")
        self.assertEqual((self.jobs.latest("images") or {})["id"], "unfinished")
        self.assertFalse(list(self.folder.glob("*.txt")))
