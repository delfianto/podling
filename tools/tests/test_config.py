"""Tests for TOML config loading, precedence, strict validation, and env overrides."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dataset_core.config import load_config
from dataset_core.paths import (
    DatasetPrepError,
    allowed_roots_scope,
    check_allowed_root,
)


class ConfigTests(unittest.TestCase):
    def test_loads_toml_and_applies_env_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "custom.toml"
            cfg_path.write_text(
                """
[paths]
allowed_roots = ["/tmp/one"]
reject_dir = "_bad"

[models]
face_detector = "/tmp/model.onnx"

[audit]
min_short_side = 640
warn_short_side = 960
max_aspect_ratio = 2.0

[face]
min_score = 0.65
min_face_size = 72

[dedupe]
max_mae = 6.0
dhash_max_distance = 6

[crawl]
request_delay_seconds = 0.25
lowres_short_side = 640
reddit_backend = "pullpush"
""",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                cfg = load_config(cfg_path)
                self.assertEqual(cfg.config_source, str(cfg_path.resolve()))
                self.assertEqual(cfg.paths.allowed_roots, ["/tmp/one"])
                self.assertEqual(cfg.paths.reject_dir, "_bad")
                self.assertEqual(cfg.models.face_detector, "/tmp/model.onnx")
                self.assertEqual(cfg.audit.min_short_side, 640)
                self.assertEqual(cfg.face.min_score, 0.65)
                self.assertEqual(cfg.face.min_face_size, 72)
                self.assertEqual(cfg.dedupe.max_mae, 6.0)
                self.assertEqual(cfg.dedupe.dhash_max_distance, 6)
                self.assertEqual(cfg.crawl.request_delay_seconds, 0.25)
                self.assertEqual(cfg.crawl.lowres_short_side, 640)
                self.assertEqual(cfg.crawl.reddit_backend, "pullpush")

            with patch.dict(
                os.environ,
                {
                    "PODLING_PREP_CONFIG": str(cfg_path),
                    "PODLING_PREP_ALLOWED_ROOTS": "/tmp/override_a:/tmp/override_b",
                    "PODLING_FACE_MODEL": "/tmp/override.onnx",
                    "PODLING_INSTAGRAM_SESSIONID": "env-session",
                    "PODLING_INSTAGRAM_COOKIE_FILE": "/tmp/cookies.txt",
                },
                clear=True,
            ):
                cfg2 = load_config()
                self.assertEqual(
                    cfg2.paths.allowed_roots, ["/tmp/override_a", "/tmp/override_b"]
                )
                self.assertEqual(cfg2.models.face_detector, "/tmp/override.onnx")
                self.assertEqual(cfg2.crawl.instagram_sessionid, "env-session")
                self.assertEqual(cfg2.crawl.instagram_cookie_file, "/tmp/cookies.txt")

    def test_rejects_unknown_keys_and_inverted_thresholds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.toml"
            bad.write_text("[audit]\nunknown_key = 1\n", encoding="utf-8")
            with self.assertRaises(DatasetPrepError):
                load_config(bad)

            inverted = Path(tmp) / "inv.toml"
            inverted.write_text(
                "[audit]\nmin_short_side = 1024\nwarn_short_side = 512\n",
                encoding="utf-8",
            )
            with self.assertRaises(DatasetPrepError):
                load_config(inverted)

    def test_allowed_roots_scope_confines_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            allowed = Path(tmp) / "allowed"
            outside = Path(tmp) / "outside"
            allowed.mkdir()
            outside.mkdir()
            with allowed_roots_scope([allowed]):
                self.assertEqual(
                    check_allowed_root(allowed / "sub"), (allowed / "sub").resolve()
                )
                with self.assertRaises(DatasetPrepError):
                    check_allowed_root(outside)
