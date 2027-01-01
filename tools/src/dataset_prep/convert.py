"""Convert AVIF images to lossless PNG for Fizgig ingestion."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

from .models import ConvertResult, FilePlanItem
from .paths import (
    DEFAULT_SKIP_DIRS,
    DatasetPrepError,
    is_convertible_avif,
    iter_regular_files,
    require_existing_dir,
    unique_dest_path,
)


def _save_png_no_clobber(avif_path: Path, png_path: Path) -> None:
    if png_path.exists():
        raise DatasetPrepError(f"Refusing to overwrite existing PNG: {png_path}")
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{png_path.stem}.",
        suffix=".png",
        dir=png_path.parent,
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        with Image.open(avif_path) as raw:
            transposed = ImageOps.exif_transpose(raw)
            mode = (
                transposed.mode
                if transposed.mode in ("RGB", "RGBA", "L", "LA")
                else ("RGBA" if "A" in transposed.getbands() else "RGB")
            )
            image = transposed if transposed.mode == mode else transposed.convert(mode)
            image.save(temp_path, format="PNG")
        os.link(temp_path, png_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def convert_avif_to_png(
    dataset_dir: str | Path,
    *,
    dry_run: bool = True,
    recursive: bool = False,
    delete_originals: bool = False,
    originals_dir_name: str = "_originals",
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS,
) -> ConvertResult:
    """Convert AVIF files to lossless PNG, quarantining originals to _originals/ by default."""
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
    avifs = [path for path in files if is_convertible_avif(path)]

    items: list[FilePlanItem] = []
    errors: list[str] = []
    converted = 0
    quarantined = 0
    deleted = 0
    captions_copied = 0
    failed = 0
    reserved: set[Path] = set()
    originals_root = root / originals_dir_name

    for avif_path in avifs:
        target_png = unique_dest_path(
            avif_path.parent, avif_path.with_suffix(".png").name, reserved
        )
        if dry_run:
            converted += 1
            items.append(
                FilePlanItem(
                    source=str(avif_path),
                    destination=str(target_png),
                    action="would_convert_png",
                    reason="delete_original"
                    if delete_originals
                    else f"quarantine_to:{originals_dir_name}",
                )
            )
            continue

        try:
            _save_png_no_clobber(avif_path, target_png)
        except Exception as exc:  # noqa: BLE001 — isolate per-file corrupt AVIF errors
            failed += 1
            errors.append(f"{avif_path.name}: {exc}")
            items.append(
                FilePlanItem(
                    source=str(avif_path),
                    destination=str(target_png),
                    action="failed",
                    reason=str(exc),
                )
            )
            continue

        converted += 1
        caption_src = avif_path.with_suffix(".txt")
        if caption_src.is_file() and not caption_src.is_symlink():
            caption_dst = target_png.with_suffix(".txt")
            if caption_dst != caption_src and not caption_dst.exists():
                shutil.copy2(caption_src, caption_dst)
                captions_copied += 1

        if delete_originals:
            avif_path.unlink()
            deleted += 1
            reason = "deleted_original"
        else:
            rel = avif_path.relative_to(root)
            quarantine_parent = originals_root / rel.parent
            quarantine_parent.mkdir(parents=True, exist_ok=True)
            quarantine_dest = unique_dest_path(quarantine_parent, avif_path.name)
            os.replace(avif_path, quarantine_dest)
            quarantined += 1
            reason = f"quarantined:{quarantine_dest}"

        items.append(
            FilePlanItem(
                source=str(avif_path),
                destination=str(target_png),
                action="converted_png",
                reason=reason,
            )
        )

    return ConvertResult(
        dry_run=dry_run,
        dataset=str(root),
        converted=converted,
        quarantined=quarantined,
        deleted=deleted,
        captions_copied=captions_copied,
        failed=failed,
        items=items,
        errors=errors,
    )
