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

    async def test_small_batches_publish_sidecars_gradually_before_job_finishes(self):
        for name in ("b.png", "c.png", "d.png", "e.png"):
            self.picture(name)
        batch2_gate = asyncio.Event()
        batch1_written_observed = asyncio.Event()
        calls = 0

        def respond(request: httpx.Request):
            nonlocal calls
            if request.url.path in {"/api/profiles", "/api/runtime"}:
                return httpx.Response(404)
            if request.url.path == "/api/unload":
                return httpx.Response(200, json={"state": "idle"})
            calls += 1
            payload = json.loads(request.content)
            prompt = payload["messages"][0]["content"][0]["text"]
            if prompt.startswith("Format"):
                idx = calls
                text = json.dumps({"short": f"cap {idx}", "taggy": f"tag {idx}"})
            else:
                text = f"obs {calls}"
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": text}, "finish_reason": "stop"}]
                },
            )

        @asynccontextmanager
        async def gated_daemon(job, registry, url):
            class _GateTransport(httpx.AsyncBaseTransport):
                async def handle_async_request(
                    self, request: httpx.Request
                ) -> httpx.Response:
                    nonlocal batch1_written_observed
                    if (
                        request.url.path == "/v1/chat/completions"
                        and calls >= 10
                        and not batch1_written_observed.is_set()
                    ):
                        # Wait until the test verifies Batch 1's .txt files are already on disk.
                        batch1_written_observed.set()
                        await batch2_gate.wait()
                    return respond(request)

            async with httpx.AsyncClient(
                base_url=url, transport=_GateTransport()
            ) as client:
                yield client

        with patch.object(self.jobs, "daemon", gated_daemon):
            job_id = self.jobs.start(
                StartJob(
                    folder="/datasets/images",
                    preset="full",
                    trigger="sky",
                    limit=0,
                    batch_size=2,
                    auto_apply_variant="short",
                )
            )["id"]
            await asyncio.wait_for(batch1_written_observed.wait(), timeout=5.0)
            mid_status = self.jobs.status(job_id)
            self.assertEqual(mid_status["status"], "running")
            self.assertEqual(mid_status["completed"], 2)
            self.assertEqual(mid_status["written"], 2)
            self.assertEqual(mid_status["batch_count"], 3)
            self.assertEqual(
                sorted(p.name for p in self.folder.glob("*.txt")), ["a.txt", "b.txt"]
            )
            batch2_gate.set()
            await self.finish()

        final_status = self.jobs.status(job_id)
        self.assertEqual(final_status["status"], "complete")
        self.assertEqual(final_status["completed"], 5)
        self.assertEqual(final_status["written"], 5)
        self.assertEqual(
            sorted(p.name for p in self.folder.glob("*.txt")),
            ["a.txt", "b.txt", "c.txt", "d.txt", "e.txt"],
        )

    async def test_resume_skips_completed_batches_and_recorded_witnesses(self):
        for name in ("b.png", "c.png", "d.png"):
            self.picture(name)
        seen_calls: list[tuple[str, str]] = []
        should_crash = True

        def respond(request: httpx.Request):
            if request.url.path in {"/api/profiles", "/api/runtime"}:
                return httpx.Response(404)
            if request.url.path == "/api/unload":
                return httpx.Response(200, json={"state": "idle"})
            payload = json.loads(request.content)
            model = payload["model"]
            prompt = payload["messages"][0]["content"][0]["text"]
            seen_calls.append((model, prompt))
            # Batch 1 uses 2 * 5 = 10 calls. Batch 2 finishes Witness 1 (2 calls on model 'a'),
            # then crashes the daemon on the first Witness 2 call (model 'b').
            if should_crash and model == "b" and len(seen_calls) > 10:
                return httpx.Response(500, json={"error": "simulated crash"})
            if prompt.startswith("Format"):
                text = '{"short":"short cap","taggy":"tag, cap"}'
            else:
                text = f"text-{model}-{len(seen_calls)}"
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": text}, "finish_reason": "stop"}]
                },
            )

        @asynccontextmanager
        async def crash_daemon(job, registry, url):
            async with httpx.AsyncClient(
                base_url=url, transport=httpx.MockTransport(respond)
            ) as client:
                yield client

        with patch.object(self.jobs, "daemon", crash_daemon):
            job_id = self.jobs.start(
                StartJob(
                    folder="/datasets/images",
                    preset="full",
                    trigger="sky",
                    limit=0,
                    batch_size=2,
                    auto_apply_variant="long",
                )
            )["id"]
            await self.finish()

            # Simulate server restart leaving the unfinished job interrupted
            with self.jobs.database() as db:
                db.execute("UPDATE jobs SET status='interrupted' WHERE id=?", (job_id,))

            # Batch 1 already wrote a.txt and b.txt before Batch 2 crashed.
            self.assertEqual(
                sorted(p.name for p in self.folder.glob("*.txt")), ["a.txt", "b.txt"]
            )
            pre_resume = self.jobs.status(job_id)
            self.assertEqual((pre_resume["completed"], pre_resume["written"]), (2, 2))

            seen_calls.clear()
            should_crash = False
            resumed = self.jobs.resume(job_id)
            self.assertEqual(resumed["status"], "running")
            await self.finish()

        final = self.jobs.status(job_id)
        self.assertEqual(final["status"], "complete")
        self.assertEqual(final["completed"], 4)
        self.assertEqual(final["written"], 4)
        self.assertEqual(
            sorted(p.name for p in self.folder.glob("*.txt")),
            ["a.txt", "b.txt", "c.txt", "d.txt"],
        )
        # Only Batch 2's remaining stages ran: zero Witness 1 ('a') calls and zero Batch 1 calls!
        # Expected models for c.png & d.png: Witness 2 ('b') x2, distill ('c') x2, validate ('d') x2, format ('e') x2.
        self.assertEqual(
            [m for m, _ in seen_calls], ["b", "b", "c", "c", "d", "d", "e", "e"]
        )

    async def test_zero_swap_dual_witness_then_streaming_heretic_writes_incrementally(
        self,
    ):
        from podling.domains.captioning.models import ResumeJob

        self.config.write_text(
            """presets:
  dual_heretic:
    label: Dual Heretic
    max_image_side: 224
    witnesses: [{model: w1, prompt: W1}, {model: w2, prompt: W2}]
    distill: {model: heretic, prompt: Distill}
    validate_image: {model: heretic, prompt: Validate}
    format_caption: {model: heretic, prompt: Format}
""",
            encoding="utf-8",
        )
        for name in ("b.png", "c.png", "d.png"):
            self.picture(name)

        call_models: list[str] = []
        unloaded: list[str] = []
        heretic_gate = asyncio.Event()
        two_written_seen = asyncio.Event()
        target_folder = self.folder

        @asynccontextmanager
        async def daemon(job, registry, url):
            class _Transport(httpx.AsyncBaseTransport):
                async def handle_async_request(
                    self, request: httpx.Request
                ) -> httpx.Response:
                    if request.url.path == "/api/profiles":
                        return httpx.Response(
                            200,
                            json={
                                "data": [
                                    {"id": "w1", "capabilities": ["text", "vision"]},
                                    {"id": "w2", "capabilities": ["text", "vision"]},
                                    {
                                        "id": "heretic",
                                        "capabilities": ["text", "vision"],
                                    },
                                ]
                            },
                        )
                    if request.url.path == "/api/runtime":
                        return httpx.Response(
                            200, json={"state": "ready", "max_loaded_models": 2}
                        )
                    if request.url.path == "/api/unload":
                        unloaded.append(json.loads(request.content)["profile"])
                        return httpx.Response(200, json={"state": "idle"})

                    payload = json.loads(request.content)
                    model = payload["model"]
                    prompt = payload["messages"][0]["content"][0]["text"]
                    call_models.append(model)
                    if prompt.startswith("Format"):
                        if (
                            len(list(target_folder.glob("*.txt"))) >= 2
                            and not two_written_seen.is_set()
                        ):
                            # Wait for test to observe 2 .txt files already on disk mid-run.
                            two_written_seen.set()
                            await heretic_gate.wait()
                        text = '{"short":"s","taggy":"t"}'
                    else:
                        text = f"ok-{model}"
                    return httpx.Response(
                        200,
                        json={
                            "choices": [
                                {"message": {"content": text}, "finish_reason": "stop"}
                            ]
                        },
                    )

            async with httpx.AsyncClient(
                base_url=url, transport=_Transport()
            ) as client:
                yield client

        with patch.object(self.jobs, "daemon", daemon):
            job_id = self.jobs.start(
                StartJob(
                    folder="/datasets/images",
                    preset="dual_heretic",
                    trigger="sky",
                    limit=0,
                    batch_size=0,
                    parallel_requests=2,
                    auto_apply_variant="long",
                )
            )["id"]
            await asyncio.wait_for(two_written_seen.wait(), timeout=5.0)
            # Witnesses unloaded before heretic ran; 2 .txt files already written on disk!
            self.assertIn("w1", unloaded)
            self.assertIn("w2", unloaded)
            self.assertGreaterEqual(len(list(self.folder.glob("*.txt"))), 2)
            heretic_gate.set()
            await self.finish()

        # Zero model thrashing: all witness calls happened strictly before first heretic call.
        first_heretic = call_models.index("heretic")
        self.assertEqual(set(call_models[:first_heretic]), {"w1", "w2"})
        self.assertEqual(set(call_models[first_heretic:]), {"heretic"})
        self.assertEqual(self.jobs.status(job_id)["written"], 4)
        self.assertEqual(
            sorted(p.name for p in self.folder.glob("*.txt")),
            ["a.txt", "b.txt", "c.txt", "d.txt"],
        )

        # Resume upgrade smoke: mark an image unfinished with one pre-saved witness slot
        # and confirm ResumeJob(auto_apply_variant="long") skips that recorded slot.
        with self.jobs.database() as db:
            db.execute(
                "INSERT INTO jobs (id, folder, preset, trigger, status, stage, total, "
                "batch_size, parallel_requests, auto_apply_variant, batch_index, batch_count, written, skipped) "
                "VALUES ('slot-resume', 'images', 'dual_heretic', 'sky', 'interrupted', 'Witnesses', 1, 0, 1, NULL, 1, 1, 0, 0)"
            )
            (self.folder / "e.png").write_bytes((self.folder / "a.png").read_bytes())
            from podling.domains.captioning.images import source_stamp

            db.execute(
                "INSERT INTO images (job, name, stamp, evidence, long, completed) "
                "VALUES ('slot-resume', 'e.png', ?, ?, 'saved-w1', 0)",
                (source_stamp(self.folder / "e.png"), json.dumps(["saved-w1", None])),
            )

        call_models.clear()
        with patch.object(self.jobs, "daemon", daemon):
            self.jobs.resume(
                "slot-resume",
                ResumeJob(parallel_requests=2, auto_apply_variant="long"),
            )
            await self.finish()

        # w1 was already saved in slot 0 so only w2 + heretic ran!
        self.assertNotIn("w1", call_models)
        self.assertIn("w2", call_models)
        self.assertEqual(call_models.count("heretic"), 3)
        self.assertTrue((self.folder / "e.txt").exists())
