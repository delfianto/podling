"""Tests for dataset readiness auditing."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from dataset_prep.dataset.audit import audit_dataset


def _write_png(path: Path, size: tuple[int, int], color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format="PNG")


class AuditTests(unittest.TestCase):
    def test_clean_captioned_dataset_is_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _write_png(root / "a.png", (1024, 1024), (10, 20, 30))
            (root / "a.txt").write_text("clean caption", encoding="utf-8")
            _write_png(root / "b.png", (800, 1200), (30, 40, 50))
            (root / "b.txt").write_text("another caption", encoding="utf-8")

            report = audit_dataset(root)
            self.assertTrue(report.ready)
            self.assertTrue(report.caption_ready)
            self.assertEqual(report.total_images, 2)
            self.assertEqual(report.corrupt_files, [])
            self.assertEqual(report.hidden_files, [])
            self.assertEqual(report.low_res, [])
            self.assertEqual(report.weird_aspect, [])
            self.assertEqual(report.duplicates, [])

    def test_audit_flags_all_issue_classes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _write_png(root / "good.png", (1024, 1024), (12, 34, 56))
            (root / "good.txt").write_text("ok", encoding="utf-8")
            _write_png(root / "dup.png", (1024, 1024), (12, 34, 56))
            (root / "dup.txt").write_text("   ", encoding="utf-8")
            _write_png(root / "tiny.png", (300, 400), (90, 10, 20))
            _write_png(root / "warn.png", (640, 960), (20, 90, 10))
            _write_png(root / "strip.png", (800, 2400), (80, 80, 80))
            (root / ".tmp_partial.png").write_bytes(b"\x89PNG\r\n\x1a\nbad")
            (root / "photo.avif").write_bytes(b"fake-avif")
            (root / "clip.mp4").write_bytes(b"fake-mp4")
            (root / "book.cbz").write_bytes(b"fake-cbz")
            (root / "orphan.txt").write_text("no image", encoding="utf-8")
            os.symlink(root / "good.png", root / "sym.png")

            report = audit_dataset(
                root, min_short_side=512, warn_short_side=768, max_aspect_ratio=2.5
            )
            self.assertFalse(report.ready)
            self.assertFalse(report.caption_ready)
            self.assertEqual(report.hidden_files, [".tmp_partial.png"])
            self.assertEqual(
                {i.name for i in report.corrupt_files},
                {".tmp_partial.png", "photo.avif"},
            )
            self.assertEqual(
                [i.name for i in report.unsupported_formats], ["photo.avif"]
            )
            self.assertTrue(report.unsupported_formats[0].convertible_to_png)
            self.assertEqual([i.name for i in report.low_res], ["tiny.png"])
            self.assertEqual([i.name for i in report.warn_low_res], ["warn.png"])
            self.assertEqual([i.name for i in report.weird_aspect], ["strip.png"])
            self.assertEqual(len(report.duplicates), 1)
            self.assertEqual(
                sorted(report.duplicates[0].files), ["dup.png", "good.png"]
            )
            self.assertIn("tiny.png", report.missing_captions)
            self.assertEqual(report.empty_captions, ["dup.png"])
            self.assertEqual(report.orphan_captions, ["orphan.txt"])
            self.assertEqual(report.unextracted_videos, ["clip.mp4"])
            self.assertEqual(report.unextracted_archives, ["book.cbz"])
            self.assertEqual(report.symlinks_skipped, ["sym.png"])
