"""Strict Pydantic models for dataset_prep CLI and MCP responses."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class PrepModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FilePlanItem(PrepModel):
    source: str
    destination: str
    action: str
    reason: str = ""


class CopyResult(PrepModel):
    dry_run: bool
    source: str
    destination: str
    copied: int
    captions_copied: int
    skipped_duplicates: int
    skipped_symlinks: int
    skipped_other: int
    items: list[FilePlanItem]
    warnings: list[str] = []


class FlattenResult(PrepModel):
    dry_run: bool
    dataset: str
    moved: int
    captions_moved: int
    duplicates_skipped: int
    symlinks_skipped: int
    dirs_removed: int
    items: list[FilePlanItem]
    warnings: list[str] = []


class ConvertResult(PrepModel):
    dry_run: bool
    dataset: str
    converted: int
    quarantined: int
    deleted: int
    captions_copied: int
    failed: int
    items: list[FilePlanItem]
    errors: list[str] = []


class ImageIssue(PrepModel):
    name: str
    path: str
    issue: str
    detail: str
    width: int | None = None
    height: int | None = None
    aspect_ratio: float | None = None
    convertible_to_png: bool = False


class DuplicateGroup(PrepModel):
    sha256: str
    files: list[str]


class AuditResult(PrepModel):
    dataset: str
    ready: bool
    caption_ready: bool
    min_short_side: int
    warn_short_side: int
    max_aspect_ratio: float
    total_images: int
    supported_images: int
    hidden_files: list[str]
    corrupt_files: list[ImageIssue]
    unsupported_formats: list[ImageIssue]
    low_res: list[ImageIssue]
    warn_low_res: list[ImageIssue]
    weird_aspect: list[ImageIssue]
    no_face: list[ImageIssue] = []
    duplicates: list[DuplicateGroup]
    missing_captions: list[str]
    empty_captions: list[str]
    orphan_captions: list[str]
    unextracted_videos: list[str]
    unextracted_archives: list[str]
    symlinks_skipped: list[str]


class VideoInfo(PrepModel):
    path: str
    width: int
    height: int
    fps: float
    duration_seconds: float
    frame_count: int | None = None


class VideoExtractResult(PrepModel):
    dry_run: bool
    video: str
    output_dir: str
    mode: str
    info: VideoInfo
    extracted: int
    skipped_black: int
    files: list[str]
    warnings: list[str] = []


class ArchiveExtractResult(PrepModel):
    dry_run: bool
    archive: str
    output_dir: str
    format: str
    extracted: int
    skipped_non_image: int
    skipped_duplicates: int
    total_bytes: int
    files: list[str]
    warnings: list[str] = []


class FaceBox(PrepModel):
    x1: float
    y1: float
    x2: float
    y2: float
    width: float
    height: float
    score: float
    area_ratio: float
    landmarks: list[tuple[float, float]] = []


class FaceCheckResult(PrepModel):
    name: str
    path: str
    width: int
    height: int
    has_proper_face: bool
    face_count: int
    best_face: FaceBox | None = None
    reason: str


class RenameResult(PrepModel):
    dry_run: bool
    dataset: str
    pattern: str
    start: int
    sort_by: str
    renamed: int
    captions_renamed: int
    unchanged: int
    skipped_prefix: int = 0
    items: list[FilePlanItem]


class FaceFilterResult(PrepModel):
    dry_run: bool
    dataset: str
    model: str
    min_score: float
    min_face_size: int
    min_face_area_ratio: float
    checked: int
    kept: int
    rejected: int
    captions_moved: int
    items: list[FilePlanItem]
    checks: list[FaceCheckResult]
    errors: list[str] = []


class DedupeGroup(PrepModel):
    keep: str
    duplicates: list[str]
    kind: str


class DedupeResult(PrepModel):
    dry_run: bool
    dataset: str
    total_images: int
    unique_images: int
    exact_duplicates: int
    near_duplicates: int
    quarantined: int
    captions_moved: int
    quarantine_dir: str
    items: list[FilePlanItem]
    groups: list[DedupeGroup]
    warnings: list[str] = []
    errors: list[str] = []
