"""Explicit no-clobber sidecar publication for completed batch caption jobs."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from pathlib import Path

from .images import count_unique_image_stems, resolve_dataset_folder, source_stamp
from .models import CaptionJobError, Variant
from .repository import CaptionRepository


def apply_trigger_prefix(caption: str, trigger: str) -> str:
    """Prepend ``trigger, `` unless the caption already equals or starts with ``trigger,``."""
    if trigger and caption != trigger and not caption.startswith(f"{trigger},"):
        return f"{trigger}, {caption}"
    return caption


def publish_job_captions(
    *,
    repo: CaptionRepository,
    dataset_root: Path,
    job_id: str,
    variant: Variant,
    stamp_fn: Callable[[Path], str] = source_stamp,
) -> dict[str, int]:
    """Publish a completed job's variant via exclusive hard-link creation (never overwrites)."""
    status = repo.get_status(job_id)
    if status["status"] != "complete":
        raise CaptionJobError("Wait for caption generation to complete", 409)
    folder = resolve_dataset_folder(dataset_root, status["folder"])
    stems = count_unique_image_stems(folder)
    rows = repo.list_succeeded_images(job_id)
    written, skipped = 0, 0
    for row in rows:
        path = folder / row["name"]
        caption = row[variant]
        try:
            if (
                not caption
                or stems[path.stem.casefold()] != 1
                or path.is_symlink()
                or stamp_fn(path) != row["stamp"]
            ):
                skipped += 1
                continue
            final_caption = apply_trigger_prefix(caption, status["trigger"])
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=folder
            ) as output:
                output.write(final_caption + "\n")
                output.flush()
                # A hard link publishes a complete file and never replaces existing edits.
                os.link(output.name, path.with_suffix(".txt"))
            written += 1
        except (FileExistsError, FileNotFoundError):
            skipped += 1
    return {"written": written, "skipped": skipped}
