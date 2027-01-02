"""Exact and near-duplicate image detection with safe quarantine."""

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Sequence
from itertools import combinations
from pathlib import Path

from PIL import Image, ImageChops, ImageOps, ImageStat

from dataset_core.models import DedupeGroup, DedupeResult, FilePlanItem
from dataset_core.paths import (
    DEFAULT_SKIP_DIRS,
    DatasetPrepError,
    is_image_ext,
    iter_regular_files,
    require_existing_dir,
    sha256_file,
    unique_dest_path,
)

_THUMB_SIZE = 64


def _signature(path: Path) -> tuple[int, int, int, bytes]:
    with Image.open(path) as raw:
        raw.load()
        oriented = ImageOps.exif_transpose(raw)
        width, height = oriented.size
        gray = oriented.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        gray_pixels = gray.tobytes()
        dhash = 0
        for row in range(8):
            base = row * 9
            for col in range(8):
                dhash = (dhash << 1) | (
                    1 if gray_pixels[base + col] > gray_pixels[base + col + 1] else 0
                )
        thumb = oriented.convert("RGB").resize(
            (_THUMB_SIZE, _THUMB_SIZE), Image.Resampling.BILINEAR
        )
        return width, height, dhash, thumb.tobytes()


def _mean_abs_error(a: bytes, b: bytes) -> float:
    image_a = Image.frombytes("RGB", (_THUMB_SIZE, _THUMB_SIZE), a)
    image_b = Image.frombytes("RGB", (_THUMB_SIZE, _THUMB_SIZE), b)
    diff = ImageChops.difference(image_a, image_b)
    means = ImageStat.Stat(diff).mean
    return sum(means) / len(means) if means else 0.0


def dedupe_dataset(
    dataset_dir: str | Path,
    *,
    dry_run: bool = True,
    recursive: bool = False,
    dhash_max_distance: int = 8,
    max_mae: float = 8.0,
    max_aspect_delta: float = 0.15,
    quarantine_dir_name: str = "_duplicates",
    skip_prefixes: Sequence[str] = ("FaceCrop_",),
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS,
) -> DedupeResult:
    """Detect exact and near-duplicate images and quarantine extra copies."""
    if not 0 <= dhash_max_distance <= 64:
        raise DatasetPrepError("dhash_max_distance must be between 0 and 64")
    if max_mae < 0:
        raise DatasetPrepError("max_mae must be >= 0")
    if max_aspect_delta < 0:
        raise DatasetPrepError("max_aspect_delta must be >= 0")
    if (
        not quarantine_dir_name
        or Path(quarantine_dir_name).name != quarantine_dir_name
        or quarantine_dir_name in {".", ".."}
    ):
        raise DatasetPrepError(f"Invalid quarantine_dir_name: {quarantine_dir_name!r}")

    root = require_existing_dir(dataset_dir, label="dataset directory")
    effective_skip = skip_dirs | {quarantine_dir_name}
    files, _ = iter_regular_files(
        root, recursive=recursive, include_hidden=False, skip_dirs=effective_skip
    )
    folded_prefixes = tuple(prefix.casefold() for prefix in skip_prefixes if prefix)
    images = [
        path
        for path in files
        if is_image_ext(path)
        and not (
            folded_prefixes
            and any(
                path.name.casefold().startswith(prefix) for prefix in folded_prefixes
            )
        )
    ]
    warnings: list[str] = []
    records: list[tuple[Path, int, int, int, bytes, str]] = []
    for path in images:
        try:
            digest = sha256_file(path)
            width, height, dhash, thumb = _signature(path)
        except Exception as exc:  # noqa: BLE001 — keep deduping readable images
            warnings.append(f"Skipped unreadable image {path.name}: {exc}")
            continue
        records.append((path, width, height, dhash, thumb, digest))

    count = len(records)
    parent = list(range(count))

    def _find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def _union(a: int, b: int) -> None:
        root_a, root_b = _find(a), _find(b)
        if root_a != root_b:
            parent[root_b] = root_a

    by_hash: dict[str, list[int]] = defaultdict(list)
    for index, record in enumerate(records):
        by_hash[record[5]].append(index)
    for indices in by_hash.values():
        for other in indices[1:]:
            _union(indices[0], other)

    aspect_limit = 1.0 + max_aspect_delta
    for i, j in combinations(range(count), 2):
        _path_i, width_i, height_i, dhash_i, thumb_i, digest_i = records[i]
        _path_j, width_j, height_j, dhash_j, thumb_j, digest_j = records[j]
        if (dhash_i ^ dhash_j).bit_count() > dhash_max_distance:
            continue
        if digest_i == digest_j:
            continue
        aspect_i = width_i / max(1, height_i)
        aspect_j = width_j / max(1, height_j)
        if max(aspect_i, aspect_j) / max(1e-9, min(aspect_i, aspect_j)) > aspect_limit:
            continue
        if _mean_abs_error(thumb_i, thumb_j) < max_mae:
            _union(i, j)

    clusters: dict[int, list[int]] = defaultdict(list)
    for index in range(count):
        clusters[_find(index)].append(index)

    groups: list[DedupeGroup] = []
    plans: list[tuple[Path, Path, str]] = []
    exact_duplicates = 0
    near_duplicates = 0
    reserved: set[Path] = set()
    ordered_clusters = sorted(
        (indices for indices in clusters.values() if len(indices) > 1),
        key=lambda indices: min(records[i][0].as_posix() for i in indices),
    )
    for cluster in ordered_clusters:
        ordered = sorted(
            cluster,
            key=lambda i: (
                records[i][0].name.casefold().startswith("facecrop_"),
                -(records[i][1] * records[i][2]),
                len(records[i][0].relative_to(root).parts),
                records[i][0].name.casefold(),
                records[i][0].as_posix(),
            ),
        )
        keep_idx = ordered[0]
        keep_path = records[keep_idx][0]
        keep_rel = str(keep_path.relative_to(root))
        dup_idxs = ordered[1:]
        kind = "exact" if len({records[i][5] for i in cluster}) == 1 else "near"
        dup_rels = [str(records[i][0].relative_to(root)) for i in dup_idxs]
        groups.append(DedupeGroup(keep=keep_rel, duplicates=dup_rels, kind=kind))
        if kind == "exact":
            exact_duplicates += len(dup_idxs)
        else:
            near_duplicates += len(dup_idxs)
        for idx in dup_idxs:
            source = records[idx][0]
            rel = source.relative_to(root)
            dest_parent = root / quarantine_dir_name / rel.parent
            dest = unique_dest_path(dest_parent, source.name, reserved)
            plans.append((source, dest, f"{kind}_duplicate_of:{keep_rel}"))

    items: list[FilePlanItem] = []
    quarantined = 0
    captions_moved = 0
    errors: list[str] = []
    if not dry_run:
        (root / quarantine_dir_name).mkdir(parents=True, exist_ok=True)
    for source, dest, reason in plans:
        caption_src = source.with_suffix(".txt")
        caption_dest = dest.with_suffix(".txt")
        has_caption = caption_src.is_file() and not caption_src.is_symlink()
        if dry_run:
            quarantined += 1
            if has_caption:
                captions_moved += 1
            items.append(
                FilePlanItem(
                    source=str(source),
                    destination=str(dest),
                    action="would_quarantine",
                    reason=reason,
                )
            )
            continue
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, dest)
        except OSError as exc:
            errors.append(f"{source.name}: {exc}")
            items.append(
                FilePlanItem(
                    source=str(source),
                    destination=str(dest),
                    action="failed",
                    reason=str(exc),
                )
            )
            continue
        quarantined += 1
        if has_caption:
            if caption_dest.exists():
                warnings.append(f"Skipped caption overwrite for {caption_dest}")
            else:
                try:
                    os.replace(caption_src, caption_dest)
                    captions_moved += 1
                    reason = f"{reason}; caption_moved"
                except OSError as exc:
                    errors.append(f"{caption_src.name}: {exc}")
        items.append(
            FilePlanItem(
                source=str(source),
                destination=str(dest),
                action="quarantined",
                reason=reason,
            )
        )

    duplicate_total = exact_duplicates + near_duplicates
    return DedupeResult(
        dry_run=dry_run,
        dataset=str(root),
        total_images=len(images),
        unique_images=max(0, len(images) - duplicate_total),
        exact_duplicates=exact_duplicates,
        near_duplicates=near_duplicates,
        quarantined=quarantined,
        captions_moved=captions_moved,
        quarantine_dir=str(root / quarantine_dir_name),
        items=items,
        groups=groups,
        warnings=warnings,
        errors=errors,
    )
