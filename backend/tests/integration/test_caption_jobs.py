"""Caption jobs check source identity and publish sidecars only on apply."""

import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2 as httpx
import yaml
from PIL import Image

from fizgig_local.catalog import Catalog
from fizgig_mcp.caption_jobs import CaptionJobError, CaptionJobs, StartJob


class FixtureJobs(CaptionJobs):
    @asynccontextmanager
    async def daemon(self, job: str, registry: Path | None, url: str):
        def respond(request: httpx.Request):
            import json

            if request.url.path in {"/api/profiles", "/api/runtime"}:
                return httpx.Response(404)
            if request.url.path == "/api/unload":
                return httpx.Response(200, json={"state": "idle"})
            payload = json.loads(request.content)
            prompt = payload["messages"][0]["content"][0]["text"]
            if prompt.startswith("Format"):
                caption = '{"short":"A red square.","taggy":"red, square"}'
            else:
                caption = "A red square on white."
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": caption}, "finish_reason": "stop"}
                    ]
                },
            )

        async with httpx.AsyncClient(
            base_url=url, transport=httpx.MockTransport(respond)
        ) as client:
            yield client


class CaptionJobTests(unittest.IsolatedAsyncioTestCase):
    async def test_validated_job_preserves_existing_and_colliding_sidecars(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "source"
            folder.mkdir()
            for name in (
                "keep.png",
                "collision.png",
                "collision.jpg",
                "existing.png",
                "changed.png",
            ):
                Image.new("RGB", (16, 16), "red").save(folder / name)
            (folder / "existing.txt").write_text("manual edit")
            (root / "daemon.yaml").write_text(
                "listen: 127.0.0.1:8094\nprofiles: {fixture: {}}\n"
            )
            config = root / "presets.yaml"
            config.write_text(
                "registry: daemon.yaml\npresets:\n  validated:\n    label: Validated\n"
                "    witnesses: [{model: fixture, prompt: Observe}]\n"
                "    validate_image: {model: fixture, prompt: Verify}\n"
                "    format_caption: {model: fixture, prompt: Format}\n"
            )

            jobs = FixtureJobs(config, root, root / "state")
            with self.assertRaises(CaptionJobError):
                jobs.start(StartJob(folder="/datasets/../", preset="validated"))
            started = jobs.start(
                StartJob(folder="/datasets/source", preset="validated", trigger="token")
            )
            with self.assertRaises(CaptionJobError):
                jobs.start(StartJob(folder="/datasets/source", preset="validated"))
            self.assertIsNotNone(jobs.task)
            assert jobs.task is not None
            await jobs.task

            job_id = started["id"]
            status = jobs.status(job_id)
            self.assertEqual((status["status"], status["generated"]), ("complete", 2))
            self.assertFalse((folder / "keep.txt").exists())
            Image.new("RGB", (20, 20), "blue").save(folder / "changed.png")
            self.assertEqual(jobs.apply(job_id, "short"), {"written": 1, "skipped": 1})
            self.assertEqual(
                (folder / "keep.txt").read_text(), "token, A red square.\n"
            )
            self.assertEqual((folder / "existing.txt").read_text(), "manual edit")
            self.assertFalse((folder / "collision.txt").exists())
            self.assertEqual(jobs.apply(job_id, "taggy"), {"written": 0, "skipped": 2})

    def test_remote_caption_url_allows_presets_without_registry(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / "presets.yaml"
            config.write_text(
                "presets:\n  direct:\n    label: Direct\n"
                "    witnesses: [{model: remote-vlm, prompt: Observe}]\n"
            )
            jobs = CaptionJobs(
                config,
                root,
                root / "state",
                caption_url="http://llama-captioner:8094/",
            )
            settings, registry, url = jobs.settings()
            self.assertIsNone(registry)
            self.assertEqual(url, "http://llama-captioner:8094")
            self.assertIn("direct", settings.presets)

    def test_shipped_config_fixtures_parse_without_daemon_launch(self):
        repo_root = next(
            parent
            for parent in Path(__file__).resolve().parents
            if (parent / "config" / "captioning" / "presets.yaml").is_file()
        )
        caption_dir = repo_root / "config" / "captioning"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            jobs = CaptionJobs(
                caption_dir / "presets.yaml",
                root / "datasets",
                root / "state",
            )
            options = jobs.options()
            settings, registry, url = jobs.settings()
            self.assertEqual(registry, (caption_dir / "daemon.yaml").resolve())
            self.assertEqual(url, "http://127.0.0.1:8090")
            self.assertEqual(
                options["presets"],
                [
                    {
                        "id": "joycaption",
                        "label": settings.presets["joycaption"].label,
                        "variants": ["long"],
                    },
                    {
                        "id": "caprl",
                        "label": settings.presets["caprl"].label,
                        "variants": ["long"],
                    },
                    {
                        "id": "opencaption",
                        "label": settings.presets["opencaption"].label,
                        "variants": ["long"],
                    },
                    {
                        "id": "toriigate",
                        "label": settings.presets["toriigate"].label,
                        "variants": ["long"],
                    },
                    {
                        "id": "qwen3vl_formatted",
                        "label": settings.presets["qwen3vl_formatted"].label,
                        "variants": ["long", "short", "taggy"],
                    },
                    {
                        "id": "validated_dual",
                        "label": settings.presets["validated_dual"].label,
                        "variants": ["long", "short", "taggy"],
                    },
                ],
            )
            assert registry is not None
            raw_registry = yaml.safe_load(registry.read_text(encoding="utf-8"))
            self.assertEqual(raw_registry["max_loaded_models"], 2)
            self.assertEqual(len(raw_registry["profiles"]), 6)
            for profile in raw_registry["profiles"].values():
                profile_path = (registry.parent / profile["config"]).resolve()
                self.assertTrue(profile_path.is_file())
                profile_cfg = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
                self.assertIn("paths", profile_cfg)
                self.assertIn("inference", profile_cfg)
            self.assertIsNone(jobs.task)

        catalog = Catalog(repo_root / "config" / "examples" / "models.json")
        self.assertEqual(catalog.config["version"], 1)
        self.assertIsInstance(catalog.bundles, dict)
