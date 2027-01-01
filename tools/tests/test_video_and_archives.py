"""Tests for comic archive extraction and video frame extraction."""

from __future__ import annotations

import io
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from dataset_core.paths import DatasetPrepError
from dataset_prep.media.archives import extract_comic_archive
from dataset_prep.media.video import extract_video_frames, probe_video


def _png_bytes(
    size: tuple[int, int] = (512, 512), color: tuple[int, int, int] = (100, 140, 180)
) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


class ArchivesAndVideoTests(unittest.TestCase):
    def test_extract_cbz_flattens_skips_non_images_and_dedupes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cbz = root / "issue_01.cbz"
            out = root / "dataset"
            img_a = _png_bytes(color=(10, 50, 90))
            img_b = _png_bytes(color=(200, 10, 30))
            with zipfile.ZipFile(cbz, "w") as zf:
                zf.writestr("ch1/001.png", img_a)
                zf.writestr("ch1/002.png", img_b)
                zf.writestr("ch1/003_dup.png", img_a)
                zf.writestr("ComicInfo.xml", "<ComicInfo/>")
                zf.writestr("__MACOSX/.hidden.png", img_a)

            dry = extract_comic_archive(cbz, out, dry_run=True)
            self.assertTrue(dry.dry_run)
            self.assertEqual(dry.format, "zip")
            self.assertEqual(len(dry.files), 3)
            self.assertEqual(dry.skipped_non_image, 2)
            self.assertFalse(out.exists())

            applied = extract_comic_archive(cbz, out, dry_run=False, flatten=True)
            self.assertEqual(applied.extracted, 2)
            self.assertEqual(applied.skipped_duplicates, 1)
            names = sorted(p.name for p in out.iterdir())
            self.assertEqual(
                names, ["issue_01__ch1__001.png", "issue_01__ch1__002.png"]
            )

    def test_extract_cbz_rejects_zip_slip_and_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            slip = root / "slip.cbz"
            with zipfile.ZipFile(slip, "w") as zf:
                zf.writestr("../escape.png", _png_bytes())
            with self.assertRaises(DatasetPrepError):
                extract_comic_archive(slip, root / "out", dry_run=False)

            link = root / "link.cbz"
            info = zipfile.ZipInfo("sym.png")
            info.external_attr = 0o120777 << 16
            with zipfile.ZipFile(link, "w") as zf:
                zf.writestr(info, "target.png")
            with self.assertRaises(DatasetPrepError):
                extract_comic_archive(link, root / "out2", dry_run=False)

    def test_extract_cbt_tar_gz_and_rejects_link(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cbt = root / "pack.tar.gz"
            payload = _png_bytes(color=(50, 80, 110))
            with tarfile.open(cbt, "w:gz") as tf:
                info = tarfile.TarInfo("dir/page.png")
                info.size = len(payload)
                tf.addfile(info, io.BytesIO(payload))
            res = extract_comic_archive(cbt, root / "out", dry_run=False)
            self.assertEqual(res.format, "tar")
            self.assertEqual(res.extracted, 1)

            bad = root / "bad.tar"
            with tarfile.open(bad, "w") as tf:
                sym = tarfile.TarInfo("evil.png")
                sym.type = tarfile.SYMTYPE
                sym.linkname = "/etc/passwd"
                tf.addfile(sym)
            with self.assertRaises(DatasetPrepError):
                extract_comic_archive(bad, root / "out_bad", dry_run=False)

    def test_probe_and_extract_video_frames_with_black_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "clip.mp4"
            video.write_bytes(b"synthetic")
            out = root / "frames"

            def fake_which(name: str) -> str | None:
                return f"/usr/bin/{name}" if name in ("ffprobe", "ffmpeg") else None

            def fake_run(
                cmd: list[str], **_kwargs: object
            ) -> subprocess.CompletedProcess[str]:
                if cmd[0].endswith("ffprobe"):
                    stdout = (
                        '{"streams":[{"width":1280,"height":720,"avg_frame_rate":"30000/1001","nb_frames":"90"}],'
                        '"format":{"duration":"3.0"}}'
                    )
                    return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
                # Write one pure-black frame and one lit frame into ffmpeg staging dir.
                out_pattern = Path(cmd[-1])
                stage_dir = out_pattern.parent
                Image.new("RGB", (64, 64), (0, 0, 0)).save(
                    stage_dir / "frame_00001.png", format="PNG"
                )
                Image.new("RGB", (64, 64), (120, 140, 160)).save(
                    stage_dir / "frame_00002.png", format="PNG"
                )
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with (
                patch("dataset_prep.media.video.shutil.which", side_effect=fake_which),
                patch("dataset_prep.media.video.subprocess.run", side_effect=fake_run),
            ):
                info = probe_video(video)
                self.assertEqual(info.width, 1280)
                self.assertEqual(info.height, 720)
                self.assertAlmostEqual(info.fps, 29.97, places=2)
                self.assertEqual(info.frame_count, 90)

                dry = extract_video_frames(
                    video, out, dry_run=True, interval_seconds=1.0
                )
                self.assertTrue(dry.dry_run)
                self.assertFalse(out.exists())

                applied = extract_video_frames(
                    video, out, dry_run=False, skip_black_frames=True
                )
                self.assertEqual(applied.extracted, 1)
                self.assertEqual(applied.skipped_black, 1)
                self.assertTrue((out / "clip_f0002.png").is_file())
