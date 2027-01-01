"""Gateway contracts through ASGI with no network, hardware or training worker."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import create_autospec

import httpx2 as httpx
from starlette.testclient import TestClient

from fizgig_mcp.caption_jobs import CaptionJobs, StartJob
from fizgig_mcp.webui import TelemetryCollector, create_webui_app
from podling.domains.captioning.models import ResumeJob


class GatewayContracts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        catalog = self.root / "catalog.json"
        catalog.write_text(json.dumps({"active": ["private"]}))
        self.state_status = 200
        self.prefs_status = 200
        self.requests = []
        self.jobs = create_autospec(CaptionJobs, instance=True)
        self.telemetry = TelemetryCollector()
        http = httpx.AsyncClient(
            base_url="http://fixture.invalid",
            transport=httpx.MockTransport(self.upstream),
        )
        app = create_webui_app(
            http, self.root, catalog, telemetry=self.telemetry, caption_jobs=self.jobs
        )
        self.client = self.enterContext(TestClient(app))
        self.client.headers.update({"X-Fizgig-Token": "fixture"})

    def upstream(self, req):
        self.requests.append(req)
        if req.url.path == "/api/state":
            return httpx.Response(self.state_status, json={})
        if req.url.path == "/":
            return httpx.Response(
                200, text='<meta name="fizgig-token" content="fixture">'
            )
        if req.url.path == "/api/prefs":
            return httpx.Response(self.prefs_status, json={})
        if req.url.path == "/api/log":
            return httpx.Response(
                200,
                stream=httpx.ByteStream(b'id: 7\ndata: "log"\n\n'),
                headers={"content-type": "text/event-stream"},
            )
        if req.url.path == "/api/media":
            return httpx.Response(
                200,
                content=b"\xff\xd8\x00\x80",
                headers=[
                    ("content-type", "image/jpeg"),
                    ("set-cookie", "a=1"),
                    ("set-cookie", "b=2"),
                    ("cache-control", "private"),
                    ("content-disposition", "inline"),
                ],
            )
        raise httpx.ConnectError("offline")

    def test_failed_session_check_cannot_serve_local_data(self):
        for code in (401, 403, 500, 503):
            self.state_status = code
            for route in ("/ui-api/local/bundles", "/api/dataset-captioner/options"):
                with self.subTest(status=code, route=route):
                    response = self.client.get(route)
                    self.assertGreaterEqual(response.status_code, 400)
                    self.assertNotIn("private", response.text)
        self.jobs.options.assert_not_called()

    def test_rejected_preferences_do_not_switch_telemetry_device(self):
        self.prefs_status = 409
        response = self.client.post(
            "/api/prefs", json={"changes": {"cuda_device": "2"}}
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.telemetry.active_cuda_device, 0)
        self.prefs_status = 200
        self.client.post("/api/prefs", json={"changes": {"cuda_device": "2"}})
        self.assertEqual(self.telemetry.active_cuda_device, 2)

    def test_caption_validation_precedes_dispatch(self):
        route = "/api/dataset-captioner/start"
        body = {"preset": "simple", "folder": "images"}
        for code, kwargs in [
            (403, {"json": body, "headers": {"X-Fizgig-Token": "wrong"}}),
            (415, {"content": "{}"}),
            (413, {"json": dict(body, trigger="x" * 8192)}),
            (422, {"json": dict(body, limit=True)}),
            (422, {"json": dict(body, limit=10001)}),
            (422, {"json": dict(body, batch_size=-1)}),
            (422, {"json": dict(body, batch_size=1001)}),
            (422, {"json": dict(body, batch_size=True)}),
            (422, {"json": dict(body, parallel_requests=0)}),
            (422, {"json": dict(body, parallel_requests=9)}),
            (422, {"json": dict(body, parallel_requests=True)}),
            (422, {"json": dict(body, auto_apply_variant="bad")}),
            (422, {"json": dict(body, extra=True)}),
        ]:
            with self.subTest(expected=code):
                self.assertEqual(self.client.post(route, **kwargs).status_code, code)
        self.jobs.start.assert_not_called()
        self.jobs.start.return_value = {"id": "one"}
        response = self.client.post(route, json=dict(body, limit=0))
        self.assertEqual((response.status_code, response.json()), (202, {"id": "one"}))
        self.jobs.start.assert_called_once_with(
            StartJob(folder="images", preset="simple", limit=0)
        )

    def test_caption_actions_are_scoped_to_requested_job_and_variant(self):
        root = "/api/dataset-captioner/one"
        self.jobs.status.return_value = {"id": "one", "status": "complete"}
        self.assertEqual(self.client.get(root + "/status").json()["id"], "one")
        self.jobs.status.assert_called_once_with("one")
        self.assertEqual(
            self.client.post(root + "/apply", json={"variant": "bad"}).status_code, 422
        )
        self.jobs.apply.assert_not_called()
        self.jobs.apply.return_value = {"written": 1, "skipped": 2}
        response = self.client.post(root + "/apply", json={"variant": "taggy"})
        self.assertEqual(response.json(), {"written": 1, "skipped": 2})
        self.jobs.apply.assert_called_once_with("one", "taggy")
        self.assertEqual(self.client.post(root + "/cancel", json={}).status_code, 202)
        self.jobs.cancel.assert_called_once_with("one")
        self.jobs.resume.return_value = {"id": "one", "status": "running"}
        resumed = self.client.post(root + "/resume", json={})
        self.assertEqual(
            (resumed.status_code, resumed.json()),
            (202, {"id": "one", "status": "running"}),
        )
        self.jobs.resume.assert_called_once_with("one", ResumeJob())
        self.assertEqual(
            self.client.post(
                root + "/resume", json={"parallel_requests": 0}
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                root + "/resume", json={"parallel_requests": 9}
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                root + "/resume",
                json={"parallel_requests": 3, "auto_apply_variant": "short"},
            ).status_code,
            202,
        )
        self.jobs.resume.assert_called_with(
            "one", ResumeJob(parallel_requests=3, auto_apply_variant="short")
        )

    def test_binary_media_query_and_multiple_cookies_survive_proxy(self):
        response = self.client.get("/api/media", params={"path": "a & b/海#1.jpg"})
        self.assertEqual(response.content, b"\xff\xd8\x00\x80")
        self.assertEqual(self.requests[-1].url.params["path"], "a & b/海#1.jpg")
        self.assertEqual(response.headers.get_list("set-cookie"), ["a=1", "b=2"])
        self.assertEqual(response.headers["cache-control"], "private")
        self.assertEqual(response.headers["content-type"], "image/jpeg")

    def test_log_stream_preserves_resume_cursor_and_event_framing(self):
        response = self.client.get("/api/log?since=4", headers={"last-event-id": "6"})
        self.assertEqual(self.requests[-1].headers["last-event-id"], "6")
        self.assertEqual(response.headers["x-accel-buffering"], "no")
        self.assertEqual(response.content, b'id: 7\ndata: "log"\n\n')

    def test_unavailable_worker_does_not_replay_a_mutation(self):
        response = self.client.post("/api/start", json={"values": {}})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(len(self.requests), 1)
