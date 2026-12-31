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
