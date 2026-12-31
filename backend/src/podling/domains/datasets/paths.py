"""Shared dataset directory, training image, and sidecar path confinement helpers."""

from __future__ import annotations

from pathlib import Path

from podling.core.paths import resolve_child_path

from .models import DatasetDomainError

TRAINING_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})
MAX_DATASET_INSPECTION_IMAGES = 10000


def normalize_dataset_input(datasets_root: Path, dataset: str) -> str:
    """Normalize relative, ``/datasets/...``, or root-prefixed dataset names safely."""
    cleaned = dataset.strip()
    if not cleaned:
        raise DatasetDomainError("Dataset name must not be empty")
    raw_path = Path(cleaned)
    if ".." in raw_path.parts:
        raise DatasetDomainError(
            "Path traversal outside the dataset root is not allowed"
        )
    if cleaned == "/datasets":
        raise DatasetDomainError("Choose a dataset folder inside /datasets")
    if cleaned.startswith("/datasets/"):
        rel = cleaned[len("/datasets/") :].strip("/")
        if not rel or ".." in Path(rel).parts:
            raise DatasetDomainError("Choose a dataset folder inside /datasets")
        return rel
    if raw_path.is_absolute():
        resolved_root = datasets_root.resolve()
        if not raw_path.is_relative_to(resolved_root) or raw_path == resolved_root:
            raise DatasetDomainError("Dataset path must stay inside the dataset root")
        return str(raw_path.relative_to(resolved_root))
    rel = cleaned.strip("/")
    if not rel:
        raise DatasetDomainError("Dataset name must not be empty")
    return rel


def resolve_dataset_dir(datasets_root: Path, dataset: str) -> Path:
    """Confine ``dataset`` beneath ``datasets_root`` and require an existing directory."""
    rel = normalize_dataset_input(datasets_root, dataset)
    try:
        folder = resolve_child_path(datasets_root, rel)
    except ValueError as exc:
        raise DatasetDomainError(str(exc)) from None
    if not folder.is_dir():
        raise DatasetDomainError("Dataset directory does not exist")
    return folder


def container_dataset_path(datasets_root: Path, dataset: str) -> str:
    """Return the confined absolute folder path string for upstream Fizgig APIs."""
    return str(resolve_dataset_dir(datasets_root, dataset))


def resolve_training_image(datasets_root: Path, dataset: str, image: str) -> Path:
    """Confine ``dataset`` and ``image`` and require an existing supported image file."""
    rel = normalize_dataset_input(datasets_root, dataset)
    try:
        folder = resolve_child_path(datasets_root, rel)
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
