"""Tests verifying manual MCP set_caption/get_caption stay separate from batch publish."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2 as httpx
from mcp import Client
from PIL import Image

from podling.domains.captioning.images import source_stamp
from podling.domains.captioning.publishing import publish_job_captions
from podling.domains.captioning.repository import CaptionRepository
from podling.integrations.fizgig.client import FizgigAPI
from podling.mcp.server import create_server


class ManualCaptionSeparationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dataset = self.root / "subject"
        self.dataset.mkdir()
        env = patch.dict(os.environ, {"FIZGIG_DATASETS_ROOT": str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        self.http = httpx.AsyncClient(
            base_url="http://127.0.0.1:8081",
            transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
        )
        self.api = FizgigAPI(self.http, "super-secret-pw")

    async def asyncTearDown(self) -> None:
        await self.http.aclose()

    async def test_exact_65536_byte_ascii_and_utf8_boundaries_and_get_redaction(
        self,
    ) -> None:
        (self.dataset / "a.png").touch()
        target = self.dataset / "a.txt"
        args = {"dataset": "subject", "image": "a.png"}
        ascii_max = "a" * 65536
        utf8_max = "é" * 32768

        async with Client(create_server(self.api)) as client:
            ok_ascii = await client.call_tool(
                "set_caption", dict(args, caption=ascii_max)
            )
            self.assertFalse(ok_ascii.is_error)
            self.assertEqual(target.read_bytes(), ascii_max.encode("utf-8"))

            over_ascii = await client.call_tool(
                "set_caption", dict(args, caption=ascii_max + "x")
            )
            self.assertTrue(over_ascii.is_error)
            self.assertEqual(target.read_bytes(), ascii_max.encode("utf-8"))

            ok_utf8 = await client.call_tool(
                "set_caption", dict(args, caption=utf8_max)
            )
            self.assertFalse(ok_utf8.is_error)
            self.assertEqual(target.read_bytes(), utf8_max.encode("utf-8"))

            over_utf8 = await client.call_tool(
                "set_caption", dict(args, caption=utf8_max + "!")
            )
            self.assertTrue(over_utf8.is_error)
            self.assertEqual(target.read_bytes(), utf8_max.encode("utf-8"))

            # Read size cap rejects oversized file; secret is redacted on valid read.
            target.write_bytes(b"z" * 65537)
            too_big_read = await client.call_tool("get_caption", args)
            self.assertTrue(too_big_read.is_error)

            target.write_text("prefix super-secret-pw suffix", encoding="utf-8")
            read_ok = await client.call_tool("get_caption", args)
            self.assertFalse(read_ok.is_error)
            self.assertNotIn("super-secret-pw", read_ok.structured_content["caption"])
            self.assertIn("prefix", read_ok.structured_content["caption"])

    async def test_refuses_valid_and_broken_caption_symlinks_and_cleans_temp(
        self,
    ) -> None:
        outside = self.root / "outside.txt"
        outside.write_text("untouched", encoding="utf-8")
        (self.dataset / "sym.png").touch()
        (self.dataset / "sym.txt").symlink_to(outside)
        (self.dataset / "broken.png").touch()
        (self.dataset / "broken.txt").symlink_to(self.root / "missing.txt")

        async with Client(create_server(self.api)) as client:
            for image in ("sym.png", "broken.png"):
                with self.subTest(image=image):
                    res = await client.call_tool(
                        "set_caption",
                        {"dataset": "subject", "image": image, "caption": "hijack"},
                    )
                    self.assertTrue(res.is_error)
        self.assertEqual(outside.read_text(encoding="utf-8"), "untouched")
        self.assertFalse(list(self.dataset.glob(".caption-*")))

        # Confirm atomic replacement contrasts with batch publish no-clobber
        img = self.dataset / "regular.png"
        Image.new("RGB", (8, 8), "green").save(img)
        repo = CaptionRepository(self.root / "state")
        repo.create_job(
            "j1", "subject", "direct", "", [("regular.png", source_stamp(img))]
        )
        repo.record_witness("j1", "regular.png", ["batch caption"])
        repo.finish_job("j1", "complete")
        sidecar = self.dataset / "regular.txt"
        sidecar.write_text("manual original", encoding="utf-8")

        self.assertEqual(
            publish_job_captions(
                repo=repo, dataset_root=self.root, job_id="j1", variant="long"
            ),
            {"written": 0, "skipped": 1},
        )
        self.assertEqual(sidecar.read_text(encoding="utf-8"), "manual original")

        async with Client(create_server(self.api)) as client:
            replaced = await client.call_tool(
                "set_caption",
                {
                    "dataset": "subject",
                    "image": "regular.png",
                    "caption": "manual updated",
                },
            )
            self.assertFalse(replaced.is_error)
        self.assertEqual(sidecar.read_text(encoding="utf-8"), "manual updated")
