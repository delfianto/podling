"""Hermetic integration tests for fast parallel batch image prep REST & SSE endpoints."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import httpx2 as httpx
from PIL import Image
from starlette.testclient import TestClient

from podling.api.app import create_webui_app
from podling.domains.prep import BatchPrepJobs


class BatchPrepIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.datasets = self.root / "datasets"
        self.originals = self.root / "originals"
        self.dist = self.root / "dist"
        self.dist.mkdir()
        (self.dist / "index.html").write_text("<html></html>", encoding="utf-8")
        self.catalog = self.root / "models.json"
        self.catalog.write_text(
            json.dumps({"version": 1, "active": [], "bundles": []}), encoding="utf-8"
        )

        for ds_name in ("alpha", "beta"):
            d = self.datasets / ds_name
            d.mkdir(parents=True)
            img = Image.new("RGB", (640, 640), (120, 140, 180))
            img.save(d / "001.jpg", format="JPEG")
            img.save(d / "002.jpg", format="JPEG")

        self.auth_status = 200

        def upstream_handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                self.auth_status, json={"ok": self.auth_status == 200}
            )

        upstream = httpx.AsyncClient(
            base_url="http://fixture.invalid",
            transport=httpx.MockTransport(upstream_handler),
        )
        self.prep_jobs = BatchPrepJobs(
            datasets_root=self.datasets,
            detector_path=self.root / "missing-detector.onnx",
            originals_root=self.originals,
        )
        self.app = create_webui_app(
            upstream,
            self.dist,
            self.catalog,
            datasets_root=self.datasets,
            prep_jobs=self.prep_jobs,
        )
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.tmp.cleanup()

    def test_auth_required_and_path_traversal_rejected(self) -> None:
        self.auth_status = 401
        r = self.client.get("/api/v1/prep/jobs/latest")
        self.assertEqual(r.status_code, 401)

        self.auth_status = 200
        bad = self.client.post(
            "/api/v1/prep/jobs",
            json={"folders": ["../escape"], "face_crops": False},
        )
        self.assertEqual(bad.status_code, 400)

    def test_batch_prep_streams_sse_and_moves_originals(self) -> None:
        start = self.client.post(
            "/api/v1/prep/jobs",
            json={
                "folders": ["alpha", "beta"],
                "target_mp": 0.5,
                "face_crops": False,
                "workers": 2,
                "move_originals": True,
            },
        )
        self.assertEqual(start.status_code, 202)
        job_id = start.json()["id"]

        events: list[dict[str, object]] = []
        with self.client.stream("GET", f"/api/v1/prep/jobs/{job_id}/events") as resp:
            self.assertEqual(resp.status_code, 200)
            self.assertIn("text/event-stream", resp.headers.get("content-type", ""))
            for line in resp.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))

        self.assertTrue(events)
        final = events[-1]
        self.assertEqual(final["status"], "complete")
        self.assertEqual(final["done"], 4)
        self.assertEqual(final["total"], 4)
        self.assertEqual(final["errors"], 0)
        self.assertTrue((self.datasets / "alpha" / "001.png").is_file())
        self.assertTrue((self.datasets / "beta" / "002.png").is_file())
        self.assertTrue((self.originals / "alpha" / "001.jpg").is_file())
        self.assertTrue((self.originals / "beta" / "002.jpg").is_file())

    def test_batch_prep_skip_backup_replaces_in_place_without_originals_dir(
        self,
    ) -> None:
        start = self.client.post(
            "/api/v1/prep/jobs",
            json={
                "folders": ["alpha"],
                "target_mp": 0.5,
                "face_crops": False,
                "workers": 2,
                "backup_originals": False,
            },
        )
        self.assertEqual(start.status_code, 202)
        job_id = start.json()["id"]

        events: list[dict[str, object]] = []
        with self.client.stream("GET", f"/api/v1/prep/jobs/{job_id}/events") as resp:
            self.assertEqual(resp.status_code, 200)
            for line in resp.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))

        self.assertTrue(events)
        final = events[-1]
        self.assertEqual(final["status"], "complete")
        self.assertEqual(final["done"], 2)
        self.assertEqual(final["errors"], 0)
        self.assertTrue((self.datasets / "alpha" / "001.png").is_file())
        self.assertTrue((self.datasets / "alpha" / "002.png").is_file())
        self.assertFalse((self.datasets / "alpha" / "001.jpg").exists())
        self.assertFalse((self.datasets / "alpha" / "originals").exists())
        self.assertFalse((self.originals / "alpha").exists())
