"""Tests for two-phase collision-safe uniform dataset renaming."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from dataset_core.paths import DatasetPrepError
from dataset_prep.dataset.rename import rename_dataset, validate_naming_pattern


def _write_png(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), color).save(path, format="PNG")


class RenameTests(unittest.TestCase):
    def test_validate_naming_pattern_rejects_unsafe_or_missing_index(self) -> None:
        for bad in (
            "",
            "{dataset}",
            "{dataset.__class__}_{index:04d}",
            "../{dataset}_{index:04d}",
            "{dataset}_{index:04d",
            "{unknown}_{index}",
        ):
            with self.assertRaises(DatasetPrepError):
                validate_naming_pattern(bad)
        validate_naming_pattern("{dataset}_{index:04d}")
        validate_naming_pattern("seq-{index}")

    def test_two_phase_rename_handles_overlap_captions_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "grv_sample"
            # Intentionally create overlapping target names so a 1-pass rename would collide.
            _write_png(root / "grv_sample_0002.png", (10, 20, 30))
            (root / "grv_sample_0002.txt").write_text("first", encoding="utf-8")
            _write_png(root / "grv_sample_0003.png", (40, 50, 60))
            (root / "grv_sample_0003.txt").write_text("second", encoding="utf-8")
            _write_png(root / "zzz_last.png", (70, 80, 90))
            (root / "zzz_last.txt").write_text("third", encoding="utf-8")

            plan = rename_dataset(root, dry_run=True)
            self.assertEqual(plan.renamed, 3)
            self.assertEqual(plan.captions_renamed, 3)
            self.assertTrue((root / "grv_sample_0002.png").is_file())

            applied = rename_dataset(root, dry_run=False)
            self.assertEqual(applied.renamed, 3)
            self.assertEqual(applied.captions_renamed, 3)
            self.assertEqual(
                sorted(p.name for p in root.iterdir()),
                [
                    "grv_sample_0001.png",
                    "grv_sample_0001.txt",
                    "grv_sample_0002.png",
                    "grv_sample_0002.txt",
                    "grv_sample_0003.png",
                    "grv_sample_0003.txt",
                ],
            )
            self.assertEqual(
                (root / "grv_sample_0001.txt").read_text(encoding="utf-8"), "first"
            )
            self.assertEqual(
                (root / "grv_sample_0002.txt").read_text(encoding="utf-8"), "second"
            )
            self.assertEqual(
                (root / "grv_sample_0003.txt").read_text(encoding="utf-8"), "third"
            )

            # Second run is a clean no-op.
            noop = rename_dataset(root, dry_run=False)
            self.assertEqual(noop.renamed, 0)
            self.assertEqual(noop.unchanged, 3)

    def test_rename_preserves_facecrop_prefix_case_insensitively(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "igo_demo"
            _write_png(root / "FaceCrop_001.png", (1, 2, 3))
            (root / "FaceCrop_001.txt").write_text("face crop", encoding="utf-8")
            _write_png(root / "facecrop_002.png", (4, 5, 6))
            _write_png(root / "raw_b.png", (7, 8, 9))
            (root / "raw_b.txt").write_text("body shot", encoding="utf-8")

            res = rename_dataset(root, dry_run=False)
            self.assertEqual(res.renamed, 1)
            self.assertEqual(res.captions_renamed, 1)
            self.assertEqual(res.skipped_prefix, 2)
            self.assertEqual(
                sorted(p.name for p in root.iterdir()),
                [
                    "FaceCrop_001.png",
                    "FaceCrop_001.txt",
                    "facecrop_002.png",
                    "igo_demo_0001.png",
                    "igo_demo_0001.txt",
                ],
            )
