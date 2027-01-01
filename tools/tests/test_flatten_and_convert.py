"""Tests for flatten_dataset and convert_avif_to_png."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image, features

from dataset_prep.dataset.convert import convert_avif_to_png, convert_images
from dataset_prep.dataset.flatten import flatten_dataset


def _save_image(
    path: Path,
    fmt: str,
    size: tuple[int, int] = (512, 512),
    color: tuple[int, int, int] = (60, 90, 120),
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format=fmt)


class FlattenAndConvertTests(unittest.TestCase):
    def test_flatten_prefixes_dedupes_preserves_captions_and_skips_quarantine(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _save_image(root / "top.png", "PNG", color=(1, 2, 3))
            _save_image(root / "set1" / "one.png", "PNG", color=(20, 30, 40))
            (root / "set1" / "one.txt").write_text("tag one", encoding="utf-8")
            _save_image(root / "set1" / "dup_of_top.png", "PNG", color=(1, 2, 3))
            _save_image(root / "_reject" / "bad.png", "PNG", color=(99, 99, 99))

            plan = flatten_dataset(root, dry_run=True)
            self.assertEqual(plan.moved, 1)
            self.assertEqual(plan.captions_moved, 1)
            self.assertEqual(plan.duplicates_skipped, 1)
            self.assertTrue((root / "set1" / "one.png").is_file())

            result = flatten_dataset(root, dry_run=False)
            self.assertEqual(result.moved, 1)
            self.assertEqual(result.captions_moved, 1)
            self.assertTrue((root / "set1__one.png").is_file())
            self.assertEqual(
                (root / "set1__one.txt").read_text(encoding="utf-8"), "tag one"
            )
            # Quarantine folder stays untouched.
            self.assertTrue((root / "_reject" / "bad.png").is_file())
            # Duplicate remains in subdir (never silently deleted).
            self.assertTrue((root / "set1" / "dup_of_top.png").is_file())

    def test_convert_avif_to_png_quarantines_original_and_isolates_corrupt(
        self,
    ) -> None:
        if not features.check("avif"):
            self.skipTest("Pillow build lacks AVIF encoder support")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _save_image(
                root / "sample.avif", "AVIF", size=(640, 640), color=(90, 140, 200)
            )
            (root / "sample.txt").write_text("portrait", encoding="utf-8")
            # Existing PNG forces a collision suffix so paired .txt is copied alongside sample_001.png.
            _save_image(root / "existing.png", "PNG", size=(512, 512), color=(1, 1, 1))
            _save_image(
                root / "existing.avif", "AVIF", size=(640, 640), color=(40, 80, 120)
            )
            (root / "existing.txt").write_text("renamed portrait", encoding="utf-8")
            (root / "broken.avif").write_bytes(b"not-an-avif")

            plan = convert_avif_to_png(root, dry_run=True)
            self.assertEqual(plan.converted, 3)
            self.assertTrue((root / "sample.avif").is_file())
            self.assertFalse((root / "sample.png").exists())

            result = convert_avif_to_png(root, dry_run=False)
            self.assertEqual(result.converted, 2)
            self.assertEqual(result.quarantined, 2)
            self.assertEqual(result.deleted, 0)
            self.assertEqual(result.captions_copied, 1)
            self.assertEqual(result.failed, 1)
            self.assertTrue((root / "sample.png").is_file())
            self.assertEqual(
                (root / "sample.txt").read_text(encoding="utf-8"), "portrait"
            )
            self.assertTrue((root / "existing_001.png").is_file())
            self.assertEqual(
                (root / "existing_001.txt").read_text(encoding="utf-8"),
                "renamed portrait",
            )
            self.assertFalse((root / "sample.avif").exists())
            self.assertTrue((root / "_originals" / "sample.avif").is_file())
            self.assertTrue((root / "_originals" / "existing.avif").is_file())
            with Image.open(root / "sample.png") as png:
                self.assertEqual(png.format, "PNG")
                self.assertEqual(png.size, (640, 640))

    def test_convert_avif_delete_originals(self) -> None:
        if not features.check("avif"):
            self.skipTest("Pillow build lacks AVIF encoder support")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _save_image(
                root / "only.avif", "AVIF", size=(512, 512), color=(20, 80, 140)
            )

            result = convert_avif_to_png(root, dry_run=False, delete_originals=True)
            self.assertEqual(result.converted, 1)
            self.assertEqual(result.deleted, 1)
            self.assertEqual(result.quarantined, 0)
            self.assertFalse((root / "_originals").exists())
            self.assertTrue((root / "only.png").is_file())

    def test_convert_images_defaults_to_webp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _save_image(root / "photo.png", "PNG", size=(512, 512), color=(20, 40, 60))

            result = convert_images(root, dry_run=False, source_formats=("png",))
            self.assertEqual(result.converted, 1)
            self.assertTrue((root / "photo.webp").is_file())
            self.assertFalse((root / "photo.png").exists())
            self.assertTrue((root / "_originals" / "photo.png").is_file())
            with Image.open(root / "photo.webp") as webp:
                self.assertEqual(webp.format, "WEBP")

    def test_convert_images_jpg_to_png_and_rgba_png_to_jpg_and_webp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _save_image(
                root / "photo.jpg", "JPEG", size=(640, 480), color=(90, 120, 150)
            )
            (root / "photo.txt").write_text("jpg caption", encoding="utf-8")
            _save_image(
                root / "other.jpeg", "JPEG", size=(512, 512), color=(40, 60, 80)
            )

            res = convert_images(
                root,
                dry_run=False,
                target_format="png",
                source_formats=("jpg", "jpeg"),
            )
            self.assertEqual(res.converted, 2)
            self.assertEqual(res.quarantined, 2)
            self.assertEqual(res.failed, 0)
            self.assertTrue((root / "photo.png").is_file())
            self.assertTrue((root / "other.png").is_file())
            self.assertEqual(
                (root / "photo.txt").read_text(encoding="utf-8"), "jpg caption"
            )
            self.assertTrue((root / "_originals" / "photo.jpg").is_file())
            self.assertTrue((root / "_originals" / "other.jpeg").is_file())

            # Converting RGBA PNG -> JPG composites onto RGB cleanly.
            alpha_root = Path(tmp) / "alpha"
            alpha_root.mkdir()
            Image.new("RGBA", (128, 128), (10, 20, 30, 128)).save(
                alpha_root / "icon.png", format="PNG"
            )
            res_jpg = convert_images(
                alpha_root,
                dry_run=False,
                target_format="jpg",
                source_formats=("png",),
                quality=92,
                delete_originals=True,
            )
            self.assertEqual(res_jpg.converted, 1)
            with Image.open(alpha_root / "icon.jpg") as jpg:
                self.assertEqual(jpg.format, "JPEG")
                self.assertEqual(jpg.mode, "RGB")

            res_webp = convert_images(
                alpha_root,
                dry_run=False,
                target_format="webp",
                source_formats=("jpg",),
                quality=90,
            )
            self.assertEqual(res_webp.converted, 1)
            self.assertTrue((alpha_root / "icon.webp").is_file())
