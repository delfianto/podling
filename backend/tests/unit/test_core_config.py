"""Unit tests for typed configuration, path confinement, redaction, and errors."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from podling.core.config import DataRootsConfig, GatewayConfig, McpConfig
from podling.core.errors import ConfigurationError
from podling.core.paths import resolve_child_path, resolve_inside_root
from podling.core.redaction import redact


class CoreConfigTests(unittest.TestCase):
    def test_importing_core_never_reads_secrets(self) -> None:
        with patch.dict(
            os.environ, {"FIZGIG_AUTH_FILE": "/nonexistent/secret"}, clear=True
        ):
            for mod in (
                "podling.core",
                "podling.core.config",
                "podling.core.errors",
                "podling.core.paths",
                "podling.core.redaction",
            ):
                importlib.reload(importlib.import_module(mod))

    def test_gateway_config_allows_remote_upstream_and_disabled_captioning(
        self,
    ) -> None:
        cfg = GatewayConfig.from_env(
            {
                "FIZGIG_UPSTREAM_URL": "http://fizgig.internal:18081",
                "FIZGIG_CAPTION_CONFIG": "",
                "FIZGIG_WEBUI_PORT": "9001",
            }
        )
        self.assertEqual(cfg.upstream_url, "http://fizgig.internal:18081")
        self.assertEqual(cfg.port, 9001)
        self.assertIsNone(cfg.caption)

        with_caption = GatewayConfig.from_env(
            {
                "FIZGIG_CAPTION_CONFIG": "/cfg/caption.yaml",
                "FIZGIG_CAPTION_URL": "http://llama.internal:8094",
            }
        )
        self.assertIsNotNone(with_caption.caption)
        assert with_caption.caption is not None
        self.assertEqual(with_caption.caption.caption_url, "http://llama.internal:8094")
        self.assertTrue(with_caption.caption.unload_on_finish)

        no_unload = GatewayConfig.from_env(
            {
                "FIZGIG_CAPTION_CONFIG": "/cfg/caption.yaml",
                "FIZGIG_CAPTION_UNLOAD_ON_FINISH": "0",
            }
        )
        assert no_unload.caption is not None
        self.assertFalse(no_unload.caption.unload_on_finish)

        for bad in (
            {"FIZGIG_UPSTREAM_URL": "ftp://example.com"},
            {"FIZGIG_UPSTREAM_URL": "http://"},
            {"FIZGIG_WEBUI_PORT": "0"},
            {"FIZGIG_WEBUI_PORT": "not-a-port"},
            {
                "FIZGIG_CAPTION_CONFIG": "/cfg/caption.yaml",
                "FIZGIG_CAPTION_URL": "file:///etc/passwd",
            },
        ):
            with self.subTest(bad=bad), self.assertRaises(ConfigurationError):
                GatewayConfig.from_env(bad)

    def test_mcp_config_enforces_loopback_and_nonempty_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            secret_file = Path(tmp) / "secret"
            secret_file.write_text("  token-from-file\n", encoding="utf-8")
            cfg = McpConfig.from_env(
                {
                    "FIZGIG_AUTH_FILE": str(secret_file),
                    "FIZGIG_API_URL": "http://localhost:8081",
                }
            )
            self.assertEqual(cfg.token, "token-from-file")
            self.assertEqual(cfg.port, 8083)

            for bad in (
                {"FIZGIG_AUTH_FILE": str(Path(tmp) / "missing")},
                {"FIZGIG_PASSWORD": "pw", "FIZGIG_API_URL": "http://10.0.0.5:8081"},
                {"FIZGIG_PASSWORD": "pw", "FIZGIG_MCP_ALLOWED_HOSTS": " , "},
                {"FIZGIG_PASSWORD": "pw", "FIZGIG_MCP_PORT": "70000"},
            ):
                with self.subTest(bad=bad), self.assertRaises(ConfigurationError):
                    McpConfig.from_env(bad)

    def test_data_roots_preserve_distinct_dataset_env_vars(self) -> None:
        roots = DataRootsConfig.from_env(
            {
                "FIZGIG_DATASET_ROOT": "/cap-datasets",
                "FIZGIG_DATASETS_ROOT": "/mcp-datasets",
            }
        )
        self.assertEqual(roots.caption_dataset_root, Path("/cap-datasets"))
        self.assertEqual(roots.mcp_datasets_root, Path("/mcp-datasets"))

    def test_redaction_and_path_confinement(self) -> None:
        cleaned = redact(
            {
                "api_key": "abc",
                "HF_TOKEN": "def",
                "nested": [{"note": "contains my-secret"}],
                "ok": "value",
            },
            "my-secret",
        )
        self.assertEqual(cleaned["api_key"], "[redacted]")
        self.assertEqual(cleaned["HF_TOKEN"], "[redacted]")
        self.assertEqual(cleaned["nested"][0]["note"], "contains [redacted]")
        self.assertEqual(cleaned["ok"], "value")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            root.mkdir()
            sub = root / "child.txt"
            sub.write_text("ok", encoding="utf-8")
            outside = Path(tmp) / "outside.txt"
            outside.write_text("nope", encoding="utf-8")
            (root / "link").symlink_to(outside)

            self.assertEqual(resolve_child_path(root, "child.txt"), sub.resolve())
            self.assertEqual(resolve_inside_root(root, "child.txt"), sub.resolve())
            for bad in ("", ".", "/etc/passwd", "../outside.txt", "link"):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    resolve_child_path(root, bad)
            for bad in ("", "/etc/passwd", "../outside.txt", "link"):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    resolve_inside_root(root, bad)
