"""Two-phase collision-safe uniform filename renaming for dataset folders."""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from dataset_core.models import FilePlanItem, RenameResult
from dataset_core.paths import (
    DEFAULT_SKIP_DIRS,
    DatasetPrepError,
    is_image_ext,
    iter_regular_files,
    require_existing_dir,
    sanitize_stem,
    sha256_file,
)

SortBy = Literal["name", "mtime", "sha256"]
_PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
_INDEX_SPEC_RE = re.compile(r"^index(?::0?([1-9]\d?)d)?$")


def validate_naming_pattern(pattern: str) -> None:
    """Validate that pattern only uses {dataset} and {index[:0Nd]} placeholders."""
    cleaned = pattern.strip()
    if not cleaned:
        raise DatasetPrepError("Naming pattern must not be empty")
    if "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise DatasetPrepError(
            f"Naming pattern must not contain path separators: {pattern!r}"
        )
    has_index = False
    for match in _PLACEHOLDER_RE.finditer(cleaned):
        token = match.group(1)
        if token == "dataset":
            continue
        if _INDEX_SPEC_RE.match(token):
            has_index = True
            continue
        raise DatasetPrepError(
            f"Unsupported placeholder '{{{token}}}' in naming pattern {pattern!r}; "
            "use only {dataset} and {index} (e.g. '{dataset}_{index:04d}')."
        )
    if "{" in _PLACEHOLDER_RE.sub("", cleaned) or "}" in _PLACEHOLDER_RE.sub(
        "", cleaned
    ):
        raise DatasetPrepError(f"Unbalanced braces in naming pattern: {pattern!r}")
    if not has_index:
        raise DatasetPrepError(
            f"Naming pattern must include {{index}} to keep filenames unique: {pattern!r}"
        )


def _format_stem(pattern: str, dataset: str, index: int) -> str:
    def _replace(match: re.Match[str]) -> str:
        token = match.group(1)
        if token == "dataset":
            return dataset
        idx_match = _INDEX_SPEC_RE.match(token)
        assert idx_match is not None
        width_raw = idx_match.group(1)
        if width_raw:
            return f"{index:0{int(width_raw)}d}"
        return str(index)

    rendered = _PLACEHOLDER_RE.sub(_replace, pattern)
    return sanitize_stem(rendered)


def _sort_images(images: list[Path], sort_by: SortBy) -> list[Path]:
    if sort_by == "name":
        return sorted(images, key=lambda p: p.name.casefold())
    if sort_by == "mtime":
        return sorted(images, key=lambda p: (p.stat().st_mtime_ns, p.name.casefold()))
    if sort_by == "sha256":
        return sorted(images, key=lambda p: (sha256_file(p), p.name.casefold()))
    raise DatasetPrepError(f"Unsupported sort_by mode: {sort_by!r}")


def rename_dataset(
    dataset_dir: str | Path,
    *,
    dry_run: bool = True,
    pattern: str = "{dataset}_{index:04d}",
    start: int = 1,
    sort_by: SortBy = "name",
    prefix: str | None = None,
    skip_prefixes: Sequence[str] = ("FaceCrop_",),
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS,
) -> RenameResult:
    """Rename visible images (and paired .txt sidecars) uniformly using two-phase staging."""
    validate_naming_pattern(pattern)
    if start < 0:
        raise DatasetPrepError("start index must be >= 0")

    root = require_existing_dir(dataset_dir, label="dataset directory")
    dataset_slug = sanitize_stem(
        prefix if prefix is not None and prefix.strip() else root.name
    )
    folded_skips = tuple(p.casefold() for p in skip_prefixes if p)

    files, _ = iter_regular_files(
        root, recursive=False, include_hidden=False, skip_dirs=skip_dirs
    )
    all_images = [p for p in files if is_image_ext(p)]
    images: list[Path] = []
    skipped_prefix = 0
    for img in all_images:
        folded_name = img.name.casefold()
        if folded_skips and any(folded_name.startswith(sp) for sp in folded_skips):
            skipped_prefix += 1
            continue
        images.append(img)
    images = _sort_images(images, sort_by)

    plans: list[tuple[Path, Path, Path | None, Path | None]] = []
    seen_targets: set[Path] = set()
    items: list[FilePlanItem] = []
    unchanged = 0
    captions_renamed = 0

    for offset, src_img in enumerate(images):
        seq = start + offset
        stem = _format_stem(pattern, dataset_slug, seq)
        dst_img = root / f"{stem}{src_img.suffix.lower()}"
        if dst_img in seen_targets:
            raise DatasetPrepError(
                f"Naming pattern {pattern!r} produced colliding filename: {dst_img.name}"
            )
        seen_targets.add(dst_img)

        src_cap = src_img.with_suffix(".txt")
        has_cap = src_cap.is_file() and not src_cap.is_symlink()
        dst_cap = dst_img.with_suffix(".txt") if has_cap else None

        if src_img == dst_img and (not has_cap or src_cap == dst_cap):
            unchanged += 1
            items.append(
                FilePlanItem(
                    source=str(src_img),
                    destination=str(dst_img),
                    action="unchanged",
                )
            )
            continue

        plans.append((src_img, dst_img, src_cap if has_cap else None, dst_cap))
        if has_cap:
            captions_renamed += 1
        items.append(
            FilePlanItem(
                source=str(src_img),
                destination=str(dst_img),
                action="would_rename" if dry_run else "renamed",
            )
        )

    if not dry_run and plans:
        moving_sources: set[Path] = set()
        for src_img, _dst_img, src_cap, _dst_cap in plans:
            moving_sources.add(src_img)
            if src_cap is not None:
                moving_sources.add(src_cap)

        for _src_img, dst_img, _src_cap, dst_cap in plans:
            if dst_img.exists() and dst_img not in moving_sources:
                raise DatasetPrepError(
                    f"Refusing to overwrite unrelated file: {dst_img}"
                )
            if (
                dst_cap is not None
                and dst_cap.exists()
                and dst_cap not in moving_sources
            ):
                raise DatasetPrepError(
                    f"Refusing to overwrite unrelated caption: {dst_cap}"
                )

        token = uuid.uuid4().hex[:10]
        staged: list[
            tuple[Path, Path, Path, Path | None, Path | None, Path | None]
        ] = []
        try:
            # Phase 1: move all changing files out of the target namespace.
            for idx, (src_img, dst_img, src_cap, dst_cap) in enumerate(plans):
                tmp_img = root / f".rename_{token}_{idx:05d}{src_img.suffix.lower()}"
                os.replace(src_img, tmp_img)
                tmp_cap: Path | None = None
                if src_cap is not None and dst_cap is not None:
                    tmp_cap = root / f".rename_{token}_{idx:05d}.txt"
                    os.replace(src_cap, tmp_cap)
                staged.append((src_img, tmp_img, dst_img, src_cap, tmp_cap, dst_cap))

            # Phase 2: move staged files into their exact final names.
            for _src_img, tmp_img, dst_img, _src_cap, tmp_cap, dst_cap in staged:
                os.replace(tmp_img, dst_img)
                if tmp_cap is not None and dst_cap is not None:
                    os.replace(tmp_cap, dst_cap)
        except Exception:
            # Best-effort rollback for any files still sitting in staging.
            for src_img, tmp_img, _dst_img, src_cap, tmp_cap, _dst_cap in reversed(
                staged
            ):
                if tmp_img.exists() and not src_img.exists():
                    os.replace(tmp_img, src_img)
                if (
                    tmp_cap is not None
                    and src_cap is not None
                    and tmp_cap.exists()
                    and not src_cap.exists()
                ):
                    os.replace(tmp_cap, src_cap)
            raise

    return RenameResult(
        dry_run=dry_run,
        dataset=str(root),
        pattern=pattern,
        start=start,
        sort_by=sort_by,
        renamed=len(plans),
        captions_renamed=captions_renamed,
        unchanged=unchanged,
        skipped_prefix=skipped_prefix,
        items=items,
    )
