"""Dataset readiness audit: integrity, resolution, aspect ratio, formats, dupes, captions."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageOps

from dataset_core.models import AuditResult, DuplicateGroup, ImageIssue
from dataset_core.paths import (
    DEFAULT_SKIP_DIRS,
    DatasetPrepError,
    is_archive_path,
    is_convertible_avif,
    is_hidden_name,
    is_image_ext,
    is_supported_image_ext,
    is_video_path,
    iter_regular_files,
    require_existing_dir,
    sha256_file,
)

from ..face.detection import (
    FaceDetectorProtocol,
    ScrfdFaceDetector,
    evaluate_face_presence,
)


def _inspect_image(path: Path) -> tuple[int, int]:
    """Decode image fully to verify integrity and return EXIF-oriented (width, height)."""
    with Image.open(path) as raw:
        raw.load()
        oriented = ImageOps.exif_transpose(raw)
        return oriented.size


def _peek_size(path: Path) -> tuple[int, int]:
    with Image.open(path) as raw:
        oriented = ImageOps.exif_transpose(raw)
        return oriented.size


def audit_dataset(
    dataset_dir: str | Path,
    *,
    min_short_side: int = 512,
    warn_short_side: int = 768,
    max_aspect_ratio: float = 2.5,
    recursive: bool = False,
    check_duplicates: bool = True,
    check_captions: bool = True,
    check_integrity: bool = True,
    check_faces: bool = False,
    face_model: str | Path | None = None,
    min_face_score: float = 0.5,
    min_face_size: int = 48,
    min_face_area_ratio: float = 0.005,
    face_iou_threshold: float = 0.4,
    face_input_size: int = 640,
    face_providers: tuple[str, ...] = ("CPUExecutionProvider",),
    face_cuda_device_id: int = 0,
    face_detector: FaceDetectorProtocol | None = None,
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS,
) -> AuditResult:
    """Audit a dataset directory for Fizgig training readiness (read-only)."""
    if min_short_side <= 0 or warn_short_side < min_short_side:
        raise DatasetPrepError(
            "Thresholds must satisfy 0 < min_short_side <= warn_short_side"
        )
    if max_aspect_ratio <= 1.0:
        raise DatasetPrepError("max_aspect_ratio must be greater than 1.0")

    root = require_existing_dir(dataset_dir, label="dataset directory")
    files, symlinks = iter_regular_files(
        root, recursive=recursive, include_hidden=True, skip_dirs=skip_dirs
    )

    hidden_files: list[str] = []
    corrupt_files: list[ImageIssue] = []
    unsupported_formats: list[ImageIssue] = []
    low_res: list[ImageIssue] = []
    warn_low_res: list[ImageIssue] = []
    weird_aspect: list[ImageIssue] = []
    no_face: list[ImageIssue] = []
    missing_captions: list[str] = []
    empty_captions: list[str] = []
    unextracted_videos: list[str] = []
    unextracted_archives: list[str] = []

    active_face_detector: FaceDetectorProtocol | None = None
    if check_faces:
        active_face_detector = face_detector or ScrfdFaceDetector(
            model_path=face_model,
            score_threshold=min(0.25, min_face_score),
            iou_threshold=face_iou_threshold,
            input_size=face_input_size,
            providers=face_providers,
            cuda_device_id=face_cuda_device_id,
        )

    hash_buckets: dict[str, list[str]] = defaultdict(list)
    visible_image_stems: set[str] = set()
    caption_files: dict[str, Path] = {}
    total_images = 0
    supported_images = 0

    for file_path in files:
        rel = str(file_path.relative_to(root))
        hidden = is_hidden_name(file_path.name)
        if hidden:
            hidden_files.append(rel)

        if is_video_path(file_path):
            unextracted_videos.append(rel)
            continue
        if is_archive_path(file_path):
            unextracted_archives.append(rel)
            continue
        if file_path.suffix.lower() == ".txt" and not hidden:
            stem_key = str(file_path.relative_to(root).with_suffix("")).casefold()
            caption_files[stem_key] = file_path
            continue
        if not is_image_ext(file_path):
            continue

        if hidden:
            if check_integrity:
                try:
                    _inspect_image(file_path)
                except Exception as exc:  # noqa: BLE001 — capture corrupt temp dotfiles
                    corrupt_files.append(
                        ImageIssue(
                            name=file_path.name,
                            path=rel,
                            issue="corrupt",
                            detail=str(exc),
                        )
                    )
            continue

        total_images += 1
        stem_key = str(file_path.relative_to(root).with_suffix("")).casefold()
        visible_image_stems.add(stem_key)

        supported = is_supported_image_ext(file_path)
        if supported:
            supported_images += 1
        else:
            unsupported_formats.append(
                ImageIssue(
                    name=file_path.name,
                    path=rel,
                    issue="unsupported_format",
                    detail=f"Format {file_path.suffix.lower()} is not directly accepted by Fizgig",
                    convertible_to_png=is_convertible_avif(file_path),
                )
            )

        try:
            width, height = (
                _inspect_image(file_path) if check_integrity else _peek_size(file_path)
            )
        except Exception as exc:  # noqa: BLE001 — report corrupt/unreadable image
            corrupt_files.append(
                ImageIssue(
                    name=file_path.name,
                    path=rel,
                    issue="corrupt",
                    detail=str(exc),
                    convertible_to_png=is_convertible_avif(file_path),
                )
            )
            continue

        short_side = min(width, height)
        long_side = max(width, height)
        ratio = round(long_side / max(1, short_side), 3)

        if short_side < min_short_side:
            low_res.append(
                ImageIssue(
                    name=file_path.name,
                    path=rel,
                    issue="low_res",
                    detail=f"Short side {short_side}px < minimum {min_short_side}px",
                    width=width,
                    height=height,
                    aspect_ratio=ratio,
                )
            )
        elif short_side < warn_short_side:
            warn_low_res.append(
                ImageIssue(
                    name=file_path.name,
                    path=rel,
                    issue="warn_low_res",
                    detail=f"Short side {short_side}px < recommended {warn_short_side}px",
                    width=width,
                    height=height,
                    aspect_ratio=ratio,
                )
            )

        if ratio > max_aspect_ratio:
            weird_aspect.append(
                ImageIssue(
                    name=file_path.name,
                    path=rel,
                    issue="weird_aspect",
                    detail=f"Aspect ratio {ratio:.2f}:1 exceeds {max_aspect_ratio:.2f}:1",
                    width=width,
                    height=height,
                    aspect_ratio=ratio,
                )
            )

        if check_duplicates:
            hash_buckets[sha256_file(file_path)].append(rel)

        if active_face_detector is not None and supported:
            face_check = evaluate_face_presence(
                file_path,
                active_face_detector,
                min_score=min_face_score,
                min_face_size=min_face_size,
                min_face_area_ratio=min_face_area_ratio,
                dataset_root=root,
            )
            if not face_check.has_proper_face:
                no_face.append(
                    ImageIssue(
                        name=file_path.name,
                        path=rel,
                        issue="no_face",
                        detail=face_check.reason,
                        width=width,
                        height=height,
                        aspect_ratio=ratio,
                    )
                )

    duplicates = [
        DuplicateGroup(sha256=digest, files=paths)
        for digest, paths in sorted(hash_buckets.items())
        if len(paths) > 1
    ]

    orphan_captions: list[str] = []
    if check_captions:
        for file_path in files:
            if is_hidden_name(file_path.name) or not is_image_ext(file_path):
                continue
            rel = str(file_path.relative_to(root))
            stem_key = str(file_path.relative_to(root).with_suffix("")).casefold()
            cap_path = caption_files.get(stem_key)
            if cap_path is None:
                missing_captions.append(rel)
            else:
                text = cap_path.read_text(encoding="utf-8", errors="replace").strip()
                if not text:
                    empty_captions.append(rel)

        orphan_captions = sorted(
            str(cap_path.relative_to(root))
            for stem_key, cap_path in caption_files.items()
            if stem_key not in visible_image_stems
        )

    ready = not any(
        (
            corrupt_files,
            unsupported_formats,
            low_res,
            weird_aspect,
            no_face,
            unextracted_videos,
            unextracted_archives,
        )
    )
    caption_ready = ready and not missing_captions and not empty_captions

    return AuditResult(
        dataset=str(root),
        ready=ready,
        caption_ready=caption_ready,
        min_short_side=min_short_side,
        warn_short_side=warn_short_side,
        max_aspect_ratio=max_aspect_ratio,
        total_images=total_images,
        supported_images=supported_images,
        hidden_files=hidden_files,
        corrupt_files=corrupt_files,
        unsupported_formats=unsupported_formats,
        low_res=low_res,
        warn_low_res=warn_low_res,
        weird_aspect=weird_aspect,
        no_face=no_face,
        duplicates=duplicates,
        missing_captions=missing_captions,
        empty_captions=empty_captions,
        orphan_captions=orphan_captions,
        unextracted_videos=unextracted_videos,
        unextracted_archives=unextracted_archives,
        symlinks_skipped=[str(path.relative_to(root)) for path in symlinks],
    )
