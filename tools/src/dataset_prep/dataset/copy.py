"""Copy images (and optional paired captions) into a dataset directory with SHA-256 dedupe."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from dataset_core.models import CopyResult, FilePlanItem
from dataset_core.paths import (
    DEFAULT_SKIP_DIRS,
    DatasetPrepError,
    ensure_output_dir,
    is_image_ext,
    is_supported_image_ext,
    iter_regular_files,
    require_existing_dir,
    sha256_file,
    unique_dest_path,
)


def _atomic_copy_file(source: Path, destination: Path) -> None:
    """Copy source to destination atomically without overwriting an existing file."""
    if destination.exists():
        raise DatasetPrepError(f"Refusing to overwrite existing file: {destination}")
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{destination.stem}.",
        suffix=destination.suffix,
        dir=destination.parent,
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        shutil.copy2(source, temp_path)
        os.chmod(temp_path, 0o644)
        os.link(temp_path, destination)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def copy_to_dataset(
    source_dir: str | Path,
    destination_dir: str | Path,
    *,
    dry_run: bool = True,
    include_captions: bool = True,
    dedupe: bool = True,
    include_unsupported: bool = True,
    prefix_with_subdir: bool = False,
    max_files: int = 20000,
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS,
) -> CopyResult:
    """Copy images from source_dir into destination_dir safely (dry-run by default)."""
    if max_files <= 0:
        raise DatasetPrepError("max_files must be positive")
    src = require_existing_dir(source_dir, label="source directory")
    dst = ensure_output_dir(destination_dir, create=not dry_run)
    if src == dst:
        raise DatasetPrepError("Source and destination directories must differ")

    known_hashes: set[str] = set()
    reserved: set[Path] = set()
    if dedupe and dst.exists():
        existing_files, _ = iter_regular_files(
            dst, recursive=False, include_hidden=False, skip_dirs=skip_dirs
        )
        for existing in existing_files:
            if is_image_ext(existing):
                known_hashes.add(sha256_file(existing))

    src_files, src_symlinks = iter_regular_files(
        src, recursive=True, include_hidden=False, skip_dirs=skip_dirs
    )
    if len(src_files) > max_files:
        raise DatasetPrepError(
            f"Source contains {len(src_files)} files, exceeding max_files={max_files}"
        )

    items: list[FilePlanItem] = []
    warnings: list[str] = []
    copied = 0
    captions_copied = 0
    skipped_duplicates = 0
    skipped_other = 0

    for file_path in src_files:
        if not is_image_ext(file_path):
            if not (include_captions and file_path.suffix.lower() == ".txt"):
                skipped_other += 1
            continue
        if not include_unsupported and not is_supported_image_ext(file_path):
            skipped_other += 1
            continue

        if dedupe:
            digest = sha256_file(file_path)
            if digest in known_hashes:
                skipped_duplicates += 1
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

        rel = file_path.relative_to(src)
        if prefix_with_subdir and rel.parent != Path("."):
            slug = "__".join(rel.parent.parts)
            target_name = f"{slug}__{file_path.name}"
        else:
            target_name = file_path.name

        dest_path = unique_dest_path(dst, target_name, reserved)
        if not dry_run:
            _atomic_copy_file(file_path, dest_path)
        copied += 1
        items.append(
            FilePlanItem(
                source=str(file_path),
                destination=str(dest_path),
                action="would_copy" if dry_run else "copied",
            )
        )

        if include_captions:
            caption_src = file_path.with_suffix(".txt")
            if caption_src.is_file() and not caption_src.is_symlink():
                caption_dst = dest_path.with_suffix(".txt")
                if caption_dst.exists() or caption_dst in reserved:
                    warnings.append(f"Skipped caption overwrite for {caption_dst.name}")
                else:
                    reserved.add(caption_dst)
                    if not dry_run:
                        _atomic_copy_file(caption_src, caption_dst)
                    captions_copied += 1

    return CopyResult(
        dry_run=dry_run,
        source=str(src),
        destination=str(dst),
        copied=copied,
        captions_copied=captions_copied,
        skipped_duplicates=skipped_duplicates,
        skipped_symlinks=len(src_symlinks),
        skipped_other=skipped_other,
        items=items,
        warnings=warnings,
    )
