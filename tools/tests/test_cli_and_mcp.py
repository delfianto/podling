"""Tests for CLI JSON output and local stdio MCP tool surface."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from dataset_prep.cli import main as cli_main
from dataset_prep.mcp_server import create_server


class CliAndMcpTests(unittest.IsolatedAsyncioTestCase):
    def test_cli_audit_returns_json_and_fail_on_issues_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            root.mkdir()
            Image.new("RGB", (320, 320), (20, 40, 60)).save(
                root / "tiny.png", format="PNG"
            )
            empty_cfg = Path(tmp) / "empty.toml"
            empty_cfg.write_text("", encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli_main(
                    ["--config", str(empty_cfg), "audit", str(root), "--fail-on-issues"]
                )
            self.assertEqual(rc, 1)
            data = json.loads(buf.getvalue())
            self.assertFalse(data["ready"])
            self.assertEqual(data["low_res"][0]["name"], "tiny.png")

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = cli_main(
                    ["--config", str(empty_cfg), "audit", str(Path(tmp) / "missing")]
                )
            self.assertEqual(rc2, 2)
            self.assertIn("error", json.loads(buf2.getvalue()))

    async def test_mcp_exposes_expected_12_tools_and_annotations(self) -> None:
        server = create_server()
        tools = await server.list_tools()
        names = {tool.name for tool in tools}
        self.assertEqual(
            names,
            {
                "get_config",
                "audit_dataset",
                "probe_video",
                "copy_to_dataset",
                "flatten_dataset",
                "dedupe_dataset",
                "convert_images",
                "convert_avif_to_png",
                "filter_faces",
                "rename_dataset",
                "extract_video_frames",
                "extract_comic_archive",
            },
        )
        read_tools = {
            t.name
            for t in tools
            if t.annotations and t.annotations.read_only_hint is True
        }
        write_tools = {
            t.name
            for t in tools
            if t.annotations and t.annotations.read_only_hint is False
        }
        self.assertEqual(read_tools, {"get_config", "audit_dataset", "probe_video"})
        self.assertEqual(
            write_tools,
            {
                "copy_to_dataset",
                "flatten_dataset",
                "dedupe_dataset",
                "convert_images",
                "convert_avif_to_png",
                "filter_faces",
                "rename_dataset",
                "extract_video_frames",
                "extract_comic_archive",
            },
        )
