"""Shared dataset directory, training image, and sidecar path confinement helpers."""

from __future__ import annotations

from pathlib import Path

from podling.core.paths import resolve_child_path

from .models import DatasetDomainError

TRAINING_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})
MAX_DATASET_INSPECTION_IMAGES = 10000


def resolve_dataset_dir(datasets_root: Path, dataset: str) -> Path:
    """Confine ``dataset`` beneath ``datasets_root`` and require an existing directory."""
    try:
        folder = resolve_child_path(datasets_root, dataset)
    except ValueError as exc:
        raise DatasetDomainError(str(exc)) from None
    if not folder.is_dir():
        raise DatasetDomainError("Dataset directory does not exist")
    return folder


def resolve_training_image(datasets_root: Path, dataset: str, image: str) -> Path:
    """Confine ``dataset`` and ``image`` and require an existing supported image file."""
    try:
        folder = resolve_child_path(datasets_root, dataset)
        path = resolve_child_path(folder, image)
    except ValueError as exc:
        raise DatasetDomainError(str(exc)) from None
    if not path.is_file() or path.suffix.lower() not in TRAINING_IMAGE_SUFFIXES:
        raise DatasetDomainError(
            "Choose an existing training image below its dataset folder"
        )
    return path


def paired_sidecar_path(image_path: Path) -> Path:
    """Return the paired ``.txt`` caption path beside ``image_path``."""
    return image_path.with_suffix(".txt")
