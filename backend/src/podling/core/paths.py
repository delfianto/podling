"""Filesystem root confinement helpers."""

from __future__ import annotations

from pathlib import Path


def resolve_child_path(root: Path, name: str) -> Path:
    """Resolve a strict relative descendant beneath ``root`` (rejecting root itself)."""
    if not name or Path(name).is_absolute():
        raise ValueError("Choose a path below the configured data root")
    resolved_root = root.resolve()
    target = (root / name).resolve()
    if not target.is_relative_to(resolved_root) or target == resolved_root:
        raise ValueError("Choose a path below the configured data root")
    return target


def resolve_inside_root(root: Path, relative: str) -> Path:
    """Resolve a relative path within ``root``, rejecting parent traversal and escapes."""
    if not relative or Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise ValueError(f"Expected a relative path within {root}: {relative!r}")
    resolved_root = root.resolve()
    target = (root / relative).resolve()
    if not target.is_relative_to(resolved_root):
        raise ValueError(f"Path escapes configured root: {relative}")
    return target
