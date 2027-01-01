"""Local ONNX SCRFD face detection and no-face rejection using numpy + onnxruntime."""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from PIL import Image, ImageOps

from dataset_core.models import FaceBox, FaceCheckResult, FaceFilterResult, FilePlanItem
from dataset_core.paths import (
    DEFAULT_SKIP_DIRS,
    DatasetPrepError,
    is_supported_image_ext,
    iter_regular_files,
    require_existing_dir,
    unique_dest_path,
)

DEFAULT_SCRFD_PATHS = (
    Path.home() / ".insightface" / "models" / "buffalo_l" / "det_10g.onnx",
)
_INPUT_SIZE = 640
_STRIDES = (8, 16, 32)
_NUM_ANCHORS = 2


class FaceDetectorProtocol(Protocol):
    def detect(self, image_path: Path) -> tuple[int, int, list[FaceBox]]:
        """Return (image_width, image_height, detected_faces) sorted by score desc."""
        ...


def resolve_face_model_path(model_path: str | Path | None = None) -> Path:
    """Resolve SCRFD ONNX model path from arg, PODLING_FACE_MODEL, or known host paths."""
    if model_path is not None and str(model_path).strip():
        candidate = Path(model_path).expanduser().resolve()
        if not candidate.is_file():
            raise DatasetPrepError(f"Face detector model not found: {candidate}")
        return candidate
    env_path = os.environ.get("PODLING_FACE_MODEL", "").strip()
    if env_path:
        candidate = Path(env_path).expanduser().resolve()
        if not candidate.is_file():
            raise DatasetPrepError(f"PODLING_FACE_MODEL not found: {candidate}")
        return candidate
    for default in DEFAULT_SCRFD_PATHS:
        if default.is_file():
            return default
    raise DatasetPrepError(
        "No SCRFD ONNX face model found. Set PODLING_FACE_MODEL or pass --model path/to/det_10g.onnx."
    )


def _nms_indices(boxes: Any, scores: Any, iou_threshold: float) -> list[int]:
    """Pure-NumPy greedy Non-Maximum Suppression."""
    import numpy as np  # pyright: ignore[reportMissingImports]

    if len(scores) == 0:
        return []
    order = np.argsort(scores)[::-1]
    x1 = boxes[:, 0]
    y1 = boxes[:, 1]
    x2 = boxes[:, 2]
    y2 = boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)

    keep: list[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(x1[i], x1[rest])
        yy1 = np.maximum(y1[i], y1[rest])
        xx2 = np.minimum(x2[i], x2[rest])
        yy2 = np.minimum(y2[i], y2[rest])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        denom = areas[i] + areas[rest] - inter
        iou = np.where(denom > 0.0, inter / denom, 0.0)
        order = rest[iou <= iou_threshold]
    return keep


def decode_scrfd_outputs(
    outputs: Sequence[Any],
    *,
    img_width: int,
    img_height: int,
    det_scale: float,
    score_threshold: float = 0.5,
    iou_threshold: float = 0.4,
    input_size: int = _INPUT_SIZE,
) -> list[FaceBox]:
    """Decode SCRFD 9-tensor outputs (3 strides x score/bbox/kps) into FaceBox list."""
    import numpy as np  # pyright: ignore[reportMissingImports]

    if len(outputs) < 6:
        raise DatasetPrepError(
            f"Unexpected SCRFD output count ({len(outputs)}); expected 6 or 9 tensors"
        )
    has_kps = len(outputs) >= 9
    fmc = 3

    all_boxes: list[Any] = []
    all_scores: list[Any] = []
    all_kps: list[Any] = []

    for idx, stride in enumerate(_STRIDES):
        scores = np.asarray(outputs[idx], dtype=np.float32).reshape(-1)
        bbox_preds = np.asarray(outputs[idx + fmc], dtype=np.float32) * float(stride)
        kps_preds = (
            np.asarray(outputs[idx + fmc * 2], dtype=np.float32) * float(stride)
            if has_kps
            else None
        )
        grid_h = input_size // stride
        grid_w = input_size // stride
        ys, xs = np.mgrid[:grid_h, :grid_w]
        centers = np.stack((xs, ys), axis=-1).astype(np.float32) * float(stride)
        centers = np.stack([centers] * _NUM_ANCHORS, axis=2).reshape(-1, 2)

        if centers.shape[0] != scores.shape[0]:
            raise DatasetPrepError(
                f"SCRFD stride {stride} anchor mismatch: {centers.shape[0]} vs {scores.shape[0]}"
            )

        pos = np.where(scores >= score_threshold)[0]
        if pos.size == 0:
            continue

        cx = centers[pos, 0]
        cy = centers[pos, 1]
        deltas = bbox_preds[pos]
        x1 = np.clip((cx - deltas[:, 0]) / det_scale, 0.0, float(img_width))
        y1 = np.clip((cy - deltas[:, 1]) / det_scale, 0.0, float(img_height))
        x2 = np.clip((cx + deltas[:, 2]) / det_scale, 0.0, float(img_width))
        y2 = np.clip((cy + deltas[:, 3]) / det_scale, 0.0, float(img_height))
        boxes = np.stack((x1, y1, x2, y2), axis=-1)

        all_boxes.append(boxes)
        all_scores.append(scores[pos])
        if kps_preds is not None:
            kp_raw = kps_preds[pos].reshape(-1, 5, 2)
            kp_dec = np.empty_like(kp_raw)
            kp_dec[:, :, 0] = (cx[:, None] + kp_raw[:, :, 0]) / det_scale
            kp_dec[:, :, 1] = (cy[:, None] + kp_raw[:, :, 1]) / det_scale
            all_kps.append(kp_dec)

    if not all_boxes:
        return []

    boxes_cat = np.concatenate(all_boxes, axis=0)
    scores_cat = np.concatenate(all_scores, axis=0)
    kps_cat = np.concatenate(all_kps, axis=0) if all_kps else None

    keep = _nms_indices(boxes_cat, scores_cat, iou_threshold)
    img_area = float(max(1, img_width * img_height))
    results: list[FaceBox] = []
    for i in keep:
        bx1, by1, bx2, by2 = (float(v) for v in boxes_cat[i])
        bw = max(0.0, bx2 - bx1)
        bh = max(0.0, by2 - by1)
        if bw <= 0.0 or bh <= 0.0:
            continue
        landmarks: list[tuple[float, float]] = []
        if kps_cat is not None:
            landmarks = [
                (round(float(pt[0]), 1), round(float(pt[1]), 1)) for pt in kps_cat[i]
            ]
        results.append(
            FaceBox(
                x1=round(bx1, 1),
                y1=round(by1, 1),
                x2=round(bx2, 1),
                y2=round(by2, 1),
                width=round(bw, 1),
                height=round(bh, 1),
                score=round(float(scores_cat[i]), 4),
                area_ratio=round((bw * bh) / img_area, 5),
                landmarks=landmarks,
            )
        )
    return results


class ScrfdFaceDetector:
    """SCRFD ONNX face detector using Pillow + NumPy + ONNX Runtime (no OpenCV)."""

    def __init__(
        self,
        model_path: str | Path | None = None,
        *,
        score_threshold: float = 0.5,
        iou_threshold: float = 0.4,
        input_size: int = _INPUT_SIZE,
        providers: tuple[str, ...] = ("CPUExecutionProvider",),
        cuda_device_id: int = 0,
    ) -> None:
        try:
            import numpy as _np  # noqa: F401  # pyright: ignore[reportMissingImports]
            import onnxruntime as ort  # pyright: ignore[reportMissingImports]
        except ImportError as exc:
            raise DatasetPrepError(
                "Face detection requires numpy and onnxruntime (`--extra face` or `--extra face-gpu`)."
            ) from exc

        self.model_path = resolve_face_model_path(model_path)
        self.score_threshold = score_threshold
        self.iou_threshold = iou_threshold
        self.input_size = input_size
        available = set(ort.get_available_providers())
        provider_list = [p for p in providers if p in available] or [
            "CPUExecutionProvider"
        ]
        provider_options: list[dict[str, Any]] = [
            {"device_id": cuda_device_id} if p == "CUDAExecutionProvider" else {}
            for p in provider_list
        ]
        self._session = ort.InferenceSession(
            str(self.model_path),
            providers=provider_list,
            provider_options=provider_options,
        )
        self.active_providers = tuple(self._session.get_providers())
        self._input_name = self._session.get_inputs()[0].name

    def detect(self, image_path: Path) -> tuple[int, int, list[FaceBox]]:
        import numpy as np  # pyright: ignore[reportMissingImports]

        size = self.input_size
        with Image.open(image_path) as raw:
            oriented = ImageOps.exif_transpose(raw).convert("RGB")
            img_w, img_h = oriented.size
            im_ratio = img_h / max(1, img_w)
            if im_ratio > 1.0:
                new_h = size
                new_w = max(1, min(size, round(size / im_ratio)))
            else:
                new_w = size
                new_h = max(1, min(size, round(size * im_ratio)))
            det_scale = new_h / max(1, img_h)
            resized = oriented.resize((new_w, new_h), Image.Resampling.BILINEAR)

        canvas = np.zeros((size, size, 3), dtype=np.uint8)
        canvas[:new_h, :new_w, :] = np.asarray(resized, dtype=np.uint8)
        blob = (canvas.astype(np.float32) - 127.5) / 128.0
        blob = np.transpose(blob, (2, 0, 1))[None, ...]

        outputs = self._session.run(None, {self._input_name: blob})
        faces = decode_scrfd_outputs(
            outputs,
            img_width=img_w,
            img_height=img_h,
            det_scale=det_scale,
            score_threshold=self.score_threshold,
            iou_threshold=self.iou_threshold,
            input_size=size,
        )
        return img_w, img_h, faces


def evaluate_face_presence(
    image_path: Path,
    detector: FaceDetectorProtocol,
    *,
    min_score: float = 0.5,
    min_face_size: int = 48,
    min_face_area_ratio: float = 0.005,
    dataset_root: Path | None = None,
) -> FaceCheckResult:
    """Detect faces on one image and judge whether it contains a proper face."""
    rel = str(image_path.relative_to(dataset_root)) if dataset_root else image_path.name
    img_w, img_h, faces = detector.detect(image_path)
    proper = [
        face
        for face in faces
        if face.score >= min_score
        and min(face.width, face.height) >= min_face_size
        and face.area_ratio >= min_face_area_ratio
    ]
    if proper:
        best = max(proper, key=lambda f: (f.score, f.area_ratio))
        return FaceCheckResult(
            name=image_path.name,
            path=rel,
            width=img_w,
            height=img_h,
            has_proper_face=True,
            face_count=len(proper),
            best_face=best,
            reason="ok",
        )
    if not faces:
        return FaceCheckResult(
            name=image_path.name,
            path=rel,
            width=img_w,
            height=img_h,
            has_proper_face=False,
            face_count=0,
            reason="no_face_detected",
        )
    best_raw = max(faces, key=lambda f: (f.score, f.area_ratio))
    if best_raw.score < min_score:
        reason = f"low_score:{best_raw.score:.3f}<{min_score:.3f}"
    elif min(best_raw.width, best_raw.height) < min_face_size:
        reason = f"face_too_small:{min(best_raw.width, best_raw.height):.0f}px<{min_face_size}px"
    else:
        reason = (
            f"face_area_too_small:{best_raw.area_ratio:.4f}<{min_face_area_ratio:.4f}"
        )
    return FaceCheckResult(
        name=image_path.name,
        path=rel,
        width=img_w,
        height=img_h,
        has_proper_face=False,
        face_count=len(faces),
        best_face=best_raw,
        reason=reason,
    )


def filter_faces(
    dataset_dir: str | Path,
    *,
    dry_run: bool = True,
    min_score: float = 0.5,
    min_face_size: int = 48,
    min_face_area_ratio: float = 0.005,
    iou_threshold: float = 0.4,
    input_size: int = _INPUT_SIZE,
    providers: tuple[str, ...] = ("CPUExecutionProvider",),
    cuda_device_id: int = 0,
    reject_dir_name: str = "_reject",
    recursive: bool = False,
    model_path: str | Path | None = None,
    detector: FaceDetectorProtocol | None = None,
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS,
) -> FaceFilterResult:
    """Reject images lacking a proper face into _reject/ (dry-run by default)."""
    if not (0.0 < min_score < 1.0):
        raise DatasetPrepError("min_score must be between 0 and 1")
    if min_face_size <= 0:
        raise DatasetPrepError("min_face_size must be positive")
    if not (0.0 <= min_face_area_ratio < 1.0):
        raise DatasetPrepError("min_face_area_ratio must be in [0, 1)")
    if Path(reject_dir_name).name != reject_dir_name or reject_dir_name in (
        "",
        ".",
        "..",
    ):
        raise DatasetPrepError(f"Invalid reject_dir_name: {reject_dir_name!r}")

    root = require_existing_dir(dataset_dir, label="dataset directory")
    active_detector: FaceDetectorProtocol = detector or ScrfdFaceDetector(
        model_path=model_path,
        # Fetch slightly below min_score so diagnostics distinguish low_score vs no_face.
        score_threshold=min(0.25, min_score),
        iou_threshold=iou_threshold,
        input_size=input_size,
        providers=providers,
        cuda_device_id=cuda_device_id,
    )
    resolved_model = (
        str(active_detector.model_path)
        if isinstance(active_detector, ScrfdFaceDetector)
        else "injected"
    )

    effective_skip = skip_dirs | {reject_dir_name}
    files, _ = iter_regular_files(
        root, recursive=recursive, include_hidden=False, skip_dirs=effective_skip
    )
    images = [path for path in files if is_supported_image_ext(path)]

    reject_root = root / reject_dir_name
    items: list[FilePlanItem] = []
    checks: list[FaceCheckResult] = []
    errors: list[str] = []
    kept = 0
    rejected = 0
    captions_moved = 0

    for image_path in images:
        try:
            check = evaluate_face_presence(
                image_path,
                active_detector,
                min_score=min_score,
                min_face_size=min_face_size,
                min_face_area_ratio=min_face_area_ratio,
                dataset_root=root,
            )
        except Exception as exc:  # noqa: BLE001 — isolate per-image decode errors
            errors.append(f"{image_path.name}: {exc}")
            continue

        checks.append(check)
        if check.has_proper_face:
            kept += 1
            continue

        rejected += 1
        rel = image_path.relative_to(root)
        dest_parent = reject_root / rel.parent
        dest_path = unique_dest_path(dest_parent, image_path.name)
        if not dry_run:
            dest_parent.mkdir(parents=True, exist_ok=True)
            os.replace(image_path, dest_path)
        items.append(
            FilePlanItem(
                source=str(image_path),
                destination=str(dest_path),
                action="would_reject" if dry_run else "rejected",
                reason=check.reason,
            )
        )

        caption_src = image_path.with_suffix(".txt")
        if caption_src.is_file() and not caption_src.is_symlink():
            caption_dst = dest_path.with_suffix(".txt")
            if not caption_dst.exists():
                if not dry_run:
                    os.replace(caption_src, caption_dst)
                captions_moved += 1

    return FaceFilterResult(
        dry_run=dry_run,
        dataset=str(root),
        model=resolved_model,
        min_score=min_score,
        min_face_size=min_face_size,
        min_face_area_ratio=min_face_area_ratio,
        checked=len(checks),
        kept=kept,
        rejected=rejected,
        captions_moved=captions_moved,
        items=items,
        checks=checks,
        errors=errors,
    )
