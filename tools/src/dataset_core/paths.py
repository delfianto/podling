"""Shared path confinement, extension sets, hashing, and collision-safe naming."""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path, PurePosixPath

# Formats Fizgig accepts reliably for training datasets.
FIZGIG_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
CONVERTIBLE_TO_PNG_EXTS = frozenset({".avif"})
UNSUPPORTED_IMAGE_EXTS = frozenset(
    {
        ".avif",
        ".heic",
        ".heif",
        ".jxl",
        ".tiff",
        ".tif",
        ".bmp",
        ".gif",
        ".svg",
        ".psd",
    }
)
ALL_IMAGE_EXTS = FIZGIG_IMAGE_EXTS | UNSUPPORTED_IMAGE_EXTS
VIDEO_EXTS = frozenset(
    {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".wmv", ".flv"}
)
SIMPLE_ARCHIVE_EXTS = frozenset(
    {".cbz", ".cbr", ".cb7", ".cbt", ".zip", ".rar", ".7z", ".tar"}
)
TAR_SUFFIXES = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst", ".tgz", ".tbz2", ".txz")
DEFAULT_SKIP_DIRS = frozenset({"_reject", "_duplicates", "_originals", "originals"})

_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")
_MULTI_UNDERSCORE_RE = re.compile(r"_{3,}")
_SCOPED_ALLOWED_ROOTS: ContextVar[tuple[Path, ...] | None] = ContextVar(
    "podling_prep_allowed_roots", default=None
)


class DatasetPrepError(ValueError):
    """Domain error raised for invalid paths, unsafe archives, or missing binaries."""


@contextmanager
def allowed_roots_scope(roots: Sequence[str | Path]) -> Generator[None]:
    """Temporarily enforce allowed root prefixes for the current CLI/MCP call."""
    resolved = tuple(Path(r).expanduser().resolve() for r in roots if str(r).strip())
    token = _SCOPED_ALLOWED_ROOTS.set(resolved)
    try:
        yield
    finally:
        _SCOPED_ALLOWED_ROOTS.reset(token)


def get_allowed_roots() -> tuple[Path, ...]:
    """Return active allowlist from PODLING_PREP_ALLOWED_ROOTS or scoped config."""
    raw = os.environ.get("PODLING_PREP_ALLOWED_ROOTS", "").strip()
    if raw:
        roots: list[Path] = []
        for entry in raw.split(os.pathsep):
            cleaned = entry.strip()
            if cleaned:
                roots.append(Path(cleaned).expanduser().resolve())
        return tuple(roots)
    scoped = _SCOPED_ALLOWED_ROOTS.get()
    return scoped if scoped is not None else ()


def check_allowed_root(path: Path) -> Path:
    """Enforce PODLING_PREP_ALLOWED_ROOTS when configured."""
    resolved = path.expanduser().resolve()
    allowed = get_allowed_roots()
    if allowed and not any(resolved.is_relative_to(root) for root in allowed):
        raise DatasetPrepError(f"Path is outside allowed roots: {resolved}")
    return resolved


def require_existing_dir(path: str | Path, *, label: str = "directory") -> Path:
    """Validate that path exists, is a directory, and passes optional root allowlist."""
    candidate = check_allowed_root(Path(path))
    if not candidate.exists():
        raise DatasetPrepError(f"{label} does not exist: {candidate}")
    if not candidate.is_dir():
        raise DatasetPrepError(f"{label} is not a directory: {candidate}")
    return candidate


def require_existing_file(path: str | Path, *, label: str = "file") -> Path:
    """Validate that path exists, is a regular file (not symlink), and passes allowlist."""
    raw = Path(path).expanduser()
    if raw.is_symlink():
        raise DatasetPrepError(f"Refusing symlink {label}: {raw}")
    candidate = check_allowed_root(raw)
    if not candidate.exists():
        raise DatasetPrepError(f"{label} does not exist: {candidate}")
    if not candidate.is_file():
        raise DatasetPrepError(f"{label} is not a file: {candidate}")
    return candidate


def ensure_output_dir(path: str | Path, *, create: bool) -> Path:
    """Validate an output directory path, creating it only when create=True."""
    candidate = check_allowed_root(Path(path))
    if candidate.exists() and not candidate.is_dir():
        raise DatasetPrepError(f"Output path is not a directory: {candidate}")
    if create:
        candidate.mkdir(parents=True, exist_ok=True)
    return candidate


def resolve_inside_root(root: Path, relative: str) -> Path:
    """Resolve a relative path within root, rejecting absolute paths and traversal."""
    if not relative or Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise DatasetPrepError(f"Expected relative path inside {root}: {relative!r}")
    resolved_root = root.resolve()
    target = (resolved_root / relative).resolve()
    if not target.is_relative_to(resolved_root):
        raise DatasetPrepError(f"Path escapes root {resolved_root}: {relative!r}")
    return target


def validate_archive_member_path(member_name: str) -> PurePosixPath:
    """Validate an archive member path to prevent zip-slip or absolute writes."""
    normalized = member_name.replace("\\", "/")
    if not normalized or normalized.startswith("/") or "\x00" in normalized:
        raise DatasetPrepError(f"Unsafe archive member path: {member_name!r}")
    # Reject Windows drive letters such as C:/foo.
    if len(normalized) >= 2 and normalized[1] == ":" and normalized[0].isalpha():
        raise DatasetPrepError(f"Unsafe archive member path: {member_name!r}")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or ".." in pure.parts:
        raise DatasetPrepError(f"Unsafe archive member path: {member_name!r}")
    return pure


def is_hidden_name(name: str) -> bool:
    return name.startswith(".")


def is_image_ext(path: Path) -> bool:
    return path.suffix.lower() in ALL_IMAGE_EXTS


def is_supported_image_ext(path: Path) -> bool:
    return path.suffix.lower() in FIZGIG_IMAGE_EXTS


def is_convertible_avif(path: Path) -> bool:
    return path.suffix.lower() in CONVERTIBLE_TO_PNG_EXTS


def is_video_path(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTS


def is_archive_path(path: Path) -> bool:
    lower = path.name.lower()
    if any(lower.endswith(suffix) for suffix in TAR_SUFFIXES):
        return True
    return path.suffix.lower() in SIMPLE_ARCHIVE_EXTS


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def sanitize_stem(name: str) -> str:
    """Normalize a filename stem or relative directory slug cleanly."""
    cleaned = _SAFE_SEGMENT_RE.sub("_", name.strip())
    cleaned = _MULTI_UNDERSCORE_RE.sub("__", cleaned).strip("._-")
    return cleaned or "item"


def unique_dest_path(
    directory: Path,
    filename: str,
    reserved: set[Path] | None = None,
) -> Path:
    """Return a non-colliding destination path inside directory."""
    src = Path(filename)
    stem = sanitize_stem(src.stem)
    suffix = src.suffix.lower()
    candidate = directory / f"{stem}{suffix}"
    taken = reserved if reserved is not None else set()
    if not candidate.exists() and candidate not in taken:
        taken.add(candidate)
        return candidate
    index = 1
    while True:
        candidate = directory / f"{stem}_{index:03d}{suffix}"
        if not candidate.exists() and candidate not in taken:
            taken.add(candidate)
            return candidate
        index += 1


def iter_regular_files(
    root: Path,
    *,
    recursive: bool = True,
    include_hidden: bool = False,
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS,
) -> tuple[list[Path], list[Path]]:
    """List sorted regular files beneath root and separately report skipped symlinks."""
    files: list[Path] = []
    symlinks: list[Path] = []

    def _scan(directory: Path) -> None:
        with os.scandir(directory) as entries:
            ordered = sorted(entries, key=lambda entry: entry.name.casefold())
        for entry in ordered:
            name = entry.name
            if not include_hidden and is_hidden_name(name):
                continue
            entry_path = Path(entry.path)
            if entry.is_symlink():
                symlinks.append(entry_path)
                continue
            if entry.is_dir(follow_symlinks=False):
                if recursive and name not in skip_dirs:
                    _scan(entry_path)
            elif entry.is_file(follow_symlinks=False):
                files.append(entry_path)

    _scan(root)
    return files, symlinks
