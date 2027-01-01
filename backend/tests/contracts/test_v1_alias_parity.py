"""Parity contract tests comparing every /api/v1/* endpoint against its legacy path."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import create_autospec

import httpx2 as httpx
from starlette.testclient import TestClient

from podling.api.app import create_webui_app
from podling.domains.captioning.models import StartJob
from podling.domains.captioning.service import CaptionJobs


class V1AliasParityTests(unittest.TestCase):
    def test_v1_endpoints_match_legacy_status_headers_errors_and_bodies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dist = root / "dist"
            dist.mkdir()
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
            datasets_root = root / "datasets"
            ds = datasets_root / "海_set"
            ds.mkdir(parents=True)
            (ds / "one.png").write_bytes(b"img")
            (ds / "one.txt").write_text("cap", encoding="utf-8")
            catalog = root / "models.json"
            catalog.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "active": ["b1"],
                        "bundles": {"b1": {"family": "sdxl", "preferences": {}}},
                    }
                ),
                encoding="utf-8",
            )
            jobs = create_autospec(CaptionJobs, instance=True)
            jobs.options.return_value = {
                "presets": [{"id": "direct", "label": "Direct", "variants": ["long"]}]
            }
            sample_job = {
                "id": "j1",
                "folder": "海_set",
                "preset": "direct",
                "trigger": "",
                "status": "complete",
                "stage": "Witness 1",
                "failure": None,
                "total": 1,
                "generated": 1,
                "failed": 0,
                "preview": [],
            }
            jobs.latest.return_value = sample_job
            jobs.status.return_value = sample_job
            jobs.start.return_value = sample_job
            jobs.resume.return_value = sample_job
            jobs.apply.return_value = {"written": 1, "skipped": 0}

            state_status = 200
            plan_body: dict[str, object] = {"problems": [], "warnings": ["check"]}

            def upstream(req: httpx.Request) -> httpx.Response:
                if req.url.path == "/api/state":
                    return httpx.Response(state_status, json={"family": "sdxl"})
                if req.url.path == "/":
                    return httpx.Response(
                        200, text='<meta name="fizgig-token" content="tok-v1">'
                    )
                if req.url.path == "/api/plan":
                    return httpx.Response(200, json=plan_body)
                return httpx.Response(404)

            http = httpx.AsyncClient(
                base_url="http://fixture.invalid",
                transport=httpx.MockTransport(upstream),
            )
            app = create_webui_app(
                http,
                dist,
                catalog,
                caption_jobs=jobs,
                datasets_root=datasets_root,
            )
            headers = {"X-Fizgig-Token": "tok-v1"}
            with TestClient(app) as client:
                # 1. GET options, latest (Unicode query), status, bundles parity
                for v1_path, old_path, params in (
                    (
                        "/api/v1/captioning/options",
                        "/api/dataset-captioner/options",
                        None,
                    ),
                    (
                        "/api/v1/captioning/jobs/latest",
                        "/api/dataset-captioner/latest",
                        {"folder": "/datasets/海_set"},
                    ),
                    (
                        "/api/v1/captioning/jobs/j1",
                        "/api/dataset-captioner/j1/status",
                        None,
                    ),
                    ("/api/v1/system/bundles", "/ui-api/local/bundles", None),
                ):
                    with self.subTest(v1=v1_path):
                        r_v1 = client.get(v1_path, params=params)
                        r_old = client.get(old_path, params=params)
                        self.assertEqual(r_v1.status_code, r_old.status_code)
                        self.assertEqual(r_v1.json(), r_old.json())
                        self.assertEqual(
                            r_v1.headers["content-type"], r_old.headers["content-type"]
                        )

                # 2. Owned /api/v1/datasets/inspect (Unicode + escape rejection + auth)
                insp = client.get(
                    "/api/v1/datasets/inspect", params={"dataset": "海_set"}
                )
                self.assertEqual(insp.status_code, 200)
                self.assertEqual(insp.json()["images"], ["one.png"])
                self.assertEqual(insp.json()["captioned"], 1)
                bad_insp = client.get(
                    "/api/v1/datasets/inspect", params={"dataset": "../escape"}
                )
                self.assertEqual(bad_insp.status_code, 400)

                # 3. POST start, cancel, apply, plan parity + error guards
                for v1_path, old_path, body, expected_code in (
                    (
                        "/api/v1/captioning/jobs",
                        "/api/dataset-captioner/start",
                        {"folder": "海_set", "preset": "direct"},
                        202,
                    ),
                    (
                        "/api/v1/captioning/jobs/j1/cancel",
                        "/api/dataset-captioner/j1/cancel",
                        {},
                        202,
                    ),
                    (
                        "/api/v1/captioning/jobs/j1/resume",
                        "/api/dataset-captioner/j1/resume",
                        {},
                        202,
                    ),
                    (
                        "/api/v1/captioning/jobs/j1/apply",
                        "/api/dataset-captioner/j1/apply",
                        {"variant": "long"},
                        200,
                    ),
                    (
                        "/api/v1/training/plan",
                        "/api/plan",
                        {"family": "sdxl", "values": {}, "image_folder": "/x"},
                        200,
                    ),
                ):
                    with self.subTest(v1=v1_path):
                        r_v1 = client.post(v1_path, headers=headers, json=body)
                        r_old = client.post(old_path, headers=headers, json=body)
                        self.assertEqual(r_v1.status_code, expected_code)
                        self.assertEqual(r_old.status_code, expected_code)
                        self.assertEqual(r_v1.json(), r_old.json())

                jobs.start.assert_called_with(
                    StartJob(folder="海_set", preset="direct")
                )

                # CSRF 403, Content-Type 415, 8192-byte cap 413, strict 422 parity
                bad_cases: list[
                    tuple[dict[str, str], dict[str, object] | None, str | None, int]
                ] = [
                    (
                        {"X-Fizgig-Token": "wrong"},
                        {"folder": "a", "preset": "direct"},
                        None,
                        403,
                    ),
                    (
                        {**headers, "Content-Type": "text/plain"},
                        None,
                        "{}",
                        415,
                    ),
                    (
                        headers,
                        {
                            "folder": "a",
                            "preset": "direct",
                            "trigger": "x" * 8192,
                        },
                        None,
                        413,
                    ),
                    (
                        headers,
                        {
                            "folder": "a",
                            "preset": "direct",
                            "limit": True,
                        },
                        None,
                        422,
                    ),
                ]
                for req_headers, json_body, raw_content, expected_code in bad_cases:
                    r_v1 = client.post(
                        "/api/v1/captioning/jobs",
                        headers=req_headers,
                        json=json_body,
                        content=raw_content,
                    )
                    r_old = client.post(
                        "/api/dataset-captioner/start",
                        headers=req_headers,
                        json=json_body,
                        content=raw_content,
                    )
                    self.assertEqual(r_v1.status_code, expected_code)
                    self.assertEqual(r_v1.status_code, r_old.status_code)
                    self.assertEqual(r_v1.json(), r_old.json())

                # Unauthenticated 401 parity across v1 & legacy
                state_status = 401
                for path in (
                    "/api/v1/captioning/options",
                    "/api/dataset-captioner/options",
                    "/api/v1/system/bundles",
                    "/ui-api/local/bundles",
                    "/api/v1/datasets/inspect?dataset=海_set",
                ):
                    self.assertEqual(client.get(path).status_code, 401)
