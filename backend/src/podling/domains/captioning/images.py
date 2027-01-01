"""Dataset folder resolution, image eligibility, source stamps, and JPEG encoding."""

from __future__ import annotations

import base64
import io
import os
from collections import Counter
from pathlib import Path

from PIL import Image, ImageOps

from .models import CaptionJobError

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def resolve_dataset_folder(dataset_root: Path, name: str) -> Path:
    """Resolve a container-visible or relative folder inside ``dataset_root``."""
    resolved_root = dataset_root.resolve()
    path = Path(name)
    if path.is_absolute():
        # Fizgig's API uses container-visible paths even when the dev gateway runs on the host.
        if path.is_relative_to("/datasets"):
            path = path.relative_to("/datasets")
        elif path.is_relative_to(resolved_root):
            path = path.relative_to(resolved_root)
        else:
            raise CaptionJobError("Select a folder inside the dataset root")
    folder = (resolved_root / path).resolve()
    if (
        folder == resolved_root
        or not folder.is_relative_to(resolved_root)
        or not folder.is_dir()
    ):
        raise CaptionJobError("Select a folder inside the dataset root")
    return folder


def source_stamp(path: Path) -> str:
    """Compute a filesystem identity stamp detecting edits or replacements."""
    stat = path.stat()
    return f"{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}"


def _list_regular_images(folder: Path) -> list[Path]:
    paths: list[Path] = []
    with os.scandir(folder) as it:
        for entry in it:
            if (
                not entry.name.startswith(".")
                and Path(entry.name).suffix.lower() in IMAGE_SUFFIXES
                and not entry.is_symlink()
                and entry.is_file(follow_symlinks=False)
            ):
                paths.append(Path(entry.path))
    return sorted(paths)


def count_unique_image_stems(folder: Path) -> Counter[str]:
    """Count case-folded stems across eligible non-hidden, non-symlink images."""
    return Counter(path.stem.casefold() for path in _list_regular_images(folder))


def select_eligible_images(folder: Path, limit: int = 0) -> list[Path]:
    """Return uncaptioned images with unique case-folded stems; limit applies post-filter."""
    images = _list_regular_images(folder)
    stems = Counter(path.stem.casefold() for path in images)
    eligible = [
        path
        for path in images
        if stems[path.stem.casefold()] == 1
        and not os.path.lexists(path.with_suffix(".txt"))
    ]
    if limit:
        eligible = eligible[:limit]
    return eligible


def encode_image_data_url(path: Path, max_side: int) -> str:
    """EXIF-transpose, convert to RGB, thumbnail to ``max_side``, and return a JPEG data URL."""
    with Image.open(path) as source, io.BytesIO() as output:
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((max_side, max_side))
        image.save(output, "JPEG", quality=90)
        return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode(
            "ascii"
        )
