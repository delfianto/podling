"""Dataset folder inspection and atomic UTF-8 manual caption read/write rules."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from podling.core.paths import resolve_child_path

from .models import CaptionReadResult, DatasetDomainError, DatasetInspection
from .paths import (
    MAX_DATASET_INSPECTION_IMAGES,
    TRAINING_IMAGE_SUFFIXES,
    normalize_dataset_input,
    paired_sidecar_path,
    resolve_dataset_dir,
    resolve_training_image,
)

MAX_CAPTION_UTF8_BYTES = 65536


def inspect_dataset_folder(datasets_root: Path, dataset: str) -> DatasetInspection:
    """Return sorted non-symlink training images and paired caption count (bounded)."""
    folder = resolve_dataset_dir(datasets_root, dataset)
    images: list[str] = []
    for path in folder.iterdir():
        if (
            path.is_file()
            and not path.is_symlink()
            and path.suffix.lower() in TRAINING_IMAGE_SUFFIXES
        ):
            images.append(path.name)
            if len(images) > MAX_DATASET_INSPECTION_IMAGES:
                raise DatasetDomainError(
                    "Dataset exceeds the 10000 image inspection limit"
                )
    images.sort()
    captioned = sum(paired_sidecar_path(folder / name).is_file() for name in images)
    return DatasetInspection(
        dataset=dataset,
        path=str(folder),
        images=tuple(images),
        captioned=captioned,
    )


def list_dataset_entries(datasets_root: Path, dataset: str) -> list[dict[str, str]]:
    """Fast gallery listing using a single ``os.scandir`` pass without opening image headers."""
    rel = normalize_dataset_input(datasets_root, dataset)
    folder = resolve_dataset_dir(datasets_root, dataset)
    images: list[tuple[str, str]] = []
    txt_stems: set[str] = set()
    with os.scandir(folder) as it:
        for entry in it:
            if not entry.is_file(follow_symlinks=False):
                continue
            name = entry.name
            dot = name.rfind(".")
            if dot <= 0:
                continue
            suffix = name[dot:].lower()
            if suffix in TRAINING_IMAGE_SUFFIXES:
                images.append((name, name[:dot]))
                if len(images) > MAX_DATASET_INSPECTION_IMAGES:
                    raise DatasetDomainError(
                        "Dataset exceeds the 10000 image inspection limit"
                    )
            elif suffix == ".txt":
                txt_stems.add(name[:dot])
    images.sort(key=lambda pair: pair[0])
    items: list[dict[str, str]] = []
    for name, stem in images:
        caption = ""
        if stem in txt_stems:
            sidecar = folder / f"{stem}.txt"
            try:
                if sidecar.stat().st_size <= MAX_CAPTION_UTF8_BYTES:
                    caption = sidecar.read_text(encoding="utf-8", errors="replace")
            except OSError:
                caption = ""
        items.append(
            {
                "name": name,
                "path": f"/datasets/{rel}/{name}",
                "caption": caption,
            }
        )
    return items


def read_paired_caption(
    datasets_root: Path, dataset: str, image: str
) -> CaptionReadResult:
    """Read a paired UTF-8 sidecar caption, distinguishing absent vs empty files."""
    image_path = resolve_training_image(datasets_root, dataset, image)
    try:
        folder = resolve_child_path(datasets_root, dataset)
        sidecar = resolve_child_path(
            folder, str(paired_sidecar_path(image_path).relative_to(folder))
        )
    except ValueError as exc:
        raise DatasetDomainError(str(exc)) from None
    if not sidecar.exists():
        return CaptionReadResult(caption="", exists=False)
    if sidecar.stat().st_size > MAX_CAPTION_UTF8_BYTES:
        raise DatasetDomainError("Caption exceeds 64 KiB")
    try:
        text = sidecar.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise DatasetDomainError("Caption file is not valid UTF-8") from None
    return CaptionReadResult(caption=text, exists=True)


def write_paired_caption(
    datasets_root: Path, dataset: str, image: str, caption: str
) -> None:
    """Replace one approved paired UTF-8 ``.txt`` caption atomically via ``os.replace``."""
    try:
        encoded = caption.encode("utf-8")
    except UnicodeEncodeError:
        raise DatasetDomainError("Caption text is not valid UTF-8") from None
    if len(encoded) > MAX_CAPTION_UTF8_BYTES:
        raise DatasetDomainError("Caption exceeds 64 KiB")
    sidecar = paired_sidecar_path(resolve_training_image(datasets_root, dataset, image))
    if sidecar.is_symlink():
        raise DatasetDomainError("Caption symlinks are not writable")
    fd, temp = tempfile.mkstemp(prefix=".caption-", dir=sidecar.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(caption)
        os.replace(temp, sidecar)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
