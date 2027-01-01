"""Contract tests locking the 28 MCP tools, route tables, shims, and CLI help."""

from __future__ import annotations

import ast
import contextlib
import hashlib
import io
import json
import pkgutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import cast
from unittest.mock import patch

import httpx2 as httpx
from starlette.applications import Starlette
from starlette.routing import BaseRoute, Mount, Route

import fizgig_local.__main__ as legacy_local_main
import fizgig_local.catalog as legacy_catalog
import fizgig_local.offline as legacy_offline
import fizgig_mcp.adapter as legacy_adapter
import fizgig_mcp.caption_jobs as legacy_caption_jobs
import fizgig_mcp.server as legacy_server
import fizgig_mcp.smoke_test as legacy_smoke
import fizgig_mcp.supervise as legacy_supervise
import fizgig_mcp.webui as legacy_webui
import podling.api.app as gateway_app
import podling.caption_jobs as podling_caption_jobs
import podling.domains as podling_domains
import podling.domains.captioning.service as podling_caption_service
import podling.domains.catalog.catalog as podling_catalog
import podling.integrations.fizgig.client as podling_client
import podling.mcp.server as mcp_server
import podling.runtime.cli as podling_cli
import podling.runtime.offline as podling_offline
import podling.runtime.smoke as podling_smoke
import podling.runtime.supervisor as podling_supervisor
from podling.mcp.auth import BearerAuth

EXPECTED_TOOLS_SHA256 = (
    "3dfdf766738e1cbe4f2c0790fc3e5cd9da8be9cc436dbe51899754d37ab978ee"
)
LEGACY_READ_TOOLS = frozenset(
    {
        "get_status",
        "get_gpu_stats",
        "get_paths",
        "get_logs",
        "list_runs",
        "get_run",
        "get_run_loss",
        "get_run_files",
        "get_run_samples",
        "list_outputs",
        "list_queue",
        "get_queue_item",
        "list_families",
        "get_family",
        "prepare_training",
        "list_datasets",
        "get_dataset_info",
        "get_caption",
        "list_model_bundles",
        "validate_model_bundle",
    }
)
LEGACY_WRITE_TOOLS = frozenset(
    {
        "start_queue",
        "hold_queue",
        "start_training",
        "queue_training",
        "pause_training",
        "resume_training",
        "stop_training",
        "set_caption",
    }
)
EXPECTED_READ_TOOLS = LEGACY_READ_TOOLS | frozenset(
    {
        "audit_dataset_shot_balance",
        "build_training_config",
        "check_trigger_tokens",
        "get_caption_daemon_status",
        "get_caption_job",
        "get_latest_caption_job",
        "get_lora_block_layout",
        "get_prep_options",
        "get_prep_status",
        "inspect_checkpoint_metadata",
        "list_caption_presets",
        "list_captions",
        "list_training_presets",
        "preview_dataset_prep",
        "recommend_training_params",
        "test_face_detection",
    }
)
EXPECTED_WRITE_TOOLS = LEGACY_WRITE_TOOLS | frozenset(
    {
        "apply_caption_job",
        "bulk_affix_captions",
        "bulk_replace_captions",
        "cancel_caption_job",
        "configure_face_detector",
        "move_queue_item",
        "remove_queue_item",
        "save_block_weighted_lora",
        "set_active_gpu",
        "set_sample_override",
        "start_caption_job",
        "start_dataset_prep",
        "trigger_run_action",
        "yield_caption_daemon_vram",
    }
)


def _route_summary(routes: list[BaseRoute]) -> list[tuple[str, list[str]]]:
    summary: list[tuple[str, list[str]]] = []
    for route in routes:
        if isinstance(route, Route):
            summary.append((route.path, sorted(route.methods or [])))
        elif isinstance(route, Mount):
            summary.append((route.path, []))
    return summary


class CompatibilitySurfaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_57_tools_preserve_legacy_28_annotations_and_canonical_digest(
        self,
    ) -> None:
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8081") as client:
            server = mcp_server.create_server(podling_client.FizgigAPI(client, "pw"))
            tools = await server.list_tools()

        self.assertEqual(len(tools), 58)
        read_names = frozenset(
            t.name
            for t in tools
            if t.annotations and t.annotations.read_only_hint is True
        )
        write_names = frozenset(
            t.name
            for t in tools
            if t.annotations and t.annotations.read_only_hint is False
        )
        self.assertTrue(LEGACY_READ_TOOLS <= read_names)
        self.assertTrue(LEGACY_WRITE_TOOLS <= write_names)
        self.assertEqual(read_names, EXPECTED_READ_TOOLS)
        self.assertEqual(write_names, EXPECTED_WRITE_TOOLS)

        items = sorted(
            [
                {
                    "name": t.name,
                    "description": t.description,
                    "inputSchema": t.input_schema,
                    "annotations": t.annotations.model_dump()
                    if t.annotations
                    else None,
                }
                for t in tools
            ],
            key=lambda entry: entry["name"],
        )
        canonical = json.dumps(items, indent=2, sort_keys=True) + "\n"
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        self.assertEqual(digest, EXPECTED_TOOLS_SHA256)

    async def test_gateway_and_mcp_route_tables_and_ordering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "dist"
            dist.mkdir()
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
            catalog = Path(tmp) / "models.json"
            catalog.write_text(
                json.dumps({"version": 1, "active": [], "bundles": []}),
                encoding="utf-8",
            )
            async with (
                httpx.AsyncClient(base_url="http://127.0.0.1:18081") as upstream,
                httpx.AsyncClient(base_url="http://127.0.0.1:8081") as mcp_http,
            ):
                gw = gateway_app.create_webui_app(upstream, dist, catalog)
                self.assertEqual(
                    _route_summary(gw.routes),
                    [
                        ("/api/v1/system/bundles", ["GET", "HEAD"]),
                        ("/api/v1/datasets/inspect", ["GET", "HEAD"]),
                        ("/api/v1/datasets/entries", ["GET", "HEAD"]),
                        ("/api/v1/prep/jobs/latest", ["GET", "HEAD"]),
                        ("/api/v1/prep/jobs", ["POST"]),
                        ("/api/v1/prep/jobs/{job}", ["GET", "HEAD"]),
                        ("/api/v1/prep/jobs/{job}/events", ["GET", "HEAD"]),
                        ("/api/v1/prep/jobs/{job}/cancel", ["POST"]),
                        ("/api/v1/training/plan", ["POST"]),
                        ("/api/v1/captioning/options", ["GET", "HEAD"]),
                        ("/api/v1/captioning/jobs/latest", ["GET", "HEAD"]),
                        ("/api/v1/captioning/jobs", ["POST"]),
                        ("/api/v1/captioning/jobs/{job}", ["GET", "HEAD"]),
                        ("/api/v1/captioning/jobs/{job}/events", ["GET", "HEAD"]),
                        ("/api/v1/captioning/jobs/{job}/images", ["GET", "HEAD"]),
                        ("/api/v1/captioning/jobs/{job}/cancel", ["POST"]),
                        ("/api/v1/captioning/jobs/{job}/resume", ["POST"]),
                        ("/api/v1/captioning/jobs/{job}/apply", ["POST"]),
                        ("/ui-api/local/bundles", ["GET", "HEAD"]),
                        ("/api/dataset-captioner/{action}", ["GET", "HEAD", "POST"]),
                        (
                            "/api/dataset-captioner/{job}/{action}",
                            ["GET", "HEAD", "POST"],
                        ),
                        (
                            "/api/{rest:path}",
                            ["DELETE", "GET", "HEAD", "POST", "PUT"],
                        ),
                        ("/{rest:path}", ["GET", "HEAD"]),
                    ],
                )

                auth_app = mcp_server.create_app(
                    podling_client.FizgigAPI(mcp_http, "pw"),
                    "pw",
                    ["127.0.0.1:*"],
                )
                self.assertIsInstance(auth_app, BearerAuth)
                inner = cast(Starlette, cast(BearerAuth, auth_app).app)
                mcp_routes = _route_summary(inner.routes)
                paths = [path for path, _ in mcp_routes]
                self.assertIn("/mcp", paths)
                self.assertIn("/health", paths)
                self.assertLess(paths.index("/mcp"), paths.index("/health"))
                self.assertIn(("/health", ["GET", "HEAD"]), mcp_routes)

    def test_compatibility_shim_identity(self) -> None:
        self.assertIs(legacy_webui.create_webui_app, gateway_app.create_webui_app)
        self.assertIs(legacy_server.create_app, mcp_server.create_app)
        self.assertIs(legacy_adapter.create_server, mcp_server.create_server)
        self.assertIs(legacy_adapter.FizgigAPI, podling_client.FizgigAPI)
        self.assertIs(legacy_caption_jobs.CaptionJobs, podling_caption_jobs.CaptionJobs)
        self.assertIs(
            podling_caption_jobs.CaptionJobs, podling_caption_service.CaptionJobs
        )
        self.assertIs(legacy_supervise.main, podling_supervisor.main)
        self.assertIs(legacy_smoke.check, podling_smoke.check_mcp)
        self.assertIs(legacy_catalog.Catalog, podling_catalog.Catalog)
        self.assertIs(legacy_offline.install, podling_offline.install)
        self.assertIs(legacy_local_main.main, podling_cli.main)

    def test_cli_and_smoke_help_outputs(self) -> None:
        cli_buf = io.StringIO()
        with (
            patch.object(sys, "argv", ["python -m fizgig_local", "--help"]),
            contextlib.redirect_stdout(cli_buf),
            self.assertRaises(SystemExit) as cli_exc,
        ):
            podling_cli.main()
        self.assertEqual(cli_exc.exception.code, 0)
        self.assertIn(
            "Inspect, validate or apply explicit local model bundles",
            cli_buf.getvalue(),
        )

        for entry, expected in (
            (podling_smoke.main_mcp, "Read-only live protocol smoke test"),
            (podling_smoke.main_webui, "Check the live UI, authentication"),
        ):
            buf = io.StringIO()
            with (
                contextlib.redirect_stdout(buf),
                self.assertRaises(SystemExit) as exc,
            ):
                entry(["--help"])
            self.assertEqual(exc.exception.code, 0)
            self.assertIn(expected, buf.getvalue())

    def test_domains_do_not_import_transport_layers(self) -> None:
        forbidden = {"starlette", "mcp"}
        for info in pkgutil.walk_packages(
            podling_domains.__path__, prefix=f"{podling_domains.__name__}."
        ):
            module = __import__(info.name, fromlist=["*"])
            source = Path(module.__file__ or "").read_text(encoding="utf-8")
            tree = ast.parse(source, filename=info.name)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".", 1)[0]
                        self.assertNotIn(top, forbidden, f"{info.name} imports {top}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".", 1)[0]
                    self.assertNotIn(top, forbidden, f"{info.name} imports {top}")
