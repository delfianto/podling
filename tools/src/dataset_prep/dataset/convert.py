"""Convert images to a configurable target format (default: lossless PNG) for Fizgig."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps

from dataset_core.models import ConvertResult, FilePlanItem
from dataset_core.paths import (
    DEFAULT_SKIP_DIRS,
    DatasetPrepError,
    iter_regular_files,
    require_existing_dir,
    unique_dest_path,
)

TargetFormat = Literal["png", "jpg", "webp"]
_TARGET_EXT: dict[TargetFormat, str] = {
    "png": ".png",
    "jpg": ".jpg",
    "webp": ".webp",
}
_PILLOW_FORMAT: dict[TargetFormat, str] = {
    "png": "PNG",
    "jpg": "JPEG",
    "webp": "WEBP",
}
_CONVERTIBLE_SOURCE_EXTS = frozenset(
    {
        ".avif",
        ".bmp",
        ".gif",
        ".heic",
        ".heif",
        ".jpeg",
        ".jpg",
        ".jxl",
        ".png",
        ".tif",
        ".tiff",
        ".webp",
    }
)


def _normalize_target_format(raw: str) -> TargetFormat:
    cleaned = raw.strip().lower().lstrip(".")
    if cleaned == "jpeg":
        cleaned = "jpg"
    if cleaned not in _TARGET_EXT:
        raise DatasetPrepError(
            f"Unsupported target format {raw!r}; choose 'png', 'jpg', or 'webp'."
        )
    return cleaned  # type: ignore[return-value]


def _normalize_source_exts(
    target_format: TargetFormat,
    source_formats: Sequence[str] | None,
) -> frozenset[str]:
    target_ext = _TARGET_EXT[target_format]
    excluded = {".jpg", ".jpeg"} if target_format == "jpg" else {target_ext}
    if source_formats is None:
        return _CONVERTIBLE_SOURCE_EXTS - excluded
    normalized: set[str] = set()
    for item in source_formats:
        ext = item.strip().lower()
        if not ext:
            continue
        if not ext.startswith("."):
            ext = f".{ext}"
        if ext in excluded:
            continue
        normalized.add(ext)
    return frozenset(normalized)


def _save_converted_no_clobber(
    src_path: Path,
    dst_path: Path,
    target_format: TargetFormat,
    quality: int,
) -> None:
    if dst_path.exists():
        raise DatasetPrepError(f"Refusing to overwrite existing file: {dst_path}")
    target_ext = _TARGET_EXT[target_format]
    pillow_fmt = _PILLOW_FORMAT[target_format]
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{dst_path.stem}.",
        suffix=target_ext,
        dir=dst_path.parent,
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        with Image.open(src_path) as raw:
            transposed = ImageOps.exif_transpose(raw)
            if target_format == "jpg":
                if transposed.mode in ("RGBA", "LA", "P"):
                    bg = Image.new("RGB", transposed.size, (255, 255, 255))
                    rgba = transposed.convert("RGBA")
                    bg.paste(rgba, mask=rgba.split()[-1])
                    image = bg
                elif transposed.mode != "RGB":
                    image = transposed.convert("RGB")
                else:
                    image = transposed
                image.save(temp_path, format=pillow_fmt, quality=quality, optimize=True)
            elif target_format == "webp":
                has_alpha = "A" in transposed.getbands()
                mode = "RGBA" if has_alpha else "RGB"
                image = (
                    transposed if transposed.mode == mode else transposed.convert(mode)
                )
                image.save(temp_path, format=pillow_fmt, quality=quality)
            else:
                mode = (
                    transposed.mode
                    if transposed.mode in ("RGB", "RGBA", "L", "LA")
                    else ("RGBA" if "A" in transposed.getbands() else "RGB")
                )
                image = (
                    transposed if transposed.mode == mode else transposed.convert(mode)
                )
                image.save(temp_path, format=pillow_fmt)
        os.chmod(temp_path, 0o644)
        os.link(temp_path, dst_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def convert_images(
    dataset_dir: str | Path,
    *,
    dry_run: bool = True,
    target_format: str = "png",
    source_formats: Sequence[str] | None = None,
    quality: int = 95,
    recursive: bool = False,
    delete_originals: bool = False,
    originals_dir_name: str = "_originals",
    max_workers: int = 0,
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS,
) -> ConvertResult:
    """Convert matching images to target_format (default: lossless PNG)."""
    if not (1 <= quality <= 100):
        raise DatasetPrepError("quality must be between 1 and 100")
    fmt = _normalize_target_format(target_format)
    target_ext = _TARGET_EXT[fmt]
    src_exts = _normalize_source_exts(fmt, source_formats)

    root = require_existing_dir(dataset_dir, label="dataset directory")
    if Path(originals_dir_name).name != originals_dir_name or originals_dir_name in (
        "",
        ".",
        "..",
    ):
        raise DatasetPrepError(f"Invalid originals_dir_name: {originals_dir_name!r}")

    effective_skip = skip_dirs | {originals_dir_name}
    files, _ = iter_regular_files(
        root, recursive=recursive, include_hidden=False, skip_dirs=effective_skip
    )
    candidates = [path for path in files if path.suffix.lower() in src_exts]

    items: list[FilePlanItem] = []
    errors: list[str] = []
    reserved: set[Path] = set()
    originals_root = root / originals_dir_name

    # Reserve deterministic unique destination paths on the main thread before encoding.
    planned: list[tuple[Path, Path, Path | None]] = []
    for src_path in candidates:
        target_path = unique_dest_path(
            src_path.parent, src_path.with_suffix(target_ext).name, reserved
        )
        quarantine_dest: Path | None = None
        if not delete_originals:
            rel = src_path.relative_to(root)
            quarantine_parent = originals_root / rel.parent
            quarantine_dest = unique_dest_path(
                quarantine_parent, src_path.name, reserved
            )
        planned.append((src_path, target_path, quarantine_dest))

    action_verb = f"convert_{fmt}"
    if dry_run:
        for src_path, target_path, _q in planned:
            items.append(
                FilePlanItem(
                    source=str(src_path),
                    destination=str(target_path),
                    action=f"would_{action_verb}",
                    reason="delete_original"
                    if delete_originals
                    else f"quarantine_to:{originals_dir_name}",
                )
            )
        return ConvertResult(
            dry_run=True,
            dataset=str(root),
            converted=len(planned),
            quarantined=0,
            deleted=0,
            captions_copied=0,
            failed=0,
            items=items,
            errors=errors,
        )

    def _run_one(
        job: tuple[Path, Path, Path | None],
    ) -> tuple[FilePlanItem, bool, int, int, int, str | None]:
        src_path, target_path, quarantine_dest = job
        try:
            _save_converted_no_clobber(src_path, target_path, fmt, quality)
        except Exception as exc:  # noqa: BLE001 — isolate per-file corrupt image errors
            return (
                FilePlanItem(
                    source=str(src_path),
                    destination=str(target_path),
                    action="failed",
                    reason=str(exc),
                ),
                False,
                0,
                0,
                0,
                f"{src_path.name}: {exc}",
            )

        cap_copied = 0
        caption_src = src_path.with_suffix(".txt")
        if caption_src.is_file() and not caption_src.is_symlink():
            caption_dst = target_path.with_suffix(".txt")
            if caption_dst != caption_src and not caption_dst.exists():
                shutil.copy2(caption_src, caption_dst)
                cap_copied = 1

        if delete_originals:
            src_path.unlink()
            return (
                FilePlanItem(
                    source=str(src_path),
                    destination=str(target_path),
                    action=f"converted_{fmt}",
                    reason="deleted_original",
                ),
                True,
                0,
                1,
                cap_copied,
                None,
            )

        assert quarantine_dest is not None
        quarantine_dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src_path, quarantine_dest)
        return (
            FilePlanItem(
                source=str(src_path),
                destination=str(target_path),
                action=f"converted_{fmt}",
                reason=f"quarantined:{quarantine_dest}",
            ),
            True,
            1,
            0,
            cap_copied,
            None,
        )

    workers = max_workers if max_workers > 0 else min(8, max(1, os.cpu_count() or 1))
    if workers == 1 or len(planned) <= 1:
        results = [_run_one(job) for job in planned]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_run_one, planned))

    converted = 0
    quarantined = 0
    deleted = 0
    captions_copied = 0
    failed = 0
    for item, ok, q, d, c, err in results:
        items.append(item)
        if ok:
            converted += 1
            quarantined += q
            deleted += d
            captions_copied += c
        else:
            failed += 1
            if err:
                errors.append(err)

    return ConvertResult(
        dry_run=False,
        dataset=str(root),
        converted=converted,
        quarantined=quarantined,
        deleted=deleted,
        captions_copied=captions_copied,
        failed=failed,
        items=items,
        errors=errors,
    )


def convert_avif_to_png(
    dataset_dir: str | Path,
    *,
    dry_run: bool = True,
    recursive: bool = False,
    delete_originals: bool = False,
    originals_dir_name: str = "_originals",
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS,
) -> ConvertResult:
    """Convert AVIF files to lossless PNG (convenience wrapper over convert_images)."""
    return convert_images(
        dataset_dir,
        dry_run=dry_run,
        target_format="png",
        source_formats=("avif",),
        recursive=recursive,
        delete_originals=delete_originals,
        originals_dir_name=originals_dir_name,
        skip_dirs=skip_dirs,
    )
