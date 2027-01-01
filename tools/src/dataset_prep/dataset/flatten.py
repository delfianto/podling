"""Flatten nested dataset folders safely with collision-free naming and dedupe."""

from __future__ import annotations

import os
from pathlib import Path

from dataset_core.models import FilePlanItem, FlattenResult
from dataset_core.paths import (
    DEFAULT_SKIP_DIRS,
    DatasetPrepError,
    is_image_ext,
    iter_regular_files,
    require_existing_dir,
    sanitize_stem,
    sha256_file,
    unique_dest_path,
)


def _move_no_clobber(source: Path, destination: Path) -> None:
    if destination.exists():
        raise DatasetPrepError(f"Refusing to overwrite existing file: {destination}")
    os.replace(source, destination)


def flatten_dataset(
    dataset_dir: str | Path,
    *,
    dry_run: bool = True,
    prefix_with_subdir: bool = True,
    dedupe: bool = True,
    remove_empty_dirs: bool = True,
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS,
) -> FlattenResult:
    """Move images (and paired .txt sidecars) from nested subdirectories into dataset_dir."""
    root = require_existing_dir(dataset_dir, label="dataset directory")
    all_files, symlinks = iter_regular_files(
        root, recursive=True, include_hidden=False, skip_dirs=skip_dirs
    )

    known_hashes: set[str] = set()
    reserved: set[Path] = set()
    top_level_images = [p for p in all_files if p.parent == root and is_image_ext(p)]
    nested_images = [p for p in all_files if p.parent != root and is_image_ext(p)]

    if dedupe:
        for img in top_level_images:
            known_hashes.add(sha256_file(img))

    items: list[FilePlanItem] = []
    warnings: list[str] = []
    moved = 0
    captions_moved = 0
    duplicates_skipped = 0

    for file_path in nested_images:
        if dedupe:
            digest = sha256_file(file_path)
            if digest in known_hashes:
                duplicates_skipped += 1
                items.append(
                    FilePlanItem(
                        source=str(file_path),
                        destination="",
                        action="skip_duplicate",
                        reason=f"sha256:{digest[:12]}",
                    )
                )
                continue
            known_hashes.add(digest)

        rel = file_path.relative_to(root)
        if prefix_with_subdir:
            slug = "__".join(sanitize_stem(part) for part in rel.parent.parts)
            target_name = f"{slug}__{file_path.name}"
        else:
            target_name = file_path.name

        dest_path = unique_dest_path(root, target_name, reserved)
        if not dry_run:
            _move_no_clobber(file_path, dest_path)
        moved += 1
        items.append(
            FilePlanItem(
                source=str(file_path),
                destination=str(dest_path),
                action="would_move" if dry_run else "moved",
            )
        )

        caption_src = file_path.with_suffix(".txt")
        if caption_src.is_file() and not caption_src.is_symlink():
            caption_dst = dest_path.with_suffix(".txt")
            if caption_dst.exists() or caption_dst in reserved:
                warnings.append(f"Left caption in place (collision): {caption_src}")
            else:
                reserved.add(caption_dst)
                if not dry_run:
                    _move_no_clobber(caption_src, caption_dst)
                captions_moved += 1

    dirs_removed = 0
    if not dry_run and remove_empty_dirs:
        subdirs = sorted(
            (
                p
                for p in root.rglob("*")
                if p.is_dir()
                and not p.is_symlink()
                and not any(part in skip_dirs for part in p.relative_to(root).parts)
            ),
            key=lambda p: len(p.parts),
            reverse=True,
        )
        for subdir in subdirs:
            try:
                subdir.rmdir()
                dirs_removed += 1
            except OSError:
                # Directory still contains files (duplicates, videos, captions, etc.).
                continue

    return FlattenResult(
        dry_run=dry_run,
        dataset=str(root),
        moved=moved,
        captions_moved=captions_moved,
        duplicates_skipped=duplicates_skipped,
        symlinks_skipped=len(symlinks),
        dirs_removed=dirs_removed,
        items=items,
        warnings=warnings,
    )
