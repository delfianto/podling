"""Unit tests for captioning folder resolution, eligibility, stamps, and EXIF encoding."""

from __future__ import annotations

import base64
import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from podling.domains.captioning.images import (
    count_unique_image_stems,
    encode_image_data_url,
    resolve_dataset_folder,
    select_eligible_images,
    source_stamp,
)
from podling.domains.captioning.models import CaptionJobError


def _save_rgb(path: Path, size: tuple[int, int] = (32, 24)) -> None:
    Image.new("RGB", size, (40, 120, 200)).save(path)


class CaptionImageTests(unittest.TestCase):
    def test_folder_resolution_supports_container_and_host_paths_and_blocks_escapes(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "datasets"
            outside = Path(tmp) / "outside"
            sub = root / "海_subject"
            sub.mkdir(parents=True)
            outside.mkdir()
            (root / "escape").symlink_to(outside)

            self.assertEqual(resolve_dataset_folder(root, "海_subject"), sub.resolve())
            self.assertEqual(
                resolve_dataset_folder(root, "/datasets/海_subject"), sub.resolve()
            )
            self.assertEqual(resolve_dataset_folder(root, str(sub)), sub.resolve())

            for bad in (
                "/datasets",
                "/datasets/..",
                str(root),
                "/etc",
                "escape",
                "missing",
            ):
                with self.subTest(bad=bad), self.assertRaises(CaptionJobError):
                    resolve_dataset_folder(root, bad)

    def test_eligibility_filters_hidden_symlinks_sidecars_duplicates_and_applies_limit_after(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "batch"
            folder.mkdir()
            outside_img = root / "outside.png"
            _save_rgb(outside_img)

            # Ineligible entries
            _save_rgb(folder / ".hidden.png")
            (folder / "link.png").symlink_to(outside_img)
            _save_rgb(folder / "Hero.png")
            _save_rgb(folder / "hero.JPG")
            _save_rgb(folder / "already.png")
            (folder / "already.txt").write_text("existing", encoding="utf-8")
            _save_rgb(folder / "broken_sidecar.png")
            (folder / "broken_sidecar.txt").symlink_to(root / "missing.txt")

            # 14 eligible Unicode & ASCII images
            for i in range(1, 15):
                _save_rgb(folder / f"item_{i:02d}_é.png")

            stems = count_unique_image_stems(folder)
            self.assertEqual(stems["hero"], 2)
            self.assertEqual(stems["already"], 1)

            unlimited = select_eligible_images(folder, limit=0)
            self.assertEqual(len(unlimited), 14)
            self.assertEqual(
                [p.name for p in unlimited],
                [f"item_{i:02d}_é.png" for i in range(1, 15)],
            )

            limited = select_eligible_images(folder, limit=3)
            self.assertEqual(
                [p.name for p in limited],
                ["item_01_é.png", "item_02_é.png", "item_03_é.png"],
            )

    def test_exif_transpose_resize_malformed_and_stamp_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rotated.jpg"
            img = Image.new("RGB", (120, 60), (200, 30, 30))
            exif = img.getexif()
            exif[274] = 6  # Rotate 90 CW => portrait 60x120
            img.save(path, "JPEG", exif=exif)

            stamp_before = source_stamp(path)
            data_url = encode_image_data_url(path, max_side=80)
            self.assertTrue(data_url.startswith("data:image/jpeg;base64,"))
            raw = base64.b64decode(data_url.split(",", 1)[1])
            with Image.open(io.BytesIO(raw)) as decoded:
                self.assertEqual(decoded.format, "JPEG")
                self.assertEqual(decoded.size, (40, 80))

            # Modifying the source invalidates the stamp
            path.write_bytes(b"not an image at all")
            stamp_after = source_stamp(path)
            self.assertNotEqual(stamp_before, stamp_after)
            with self.assertRaises(OSError):
                encode_image_data_url(path, max_side=80)
