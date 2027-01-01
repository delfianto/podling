"""Unified JSON-output CLI (`podling-prep`) for local dataset preparation."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Literal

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


def _print_json(data: object) -> None:
    json.dump(data, sys.stdout, indent=2)
    sys.stdout.write("\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="podling-prep",
        description="Local host-side dataset intake, hygiene, audit, face filtering, extraction, and AVIF-to-PNG tooling.",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to TOML config file (overrides PODLING_PREP_CONFIG and default search paths).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("show-config", help="Print the active resolved configuration.")

    p_audit = sub.add_parser("audit", help="Audit a dataset folder for readiness.")
    p_audit.add_argument("dataset", help="Path to the dataset directory.")
    p_audit.add_argument("--min-short-side", type=int, default=None)
    p_audit.add_argument("--warn-short-side", type=int, default=None)
    p_audit.add_argument("--max-aspect-ratio", type=float, default=None)
    p_audit.add_argument("--recursive", action="store_true")
    p_audit.add_argument("--no-duplicates", action="store_true")
    p_audit.add_argument("--no-captions", action="store_true")
    p_audit.add_argument("--no-integrity", action="store_true")
    p_audit.add_argument("--check-faces", action="store_true")
    p_audit.add_argument("--face-model", default=None)
    p_audit.add_argument("--min-face-score", type=float, default=None)
    p_audit.add_argument("--min-face-size", type=int, default=None)
    p_audit.add_argument("--min-face-area-ratio", type=float, default=None)
    p_audit.add_argument("--fail-on-issues", action="store_true")

    p_face = sub.add_parser(
        "filter-faces",
        help="Quarantine images without a proper detected face into _reject/.",
    )
    p_face.add_argument("dataset", help="Path to the dataset directory.")
    p_face.add_argument("--apply", action="store_true", help="Move rejected images.")
    p_face.add_argument("--min-score", type=float, default=None)
    p_face.add_argument("--min-face-size", type=int, default=None)
    p_face.add_argument("--min-face-area-ratio", type=float, default=None)
    p_face.add_argument("--reject-dir", default=None)
    p_face.add_argument("--recursive", action="store_true")
    p_face.add_argument("--model", default=None)

    p_copy = sub.add_parser("copy", help="Copy images into a dataset directory.")
    p_copy.add_argument("source", help="Source directory.")
    p_copy.add_argument("destination", help="Target dataset directory.")
    p_copy.add_argument("--apply", action="store_true", help="Write changes to disk.")
    p_copy.add_argument("--no-captions", action="store_true")
    p_copy.add_argument("--no-dedupe", action="store_true")
    p_copy.add_argument("--supported-only", action="store_true")
    p_copy.add_argument("--prefix-subdir", action="store_true")

    p_flat = sub.add_parser(
        "flatten", help="Flatten nested subdirectories into the dataset root."
    )
    p_flat.add_argument("dataset", help="Path to the dataset directory.")
    p_flat.add_argument("--apply", action="store_true", help="Move files on disk.")
    p_flat.add_argument("--no-prefix", action="store_true")
    p_flat.add_argument("--no-dedupe", action="store_true")
    p_flat.add_argument("--keep-empty-dirs", action="store_true")

    p_dedupe = sub.add_parser(
        "dedupe",
        help="Quarantine exact and near-duplicate images into _duplicates/.",
    )
    p_dedupe.add_argument("dataset", help="Path to the dataset directory.")
    p_dedupe.add_argument(
        "--apply", action="store_true", help="Move duplicate files to quarantine."
    )
    p_dedupe.add_argument("--recursive", action="store_true")
    p_dedupe.add_argument("--dhash-distance", type=int, default=None)
    p_dedupe.add_argument("--max-mae", type=float, default=None)
    p_dedupe.add_argument("--max-aspect-delta", type=float, default=None)
    p_dedupe.add_argument("--quarantine-dir", default=None)
    p_dedupe.add_argument(
        "--skip-prefix",
        action="append",
        default=None,
        help="Case-insensitive filename prefix to ignore (repeatable; default from config).",
    )

    p_conv = sub.add_parser("convert-avif", help="Convert AVIF images to lossless PNG.")
    p_conv.add_argument("dataset", help="Path to the dataset directory.")
    p_conv.add_argument("--apply", action="store_true", help="Write PNGs on disk.")
    p_conv.add_argument("--recursive", action="store_true")
    p_conv.add_argument("--delete-originals", action="store_true")
    p_conv.add_argument("--originals-dir", default=None)

    p_cimg = sub.add_parser(
        "convert",
        help="Convert images to the configured target format (default: lossless PNG).",
    )
    p_cimg.add_argument("dataset", help="Path to the dataset directory.")
    p_cimg.add_argument("--apply", action="store_true", help="Write converted files.")
    p_cimg.add_argument(
        "--format",
        dest="target_format",
        choices=["png", "jpg", "webp"],
        default=None,
    )
    p_cimg.add_argument(
        "--from",
        dest="source_formats",
        default=None,
        help="Comma-separated source extensions to convert (e.g. jpg,jpeg,avif).",
    )
    p_cimg.add_argument("--quality", type=int, default=None)
    p_cimg.add_argument("--recursive", action="store_true")
    p_cimg.add_argument("--delete-originals", action="store_true")
    p_cimg.add_argument("--originals-dir", default=None)

    p_probe = sub.add_parser("probe-video", help="Inspect video metadata via ffprobe.")
    p_probe.add_argument("video", help="Path to video file.")

    p_vid = sub.add_parser(
        "extract-video", help="Extract PNG frames from a video via ffmpeg."
    )
    p_vid.add_argument("video", help="Path to video file.")
    p_vid.add_argument("output_dir", help="Destination dataset directory.")
    p_vid.add_argument("--apply", action="store_true", help="Extract frames to disk.")
    p_vid.add_argument("--mode", choices=["interval", "scene"], default=None)
    p_vid.add_argument("--interval-seconds", type=float, default=None)
    p_vid.add_argument("--scene-threshold", type=float, default=None)
    p_vid.add_argument("--max-frames", type=int, default=None)
    p_vid.add_argument("--keep-black", action="store_true")
    p_vid.add_argument("--prefix", default=None)

    p_arc = sub.add_parser(
        "extract-archive",
        help="Extract images safely from .cbz/.zip, .cbr/.rar, .cb7/.7z, or .cbt/.tar*.",
    )
    p_arc.add_argument("archive", help="Path to archive file.")
    p_arc.add_argument("output_dir", help="Destination dataset directory.")
    p_arc.add_argument("--apply", action="store_true", help="Extract images to disk.")
    p_arc.add_argument("--no-flatten", action="store_true")
    p_arc.add_argument("--no-dedupe", action="store_true")
    p_arc.add_argument("--prefix", default=None)

    p_ren = sub.add_parser(
        "rename",
        help="Rename visible images (and paired .txt sidecars) uniformly in two phases.",
    )
    p_ren.add_argument("dataset", help="Path to the dataset directory.")
    p_ren.add_argument("--apply", action="store_true", help="Rename files on disk.")
    p_ren.add_argument(
        "--pattern",
        default=None,
        help="Filename stem pattern using {dataset} and {index[:0Nd]} (default from config).",
    )
    p_ren.add_argument("--start", type=int, default=None)
    p_ren.add_argument("--sort-by", choices=["name", "mtime", "sha256"], default=None)
    p_ren.add_argument("--prefix", default=None)
    p_ren.add_argument(
        "--skip-prefix",
        action="append",
        default=None,
        help="Case-insensitive filename prefix to preserve (repeatable; defaults from config).",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
        skip_dirs = frozenset(cfg.paths.skip_dirs)

        if args.command == "show-config":
            _print_json(cfg.model_dump(mode="json"))
            return 0

        with allowed_roots_scope(cfg.paths.allowed_roots):
            if args.command == "audit":
                res = audit_dataset(
                    args.dataset,
                    min_short_side=args.min_short_side
                    if args.min_short_side is not None
                    else cfg.audit.min_short_side,
                    warn_short_side=args.warn_short_side
                    if args.warn_short_side is not None
                    else cfg.audit.warn_short_side,
                    max_aspect_ratio=args.max_aspect_ratio
                    if args.max_aspect_ratio is not None
                    else cfg.audit.max_aspect_ratio,
                    recursive=args.recursive,
                    check_duplicates=not args.no_duplicates,
                    check_captions=not args.no_captions,
                    check_integrity=not args.no_integrity,
                    check_faces=args.check_faces,
                    face_model=args.face_model or cfg.models.face_detector or None,
                    min_face_score=args.min_face_score
                    if args.min_face_score is not None
                    else cfg.face.min_score,
                    min_face_size=args.min_face_size
                    if args.min_face_size is not None
                    else cfg.face.min_face_size,
                    min_face_area_ratio=args.min_face_area_ratio
                    if args.min_face_area_ratio is not None
                    else cfg.face.min_face_area_ratio,
                    face_iou_threshold=cfg.face.iou_threshold,
                    face_input_size=cfg.face.input_size,
                    face_providers=tuple(cfg.face.providers),
                    face_cuda_device_id=cfg.face.cuda_device_id,
                    skip_dirs=skip_dirs,
                )
                _print_json(res.model_dump(mode="json"))
                return 1 if args.fail_on_issues and not res.ready else 0

            if args.command == "filter-faces":
                res = filter_faces(
                    args.dataset,
                    dry_run=not args.apply,
                    min_score=args.min_score
                    if args.min_score is not None
                    else cfg.face.min_score,
                    min_face_size=args.min_face_size
                    if args.min_face_size is not None
                    else cfg.face.min_face_size,
                    min_face_area_ratio=args.min_face_area_ratio
                    if args.min_face_area_ratio is not None
                    else cfg.face.min_face_area_ratio,
                    iou_threshold=cfg.face.iou_threshold,
                    input_size=cfg.face.input_size,
                    providers=tuple(cfg.face.providers),
                    cuda_device_id=cfg.face.cuda_device_id,
                    reject_dir_name=args.reject_dir or cfg.paths.reject_dir,
                    recursive=args.recursive,
                    model_path=args.model or cfg.models.face_detector or None,
                    skip_dirs=skip_dirs,
                )
                _print_json(res.model_dump(mode="json"))
                return 1 if res.errors else 0

            if args.command == "copy":
                res = copy_to_dataset(
                    args.source,
                    args.destination,
                    dry_run=not args.apply,
                    include_captions=not args.no_captions,
                    dedupe=not args.no_dedupe,
                    include_unsupported=not args.supported_only,
                    prefix_with_subdir=args.prefix_subdir,
                    skip_dirs=skip_dirs,
                )
                _print_json(res.model_dump(mode="json"))
                return 0

            if args.command == "flatten":
                res = flatten_dataset(
                    args.dataset,
                    dry_run=not args.apply,
                    prefix_with_subdir=not args.no_prefix,
                    dedupe=not args.no_dedupe,
                    remove_empty_dirs=not args.keep_empty_dirs,
                    skip_dirs=skip_dirs,
                )
                _print_json(res.model_dump(mode="json"))
                return 0

            if args.command == "dedupe":
                res = dedupe_dataset(
                    args.dataset,
                    dry_run=not args.apply,
                    recursive=args.recursive,
                    dhash_max_distance=args.dhash_distance
                    if args.dhash_distance is not None
                    else cfg.dedupe.dhash_max_distance,
                    max_mae=args.max_mae
                    if args.max_mae is not None
                    else cfg.dedupe.max_mae,
                    max_aspect_delta=args.max_aspect_delta
                    if args.max_aspect_delta is not None
                    else cfg.dedupe.max_aspect_delta,
                    quarantine_dir_name=args.quarantine_dir
                    or cfg.dedupe.quarantine_dir,
                    skip_prefixes=tuple(args.skip_prefix)
                    if args.skip_prefix is not None
                    else tuple(cfg.dedupe.skip_prefixes),
                    skip_dirs=skip_dirs,
                )
                _print_json(res.model_dump(mode="json"))
                return 1 if res.errors else 0

            if args.command == "convert-avif":
                res = convert_avif_to_png(
                    args.dataset,
                    dry_run=not args.apply,
                    recursive=args.recursive,
                    delete_originals=args.delete_originals,
                    originals_dir_name=args.originals_dir or cfg.paths.originals_dir,
                    skip_dirs=skip_dirs,
                )
                _print_json(res.model_dump(mode="json"))
                return 1 if res.failed > 0 else 0

            if args.command == "convert":
                src_formats = (
                    [s.strip() for s in args.source_formats.split(",") if s.strip()]
                    if args.source_formats
                    else None
                )
                res = convert_images(
                    args.dataset,
                    dry_run=not args.apply,
                    target_format=args.target_format or cfg.convert.target_format,
                    source_formats=src_formats,
                    quality=args.quality
                    if args.quality is not None
                    else cfg.convert.quality,
                    recursive=args.recursive,
                    delete_originals=args.delete_originals,
                    originals_dir_name=args.originals_dir or cfg.paths.originals_dir,
                    skip_dirs=skip_dirs,
                )
                _print_json(res.model_dump(mode="json"))
                return 1 if res.failed > 0 else 0

            if args.command == "probe-video":
                _print_json(probe_video(args.video).model_dump(mode="json"))
                return 0

            if args.command == "extract-video":
                mode: Literal["interval", "scene"] = args.mode or cfg.video.default_mode
                res = extract_video_frames(
                    args.video,
                    args.output_dir,
                    dry_run=not args.apply,
                    mode=mode,
                    interval_seconds=args.interval_seconds
                    if args.interval_seconds is not None
                    else cfg.video.interval_seconds,
                    scene_threshold=args.scene_threshold
                    if args.scene_threshold is not None
                    else cfg.video.scene_threshold,
                    max_frames=args.max_frames
                    if args.max_frames is not None
                    else cfg.video.max_frames,
                    skip_black_frames=False
                    if args.keep_black
                    else cfg.video.skip_black_frames,
                    black_luma_threshold=cfg.video.black_luma_threshold,
                    prefix=args.prefix,
                )
                _print_json(res.model_dump(mode="json"))
                return 0

            if args.command == "extract-archive":
                res = extract_comic_archive(
                    args.archive,
                    args.output_dir,
                    dry_run=not args.apply,
                    flatten=not args.no_flatten,
                    dedupe=not args.no_dedupe,
                    prefix=args.prefix,
                    max_files=cfg.archives.max_files,
                    max_single_bytes=cfg.archives.max_single_bytes,
                    max_total_bytes=cfg.archives.max_total_bytes,
                )
                _print_json(res.model_dump(mode="json"))
                return 0

            if args.command == "rename":
                sort_by: Literal["name", "mtime", "sha256"] = (
                    args.sort_by or cfg.naming.sort_by
                )
                res = rename_dataset(
                    args.dataset,
                    dry_run=not args.apply,
                    pattern=args.pattern or cfg.naming.pattern,
                    start=args.start if args.start is not None else cfg.naming.start,
                    sort_by=sort_by,
                    prefix=args.prefix,
                    skip_prefixes=tuple(args.skip_prefix)
                    if args.skip_prefix is not None
                    else tuple(cfg.naming.skip_prefixes),
                    skip_dirs=skip_dirs,
                )
                _print_json(res.model_dump(mode="json"))
                return 0

        parser.error(f"Unknown command: {args.command}")
    except DatasetPrepError as exc:
        _print_json({"error": str(exc)})
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
