"""Unit tests for shared dataset path confinement, inspection, and UTF-8 caption rules."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from podling.domains.datasets.captions import (
    inspect_dataset_folder,
    read_paired_caption,
    write_paired_caption,
)
from podling.domains.datasets.models import DatasetDomainError
from podling.domains.datasets.paths import normalize_dataset_input
from podling.domains.datasets.shot_balance import (
    audit_dataset_captions,
    list_dataset_captions,
)


class DatasetsDomainTests(unittest.TestCase):
    def test_absent_vs_empty_blank_save_utf8_and_corrupt_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = root / "subject"
            ds.mkdir()
            (ds / "a.png").write_bytes(b"img")
            (ds / "b.jpg").write_bytes(b"img")

            # Absent sidecar returns exists=False; empty file returns exists=True.
            absent = read_paired_caption(root, "subject", "a.png")
            self.assertEqual(absent.to_dict(), {"caption": "", "exists": False})

            # Valid blank save creates a 0-byte .txt file.
            write_paired_caption(root, "subject", "a.png", "")
            empty = read_paired_caption(root, "subject", "a.png")
            self.assertEqual(empty.to_dict(), {"caption": "", "exists": True})
            self.assertEqual((ds / "a.txt").read_bytes(), b"")

            # Multi-byte UTF-8 (CJK, accents, emoji) round-trips intact.
            utf8_text = "海 café ✨"
            write_paired_caption(root, "subject", "b.jpg", utf8_text)
            self.assertEqual(
                read_paired_caption(root, "subject", "b.jpg").to_dict(),
                {"caption": utf8_text, "exists": True},
            )

            # Corrupt non-UTF-8 bytes fail cleanly.
            (ds / "b.txt").write_bytes(b"\xff\xfe\x80")
            with self.assertRaisesRegex(DatasetDomainError, "UTF-8"):
                read_paired_caption(root, "subject", "b.jpg")

            # Missing image and path escape are rejected.
            for dataset, image in (
                ("subject", "missing.png"),
                ("subject", "note.txt"),
                ("../escape", "a.png"),
            ):
                with (
                    self.subTest(dataset=dataset, image=image),
                    self.assertRaises(DatasetDomainError),
                ):
                    write_paired_caption(root, dataset, image, "ok")

    def test_inspect_dataset_folder_counts_pairs_and_enforces_10000_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = root / "batch"
            ds.mkdir()
            (ds / "a.png").write_bytes(b"img")
            (ds / "a.txt").write_text("hi", encoding="utf-8")
            (ds / "b.webp").write_bytes(b"img")
            (ds / "link.png").symlink_to(ds / "a.png")

            info = inspect_dataset_folder(root, "batch")
            self.assertEqual(
                info.to_dict(),
                {
                    "dataset": "batch",
                    "path": str(ds.resolve()),
                    "images": ["a.png", "b.webp"],
                    "captioned": 1,
                },
            )

            with (
                patch(
                    "podling.domains.datasets.captions.MAX_DATASET_INSPECTION_IMAGES",
                    1,
                ),
                self.assertRaisesRegex(DatasetDomainError, "10000"),
            ):
                inspect_dataset_folder(root, "batch")

    def test_dataset_normalization_shot_balance_and_pagination(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = root / "alice"
            ds.mkdir()
            (ds / "originals").mkdir()
            (ds / "01.png").write_bytes(b"img")
            (ds / "01.txt").write_text(
                "close-up, front view, smiling", encoding="utf-8"
            )
            (ds / "02_face.png").write_bytes(b"img")
            (ds / "02_face.txt").write_text("close-up, front view", encoding="utf-8")
            (ds / "03.png").write_bytes(b"img")
            (ds / "03.txt").write_text("   ", encoding="utf-8")

            self.assertEqual(normalize_dataset_input(root, "alice"), "alice")
            self.assertEqual(normalize_dataset_input(root, "/datasets/alice"), "alice")
            self.assertEqual(normalize_dataset_input(root, str(ds)), "alice")
            for bad in ("", "/datasets", "../outside", "/datasets/../outside", "/etc"):
                with self.subTest(bad=bad), self.assertRaises(DatasetDomainError):
                    normalize_dataset_input(root, bad)

            audit = audit_dataset_captions(
                root, "/datasets/alice", include_bucket="close-up"
            )
            self.assertEqual(audit["total_images"], 3)
            self.assertEqual(audit["captioned_images"], 2)
            self.assertEqual(audit["empty_caption_files"], 1)
            self.assertEqual(audit["face_crop_images"], 1)
            self.assertTrue(audit["has_originals_backup"])
            self.assertEqual(audit["matching_images"], ["01.png", "02_face.png"])
            self.assertTrue(
                any(r["level"] == "warning" for r in audit["recommendations"])
            )

            page1 = list_dataset_captions(root, "alice", limit=1, offset=0)
            self.assertEqual(page1["matched_count"], 3)
            self.assertEqual(page1["items"][0]["image"], "01.png")
            only_empty = list_dataset_captions(root, "alice", filter_mode="uncaptioned")
            self.assertEqual([i["image"] for i in only_empty["items"]], ["03.png"])
