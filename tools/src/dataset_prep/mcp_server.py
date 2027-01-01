"""Local stdio MCP server (`podling-prep-mcp`) wrapping dataset_prep."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from dataset_core.config import load_config
from dataset_core.paths import DatasetPrepError, allowed_roots_scope

from .dataset.audit import audit_dataset
from .dataset.convert import convert_avif_to_png, convert_images
from .dataset.copy import copy_to_dataset
from .dataset.dedupe import dedupe_dataset
from .dataset.flatten import flatten_dataset
from .dataset.rename import rename_dataset
from .face.detection import filter_faces
from .media.archives import extract_comic_archive
from .media.video import extract_video_frames, probe_video

SERVER_INSTRUCTIONS = (
    "Local host-side dataset preparation MCP for Podling/Fizgig. "
    "Settings and model paths load from ~/.config/podling-prep/config.toml (or PODLING_PREP_CONFIG); "
    "call get_config to inspect active thresholds, roots, and detector paths. "
    "All mutating tools default to dry_run=True; always preview the plan first "
    "and pass dry_run=False only after reviewing conflicts/duplicates/rejects. "
    "AVIF conversion writes lossless PNG and quarantines originals into _originals/ by default."
)


def create_server() -> MCPServer:
    server = MCPServer("podling-dataset-prep", instructions=SERVER_INSTRUCTIONS)
    read = ToolAnnotations(read_only_hint=True, destructive_hint=False)
    write = ToolAnnotations(read_only_hint=False, destructive_hint=False)

    @server.tool(annotations=read, name="get_config")
    def tool_get_config() -> dict[str, Any]:
        """Return the resolved TOML/env/default configuration (paths, model locations, thresholds)."""
        try:
            return load_config().model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=read, name="audit_dataset")
    def tool_audit_dataset(
        dataset: str,
        min_short_side: int | None = None,
        warn_short_side: int | None = None,
        max_aspect_ratio: float | None = None,
        recursive: bool = False,
        check_duplicates: bool = True,
        check_captions: bool = True,
        check_integrity: bool = True,
        check_faces: bool = False,
        face_model: str | None = None,
        min_face_score: float | None = None,
        min_face_size: int | None = None,
        min_face_area_ratio: float | None = None,
    ) -> dict[str, Any]:
        """Audit a dataset directory for corrupt files, hidden leftovers, AVIF/unsupported formats, low resolution, extreme aspect ratios, duplicates, caption coverage, and optional SCRFD face presence."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return audit_dataset(
                    dataset,
                    min_short_side=min_short_side
                    if min_short_side is not None
                    else cfg.audit.min_short_side,
                    warn_short_side=warn_short_side
                    if warn_short_side is not None
                    else cfg.audit.warn_short_side,
                    max_aspect_ratio=max_aspect_ratio
                    if max_aspect_ratio is not None
                    else cfg.audit.max_aspect_ratio,
                    recursive=recursive,
                    check_duplicates=check_duplicates,
                    check_captions=check_captions,
                    check_integrity=check_integrity,
                    check_faces=check_faces,
                    face_model=face_model or cfg.models.face_detector or None,
                    min_face_score=min_face_score
                    if min_face_score is not None
                    else cfg.face.min_score,
                    min_face_size=min_face_size
                    if min_face_size is not None
                    else cfg.face.min_face_size,
                    min_face_area_ratio=min_face_area_ratio
                    if min_face_area_ratio is not None
                    else cfg.face.min_face_area_ratio,
                    face_iou_threshold=cfg.face.iou_threshold,
                    face_input_size=cfg.face.input_size,
                    face_providers=tuple(cfg.face.providers),
                    face_cuda_device_id=cfg.face.cuda_device_id,
                    skip_dirs=frozenset(cfg.paths.skip_dirs),
                ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="filter_faces")
    def tool_filter_faces(
        dataset: str,
        dry_run: bool = True,
        min_score: float | None = None,
        min_face_size: int | None = None,
        min_face_area_ratio: float | None = None,
        reject_dir_name: str | None = None,
        recursive: bool = False,
        model_path: str | None = None,
    ) -> dict[str, Any]:
        """Run SCRFD ONNX face detection and quarantine images without a proper face into _reject/."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return filter_faces(
                    dataset,
                    dry_run=dry_run,
                    min_score=min_score
                    if min_score is not None
                    else cfg.face.min_score,
                    min_face_size=min_face_size
                    if min_face_size is not None
                    else cfg.face.min_face_size,
                    min_face_area_ratio=min_face_area_ratio
                    if min_face_area_ratio is not None
                    else cfg.face.min_face_area_ratio,
                    iou_threshold=cfg.face.iou_threshold,
                    input_size=cfg.face.input_size,
                    providers=tuple(cfg.face.providers),
                    cuda_device_id=cfg.face.cuda_device_id,
                    reject_dir_name=reject_dir_name or cfg.paths.reject_dir,
                    recursive=recursive,
                    model_path=model_path or cfg.models.face_detector or None,
                    skip_dirs=frozenset(cfg.paths.skip_dirs),
                ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=read, name="probe_video")
    def tool_probe_video(video_path: str) -> dict[str, Any]:
        """Read width, height, FPS, duration, and frame count of a local video via ffprobe."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return probe_video(video_path).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="copy_to_dataset")
    def tool_copy_to_dataset(
        source: str,
        destination: str,
        dry_run: bool = True,
        include_captions: bool = True,
        dedupe: bool = True,
        include_unsupported: bool = True,
        prefix_with_subdir: bool = False,
    ) -> dict[str, Any]:
        """Copy images (and optional paired .txt captions) into a dataset directory with SHA-256 deduplication."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return copy_to_dataset(
                    source,
                    destination,
                    dry_run=dry_run,
                    include_captions=include_captions,
                    dedupe=dedupe,
                    include_unsupported=include_unsupported,
                    prefix_with_subdir=prefix_with_subdir,
                    skip_dirs=frozenset(cfg.paths.skip_dirs),
                ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="flatten_dataset")
    def tool_flatten_dataset(
        dataset: str,
        dry_run: bool = True,
        prefix_with_subdir: bool = True,
        dedupe: bool = True,
        remove_empty_dirs: bool = True,
    ) -> dict[str, Any]:
        """Move images (and paired .txt sidecars) from nested subdirectories into the dataset root safely."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return flatten_dataset(
                    dataset,
                    dry_run=dry_run,
                    prefix_with_subdir=prefix_with_subdir,
                    dedupe=dedupe,
                    remove_empty_dirs=remove_empty_dirs,
                    skip_dirs=frozenset(cfg.paths.skip_dirs),
                ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="dedupe_dataset")
    def tool_dedupe_dataset(
        dataset: str,
        dry_run: bool = True,
        recursive: bool = False,
        dhash_max_distance: int | None = None,
        max_mae: float | None = None,
        max_aspect_delta: float | None = None,
        quarantine_dir_name: str | None = None,
        skip_prefixes: list[str] | None = None,
    ) -> dict[str, Any]:
        """Detect exact and near-duplicate images and quarantine extra copies into _duplicates/."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return dedupe_dataset(
                    dataset,
                    dry_run=dry_run,
                    recursive=recursive,
                    dhash_max_distance=dhash_max_distance
                    if dhash_max_distance is not None
                    else cfg.dedupe.dhash_max_distance,
                    max_mae=max_mae if max_mae is not None else cfg.dedupe.max_mae,
                    max_aspect_delta=max_aspect_delta
                    if max_aspect_delta is not None
                    else cfg.dedupe.max_aspect_delta,
                    quarantine_dir_name=quarantine_dir_name
                    or cfg.dedupe.quarantine_dir,
                    skip_prefixes=tuple(skip_prefixes)
                    if skip_prefixes is not None
                    else tuple(cfg.dedupe.skip_prefixes),
                    skip_dirs=frozenset(cfg.paths.skip_dirs),
                ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="convert_images")
    def tool_convert_images(
        dataset: str,
        dry_run: bool = True,
        target_format: Literal["png", "jpg", "webp"] | None = None,
        source_formats: list[str] | None = None,
        quality: int | None = None,
        recursive: bool = False,
        delete_originals: bool = False,
        originals_dir_name: str | None = None,
    ) -> dict[str, Any]:
        """Convert images to target_format (default from config: lossless PNG), quarantining originals to _originals/ by default."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return convert_images(
                    dataset,
                    dry_run=dry_run,
                    target_format=target_format or cfg.convert.target_format,
                    source_formats=source_formats,
                    quality=quality if quality is not None else cfg.convert.quality,
                    recursive=recursive,
                    delete_originals=delete_originals,
                    originals_dir_name=originals_dir_name or cfg.paths.originals_dir,
                    skip_dirs=frozenset(cfg.paths.skip_dirs),
                ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="convert_avif_to_png")
    def tool_convert_avif_to_png(
        dataset: str,
        dry_run: bool = True,
        recursive: bool = False,
        delete_originals: bool = False,
        originals_dir_name: str | None = None,
    ) -> dict[str, Any]:
        """Convert AVIF images to lossless PNG and quarantine originals into _originals/ by default."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return convert_avif_to_png(
                    dataset,
                    dry_run=dry_run,
                    recursive=recursive,
                    delete_originals=delete_originals,
                    originals_dir_name=originals_dir_name or cfg.paths.originals_dir,
                    skip_dirs=frozenset(cfg.paths.skip_dirs),
                ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="extract_video_frames")
    def tool_extract_video_frames(
        video_path: str,
        output_dir: str,
        dry_run: bool = True,
        mode: Literal["interval", "scene"] | None = None,
        interval_seconds: float | None = None,
        scene_threshold: float | None = None,
        max_frames: int | None = None,
        skip_black_frames: bool | None = None,
        prefix: str | None = None,
    ) -> dict[str, Any]:
        """Extract lossless PNG frames from a local video via ffmpeg, skipping blank black frames by default."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return extract_video_frames(
                    video_path,
                    output_dir,
                    dry_run=dry_run,
                    mode=mode or cfg.video.default_mode,
                    interval_seconds=interval_seconds
                    if interval_seconds is not None
                    else cfg.video.interval_seconds,
                    scene_threshold=scene_threshold
                    if scene_threshold is not None
                    else cfg.video.scene_threshold,
                    max_frames=max_frames
                    if max_frames is not None
                    else cfg.video.max_frames,
                    skip_black_frames=skip_black_frames
                    if skip_black_frames is not None
                    else cfg.video.skip_black_frames,
                    black_luma_threshold=cfg.video.black_luma_threshold,
                    prefix=prefix,
                ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="extract_comic_archive")
    def tool_extract_comic_archive(
        archive_path: str,
        output_dir: str,
        dry_run: bool = True,
        flatten: bool = True,
        dedupe: bool = True,
        prefix: str | None = None,
    ) -> dict[str, Any]:
        """Safely extract images from .cbz/.zip, .cbr/.rar, .cb7/.7z, or .cbt/.tar* with traversal and size guards."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return extract_comic_archive(
                    archive_path,
                    output_dir,
                    dry_run=dry_run,
                    flatten=flatten,
                    dedupe=dedupe,
                    prefix=prefix,
                    max_files=cfg.archives.max_files,
                    max_single_bytes=cfg.archives.max_single_bytes,
                    max_total_bytes=cfg.archives.max_total_bytes,
                ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="rename_dataset")
    def tool_rename_dataset(
        dataset: str,
        dry_run: bool = True,
        pattern: str | None = None,
        start: int | None = None,
        sort_by: Literal["name", "mtime", "sha256"] | None = None,
        prefix: str | None = None,
        skip_prefixes: list[str] | None = None,
    ) -> dict[str, Any]:
        """Rename visible images (and paired .txt sidecars) uniformly using two-phase collision-safe staging while preserving configured prefixes (default: FaceCrop_)."""
        try:
            cfg = load_config()
            with allowed_roots_scope(cfg.paths.allowed_roots):
                return rename_dataset(
                    dataset,
                    dry_run=dry_run,
                    pattern=pattern or cfg.naming.pattern,
                    start=start if start is not None else cfg.naming.start,
                    sort_by=sort_by or cfg.naming.sort_by,
                    prefix=prefix,
                    skip_prefixes=tuple(skip_prefixes)
                    if skip_prefixes is not None
                    else tuple(cfg.naming.skip_prefixes),
                    skip_dirs=frozenset(cfg.paths.skip_dirs),
                ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    return server


def main() -> None:
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
