"""Hermetic tests for exact/near-duplicate image deduplication."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance

from dataset_prep.cli import main as cli_main
from dataset_prep.dataset.dedupe import dedupe_dataset


def _pattern(
    path: Path,
    *,
    color: tuple[int, int, int] = (60, 120, 180),
    size: tuple[int, int] = (640, 480),
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(image)
    draw.rectangle((50, 50, 300, 260), fill=(220, 80, 60))
    draw.ellipse((250, 120, 560, 400), fill=(40, 180, 90))
    draw.line((0, 0, size[0] - 1, size[1] - 1), fill=(250, 240, 80), width=20)
    image.save(path, format="PNG")


def _different_pattern(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (640, 480), (30, 30, 30))
    draw = ImageDraw.Draw(image)
    for index in range(0, 640, 80):
        draw.rectangle((index, 0, index + 40, 480), fill=(200, 40, 160))
    for index in range(0, 480, 60):
        draw.line((0, index, 640, index), fill=(40, 200, 200), width=12)
    image.save(path, format="PNG")


class DedupeTests(unittest.TestCase):
    def test_exact_duplicate_dry_run_apply_caption_and_rerun(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _pattern(root / "a.png")
            shutil.copyfile(root / "a.png", root / "b.png")
            (root / "b.txt").write_text("caption b", encoding="utf-8")

            dry = dedupe_dataset(root, dry_run=True)
            self.assertTrue(dry.dry_run)
            self.assertEqual(dry.total_images, 2)
            self.assertEqual(dry.unique_images, 1)
            self.assertEqual(dry.exact_duplicates, 1)
            self.assertEqual(dry.near_duplicates, 0)
            self.assertEqual(dry.quarantined, 1)
            self.assertEqual(dry.captions_moved, 1)
            self.assertEqual(dry.groups[0].keep, "a.png")
            self.assertEqual(dry.groups[0].duplicates, ["b.png"])
            self.assertEqual(dry.groups[0].kind, "exact")
            self.assertIn("would_quarantine", dry.items[0].action)
            self.assertFalse((root / "_duplicates").exists())

            applied = dedupe_dataset(root, dry_run=False)
            self.assertFalse(applied.dry_run)
            self.assertEqual(applied.quarantined, 1)
            self.assertEqual(applied.captions_moved, 1)
            self.assertEqual(applied.errors, [])
            self.assertTrue((root / "a.png").is_file())
            self.assertFalse((root / "b.png").exists())
            self.assertTrue((root / "_duplicates" / "b.png").is_file())
            self.assertEqual(
                (root / "_duplicates" / "b.txt").read_text(encoding="utf-8"),
                "caption b",
            )

            rerun = dedupe_dataset(root, dry_run=False)
            self.assertEqual(rerun.total_images, 1)
            self.assertEqual(rerun.exact_duplicates, 0)
            self.assertEqual(rerun.near_duplicates, 0)
            self.assertEqual(rerun.quarantined, 0)

    def test_near_duplicate_detection_and_unrelated_image_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "near"
            _pattern(root / "a_orig.png")
            with Image.open(root / "a_orig.png") as image:
                ImageEnhance.Brightness(image.convert("RGB")).enhance(1.01).save(
                    root / "b_copy.png", format="PNG"
                )
            _different_pattern(root / "c_other.png")

            result = dedupe_dataset(root, dry_run=True, max_mae=8.0)
            self.assertEqual(result.total_images, 3)
            self.assertEqual(result.exact_duplicates, 0)
            self.assertEqual(result.near_duplicates, 1)
            self.assertEqual(result.quarantined, 1)
            self.assertEqual(len(result.groups), 1)
            self.assertEqual(result.groups[0].kind, "near")
            self.assertEqual(result.groups[0].keep, "a_orig.png")
            self.assertEqual(result.groups[0].duplicates, ["b_copy.png"])

    def test_recursive_mode_quarantines_nested_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rec"
            _pattern(root / "sub" / "copy.png")
            _pattern(root / "top.png")
            # Make nested file identical to top.png.
            shutil.copyfile(root / "top.png", root / "sub" / "copy.png")

            flat = dedupe_dataset(root, dry_run=True, recursive=False)
            self.assertEqual(flat.total_images, 1)
            self.assertEqual(flat.quarantined, 0)

            recursive = dedupe_dataset(root, dry_run=False, recursive=True)
            self.assertEqual(recursive.total_images, 2)
            self.assertEqual(recursive.exact_duplicates, 1)
            self.assertEqual(recursive.quarantined, 1)
            self.assertTrue((root / "_duplicates" / "sub" / "copy.png").is_file())

    def test_skip_prefixes_leave_facecrops_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _pattern(root / "a.png")
            shutil.copyfile(root / "a.png", root / "FaceCrop_0001.png")

            result = dedupe_dataset(root, dry_run=True)
            self.assertEqual(result.total_images, 1)
            self.assertEqual(result.quarantined, 0)

            included = dedupe_dataset(root, dry_run=True, skip_prefixes=())
            self.assertEqual(included.total_images, 2)
            self.assertEqual(included.exact_duplicates, 1)

    def test_facecrop_never_preferred_over_full_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _pattern(root / "of_meridee_0001.png")
            shutil.copyfile(root / "of_meridee_0001.png", root / "FaceCrop_0001.png")

            result = dedupe_dataset(root, dry_run=True, skip_prefixes=())
            self.assertEqual(result.quarantined, 1)
            self.assertEqual(len(result.groups), 1)
            self.assertEqual(result.groups[0].keep, "of_meridee_0001.png")
            self.assertEqual(result.groups[0].duplicates, ["FaceCrop_0001.png"])

    def test_higher_resolution_preferred_over_filename_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _pattern(root / "max.png", size=(640, 480))
            with Image.open(root / "max.png") as image:
                image.resize((320, 240), Image.Resampling.LANCZOS).save(
                    root / "big.png", format="PNG"
                )

            result = dedupe_dataset(root, dry_run=True)
            self.assertEqual(result.near_duplicates, 1)
            self.assertEqual(result.quarantined, 1)
            self.assertEqual(len(result.groups), 1)
            self.assertEqual(result.groups[0].keep, "max.png")
            self.assertEqual(result.groups[0].duplicates, ["big.png"])

    def test_cli_dedupe_dry_run_returns_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "ds"
            _pattern(root / "a.png")
            shutil.copyfile(root / "a.png", root / "b.png")
            cfg = base / "empty.toml"
            cfg.write_text("", encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli_main(["--config", str(cfg), "dedupe", str(root)])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["dry_run"])
            self.assertEqual(payload["exact_duplicates"], 1)
            self.assertEqual(payload["quarantined"], 1)


if __name__ == "__main__":
    unittest.main()
