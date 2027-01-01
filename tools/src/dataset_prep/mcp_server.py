"""Local stdio MCP server (`podling-prep-mcp`) wrapping dataset_prep."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .archives import extract_comic_archive
from .audit import audit_dataset
from .convert import convert_avif_to_png
from .copy import copy_to_dataset
from .flatten import flatten_dataset
from .paths import DatasetPrepError
from .video import extract_video_frames, probe_video

SERVER_INSTRUCTIONS = (
    "Local host-side dataset preparation MCP for Podling/Fizgig. "
    "All mutating tools default to dry_run=True; always preview the plan first "
    "and pass dry_run=False only after reviewing conflicts/duplicates. "
    "AVIF conversion writes lossless PNG and quarantines originals into _originals/ by default. "
    "Set PODLING_PREP_ALLOWED_ROOTS (colon-separated) to confine accessible host directories."
)


def create_server() -> MCPServer:
    server = MCPServer("podling-dataset-prep", instructions=SERVER_INSTRUCTIONS)
    read = ToolAnnotations(read_only_hint=True, destructive_hint=False)
    write = ToolAnnotations(read_only_hint=False, destructive_hint=False)

    @server.tool(annotations=read, name="audit_dataset")
    def tool_audit_dataset(
        dataset: str,
        min_short_side: int = 512,
        warn_short_side: int = 768,
        max_aspect_ratio: float = 2.5,
        recursive: bool = False,
        check_duplicates: bool = True,
        check_captions: bool = True,
        check_integrity: bool = True,
    ) -> dict[str, Any]:
        """Audit a dataset directory for corrupt files, hidden leftovers, AVIF/unsupported formats, low resolution, extreme aspect ratios, duplicates, and caption coverage."""
        try:
            return audit_dataset(
                dataset,
                min_short_side=min_short_side,
                warn_short_side=warn_short_side,
                max_aspect_ratio=max_aspect_ratio,
                recursive=recursive,
                check_duplicates=check_duplicates,
                check_captions=check_captions,
                check_integrity=check_integrity,
            ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=read, name="probe_video")
    def tool_probe_video(video_path: str) -> dict[str, Any]:
        """Read width, height, FPS, duration, and frame count of a local video via ffprobe."""
        try:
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
            return copy_to_dataset(
                source,
                destination,
                dry_run=dry_run,
                include_captions=include_captions,
                dedupe=dedupe,
                include_unsupported=include_unsupported,
                prefix_with_subdir=prefix_with_subdir,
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
            return flatten_dataset(
                dataset,
                dry_run=dry_run,
                prefix_with_subdir=prefix_with_subdir,
                dedupe=dedupe,
                remove_empty_dirs=remove_empty_dirs,
            ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="convert_avif_to_png")
    def tool_convert_avif_to_png(
        dataset: str,
        dry_run: bool = True,
        recursive: bool = False,
        delete_originals: bool = False,
        originals_dir_name: str = "_originals",
    ) -> dict[str, Any]:
        """Convert AVIF images to lossless PNG and quarantine originals into _originals/ by default."""
        try:
            return convert_avif_to_png(
                dataset,
                dry_run=dry_run,
                recursive=recursive,
                delete_originals=delete_originals,
                originals_dir_name=originals_dir_name,
            ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=write, name="extract_video_frames")
    def tool_extract_video_frames(
        video_path: str,
        output_dir: str,
        dry_run: bool = True,
        mode: Literal["interval", "scene"] = "interval",
        interval_seconds: float = 1.0,
        scene_threshold: float = 0.35,
        max_frames: int = 200,
        skip_black_frames: bool = True,
        prefix: str | None = None,
    ) -> dict[str, Any]:
        """Extract lossless PNG frames from a local video via ffmpeg, skipping blank black frames by default."""
        try:
            return extract_video_frames(
                video_path,
                output_dir,
                dry_run=dry_run,
                mode=mode,
                interval_seconds=interval_seconds,
                scene_threshold=scene_threshold,
                max_frames=max_frames,
                skip_black_frames=skip_black_frames,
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
            return extract_comic_archive(
                archive_path,
                output_dir,
                dry_run=dry_run,
                flatten=flatten,
                dedupe=dedupe,
                prefix=prefix,
            ).model_dump(mode="json")
        except DatasetPrepError as exc:
            raise ToolError(str(exc)) from None

    return server


def main() -> None:
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
