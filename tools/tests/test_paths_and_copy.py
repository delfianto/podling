"""Tests for path confinement, archive member safety, and copy_to_dataset."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from dataset_core.paths import (
    DatasetPrepError,
    resolve_inside_root,
    validate_archive_member_path,
)
from dataset_prep.dataset.copy import copy_to_dataset


def _write_png(
    path: Path,
    size: tuple[int, int] = (600, 600),
    color: tuple[int, int, int] = (40, 120, 180),
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format="PNG")


class PathsAndCopyTests(unittest.TestCase):
    def test_validate_archive_member_path_rejects_traversal_and_absolute(self) -> None:
        for bad in (
            "../evil.png",
            "a/../../b.png",
            "/etc/passwd",
            "C:\\win\\a.png",
            "a\x00.png",
        ):
            with self.assertRaises(DatasetPrepError):
                validate_archive_member_path(bad)
        self.assertEqual(
            str(validate_archive_member_path("vol1/001.png")), "vol1/001.png"
        )

    def test_resolve_inside_root_rejects_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            root.mkdir()
            with self.assertRaises(DatasetPrepError):
                resolve_inside_root(root, "../outside")
            self.assertEqual(
                resolve_inside_root(root, "sub/a.png"), (root / "sub/a.png").resolve()
            )

    def test_copy_dry_run_apply_dedupe_and_captions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "raw"
            dst = base / "dataset"
            _write_png(src / "a" / "shot.png", color=(10, 20, 30))
            (src / "a" / "shot.txt").write_text("caption a", encoding="utf-8")
            _write_png(src / "b" / "shot.png", color=(200, 100, 50))
            (src / "b" / "shot.txt").write_text("caption b", encoding="utf-8")
            # Exact duplicate of a/shot.png
            _write_png(src / "c" / "dup.png", color=(10, 20, 30))
            (src / "notes.md").write_text("ignore me", encoding="utf-8")
            os.symlink(src / "a" / "shot.png", src / "link.png")

            plan = copy_to_dataset(src, dst, dry_run=True)
            self.assertTrue(plan.dry_run)
            self.assertEqual(plan.copied, 2)
            self.assertEqual(plan.captions_copied, 2)
            self.assertEqual(plan.skipped_duplicates, 1)
            self.assertEqual(plan.skipped_symlinks, 1)
            self.assertEqual(plan.skipped_other, 1)
            self.assertFalse(dst.exists())

            applied = copy_to_dataset(src, dst, dry_run=False)
            self.assertFalse(applied.dry_run)
            self.assertEqual(applied.copied, 2)
            self.assertEqual(applied.captions_copied, 2)
            self.assertTrue((dst / "shot.png").is_file())
            self.assertEqual(
                (dst / "shot.txt").read_text(encoding="utf-8"), "caption a"
            )
            self.assertTrue((dst / "shot_001.png").is_file())
            self.assertEqual(
                (dst / "shot_001.txt").read_text(encoding="utf-8"), "caption b"
            )

            # Re-running copy skips all existing duplicates without overwriting.
            second = copy_to_dataset(src, dst, dry_run=False)
            self.assertEqual(second.copied, 0)
            self.assertEqual(second.skipped_duplicates, 3)

    def test_allowed_roots_env_confines_access(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            allowed = Path(tmp) / "allowed"
            outside = Path(tmp) / "outside"
            allowed.mkdir()
            outside.mkdir()
            with (
                patch.dict(os.environ, {"PODLING_PREP_ALLOWED_ROOTS": str(allowed)}),
                self.assertRaises(DatasetPrepError),
            ):
                copy_to_dataset(outside, allowed / "ds")
