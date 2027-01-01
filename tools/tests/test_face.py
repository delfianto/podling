"""Hermetic tests for SCRFD decoding, face thresholds, audit --check-faces, and filter_faces."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from dataset_core.models import FaceBox
from dataset_prep.dataset.audit import audit_dataset
from dataset_prep.face import decode_scrfd_outputs, filter_faces


class _FakeDetector:
    def __init__(self, mapping: dict[str, list[FaceBox]]) -> None:
        self.mapping = mapping

    def detect(self, image_path: Path) -> tuple[int, int, list[FaceBox]]:
        with Image.open(image_path) as im:
            w, h = im.size
        return w, h, self.mapping.get(image_path.name, [])


def _write_png(
    path: Path,
    size: tuple[int, int] = (1000, 1000),
    color: tuple[int, int, int] = (40, 80, 120),
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format="PNG")


def _box(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    score: float,
    img_w: int = 1000,
    img_h: int = 1000,
) -> FaceBox:
    bw = x2 - x1
    bh = y2 - y1
    return FaceBox(
        x1=x1,
        y1=y1,
        x2=x2,
        y2=y2,
        width=bw,
        height=bh,
        score=score,
        area_ratio=round((bw * bh) / (img_w * img_h), 5),
    )


class FaceDetectionTests(unittest.TestCase):
    def test_decode_scrfd_outputs_with_synthetic_tensors(self) -> None:
        try:
            import numpy as np  # pyright: ignore[reportMissingImports]
        except ImportError:
            self.skipTest("numpy not installed in this environment")

        # Build 9 empty tensors matching SCRFD-10GF (640x640, strides 8/16/32, 2 anchors/cell).
        counts = (12800, 3200, 800)
        scores = [np.zeros((n, 1), dtype=np.float32) for n in counts]
        bboxes = [np.zeros((n, 4), dtype=np.float32) for n in counts]
        kps = [np.zeros((n, 10), dtype=np.float32) for n in counts]

        # Put one strong detection on stride 32 (grid 20x20, 2 anchors/cell) at cell (y=5, x=5).
        idx = (5 * 20 + 5) * 2
        scores[2][idx, 0] = 0.92
        bboxes[2][idx] = np.array(
            [2.0, 2.0, 3.0, 3.0], dtype=np.float32
        )  # scaled by 32
        # Add an overlapping weaker duplicate that NMS must suppress.
        scores[2][idx + 1, 0] = 0.71
        bboxes[2][idx + 1] = np.array([2.0, 2.0, 2.9, 2.9], dtype=np.float32)

        boxes = decode_scrfd_outputs(
            scores + bboxes + kps,
            img_width=640,
            img_height=640,
            det_scale=1.0,
            score_threshold=0.5,
            iou_threshold=0.4,
        )
        self.assertEqual(len(boxes), 1)
        self.assertAlmostEqual(boxes[0].score, 0.92, places=3)
        self.assertAlmostEqual(boxes[0].x1, 96.0, places=1)
        self.assertAlmostEqual(boxes[0].y1, 96.0, places=1)
        self.assertAlmostEqual(boxes[0].x2, 256.0, places=1)
        self.assertAlmostEqual(boxes[0].y2, 256.0, places=1)
        self.assertEqual(len(boxes[0].landmarks), 5)

    def test_filter_faces_dry_run_and_apply_moves_rejects_and_captions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ds"
            _write_png(root / "good.png")
            _write_png(root / "no_face.png")
            (root / "no_face.txt").write_text("back view", encoding="utf-8")
            _write_png(root / "tiny_face.png")
            _write_png(root / "low_score.png")

            det = _FakeDetector(
                {
                    "good.png": [_box(200, 150, 420, 420, score=0.91)],
                    "no_face.png": [],
                    "tiny_face.png": [_box(10, 10, 40, 40, score=0.88)],
                    "low_score.png": [_box(200, 150, 420, 420, score=0.35)],
                }
            )

            report = audit_dataset(root, check_faces=True, face_detector=det)
            self.assertFalse(report.ready)
            self.assertEqual(
                {i.name for i in report.no_face},
                {"no_face.png", "tiny_face.png", "low_score.png"},
            )

            plan = filter_faces(root, dry_run=True, detector=det)
            self.assertEqual(plan.checked, 4)
            self.assertEqual(plan.kept, 1)
            self.assertEqual(plan.rejected, 3)
            self.assertTrue((root / "no_face.png").is_file())

            applied = filter_faces(root, dry_run=False, detector=det)
            self.assertEqual(applied.kept, 1)
            self.assertEqual(applied.rejected, 3)
            self.assertEqual(applied.captions_moved, 1)
            self.assertTrue((root / "good.png").is_file())
            self.assertTrue((root / "_reject" / "no_face.png").is_file())
            self.assertTrue((root / "_reject" / "no_face.txt").is_file())
            self.assertTrue((root / "_reject" / "tiny_face.png").is_file())
            self.assertTrue((root / "_reject" / "low_score.png").is_file())
