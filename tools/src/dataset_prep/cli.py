"""Unified JSON-output CLI (`podling-prep`) for local dataset preparation."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Literal

from .archives import extract_comic_archive
from .audit import audit_dataset
from .convert import convert_avif_to_png
from .copy import copy_to_dataset
from .flatten import flatten_dataset
from .paths import DatasetPrepError
from .video import extract_video_frames, probe_video


def _print_json(data: object) -> None:
    json.dump(data, sys.stdout, indent=2)
    sys.stdout.write("\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="podling-prep",
        description="Local host-side dataset intake, hygiene, audit, extraction, and AVIF-to-PNG tooling.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Audit a dataset folder for readiness.")
    p_audit.add_argument("dataset", help="Path to the dataset directory.")
    p_audit.add_argument("--min-short-side", type=int, default=512)
    p_audit.add_argument("--warn-short-side", type=int, default=768)
    p_audit.add_argument("--max-aspect-ratio", type=float, default=2.5)
    p_audit.add_argument("--recursive", action="store_true")
    p_audit.add_argument("--no-duplicates", action="store_true")
    p_audit.add_argument("--no-captions", action="store_true")
    p_audit.add_argument("--no-integrity", action="store_true")
    p_audit.add_argument("--fail-on-issues", action="store_true")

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

    p_conv = sub.add_parser("convert-avif", help="Convert AVIF images to lossless PNG.")
    p_conv.add_argument("dataset", help="Path to the dataset directory.")
    p_conv.add_argument("--apply", action="store_true", help="Write PNGs on disk.")
    p_conv.add_argument("--recursive", action="store_true")
    p_conv.add_argument("--delete-originals", action="store_true")
    p_conv.add_argument("--originals-dir", default="_originals")

    p_probe = sub.add_parser("probe-video", help="Inspect video metadata via ffprobe.")
    p_probe.add_argument("video", help="Path to video file.")

    p_vid = sub.add_parser(
        "extract-video", help="Extract PNG frames from a video via ffmpeg."
    )
    p_vid.add_argument("video", help="Path to video file.")
    p_vid.add_argument("output_dir", help="Destination dataset directory.")
    p_vid.add_argument("--apply", action="store_true", help="Extract frames to disk.")
    p_vid.add_argument("--mode", choices=["interval", "scene"], default="interval")
    p_vid.add_argument("--interval-seconds", type=float, default=1.0)
    p_vid.add_argument("--scene-threshold", type=float, default=0.35)
    p_vid.add_argument("--max-frames", type=int, default=200)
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

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "audit":
            res = audit_dataset(
                args.dataset,
                min_short_side=args.min_short_side,
                warn_short_side=args.warn_short_side,
                max_aspect_ratio=args.max_aspect_ratio,
                recursive=args.recursive,
                check_duplicates=not args.no_duplicates,
                check_captions=not args.no_captions,
                check_integrity=not args.no_integrity,
            )
            _print_json(res.model_dump(mode="json"))
            return 1 if args.fail_on_issues and not res.ready else 0

        if args.command == "copy":
            res = copy_to_dataset(
                args.source,
                args.destination,
                dry_run=not args.apply,
                include_captions=not args.no_captions,
                dedupe=not args.no_dedupe,
                include_unsupported=not args.supported_only,
                prefix_with_subdir=args.prefix_subdir,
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
            )
            _print_json(res.model_dump(mode="json"))
            return 0

        if args.command == "convert-avif":
            res = convert_avif_to_png(
                args.dataset,
                dry_run=not args.apply,
                recursive=args.recursive,
                delete_originals=args.delete_originals,
                originals_dir_name=args.originals_dir,
            )
            _print_json(res.model_dump(mode="json"))
            return 1 if res.failed > 0 else 0

        if args.command == "probe-video":
            _print_json(probe_video(args.video).model_dump(mode="json"))
            return 0

        if args.command == "extract-video":
            mode: Literal["interval", "scene"] = args.mode
            res = extract_video_frames(
                args.video,
                args.output_dir,
                dry_run=not args.apply,
                mode=mode,
                interval_seconds=args.interval_seconds,
                scene_threshold=args.scene_threshold,
                max_frames=args.max_frames,
                skip_black_frames=not args.keep_black,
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
